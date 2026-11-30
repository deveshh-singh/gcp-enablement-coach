# Everyday commands. `make help` lists them. CI runs the same checks.
.DEFAULT_GOAL := help
PY := .venv/bin
EMULATOR := 127.0.0.1:8787

.PHONY: help setup lint test test-firestore e2e coverage audit check run emulator evals lock plan smoke

help: ## List the commands
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F ':.*## ' '{printf "  make %-15s %s\n", $$1, $$2}'

setup: ## Create .venv with exactly the locked versions, and Playwright's browser
	uv venv --python 3.12 .venv
	uv pip install --python $(PY)/python --require-hashes -r requirements-dev.txt
	$(PY)/playwright install chromium

lint: ## Lint, format check and type check
	$(PY)/ruff check .
	$(PY)/ruff format --check .
	$(PY)/mypy

test: ## Unit tests (fast, no network)
	$(PY)/pytest

test-firestore: ## Unit tests plus Firestore tests, against a running `make emulator`
	FIRESTORE_EMULATOR_HOST=$(EMULATOR) GOOGLE_CLOUD_PROJECT=demo-coach $(PY)/pytest

e2e: ## Browser tests of the real page
	$(PY)/pytest -m e2e

coverage: ## Tests with a coverage report (fails under 90%)
	$(PY)/pytest --cov --cov-report=term

audit: ## Known vulnerabilities in production dependencies
	$(PY)/pip-audit --require-hashes --disable-pip -r requirements.txt

check: lint coverage e2e audit ## Everything CI checks, except the container build

run: ## Run the API and page locally on :8000, with in-memory stores
	$(PY)/uvicorn app.main:app --reload

emulator: ## Start the Firestore emulator (needs Java 25+)
	gcloud emulators firestore start --host-port=$(EMULATOR)

evals: ## Measure quiz quality with real Gemini (costs a few cents)
	GOOGLE_CLOUD_LOCATION=asia-south1 $(PY)/python -m evals.run --repeats 2

lock: ## Recompile the hashed lockfiles after editing a .in file
	uv pip compile requirements.in --generate-hashes --python-version 3.12 -o requirements.txt
	uv pip compile requirements-dev.in --generate-hashes --python-version 3.12 -o requirements-dev.txt

plan: ## Show what Terraform would change
	cd infra && terraform plan

smoke: ## Smoke test the live API
	scripts/smoke.sh https://coach-api-391985624624.asia-south1.run.app
