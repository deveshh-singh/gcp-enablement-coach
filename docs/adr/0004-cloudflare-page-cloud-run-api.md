# 4. Page on Cloudflare, API on Cloud Run, called directly

**Status:** accepted

## Context

The site lives at `coach.devesh-singh.com`, whose DNS is on Cloudflare. Google's
custom domain mapping isn't available in `asia-south1`. A job posting quiz can take
two minutes.

## Decision

The static page is served by Cloudflare (Workers static assets). The browser calls the
Cloud Run API at its own `run.app` address, not through a Cloudflare proxy.

## Consequences

- A proxy would cut requests off after Cloudflare's 125-second limit and would hide
  each visitor's address, which the hourly limit relies on. Calling directly avoids both.
- CORS must allow exactly one origin, and the content security policy must name the API.
  Both copies of the policy (`app/main.py`, `static/_headers`) are checked against each
  other by a test.
- A release has two parts, the API and the page. The pipeline does them in order: API
  first, so a new page never calls an old API.
