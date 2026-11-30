# Enablement Coach

[![Deploy](https://github.com/deveshh-singh/gcp-enablement-coach/actions/workflows/deploy.yml/badge.svg)](https://github.com/deveshh-singh/gcp-enablement-coach/actions/workflows/deploy.yml)
[![CodeQL](https://github.com/deveshh-singh/gcp-enablement-coach/actions/workflows/codeql.yml/badge.svg)](https://github.com/deveshh-singh/gcp-enablement-coach/actions/workflows/codeql.yml)

Turns a document, a web page or your own notes into a five-question quiz. Give it a job
posting and it researches the key skills instead, so you can practise for the role.
Gemini writes the questions on Google Cloud. Code checks them, keeps the answers and
does the marking.

**Try it:** https://coach.devesh-singh.com, no sign-in needed for the samples.
**How it's built**, for a non-specialist reader: https://coach.devesh-singh.com/engineering.html

| | |
|---|---|
| **Stack** | Python 3.12, FastAPI, Gemini on Vertex AI, Cloud Run, Firestore, Firebase Auth, Cloudflare |
| **Quality** | 190+ tests: unit, Firestore emulator, Playwright browser and accessibility tests, with coverage of at least 90% enforced |
| **Model quality** | Evaluation with a model judge: 50 of 50 answers supported by the source, prompt injection ignored ([results](evals/results/latest.md)) |
| **Delivery** | CI on every pull request. Keyless deploys through staging, then production behind an approval, with no traffic until smoke tests pass |
| **Operations** | Terraform for all infrastructure. 99% SLO with burn-rate alerts, uptime checks, JSON logs, a dashboard and a [runbook](RUNBOOK.md) |

## How it works

```mermaid
flowchart LR
    B[Browser] -->|page| CF[Cloudflare<br/>static page + headers]
    B -->|Google sign-in| FB[Firebase Auth]
    B -->|HTTPS + ID token| API
    subgraph GCP[Google Cloud, asia-south1]
      API[Cloud Run: FastAPI<br/>checks token, validates output,<br/>marks answers]
      API -->|read, research, write| G[Gemini on Vertex AI<br/>URL context + Google Search]
      API -->|budgets, quizzes, limits| FS[(Firestore<br/>with TTL)]
      API -.->|JSON logs, metrics| MON[Cloud Monitoring<br/>SLO + alerts]
    end
```

1. **Sign-in is checked on the server, before the body is read.** Every `/api/` route needs a
   valid Firebase ID token, unless it's on a short guest list. If a token can't be checked,
   the request is refused.
2. **Every model call is paid for first.** A daily budget, a per-user share and a
   per-visitor hourly limit are counted in Firestore transactions. If Firestore can't be
   reached, quizzes are refused ([ADR 3](docs/adr/0003-fail-closed-budget.md)).
3. **Gemini reads the material.** Links are fetched by Gemini's URL context tool, so the
   server never connects to a visitor's address ([ADR 1](docs/adr/0001-gemini-fetches-links.md)).
   Job postings are spotted, and their key skills are researched with Google Search.
4. **Code checks the output.** Four different options, an answer that is one of them, no
   repeats. If too few pass, it asks again, up to three times. Options are then shuffled:
   the evaluation found Gemini put the answer first 22 times in 50 and never fourth
   ([ADR 2](docs/adr/0002-code-marks-the-quiz.md)).
5. **Answers stay on the server.** The quiz is stored in Firestore for an hour, so any
   instance can mark it ([ADR 5](docs/adr/0005-shared-state-in-firestore.md)). Marking
   compares text in code.

Guests take stored sample quizzes that were written once by `scripts/make_samples.py`,
so they can't spend anything.

## Security

The threat model, and where each protection lives, is in [SECURITY.md](SECURITY.md).
In short: no stored keys anywhere, a content security policy with no inline scripts,
prompt-injection defences that are tested by the evaluation, hashed lockfiles,
commit-pinned actions, and least-privilege service accounts.

## Repository

| Path | What's there |
|---|---|
| `app/` | The API. `main.py` is the web layer, `coach.py` the quiz logic, `gemini.py` the only file that talks to the model |
| `static/` | The page, served by Cloudflare and, on staging, by the API |
| `tests/` | Unit tests by area, Firestore tests, and browser tests in `tests/e2e/` |
| `evals/` | Measures question quality with real Gemini |
| `infra/` | Terraform for everything on Google Cloud |
| `.github/workflows/` | CI, deploy and CodeQL |
| `docs/adr/` | Architecture decision records |
| `RUNBOOK.md` | What to do for each alert |

## Run it locally

```sh
make setup   # Python 3.12 venv with locked versions, and Playwright's browser
make check   # lint, types, tests with coverage, browser tests, dependency audit
make run     # http://127.0.0.1:8000
```

The samples work offline. Making your own quiz needs
`gcloud auth application-default login` and `GOOGLE_CLOUD_PROJECT`.
See [CONTRIBUTING.md](CONTRIBUTING.md) for the Firestore emulator and evaluation.

## What isn't built yet

Chat grounded in the material, and saved progress.
