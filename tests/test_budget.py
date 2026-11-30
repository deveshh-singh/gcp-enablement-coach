"""The daily budget and each user's share of it."""

import pytest
from google.api_core.exceptions import Aborted

from app.budget import DAY_USED, OK, USER_USED, MemoryBudget
from app.coach import (
    Coach,
    UserLimitReached,
)
from app.firestore_db import backoff, retry_when_contended
from tests.helpers import (
    LONG_TEXT,
    SAMPLES,
    USER,
    Clock,
    CountingWriter,
    make_coach,
    signed_in,
)


def spend_quizzes(coach, count, user=USER):
    for _ in range(count):
        coach.quiz_from_material(LONG_TEXT, user)


def test_the_31st_call_from_one_user_is_refused():
    writer = CountingWriter()
    coach = make_coach(writer)
    spend_quizzes(coach, 30)
    with pytest.raises(UserLimitReached):
        coach.quiz_from_material(LONG_TEXT, USER)
    assert writer.calls == 30


def test_one_users_limit_does_not_affect_another():
    coach = make_coach(user_model_calls=1)
    spend_quizzes(coach, 1)
    spend_quizzes(coach, 1, "user-2")


def test_user_limit_resets_the_next_day():
    clock = Clock()
    coach = make_coach(clock=clock, user_model_calls=1)
    spend_quizzes(coach, 1)
    clock.now += 86_400
    spend_quizzes(coach, 1)


def test_a_refused_call_costs_nothing():
    budget = MemoryBudget(10, Clock(), user_calls=1)
    assert budget.spend("a") == OK
    assert budget.spend("a") == USER_USED
    for _ in range(9):
        assert budget.spend("b" + str(_)) == OK
    assert budget.spend("c") == DAY_USED


def test_a_search_costs_a_user_one_call_but_the_day_ten():
    budget = MemoryBudget(10, Clock(), user_calls=1)
    assert budget.spend("a", units=10) == OK
    assert budget.spend("b") == DAY_USED


def test_user_limit_over_http_is_polite(reader):
    coach = make_coach(user_model_calls=1)
    client = signed_in(coach, reader)
    assert client.post("/api/quiz/text", json={"text": LONG_TEXT}).status_code == 200
    refused = client.post("/api/quiz/text", json={"text": LONG_TEXT})
    assert refused.status_code == 429
    assert "tomorrow" in refused.json()["detail"]
    other = {"Authorization": "Bearer other-token"}
    assert client.post("/api/quiz/text", json={"text": LONG_TEXT}, headers=other).status_code == 200


def test_the_signed_in_user_is_the_one_charged(reader):
    class Recording(MemoryBudget):
        users = []

        def spend(self, user, units=1):
            self.users.append(user)
            return super().spend(user, units)

    budget = Recording()
    coach = Coach(CountingWriter(), budget, samples=SAMPLES)
    signed_in(coach, reader).post("/api/quiz/text", json={"text": LONG_TEXT})
    assert budget.users == [USER]


def test_a_contended_transaction_is_tried_again():
    replies = iter([Aborted("busy"), Aborted("busy"), OK])
    waits = []

    def attempt():
        reply = next(replies)
        if isinstance(reply, Exception):
            raise reply
        return reply

    assert retry_when_contended(attempt, sleep=waits.append) == OK
    assert len(waits) == 2


def test_contention_that_never_clears_is_refused():
    def attempt():
        raise Aborted("busy")

    with pytest.raises(Aborted):
        retry_when_contended(attempt, sleep=lambda _: None)


def test_a_commit_the_library_gave_up_on_is_tried_again():
    """Found against the emulator: ten requests at once exhaust the library's own
    five commit attempts, which it reports as a ValueError, not as Aborted."""
    replies = iter([ValueError("Failed to commit transaction in 5 attempts."), OK])

    def attempt():
        reply = next(replies)
        if isinstance(reply, Exception):
            raise reply
        return reply

    assert retry_when_contended(attempt, sleep=lambda _: None) == OK


def test_other_errors_are_not_retried():
    calls = []

    def attempt():
        calls.append(1)
        raise ValueError("something else")

    with pytest.raises(ValueError, match="something else"):
        retry_when_contended(attempt, sleep=lambda _: None)
    assert len(calls) == 1


def test_waits_grow_but_stay_under_two_seconds():
    assert all(0 <= backoff(n) <= min(2.0, 0.05 * 2**n) for n in range(10) for _ in range(50))
