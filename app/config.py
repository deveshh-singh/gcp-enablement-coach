"""Settings that change between environments, read once from the environment.

The defaults are production's values, so a test or a local run needs no setup.
Staging overrides them in its Cloud Run service (see infra/).
"""

from __future__ import annotations

import os
from dataclasses import dataclass


def _env(name: str, default: str) -> str:
    return os.environ.get(name, "").strip() or default


@dataclass(frozen=True)
class Settings:
    # The only site whose pages may call the API from a browser.
    public_site: str
    # This service's own address, which the page on Cloudflare calls.
    api_url: str
    # Firebase signs people in. Its project ID names the sign-in frame.
    firebase_project: str
    # Keeps staging's documents apart from production's in one Firestore.
    firestore_prefix: str
    # The release that is running, shown by the health check.
    version: str
    # "production", "staging" or "local".
    environment: str
    # The day's model budget. Staging gets a smaller one, so it can't double the bill.
    daily_model_calls: int

    @property
    def firebase_frame(self) -> str:
        return f"https://{self.firebase_project}.firebaseapp.com"


def load() -> Settings:
    return Settings(
        public_site=_env("PUBLIC_SITE", "https://coach.devesh-singh.com"),
        api_url=_env("API_URL", "https://coach-api-391985624624.asia-south1.run.app"),
        firebase_project=_env("FIREBASE_PROJECT", "enablement-coach-ds26"),
        firestore_prefix=_env("FIRESTORE_PREFIX", ""),
        version=_env("APP_VERSION", "dev"),
        # Cloud Run sets K_SERVICE itself, so a deployed copy never claims to be local.
        environment=_env("APP_ENV", "production" if os.environ.get("K_SERVICE") else "local"),
        daily_model_calls=int(_env("DAILY_MODEL_CALLS", "200")),
    )


settings = load()
