"""The daily limits on model calls.

The whole app gets 200 units a day, which protects the bill, and each signed-in
user gets 30 calls, so one person can't use up everyone's share. These have to
survive restarts, which is why production keeps the counts in Firestore.

A web search takes 10 units from the app's budget but counts as one call for the
user. The budget follows the cost; the user's limit follows how much they asked for.
"""

from __future__ import annotations

import datetime as dt
import threading
import time
from collections.abc import Callable
from typing import Protocol

from app import firestore_db

DAILY_MODEL_CALLS = 200
DAILY_USER_CALLS = 30
SECONDS_PER_DAY = 86_400
USAGE_KEPT_DAYS = 90

OK = "ok"
DAY_USED = "day_used"
USER_USED = "user_used"


class Budget(Protocol):
    def spend(self, user: str, units: int = 1) -> str:
        """Pay for a call. Return OK, or DAY_USED or USER_USED if it's refused.
        A refused call costs nothing."""


def decide(day_used: int, user_used: int, units: int, daily_calls: int, user_calls: int) -> str:
    # The user's own limit comes first, so that their message is about them.
    if user_used + 1 > user_calls:
        return USER_USED
    if day_used + units > daily_calls:
        return DAY_USED
    return OK


class MemoryBudget:
    """For tests and local runs. The counts are lost when the process stops."""

    def __init__(
        self,
        daily_calls: int = DAILY_MODEL_CALLS,
        clock: Callable[[], float] = time.time,
        user_calls: int = DAILY_USER_CALLS,
    ):
        self._daily_calls = daily_calls
        self._user_calls = user_calls
        self._clock = clock
        self._lock = threading.Lock()
        self._day = int(clock() // SECONDS_PER_DAY)
        self._used = 0
        self._users: dict[str, int] = {}

    def spend(self, user: str, units: int = 1) -> str:
        with self._lock:
            today = int(self._clock() // SECONDS_PER_DAY)
            if today != self._day:
                self._day, self._used, self._users = today, 0, {}
            user_used = self._users.get(user, 0)
            result = decide(self._used, user_used, units, self._daily_calls, self._user_calls)
            if result == OK:
                self._used += units
                self._users[user] = user_used + 1
            return result


class FirestoreBudget:
    """Keeps one document per day and one per user per day, updated in a single
    transaction so that two requests arriving together can't both take the last
    call. The user's document holds their Firebase ID, never their name or email.

    If Firestore can't be reached, the error propagates and the quiz is refused.
    Failing closed is deliberate: with no way to count, no calls should be made.
    """

    def __init__(
        self,
        daily_calls: int = DAILY_MODEL_CALLS,
        user_calls: int = DAILY_USER_CALLS,
        collection: str = "usage",
    ):
        self._daily_calls = daily_calls
        self._user_calls = user_calls
        self._collection = collection

    def spend(self, user: str, units: int = 1) -> str:
        from google.cloud import firestore

        client = firestore_db.firestore_client()
        date = dt.datetime.now(dt.UTC).date().isoformat()
        day = client.collection(firestore_db.collection_name(self._collection)).document(date)
        person = day.collection("users").document(user)
        daily_calls, user_calls = self._daily_calls, self._user_calls

        @firestore.transactional
        def take(transaction) -> str:
            # Firestore needs every read in a transaction to come before any write.
            day_used = (day.get(transaction=transaction).to_dict() or {}).get("model_calls", 0)
            user_used = (person.get(transaction=transaction).to_dict() or {}).get("model_calls", 0)
            result = decide(day_used, user_used, units, daily_calls, user_calls)
            if result == OK:
                # Firestore's TTL policy deletes these after USAGE_KEPT_DAYS.
                expires = dt.datetime.now(dt.UTC) + dt.timedelta(days=USAGE_KEPT_DAYS)
                transaction.set(day, {"model_calls": day_used + units, "expires_at": expires})
                transaction.set(person, {"model_calls": user_used + 1, "expires_at": expires})
            return result

        return firestore_db.retry_when_contended(lambda: take(firestore_db.transaction(client)))
