# Learning checklist

This file has three parts:

1. **Go live.** The steps, in order, that put this work into production. They were all
   done on 30 November 2026. Each one now records the exact commands that were run and how
   to check the result, so you can review it and redo it yourself. The boxes are left for you.
2. **Learn it by doing it.** Exercises that make you rebuild, break or watch each piece,
   so you understand it rather than just describe it.
3. **Explain it.** The questions a recruiter or engineer is likely to ask, with the
   short answer and where in the code to point.

Tick each box as you go. Each step's "Why" is the sentence to say in an interview.

---

## Part 1: Go live

Order matters. The infrastructure comes first, then the pipeline, then the release,
and only then more instances.

### 1.1 Read the plan before changing anything

- [ ] `cd infra && cp terraform.tfvars.example terraform.tfvars`, then put your alert email in it.
- [ ] Read every `.tf` file once, top to bottom. Each starts with a comment saying what it's for.

**Why:** Terraform describes the infrastructure you want. `plan` compares it with what
exists and shows the difference. You never apply a plan you haven't read.

### 1.2 Create the bucket for Terraform's state

```sh
gcloud storage buckets create gs://enablement-coach-ds26-tfstate \
  --project enablement-coach-ds26 --location asia-south1 \
  --uniform-bucket-level-access --public-access-prevention
gcloud storage buckets update gs://enablement-coach-ds26-tfstate --versioning
```

- [ ] Done. Check it with `gcloud storage buckets describe gs://enablement-coach-ds26-tfstate`.

**Why:** Terraform's state file maps the code to the real resources. On a laptop it can
be lost, and two people could apply at once. A versioned bucket keeps every past
version and locks the state during an apply.

**Chicken and egg:** the bucket can't be in the Terraform that stores its state in it,
so it's made by hand once. This is normal, and worth saying if asked.

### 1.3 Plan, then apply

```sh
cd infra
rm -f local_override.tf   # only used for the dry run; makes Terraform use the bucket
terraform init
terraform plan -var max_instances=1 -out tfplan
```

- [ ] The plan says **5 to import, 50 to add, 3 to change, 0 to destroy**. If it says
      destroy or replace for anything, stop and find out why.
- [ ] The 3 changes are: the budget (gains a forecast alert and the email channel), the
      production service (new settings, health probes), and Firestore (delete protection on).
- [ ] `terraform apply tfplan`
- [ ] `terraform output` shows the values for step 1.5.

**Why `max_instances=1` for now:** production is still running the old code, which
keeps quizzes in memory. Allowing 3 instances before the new code is live would bring
back the bug the new code fixes. You'll raise it in step 1.10.

**What "import" means:** `infra/imports.tf` adopts the project, Firestore, the production
service, the service accounts and the budget, which you created by hand earlier.
Terraform starts managing them without recreating them.

### 1.4 Remove a role nobody uses

> **Done on 30 November 2026** with the command below.

The runtime account `coach-sa` had `roles/secretmanager.secretAccessor`, but the
project has no secrets and the code reads none.

```sh
gcloud projects remove-iam-policy-binding enablement-coach-ds26 \
  --member serviceAccount:coach-sa@enablement-coach-ds26.iam.gserviceaccount.com \
  --role roles/secretmanager.secretAccessor --condition=None
```

**Check:** this lists exactly `aiplatform.user`, `datastore.user` and `logging.logWriter`.

```sh
gcloud projects get-iam-policy enablement-coach-ds26 '--flatten=bindings[].members' \
  '--filter=bindings.members:coach-sa@' '--format=value(bindings.role)'
```

- [ ] Reviewed: I can say what each of the three remaining roles is for.

**Why:** least privilege. If the service were ever compromised, every unused permission
is something an attacker gets for free. It's also a concrete story: "I audited the IAM
and removed a grant left over from setup."

**Watch out in zsh:** `bindings[].members` must be quoted, or zsh treats `[]` as a file pattern.

### 1.5 Connect GitHub to Google, with no key

> **Done on 30 November 2026** with the `gh` CLI. The browser route is GitHub → the
> repository → **Settings → Secrets and variables → Actions → Variables**.

```sh
gh variable set GCP_PROJECT --body enablement-coach-ds26
gh variable set GCP_WORKLOAD_IDENTITY_PROVIDER --body "$(terraform -chdir=infra output -raw GCP_WORKLOAD_IDENTITY_PROVIDER)"
gh variable set GCP_DEPLOY_SERVICE_ACCOUNT --body "$(terraform -chdir=infra output -raw GCP_DEPLOY_SERVICE_ACCOUNT)"
gh variable set API_URL --body "$(terraform -chdir=infra output -raw API_URL)"
```

**Check:** `gh variable list` shows the four. `grep -n 'vars\.' .github/workflows/deploy.yml`
shows where each is used.

- [ ] Reviewed: I can explain why these are *variables* (public) and not *secrets*.

**Why:** see ADR 6. GitHub signs a token for each run. Google checks it came from this
repo's main branch and gives an hour of access. There's no key to leak, so nothing
here is secret: these values are useless outside a GitHub Actions run on this repo's `main`.

### 1.6 Connect GitHub to Cloudflare

> **Done on 30 November 2026.** The token is named `github-actions-coach-deploy` and
> **expires on 30 November 2027**. Put a reminder in your calendar to rotate it.

How it was made, in the Cloudflare dashboard → My Profile → **API Tokens** → Create Token:

1. Template **Edit Cloudflare Workers**.
2. Zone policy: *Specific zone* → `devesh-singh.com` (not all zones).
3. Account policy: your one account (not "All accounts").
4. Expiration: **1 year**. Continue to summary → Create Token.
5. The token is shown once. It went straight from the clipboard into GitHub, without
   being printed anywhere:

```sh
pbpaste | tr -d '\n' | gh secret set CLOUDFLARE_API_TOKEN
gh secret set CLOUDFLARE_ACCOUNT_ID --body <account id>   # from the Workers overview page, or:
curl -s -H "Authorization: Bearer $(pbpaste)" https://api.cloudflare.com/client/v4/accounts
printf '' | pbcopy                                       # clear the clipboard afterwards
```

**Check:** the token is live and scoped (prints `active` and the expiry date):

```sh
curl -s -H "Authorization: Bearer <token>" https://api.cloudflare.com/client/v4/user/tokens/verify
gh secret list    # CLOUDFLARE_API_TOKEN and CLOUDFLARE_ACCOUNT_ID, values hidden
```

- [ ] Reviewed: I can find the token in Cloudflare and know how to roll or delete it (RUNBOOK.md, "Rotate or revoke access").

**Why these are secrets and the Google values aren't:** this token works from anywhere
until it expires or is revoked. So it's limited to one zone and one account, it expires,
and GitHub stores it encrypted and masks it in logs.

### 1.7 Add the release gate

> **Done on 30 November 2026** through the GitHub API. The browser route is
> Settings → **Environments**, **Branches** and **Code security**.

```sh
R=repos/deveshh-singh/gcp-enablement-coach

# Environments: staging has no rules; production needs your approval, and only from main.
gh api -X PUT $R/environments/staging
gh api -X PUT $R/environments/production --input - <<'JSON'
{"reviewers":[{"type":"User","id":36027486}],"prevent_self_review":false,
 "deployment_branch_policy":{"protected_branches":false,"custom_branch_policies":true}}
JSON
gh api -X POST $R/environments/production/deployment-branch-policies -f name=main -f type=branch

# main: changes only through a pull request whose checks all pass, for admins too.
gh api -X PUT $R/branches/main/protection --input - <<'JSON'
{"required_status_checks":{"strict":true,"checks":[
  {"context":"Lint and type check"},{"context":"Unit and Firestore tests"},{"context":"Browser tests"},
  {"context":"Dependency audit"},{"context":"Container builds"},{"context":"Terraform format and validate"},
  {"context":"analyse (python)"},{"context":"analyse (javascript-typescript)"},{"context":"analyse (actions)"}]},
 "enforce_admins":true,
 "required_pull_request_reviews":{"required_approving_review_count":0,"dismiss_stale_reviews":true},
 "restrictions":null,"required_linear_history":true,"allow_force_pushes":false,"allow_deletions":false,
 "required_conversation_resolution":true}
JSON

# Code security
gh api -X PATCH $R --input - <<'JSON'
{"security_and_analysis":{"secret_scanning":{"status":"enabled"},"secret_scanning_push_protection":{"status":"enabled"}}}
JSON
gh api -X PUT $R/vulnerability-alerts            # Dependabot alerts
gh api -X PUT $R/automated-security-fixes        # Dependabot security pull requests
gh api -X PUT $R/private-vulnerability-reporting # SECURITY.md points here
```

**Check:**

```sh
gh api $R/environments --jq '.environments[] | {name, rules: [.protection_rules[]?.type]}'
gh api $R/branches/main/protection --jq '[.required_status_checks.checks[].context]'
gh api $R --jq .security_and_analysis
```

- [ ] Reviewed: I can explain each protection rule and what it stops.

**Why:** nothing reaches production without passing every check and a person saying yes.

**Choices worth explaining:**
- *0 required approvals* on pull requests, because you're the only developer and GitHub
  doesn't let you approve your own. The human gate is the **production environment** instead.
- *Enforce for admins*: even you can't push straight to `main`. That's what makes the
  checks a guarantee rather than a habit.
- *Linear history*: merges are rebase or squash, so `main` reads as a straight line.
- The check names must match the job `name:` in the workflows exactly. Get them with `gh pr checks <number>`.

### 1.8 Let staging sign people in

> **Done on 30 November 2026** through the Identity Toolkit API, which is what the
> Firebase console uses. The browser route is Firebase console → Authentication →
> Settings → **Authorized domains** → Add domain.

```sh
P=enablement-coach-ds26
T=$(gcloud auth print-access-token)
# Read the current list first, because the update replaces the whole list.
curl -s -H "Authorization: Bearer $T" -H "x-goog-user-project: $P" \
  "https://identitytoolkit.googleapis.com/admin/v2/projects/$P/config" | jq .authorizedDomains
curl -s -X PATCH -H "Authorization: Bearer $T" -H "x-goog-user-project: $P" -H "Content-Type: application/json" \
  "https://identitytoolkit.googleapis.com/admin/v2/projects/$P/config?updateMask=authorizedDomains" \
  -d '{"authorizedDomains":["localhost","enablement-coach-ds26.firebaseapp.com","enablement-coach-ds26.web.app",
       "coach.devesh-singh.com","coach-api-391985624624.asia-south1.run.app",
       "coach-api-staging-391985624624.asia-south1.run.app"]}'
```

- [ ] Reviewed: the staging address is in the list in the Firebase console.

**Why:** Firebase only completes a Google sign-in on sites you've listed. Staging is a
full copy of the site on its own address.

**Lesson:** `updateMask` means "only change this field", but the field itself is replaced
whole. Read, add, write back, or you delete the other domains.

### 1.9 Ship it

> **Done on 30 November 2026.** PR #1 was merged by rebase, staging deployed and passed
> its smoke test, production was approved, and release `0ad595c` went live.

```sh
gh pr checks 1 --watch                      # wait for every check
gh pr merge 1 --rebase --delete-branch      # main needs linear history, so rebase or squash
gh run list --workflow deploy.yml --limit 1 # the Deploy run the merge started
scripts/smoke.sh https://coach-api-staging-391985624624.asia-south1.run.app
```

Approving production from the terminal, instead of the **Review deployments** button in Actions:

```sh
R=repos/deveshh-singh/gcp-enablement-coach
gh api $R/actions/runs/<run id>/pending_deployments --jq '.[] | .environment.name, .environment.id'
gh api -X POST $R/actions/runs/<run id>/pending_deployments \
  -F "environment_ids[]=<environment id>" -f state=approved -f comment="Staging checked."
```

What was checked:

- [ ] Staging: smoke test passes, the sample quiz works in a browser, and the security policy allows
      every address Firebase's sign-in needs (`curl -sD - -o /dev/null <staging url> | grep -i content-security`).
- [ ] Production: `make smoke` passes all 10 checks (four failed before the release) and
      `scripts/smoke_page.sh https://coach.devesh-singh.com` passes.
- [ ] On `https://coach.devesh-singh.com`, signed in with Google: a quiz was made from pasted
      text by Gemini, answered and marked. No "Content Security Policy" errors in the console.
- [ ] Redo it yourself: sign out, **sign in with Google** with a real click, and make one quiz.

**Two lessons from this release:**
- **A click from automation can't open a pop-up.** Chrome only allows pop-ups from a real
  user gesture, so the automated sign-in click on staging showed "allow pop-ups". This wasn't
  a fault in the site. Firebase's sign-in is the one thing only a person can test.
- **The pipeline asked for approval twice.** The page job also used the `production`
  environment, so it waited for a second approval after the API was already live. Fixed by
  publishing the page as steps in the same job. One release, one approval.

### 1.10 Allow more than one instance

> **Done on 30 November 2026.** Production now runs up to 3 instances.

Now that quizzes live in Firestore, any instance can mark any quiz.

```sh
cd infra
terraform plan -out tfplan     # expect max_instance_count 1 -> 3 and nothing else of note
terraform apply tfplan
gcloud run services describe coach-api --region asia-south1 \
  --format='value(spec.template.metadata.annotations."autoscaling.knative.dev/maxScale")'   # 3
terraform plan                 # "No changes."
```

- [ ] Reviewed: a plan right after an apply says **No changes**.
- [ ] Exercise 2.4 below proves it works across instances.

**Lesson: drift that isn't real.** The plan kept showing a change to the dashboard after
every apply. Google's API fills in defaults (`targetAxis = "Y1"`) and drops zero positions,
so the stored JSON never matched the code. The fix was to write the dashboard the way the
API returns it. A plan that always shows a change trains you to ignore plans, which is
how a real change slips through.

The same happened with the service: every pipeline deploy names its revision, and the next
plan wanted to clear the name. `template[0].revision` joined `ignore_changes` in `infra/run.tf`,
next to the image, because the pipeline owns both.

### 1.11 Turn on the last alerts

> **Done on 30 November 2026, in code instead of the console.** Error Reporting's
> "Configure notifications" can only be set by hand in the console, so the same alert is
> now a Terraform resource: `google_monitoring_alert_policy.errors_logged` in
> `infra/monitoring.tf`. It emails you when the production service logs anything at
> ERROR or above, at most once an hour, and links to the runbook.

```sh
cd infra && terraform apply -var max_instances=1 -target google_monitoring_alert_policy.errors_logged
```

(`-target` applied only this alert. Use it sparingly: it's for one deliberate change, not a habit.)

**Check:** Monitoring → Alerting → **Errors logged in production** exists, with your email channel.

- [ ] Send yourself a test email: Monitoring → Alerting → Edit notification channels →
      the email channel → **Send test notification**. Check it isn't in spam.
- [ ] Optional: also turn on Error Reporting → **Configure notifications** in the console.
      Sign in to Chrome with the Google account that owns the project first. Another account
      gets "Permission denied".

**Why:** an alert that lives in code is reviewed, versioned and recreated with everything
else. One set by clicking is lost the day the project is rebuilt. "Log-match alert
policy" is the phrase to know.

### 1.12 Mark the release

> **Done on 30 November 2026.** Tag `v1.0.0` and a GitHub release with the changelog's notes.

The changelog's date goes in through a pull request, like any change to `main`. Then:

```sh
git checkout main && git pull
git tag -a v1.0.0 -m "Production readiness: see CHANGELOG.md"
git push origin v1.0.0
awk '/^## 1.0.0/{on=1; next} /^## 0.x/{on=0} on' CHANGELOG.md > /tmp/notes.md   # this release's section
gh release create v1.0.0 --title "1.0.0: production readiness" --notes-file /tmp/notes.md
```

(`head -n -1` doesn't work on macOS, which is why this uses `awk`.)

- [ ] Reviewed: the release is on the repository's front page, under **Releases**.
- [ ] Put the links on your CV: the site, and **`https://coach.devesh-singh.com/engineering.html`**.
      The second one is written for exactly this reader.

---

## Part 2: Learn it by doing it

Each exercise takes 10 to 30 minutes. Do them on a branch or on staging, never on
production unless it says so.

### 2.1 Tests as a safety net

- [ ] `make test`. Then, in `app/main.py`, change `needs_sign_in` to `return False`. Run
      `make test` again and read which tests fail and why. Undo it.
- [ ] Do the same with `problems_with` in `app/coach.py`: delete the "answer is not one of
      the options" check. Which test catches it?
- [ ] **Concept:** tests are written to fail when a promise is broken. Their names read as
      the promises: `test_a_forged_token_is_refused`.

### 2.2 The Firestore bug you found

- [ ] `make emulator` in one terminal, `make test-firestore` in another.
- [ ] In `app/firestore_db.py`, make `is_contention` return only `isinstance(error, Aborted)`,
      which is how it was before. Run `pytest tests/test_store.py -k contention` a few times.
      Watch some requests fail with "Failed to commit transaction". Undo it.
- [ ] Now change `transaction()` to return `client.transaction()` (the library's default of
      five immediate retries). Run `pytest tests/test_store.py -k "heavy or realistic"` ten
      times in a loop and time it. It gets slower and sometimes fails. Undo it.
- [ ] **Concept:** contention. When two transactions touch the same document, one has to
      retry. Retrying at once makes the same requests collide again. Growing random waits
      ("exponential backoff with full jitter") spread them out. Read `backoff` in
      `app/firestore_db.py`.
- [ ] **Concept:** safety versus progress. The tests check separately that a limit is never
      exceeded (always), and that everyone gets an answer (at a realistic load). Under extreme
      load, refusing a request is the safe failure.
- [ ] **Concept:** this bug was invisible with a fake. Testing against the real database's
      emulator is what found it. This is your best interview story. Learn to tell it in a minute.

### 2.3 Read a request's whole story

- [ ] Make a quiz on staging. In the browser's Network tab, copy the `x-request-id` response header.
- [ ] Cloud Logging → query `jsonPayload.request_id="<that id>"`. You'll see every line that
      request wrote, including `quiz_request` with its `seconds`.
- [ ] Click **Trace** on one line to see the timing in Cloud Trace.
- [ ] **Concept:** structured logs. One JSON object per line means Cloud Logging can filter on
      fields and turn them into metrics. See `app/logs.py` and `infra/monitoring.tf`.

### 2.4 Prove two instances share quizzes

- [ ] On staging: `gcloud run services update coach-api-staging --region asia-south1 --max-instances 3 --min-instances 2`.
- [ ] Take a quiz, then in Logging check that the `quiz_request` line and the `/api/grade`
      request came from different instances (`labels.instanceId`). Try a few times until they do.
- [ ] Set `--min-instances 0` again, or run `terraform apply`. **Min instances cost money while idle.**
- [ ] **Concept:** a stateless service. Any copy can answer any request because nothing
      that matters lives in one copy's memory. That's what lets Cloud Run scale and restart freely.

### 2.5 Roll back

- [ ] On staging, deploy the "hello" image: `gcloud run services update coach-api-staging --region asia-south1 --image us-docker.pkg.dev/cloudrun/container/hello`.
- [ ] Run `scripts/smoke.sh <staging-url>` and watch it fail.
- [ ] Roll back with `update-traffic --to-revisions` (RUNBOOK.md). Run the smoke test again and watch it pass.
- [ ] **Concept:** Cloud Run keeps old revisions. A rollback moves traffic and builds nothing,
      so it takes seconds. The pipeline's `--no-traffic --tag candidate` step uses the same idea
      to test a release before anyone sees it.

### 2.6 Keyless deploys

- [ ] Read `infra/github.tf`, then the `auth` step in `.github/workflows/deploy.yml`.
- [ ] In a failed or finished Deploy run, open the `auth` step's log. It exchanges a token,
      it doesn't read a key.
- [ ] Explain to yourself why a pull request from a fork can't deploy. Answer: the
      `attribute_condition` requires this repository and `refs/heads/main`.

### 2.7 Watch an alert fire

- [ ] Monitoring → Uptime checks → "API ready" → see the six regions checking it.
- [ ] On staging only, create a temporary uptime check against `/api/does-not-exist` with an
      alert, and watch the email arrive in about 10 minutes. Delete both afterwards.
- [ ] **Concept: SLO and error budget.** 99% success over 28 days means 1% may fail, which is
      the budget. A burn rate of 14.4 for an hour spends 2% of a month's budget, so it pages
      quickly. Steady small failures trip the slow 6-hour alert instead. Read
      `infra/monitoring.tf` and the SRE notes in `evals/cases/sre-notes.md`.

### 2.8 Measure the model

- [ ] `make evals` and read `evals/results/latest.md`.
- [ ] Change one line of `WRITE_PROMPT` in `app/gemini.py`, such as removing "Make every option
      believable and of similar length". Run `make evals` again and compare. Undo it.
- [ ] **Concept:** unit tests prove the code. Evaluations measure the model. You need both,
      because a model change can make questions worse without breaking any test.
- [ ] Look at "Where the correct answer sits": it shows why the code shuffles options.

### 2.9 The content security policy

- [ ] Open the live site's developer tools → Network → the page → Response Headers → `content-security-policy`.
- [ ] Locally, add `<script>alert(1)</script>` to `static/index.html`, run `make run`, and
      open the page. The Console shows the browser refusing it. Undo it.
- [ ] **Concept:** even if model output were somehow put into the page as HTML, the
      browser won't run inline scripts. That's defence in depth on top of `textContent`.

### 2.10 Infrastructure as code

- [ ] In the Console, change the production service's memory to 1 GiB by hand.
- [ ] `terraform plan` shows the drift and proposes setting it back. Apply it.
- [ ] **Concept:** the code is the source of truth. Hand changes get noticed and reverted.

---

## Part 3: Explain it

Short answers, with where to point. Practise saying them aloud.

**"Walk me through the architecture."**
The page is static on Cloudflare. The browser signs in with Firebase and calls a FastAPI
service on Cloud Run in Mumbai. The API checks the token, counts the call in a Firestore
transaction, and has Gemini on Vertex AI read the material and write questions. Code
validates them, stores the quiz with its answers in Firestore for an hour, and sends only
the questions back. Marking is done in code. *Point to:* the diagram on `/engineering.html`.

**"How do you know the AI's output is good?"**
At two levels. At runtime, every question is checked in code: a strict schema, four
different options, an answer that's one of them, retries if too few pass. Offline, an
evaluation runs the real model on fixed material, including a prompt injection case and a
job posting, and a separate judge call checks each answer against the source. The latest
run: 50 of 50 answers supported, and the injection was ignored both times. It also showed
Gemini put the correct answer first 22 times in 50 and never fourth, which is the measured
reason the code shuffles the options.
*Point to:* `app/coach.py` `problems_with`, `evals/results/latest.md`.

**"What about prompt injection?"**
Material goes between tags with an instruction not to follow anything inside. The model
has no tools when it writes questions, so there's nothing for injected text to call. The
output must match a schema and pass code checks, it's rendered as text, and the CSP blocks
scripts. And it's tested: the eval includes a page that tries to hijack the quiz.

**"How do you stop someone running up your bill?"**
Three layers: a daily budget and per-user share, counted in Firestore transactions, which
fail closed. An hourly limit per visitor. A billing budget with a forecast alert. Guests
can't trigger model calls at all. *Point to:* `app/budget.py`, ADR 3.

**"Tell me about a bug you found."**
Concurrency tests against the Firestore emulator. With ten requests at once, the client
library's own retries ran out and it raised a `ValueError`, not the `Aborted` my code
expected, so requests failed. The limits held, but users would have seen errors. My first
fix passed locally, then failed now and then in CI. The real cause was that the library
retries immediately, so colliding requests collide again. I made it commit once and route
every retry through exponential backoff with full jitter. I also split the test into
safety (a limit is never exceeded) and progress (everyone is served at a realistic load).
A fake database would never have shown any of it. *Point to:* `app/firestore_db.py`, ADR 3.

**"What was wrong with keeping state in memory?"**
Cloud Run can run several instances and stops idle ones. A quiz written on one instance
couldn't be marked on another, and a pause could lose it. It only worked because I'd
pinned it to one instance. Moving to Firestore with a TTL made it stateless, so it can
scale. *Point to:* ADR 5.

**"How do you deploy?"**
Every pull request runs lint, types, tests with a coverage gate, browser tests, a
dependency audit, CodeQL and a container build. Merging builds one image and deploys it to
staging with a smoke test. Production needs my approval, gets the new revision with zero
traffic, smoke tests it at its own address, then moves traffic. GitHub has no Google key:
it uses Workload Identity Federation, limited to main. *Point to:* `.github/workflows/deploy.yml`.

**"How would you know it's broken?"**
An SLO of 99% over 28 days, with fast and slow burn-rate alerts, uptime checks on the API
and the page, and alerts on slow quizzes and on model output failing validation. Logs are
JSON with request and trace IDs, and errors go to Error Reporting. Each alert links to a
runbook section. *Point to:* `infra/monitoring.tf`, `RUNBOOK.md`.

**"Why Cloudflare and Cloud Run, not one platform?"**
The domain's DNS is on Cloudflare, and Google's domain mapping isn't offered in
`asia-south1`. A proxy would time out at 125 seconds on job postings and hide visitors'
addresses, so the browser calls Cloud Run directly. The cost is CORS and two deploys,
both automated. *Point to:* ADR 4.

**"What would you do next?"**
- Chat grounded in the material.
- Saved progress, so people can see what they've improved on.
- Put the API behind a load balancer with Cloud Armor if traffic grows, for rate limits at the edge.
- Run the evaluation automatically on prompt changes.

**"What would you do differently?"**
- I'd have started with state in Firestore and an emulator test from day one, because the
  in-memory design hid two bugs.
- I'd also have set up Terraform before creating anything by hand, rather than importing later.

---

## Glossary

| Term | Meaning here |
|---|---|
| ADR | Architecture decision record: a short note on one decision and its trade-offs (`docs/adr/`). |
| Burn rate | How fast the error budget is used, relative to using it exactly over the window. |
| CORS | The browser rule that only lets `coach.devesh-singh.com` read the API's replies. |
| CSP | Content security policy: a header listing what the page may load and run. |
| Error budget | The failures the SLO allows: 1% of requests over 28 days. |
| Fail closed | When a safety check can't run, refuse rather than allow. |
| HSTS | A header telling browsers to always use HTTPS for this site. |
| Idempotent | Safe to repeat. A Firestore transaction retry must be. |
| OIDC | The signed-token standard GitHub uses to prove which workflow is running. |
| Revision | One immutable version of a Cloud Run service. Traffic is split between revisions. |
| SLI / SLO | What you measure (successful requests) / the target for it (99%). |
| Smoke test | A quick check that a deploy basically works, before it gets traffic. |
| SSRF | Tricking a server into requesting an internal address. Avoided by letting Gemini fetch links. |
| TTL policy | Firestore deletes a document once its `expires_at` has passed. |
| Workload Identity Federation | Swapping another system's signed token for short-lived Google credentials, with no key. |
