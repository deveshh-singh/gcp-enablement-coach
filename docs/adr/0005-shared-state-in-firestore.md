# 5. Keep quizzes and visitor limits in Firestore, not memory

**Status:** accepted. Replaces the earlier in-memory store.

## Context

Quizzes in progress, with their answers, and the per-visitor hourly counts were held
in the process's memory. That only worked because the service was limited to one
instance. Even then, Cloud Run stops an idle instance, so a visitor who paused for a
while mid-quiz came back to "This quiz has expired". With more than one instance, a
quiz written by one copy couldn't be marked by another.

## Decision

- Quizzes are stored in Firestore, one document each, named by a random 128-bit ID
  that only the taker knows, with an `expires_at` an hour ahead.
- Visitor counts are stored per clock hour, under a hash of the address and the hour,
  so raw IP addresses are never stored and the documents can't be linked across hours.
- Firestore's TTL policy deletes expired documents. Deletion can lag by up to a day, so
  the code checks the time itself as well.
- Memory versions remain behind the same interface for tests and local runs.

## Consequences

- Any instance can mark any quiz, so the service can scale and restart freely. The
  instance limit is raised from 1 to 3.
- Each quiz adds one write and one read: milliseconds, and well inside the free tier.
- A clock hour lets a visitor make up to twice the hourly limit across the turn of an
  hour. The daily budget is what protects the bill, so this is accepted.
