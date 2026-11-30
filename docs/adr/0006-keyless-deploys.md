# 6. Deploy from GitHub with Workload Identity Federation, no keys

**Status:** accepted

## Context

Deploying from a laptop is unrepeatable and unreviewed. Deploying from CI with a
downloaded service account key means a long-lived secret that works from anywhere
until someone notices it leaked.

## Decision

GitHub Actions signs a short-lived OIDC token for each run. Google's Workload Identity
Federation accepts it only if it comes from this repository, its owner's numeric ID and
the main branch, and swaps it for an hour of credentials as `coach-deployer`. That
account can push images and roll out revisions, and act as the runtime account, nothing more.

Releases go: build once, deploy to staging, smoke test, approval, deploy to production
with no traffic, smoke test that revision at its own address, then move all traffic.

## Consequences

- There's no key to leak or rotate.
- A failing release never receives production traffic. A rollback is a traffic move to
  the previous revision, in seconds.
- The pipeline is the only routine way to deploy. A manual fallback is in the runbook.
