# Contributing

## Set up

Needs Python 3.12, [uv](https://docs.astral.sh/uv/), and for the Firestore tests, Java 25+.

```sh
make setup      # .venv with the locked versions, and Playwright's Chromium
make check      # everything CI checks
make run        # the app on http://127.0.0.1:8000, with in-memory stores
```

`make run` uses a fake budget and stores in memory, but real Gemini, so it needs
`gcloud auth application-default login` and `GOOGLE_CLOUD_PROJECT`. The samples work
without either.

## Tests

| Command | What runs | Needs |
|---|---|---|
| `make test` | Unit tests with a fake model, in about a second | nothing |
| `make emulator`, then `make test-firestore` | Also the Firestore tests | Java 25+ |
| `make e2e` | The page in Chromium | `make setup` |
| `make evals` | Question quality with real Gemini | Google Cloud credentials, a few cents |

## Dependencies

Edit `requirements.in` or `requirements-dev.in`, then `make lock`. The `.txt` files are
generated, with a hash for every package, and must be committed with the change.

## Changes

1. Branch from main and open a pull request. CI must pass.
2. A change to a prompt or the model needs `make evals` before and after, with the
   results in the pull request.
3. A change to infrastructure goes in `infra/`, with the `terraform plan` output in the
   pull request.
4. A significant decision gets an ADR in `docs/adr/`.
5. Note user-visible changes in `CHANGELOG.md`.

Merging to main deploys to staging automatically. Production needs an approval.
