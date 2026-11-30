"""Riding out busy spells at Gemini."""

import pytest
from google.genai import errors

from app.gemini import Gemini
from app.sources import ModelBusy
from tests.helpers import (
    FakeReader,
    make_coach,
    signed_in,
)


class BusyThen:
    """Stands in for a Gemini client that is busy a set number of times."""

    def __init__(self, busy_times, code=429):
        self.busy_times = busy_times
        self.code = code
        self.calls = 0
        self.models = self

    def generate_content(self, **_):
        self.calls += 1
        if self.calls <= self.busy_times:
            raise errors.ClientError(self.code, {"error": {"code": self.code, "message": "x", "status": "x"}})
        return "reply"


def gemini_with(home, fallback):
    waits = []
    gemini = Gemini(sleep=waits.append)
    gemini._clients = {"asia-south1": home, "global": fallback}
    return gemini, waits


def test_gemini_retries_when_busy(monkeypatch):
    monkeypatch.delenv("GOOGLE_CLOUD_LOCATION", raising=False)
    home, fallback = BusyThen(1), BusyThen(0)
    gemini, waits = gemini_with(home, fallback)
    assert gemini._generate("hi") == "reply"
    assert (home.calls, fallback.calls, len(waits)) == (2, 0, 1)


def test_gemini_moves_to_the_global_endpoint_when_the_region_stays_busy(monkeypatch):
    monkeypatch.delenv("GOOGLE_CLOUD_LOCATION", raising=False)
    home, fallback = BusyThen(9), BusyThen(0)
    gemini, _ = gemini_with(home, fallback)
    assert gemini._generate("hi") == "reply"
    assert (home.calls, fallback.calls) == (2, 1)


def test_gemini_gives_up_after_every_retry(monkeypatch):
    monkeypatch.delenv("GOOGLE_CLOUD_LOCATION", raising=False)
    gemini, _ = gemini_with(BusyThen(9), BusyThen(9))
    with pytest.raises(ModelBusy):
        gemini._generate("hi")


def test_real_errors_are_not_retried(monkeypatch):
    monkeypatch.delenv("GOOGLE_CLOUD_LOCATION", raising=False)
    home, fallback = BusyThen(9, code=403), BusyThen(0)
    gemini, _ = gemini_with(home, fallback)
    with pytest.raises(errors.ClientError):
        gemini._generate("hi")
    assert (home.calls, fallback.calls) == (1, 0)


def test_busy_model_gets_a_clear_message(writer):
    class BusyReader(FakeReader):
        def read_link(self, link):
            raise ModelBusy()

    client = signed_in(make_coach(writer), BusyReader())
    response = client.post("/api/quiz/link", json={"link": "example.com"})
    assert response.status_code == 503
    assert "busy" in response.json()["detail"]


def test_a_timeout_counts_as_busy(monkeypatch):
    monkeypatch.delenv("GOOGLE_CLOUD_LOCATION", raising=False)

    class TimesOutOnce(BusyThen):
        def generate_content(self, **_):
            self.calls += 1
            if self.calls == 1:
                raise errors.ServerError(504, {"error": {"code": 504, "message": "x", "status": "x"}})
            return "reply"

    home = TimesOutOnce(0)
    gemini, _ = gemini_with(home, BusyThen(0))
    assert gemini._generate("hi") == "reply"
    assert home.calls == 2
