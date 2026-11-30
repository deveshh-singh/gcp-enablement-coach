# Architecture decision records

Short notes on the decisions that shape this system: the context, the choice, and what
it costs. A new significant decision gets a new numbered file. An old one is never
edited to change its meaning; a later record replaces it.

| # | Decision | Status |
|---|---|---|
| [0001](0001-gemini-fetches-links.md) | Gemini fetches links, not the server | Accepted |
| [0002](0002-code-marks-the-quiz.md) | Code checks the model's output and marks the quiz | Accepted |
| [0003](0003-fail-closed-budget.md) | Count model calls in Firestore and fail closed | Accepted |
| [0004](0004-cloudflare-page-cloud-run-api.md) | Page on Cloudflare, API on Cloud Run, called directly | Accepted |
| [0005](0005-shared-state-in-firestore.md) | Keep quizzes and visitor limits in Firestore, not memory | Accepted |
| [0006](0006-keyless-deploys.md) | Deploy from GitHub with Workload Identity Federation, no keys | Accepted |
| [0007](0007-evaluate-model-quality.md) | Measure question quality with an evaluation and a model judge | Accepted |
