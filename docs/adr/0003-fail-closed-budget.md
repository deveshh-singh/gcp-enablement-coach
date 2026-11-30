# 3. Count model calls in Firestore and fail closed

**Status:** accepted

## Context

Every quiz costs money. The service is public, scales to several copies and restarts
whenever Cloud Run likes, so a count kept in memory resets and isn't shared.

## Decision

- A daily budget of 200 units for the whole app (a web search costs 10), and 30 calls
  per signed-in user, counted in one Firestore transaction per call, so two requests
  can't both take the last unit.
- Users are counted under their random Firebase ID, never their name or email.
- Transactions that collide are retried with growing random waits ("full jitter").
- **If Firestore can't be reached, the quiz is refused.** With no way to count, no
  money should be spent.

## Consequences

- The bill has a hard daily ceiling, enforced at the moment of spending.
- A Firestore outage stops new quizzes. Samples, which cost nothing, keep working.
- Testing against the Firestore emulator found that with ten requests at once, the
  client library gave up after five commit attempts and raised a `ValueError` the
  retry didn't catch. The limit held, but requests failed. `is_contention` now treats
  that as contention too.
