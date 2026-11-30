# Security

## Reporting a problem

Please report security problems privately, through
[GitHub's private vulnerability reporting](https://github.com/deveshh-singh/gcp-enablement-coach/security/advisories/new),
not in a public issue. You'll get a reply within a week. Please don't test against
the live site in a way that could affect other people or run up its costs.

## How the service is protected

| Threat | Protection | Where |
|---|---|---|
| Someone uses the AI model without signing in | Every `/api/` route needs a Firebase ID token, checked before the request body is read. New routes need sign-in unless they are added to a short guest list. | `app/main.py`, `app/auth.py` |
| A forged or expired token | Firebase's library checks Google's signature, the project, the issuer and the expiry. If the check itself fails, the request is refused. | `app/auth.py` |
| Running up the bill | A daily budget of model calls, a per-user share and a per-visitor hourly limit, all counted in Firestore transactions. If Firestore can't be reached, quizzes are refused. A billing budget sends alerts as well. | `app/budget.py`, `app/store.py`, `infra/budget.tf` |
| A link to an internal address (SSRF) | The server never fetches a link. Gemini's URL context tool reads it on Google's side. | `app/gemini.py` |
| Instructions hidden in the material (prompt injection) | Material is placed between tags and the model is told not to follow instructions inside it. When it writes questions, the model has no tools. Its output is checked against a strict format. The evaluation includes an injection case. | `app/gemini.py`, `evals/` |
| Model output that runs as code (XSS) | The page shows model output with `textContent`, never `innerHTML`. A content security policy allows no inline scripts or styles. | `static/app.js`, `app/main.py`, `static/_headers` |
| Malicious uploads | 5 MB limit, held in memory only. PDFs must start with a PDF signature. A Word file's unpacked size is checked before it's read, which stops zip bombs. | `app/sources.py` |
| Answers read before submitting | Answers stay on the server until the quiz is submitted, and marking is done in code. | `app/coach.py` |
| Leaked credentials | No keys exist. Cloud Run supplies the API's credentials, and GitHub Actions uses Workload Identity Federation, limited to this repository's main branch. | `infra/github.tf` |
| Tampered dependencies | Every package is installed against a hash in the lockfile. Actions are pinned to commits. Dependabot, `pip-audit` and CodeQL run in CI. | `requirements.txt`, `.github/` |
| Too much access | Each service account has only the roles it needs. | `infra/iam.tf` |
