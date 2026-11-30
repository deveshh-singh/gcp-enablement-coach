# Changelog

Notable changes, newest first. Versions follow [semantic versioning](https://semver.org).
Each release runs as the image tagged with its commit, shown by `/api/health`.

## Unreleased

### Changed
- New logo: an orange tick between code brackets on the site's blue, for "the model writes,
  code marks". The header
  uses the favicon file, so the two always match. The link preview image shows it too.
- The author's name on the home, privacy and terms pages links to https://devesh-singh.com/.
- The engineering page says who built it, under the title and in the footer.
- The signed-in visitor's name in the header reads "Signed in as …", so it isn't mistaken for the author's credit.

## 1.0.0 (30 November 2026)

Production readiness.

### Fixed
- The release pipeline asked for production approval twice, once for the API and again
  for the page. The page is now published in the same job, after the API's smoke test.
- `terraform plan` always showed a change to the dashboard, because Google's API fills in
  defaults. The dashboard is now written the way the API returns it, so a clean plan says
  "No changes", including after the pipeline names a new revision.
- Changes only to docs, Terraform or evals no longer start a release.
- Quizzes in progress were held in one instance's memory, so a quiz could be lost when
  Cloud Run stopped an idle instance, and the service couldn't safely run more than one
  instance. They're now stored in Firestore with a one-hour expiry (ADR 5).
- With ten requests at once, Firestore's client gave up after five commit attempts and
  raised an error the retry didn't catch, so requests failed. Found by the new emulator
  tests. The first fix was still unreliable on CI's slower machines: the client's own
  retries come immediately, so colliding requests collided again. The client now tries
  each commit once, and every retry waits a random, growing time (full jitter), up to
  20 tries.
- The per-visitor hourly limit reset on every restart. It's now counted in Firestore,
  under a hash that changes every hour, never the raw address.

### Added
- **Pipeline:** CI on every pull request (lint, types, tests, coverage of at least 90%,
  browser tests, dependency audit, CodeQL, container build, Terraform check). Keyless
  deploys from main through staging, then production behind an approval, with no
  traffic until the new revision passes its smoke test.
- **Infrastructure as code:** Terraform for service accounts, IAM, both Cloud Run
  services, Firestore TTL policies, the image registry, Workload Identity Federation,
  monitoring and the billing budget.
- **An alert for any production error:** an email at most once an hour, defined in
  Terraform rather than set by hand in Error Reporting.
- **Monitoring:** a 99% availability objective with fast and slow burn-rate alerts,
  uptime checks for the API and the page, metrics and alerts from structured logs, and
  a dashboard.
- **Staging:** a second Cloud Run service with its own Firestore prefix and a smaller budget.
- **Evaluation:** `evals/` measures question quality with real Gemini and a model judge.
- **Operations:** JSON logs with request and trace IDs, Error Reporting, a `/api/ready`
  check that proves Firestore answers, the release shown in `/api/health`.
- **Security:** no inline scripts or styles allowed by the content security policy;
  HSTS and Permissions-Policy headers; lockfiles with hashes; actions pinned to commits;
  Dependabot.
- **Pages:** privacy, terms and "How it's built". A link preview image. The loading screen
  shows elapsed time and the steps involved.
- **Redesign:** a new look (direction B16 of the mock-ups): the app sits in a product
  window on the home page, with a hero, "how it works" tiles and an engineering section
  around it. Geist type served from this site (no third-party font host, so no visitor
  address leaves for fonts), royal blue and orange, and a dark mode that follows the
  visitor's setting.
- **Docs:** runbook, security policy, architecture decision records, contributing guide.

### Changed
- Settings are read from the environment (`app/config.py`) instead of being written into code.
- The page's script, styles and settings moved into `app.js`, `app.css` and `config.js`.
- Tests are split by area, and Python is 3.12 everywhere, matching production.
- Usage records now expire after 90 days.

## 0.x

Earlier work, before versioning. See `PROGRESS.md` and the git history: the first quiz,
visitors' own material, job postings, retries when Gemini is busy, the custom domain and
Google sign-in.
