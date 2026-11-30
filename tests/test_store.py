"""Where quizzes in progress and visitor counts live between requests.

The memory versions run everywhere. The Firestore versions run against Google's
Firestore emulator, which CI starts; locally, start it with `make emulator`. They are
skipped when FIRESTORE_EMULATOR_HOST isn't set, so a plain `pytest` needs no Java.
"""

import dataclasses
import os
import threading
import uuid

import pytest

from app import firestore_db, store
from app.budget import DAY_USED, OK, FirestoreBudget
from app.coach import QuizNotFound
from tests.helpers import LONG_TEXT, USER, Clock, make_coach

QUIZ = {"topic": "custom", "questions": [{"question": "Q?", "options": ["A", "B", "C", "D"], "answer": "B"}], "job": None}

needs_emulator = pytest.mark.skipif(not os.environ.get("FIRESTORE_EMULATOR_HOST"), reason="Firestore emulator isn't running")


def test_memory_store_returns_what_was_saved():
    quizzes = store.MemoryQuizStore(60, 10, Clock())
    quizzes.save("a", QUIZ)
    assert quizzes.load("a")["questions"] == QUIZ["questions"]
    assert quizzes.load("missing") is None


def test_memory_store_forgets_expired_quizzes():
    clock = Clock()
    quizzes = store.MemoryQuizStore(60, 10, clock)
    quizzes.save("a", QUIZ)
    clock.now += 61
    assert quizzes.load("a") is None


def test_coach_uses_the_store_it_is_given():
    class Recording(store.MemoryQuizStore):
        saved: list = []

        def save(self, quiz_id, quiz):
            self.saved.append(quiz_id)
            super().save(quiz_id, quiz)

    quizzes = Recording(60, 10)
    coach = make_coach()
    coach._quizzes = quizzes
    quiz = coach.quiz_from_material(LONG_TEXT, USER)
    assert quizzes.saved == [quiz["quiz_id"]]
    assert coach.grade(quiz["quiz_id"], ["B"] * 5)["total"] == 5


def test_a_quiz_another_copy_of_the_service_wrote_can_be_marked():
    """Two Coaches sharing one store stand in for two Cloud Run instances."""
    shared = store.MemoryQuizStore(3_600, 100)
    first, second = make_coach(), make_coach()
    first._quizzes = second._quizzes = shared
    quiz = first.quiz_from_material(LONG_TEXT, USER)
    assert second.grade(quiz["quiz_id"], ["B"] * 5)["total"] == 5


def test_a_quiz_that_was_never_issued_is_not_found():
    with pytest.raises(QuizNotFound):
        make_coach().grade(uuid.uuid4().hex, ["B"] * 5)


def test_visitor_documents_do_not_reveal_the_address():
    key = store.visitor_key("203.0.113.9", "2026-11-30T10")
    assert "203" not in key
    assert key != store.visitor_key("203.0.113.9", "2026-11-30T11")
    assert key == store.visitor_key("203.0.113.9", "2026-11-30T10")


def test_collection_names_carry_the_environment_prefix(monkeypatch):
    monkeypatch.setattr(firestore_db, "settings", dataclasses.replace(firestore_db.settings, firestore_prefix="staging-"))
    assert firestore_db.collection_name("quizzes") == "staging-quizzes"


# Against the Firestore emulator.


@pytest.fixture
def firestore_client():
    from google.cloud import firestore

    return firestore.Client(project=os.environ.get("GOOGLE_CLOUD_PROJECT", "demo-coach"))


@needs_emulator
def test_firestore_store_round_trip(firestore_client):
    quizzes = store.FirestoreQuizStore(3_600, lambda: firestore_client)
    quiz_id = uuid.uuid4().hex
    quizzes.save(quiz_id, QUIZ)
    loaded = quizzes.load(quiz_id)
    assert loaded["questions"] == QUIZ["questions"]
    assert loaded["expires_at"] > loaded["created"]
    assert quizzes.load(uuid.uuid4().hex) is None


@needs_emulator
def test_firestore_store_treats_an_expired_quiz_as_gone(firestore_client):
    """Firestore's TTL deletion can lag by a day, so the code checks the time too."""
    quizzes = store.FirestoreQuizStore(-1, lambda: firestore_client)
    quiz_id = uuid.uuid4().hex
    quizzes.save(quiz_id, QUIZ)
    assert quizzes.load(quiz_id) is None


@needs_emulator
def test_firestore_visitor_limit_holds_under_concurrency(firestore_client):
    counter = store.FirestoreVisitorCounter(lambda: firestore_client)
    visitor = uuid.uuid4().hex
    results: list[bool] = []

    def attempt():
        results.append(counter.allow(visitor, 6))

    threads = [threading.Thread(target=attempt) for _ in range(10)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert results.count(True) == 6


@needs_emulator
def test_firestore_budget_never_overspends_under_concurrency(firestore_client, monkeypatch):
    monkeypatch.setattr(firestore_db, "firestore_client", lambda: firestore_client)
    budget = FirestoreBudget(daily_calls=5, user_calls=100, collection=f"usage-{uuid.uuid4().hex}")
    results: list[str] = []

    def attempt():
        results.append(budget.spend(USER))

    threads = [threading.Thread(target=attempt) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert results.count(OK) == 5
    assert results.count(DAY_USED) == 3


@needs_emulator
def test_ping_succeeds_when_firestore_answers(firestore_client):
    store.ping(lambda: firestore_client)
