"""The Firestore client, and retrying transactions when requests collide.

Shared by the budget (app/budget.py) and the stores (app/store.py).
"""

from __future__ import annotations

import functools
import random
import time
from collections.abc import Callable
from typing import Any

from app.config import settings

# Requests arriving together can make Firestore abort each other's transactions.
TRANSACTION_ATTEMPTS = 20


@functools.cache
def firestore_client() -> Any:
    """One client for the process. It's thread-safe and keeps its connections open."""
    from google.cloud import firestore

    return firestore.Client()


def collection_name(name: str) -> str:
    return settings.firestore_prefix + name


def is_contention(error: Exception) -> bool:
    """True if Firestore gave up because other requests held the same documents.

    That shows up two ways. A read can be aborted outright. Or the library retries
    the commit itself and, after its own five attempts, raises a ValueError. The
    second was found by the concurrency tests against the emulator.
    """
    from google.api_core.exceptions import Aborted

    if isinstance(error, Aborted):
        return True
    return isinstance(error, ValueError) and str(error).startswith("Failed to commit transaction")


def backoff(attempt: int) -> float:
    """Random wait that grows with each try ("full jitter"), so that requests which
    collided spread out instead of colliding again, capped at two seconds."""
    return random.uniform(0, min(2.0, 0.05 * 2**attempt))  # noqa: S311 - jitter, not security


def transaction(client: Any) -> Any:
    """A transaction that tries its commit once.

    The library would otherwise retry a failed commit up to five times at once,
    with no wait, so requests that collided collide again. With one attempt here,
    every retry goes through retry_when_contended, which waits a random, growing
    time first.
    """
    return client.transaction(max_attempts=1)


def retry_when_contended(attempt: Callable[[], str], sleep: Callable[[float], None] = time.sleep) -> str:
    """Run a transaction again while Firestore reports contention.

    If it never clears, the error propagates and the quiz is refused, as with any
    other Firestore fault. Any other error is raised at once.
    """
    for number in range(TRANSACTION_ATTEMPTS):
        try:
            return attempt()
        except Exception as error:
            if not is_contention(error) or number == TRANSACTION_ATTEMPTS - 1:
                raise
            sleep(backoff(number))
    raise AssertionError("unreachable")
