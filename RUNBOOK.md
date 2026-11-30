# Runbook

What to do when something goes wrong. Each alert's email links to a section here.

Settings used below:

```sh
P=enablement-coach-ds26
R=asia-south1
API=https://coach-api-391985624624.asia-south1.run.app
```

## First, for any alert

1. Open the **Enablement Coach** dashboard in Cloud Monitoring (`terraform output DASHBOARD`).
2. Run the smoke test: `scripts/smoke.sh $API`. It shows which part is broken in under a minute.
3. Check whether a release went out recently: GitHub → Actions → Deploy. If it did, a
   rollback is usually the fastest fix (below), and the cause can be found afterwards.
4. Find the errors: Cloud Logging, with
   `resource.labels.service_name="coach-api" severity>=ERROR`. Every line has a
   `request_id`. Searching for one shows everything that request did.

## Roll back a release

Move all traffic to the previous revision. This takes seconds and needs no build.

```sh
gcloud run revisions list --service coach-api --region $R --project $P --limit 5
gcloud run services update-traffic coach-api --region $R --project $P \
  --to-revisions <previous-revision>=100
scripts/smoke.sh $API
```

Then revert the bad commit on main with a pull request, so the next deploy doesn't
bring it back. For the page, `git checkout <good-commit> -- static && npx wrangler@4 deploy`.

## The site is down

*Alert: Down: api, or Down: page*

- **The API is down, but the page is up.** Check `curl $API/api/health`.
  - If health fails: the service isn't starting. Read the revision's logs for a startup
    error. Was it a new release? Roll back.
  - If health passes but `/api/ready` fails: Firestore isn't reachable. See below.
- **The page is down, but the API is up.** Cloudflare is serving errors, or the Worker
  was deleted. Check the Cloudflare dashboard → Workers → enablement-coach, and redeploy
  with `npx wrangler@4 deploy`.

## Firestore isn't reachable

*Alert: Down: api (ready check), or `coach/not_ready` rising*

Quizzes are refused on purpose while Firestore can't be reached (ADR 3). Samples
still work.

1. Check the [Google Cloud status page](https://status.cloud.google.com) for Firestore in asia-south1.
2. Check the runtime account still has `roles/datastore.user`:
   `gcloud projects get-iam-policy $P --flatten=bindings --filter="bindings.members:coach-sa@"`.
   If someone removed it, `cd infra && terraform apply` puts it back.
3. Nothing else to do for a regional outage. The service recovers when Firestore does.

## Errors are rising

*Alert: Error budget burning (fast or slow)*

More than 1% of requests are failing with a 5xx error.

- **503 "Google's AI service is busy".** Gemini had no capacity, even after retrying and
  moving to the global endpoint. This usually passes. If it lasts, check Vertex AI quotas:
  Console → IAM & Admin → Quotas, filtered to `aiplatform` and `generate_content`.
- **502 "Couldn't write a quiz".** An unexpected error. Cloud Error Reporting groups them
  with stack traces. A new error type straight after a release means: roll back.
- **503 "Sign-in can't be checked".** The server couldn't fetch Google's public keys for
  checking tokens. Usually brief.

## Quizzes are slow

*Alert: Quizzes are slow*

The 95th percentile of quiz time is over 90 seconds.

- Look for `Gemini busy` warnings in the logs. Retries add 3 seconds each.
- Job postings with web research normally take about 50 seconds. A burst of them raises
  the percentile without anything being wrong.
- Cold starts add a few seconds. If they matter, set `min_instance_count = 1` in
  `infra/run.tf`. That costs money all the time, so it's off by default.

## Quizzes fail the checks

*Alert: Model output failing checks*

Gemini's questions keep failing validation, so visitors get "The questions didn't pass
the checks".

1. Look at `rejected question` log lines. They say why, without visitor material.
2. Was the model changed? The model name is `GEMINI_MODEL`, which defaults to the one
   in `app/gemini.py`. Run `make evals` and compare with `evals/results/latest.md`.
3. Pin back to the previous model with `gcloud run services update coach-api
   --update-env-vars GEMINI_MODEL=<previous>`, then fix the prompt in a pull request.

## The budget is used up early

Visitors see "Today's limit has been reached".

- Check the day's usage: Firestore → `usage/<YYYY-MM-DD>`.
- If one user is responsible, their document is under `usage/<date>/users/<uid>`. Find
  them in Firebase Authentication by UID, and disable the account if it's abuse.
- The limits reset at midnight UTC. To raise them, change `DAILY_MODEL_CALLS` in
  `infra/run.tf` and apply. Think about the bill first.

## A billing budget email arrived

The month's spend has passed 50%, 90% or 100% of the budget, or is forecast to.

1. Billing → Reports, grouped by service, shows what is costing money.
2. Vertex AI should be nearly all of it. If something else appears, find out why.
3. To stop all model spend at once:
   `gcloud run services update coach-api --update-env-vars DAILY_MODEL_CALLS=0`.

## Rotate or revoke access

- **Deploys:** there's no key to rotate. To stop GitHub deploying, disable the provider:
  `gcloud iam workload-identity-pools providers update-oidc github-actions --workload-identity-pool github --location global --disabled`.
- **A user:** Firebase console → Authentication → disable the user.
- **Cloudflare:** the deploy token `github-actions-coach-deploy` expires on 30 November 2027.
  Before then, or at once if it leaks: Cloudflare → My Profile → API Tokens → **Roll** it, then
  `pbpaste | tr -d '\n' | gh secret set CLOUDFLARE_API_TOKEN`. A deploy that fails at
  "Publish the page" with an authentication error usually means it expired.

## Deploy by hand, if the pipeline is broken

```sh
gcloud run deploy coach-api --source . --region $R --project $P \
  --build-service-account projects/$P/serviceAccounts/coach-build@$P.iam.gserviceaccount.com
scripts/smoke.sh $API
npx wrangler@4 deploy
```

Then fix the pipeline. A manual deploy is unreviewed, so note why in the changelog.
