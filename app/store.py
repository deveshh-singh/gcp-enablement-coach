"""Where quizzes in progress and per-visitor counts are kept between requests.

Cloud Run may run more than one copy of this service, and stops a copy that has been
idle. Anything kept in one copy's memory is lost to the others and lost on a stop, so
production keeps these in Firestore. The memory versions are for tests and local runs.

Firestore deletes an expired document on its own, using a TTL policy on `expires_at`
(see infra/firestore.tf). That deletion can take up to a day, so the code also checks
the time itself and treats an expired quiz as gone.
"""

from __future__ import annotations

import datetime as dt
import functools
import hashlib
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from typing import Any, Protocol

from app.budget import retry_when_contended
from app.config import settings


@functools.cache
def firestore_client() -> Any:
    """One client for the process. It's thread-safe and keeps its connections open."""
    from google.cloud import firestore

    return firestore.Client()


def collection_name(name: str) -> str:
    return settings.firestore_prefix + name


class QuizStore(Protocol):
    def save(self, quiz_id: str, quiz: dict) -> None: ...

    def load(self, quiz_id: str) -> dict | None:
        """Return the quiz, or None if it has expired or never existed."""
        ...


class VisitorCounter(Protocol):
    def allow(self, visitor: str, limit: int) -> bool:
        """Count one quiz for this visitor in the current hour. Return False, and
        count nothing, if they have already made `limit` quizzes this hour."""
        ...


class MemoryQuizStore:
    def __init__(self, lifetime_seconds: int, max_quizzes: int, clock: Callable[[], float] = time.time):
        self._lifetime = lifetime_seconds
        self._max = max_quizzes
        self._clock = clock
        self._lock = threading.Lock()
        self._quizzes: OrderedDict[str, dict] = OrderedDict()

    def save(self, quiz_id: str, quiz: dict) -> None:
        with self._lock:
            self._quizzes[quiz_id] = {**quiz, "created": self._clock()}
            while len(self._quizzes) > self._max:
                self._quizzes.popitem(last=False)

    def load(self, quiz_id: str) -> dict | None:
        with self._lock:
            oldest_allowed = self._clock() - self._lifetime
            for key in [k for k, q in self._quizzes.items() if q["created"] < oldest_allowed]:
                del self._quizzes[key]
            return self._quizzes.get(quiz_id)


class FirestoreQuizStore:
    """One document per quiz, named by its random ID, which only its taker knows."""

    def __init__(self, lifetime_seconds: int, client_factory: Callable[[], Any] = firestore_client):
        self._lifetime = dt.timedelta(seconds=lifetime_seconds)
        self._client = client_factory
        self._name = collection_name("quizzes")

    def save(self, quiz_id: str, quiz: dict) -> None:
        now = dt.datetime.now(dt.UTC)
        self._client().collection(self._name).document(quiz_id).set({**quiz, "created": now, "expires_at": now + self._lifetime})

    def load(self, quiz_id: str) -> dict | None:
        snapshot = self._client().collection(self._name).document(quiz_id).get()
        quiz = snapshot.to_dict() if snapshot.exists else None
        if quiz is None or quiz["expires_at"] <= dt.datetime.now(dt.UTC):
            return None
        return quiz


class MemoryVisitorCounter:
    """A sliding hour, kept in memory."""

    def __init__(self, clock: Callable[[], float] = time.time):
        self._clock = clock
        self._lock = threading.Lock()
        self._visitors: dict[str, list[float]] = {}

    def allow(self, visitor: str, limit: int) -> bool:
        now = self._clock()
        with self._lock:
            recent = [t for t in self._visitors.get(visitor, []) if now - t < 3_600]
            if len(recent) >= limit:
                self._visitors[visitor] = recent
                return False
            recent.append(now)
            self._visitors[visitor] = recent
            if len(self._visitors) > 5_000:
                self._visitors.clear()
            return True


def visitor_key(visitor: str, hour: str) -> str:
    """Name a visitor's document without storing their address.

    The hash is salted with the hour, so the same address gives unrelated names from
    one hour to the next and the documents can't be joined into a history.
    """
    return hashlib.sha256(f"{hour}|{visitor}".encode()).hexdigest()[:32]


class FirestoreVisitorCounter:
    """One document per visitor per clock hour, counted in a transaction.

    A clock hour is simpler to store than a sliding one. The cost is that a visitor
    can make up to twice the limit across the turn of an hour, which is acceptable
    here because the daily budget is what protects the bill.
    """

    def __init__(self, client_factory: Callable[[], Any] = firestore_client):
        self._client = client_factory
        self._name = collection_name("visitors")

    def allow(self, visitor: str, limit: int) -> bool:
        from google.cloud import firestore

        now = dt.datetime.now(dt.UTC)
        hour = now.strftime("%Y-%m-%dT%H")
        client = self._client()
        document = client.collection(self._name).document(visitor_key(visitor, hour))

        @firestore.transactional
        def take(transaction) -> str:
            used = (document.get(transaction=transaction).to_dict() or {}).get("quizzes", 0)
            if used >= limit:
                return "refused"
            transaction.set(
                document,
                {"quizzes": used + 1, "expires_at": now + dt.timedelta(hours=2)},
            )
            return "ok"

        return retry_when_contended(lambda: take(client.transaction())) == "ok"


def ping(client_factory: Callable[[], Any] = firestore_client) -> None:
    """Read one document, to prove Firestore answers. Raises if it doesn't."""
    client_factory().collection(collection_name("health")).document("ping").get(timeout=5)
