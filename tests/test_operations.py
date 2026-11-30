"""What an operator relies on: health checks, request IDs, logs and settings."""

import json
import logging

import pytest
from fastapi.testclient import TestClient

from app import config, logs
from app.main import HEALTH_PATH, READY_PATH, Readiness, create_app
from tests.helpers import LONG_TEXT, Clock, FakeReader, FakeTokens, make_coach


def app_with(readiness):
    return TestClient(create_app(make_coach(), FakeReader(), FakeTokens(), readiness), raise_server_exceptions=False)


def test_health_reports_the_running_version(client):
    health = client.get(HEALTH_PATH).json()
    assert health["status"] == "ok"
    assert health["version"] == config.settings.version


def test_ready_when_firestore_answers():
    response = app_with(Readiness(lambda: None)).get(READY_PATH)
    assert response.status_code == 200
    assert response.json()["status"] == "ready"


def test_not_ready_when_firestore_fails():
    def broken():
        raise RuntimeError("firestore down")

    response = app_with(Readiness(broken)).get(READY_PATH)
    assert response.status_code == 503
    assert "firestore" not in response.text


def test_readiness_is_checked_at_most_every_30_seconds():
    calls = []
    clock = Clock()
    readiness = Readiness(lambda: calls.append(1), clock)
    for _ in range(5):
        assert readiness.ready()
    clock.now += 31
    readiness.ready()
    assert len(calls) == 2


def test_readiness_needs_no_sign_in(stranger):
    assert stranger.get(READY_PATH).status_code == 200


def test_every_response_carries_a_request_id(client):
    first = client.get(HEALTH_PATH).headers["x-request-id"]
    second = client.get(HEALTH_PATH).headers["x-request-id"]
    assert len(first) == 32
    assert first != second


def test_a_callers_request_id_is_kept_if_it_is_safe(client):
    assert client.get(HEALTH_PATH, headers={"X-Request-ID": "abc123"}).headers["x-request-id"] == "abc123"
    odd = client.get(HEALTH_PATH, headers={"X-Request-ID": "<script>"}).headers["x-request-id"]
    assert odd != "<script>"


def test_the_page_can_read_the_request_id(client):
    response = client.get(HEALTH_PATH, headers={"Origin": "https://coach.devesh-singh.com"})
    assert "x-request-id" in response.headers["access-control-expose-headers"].lower()


def record(message="hello", exc_info=None, **extra):
    item = logging.LogRecord("coach", logging.INFO, __file__, 1, message, None, exc_info)
    for key, value in extra.items():
        setattr(item, key, value)
    return item


def test_log_lines_are_json_cloud_logging_can_read():
    token = logs.request_id.set("r1")
    try:
        line = json.loads(logs.JsonFormatter().format(record(event="quiz_request", seconds=1.5)))
    finally:
        logs.request_id.reset(token)
    assert line["severity"] == "INFO"
    assert line["message"] == "hello"
    assert line["request_id"] == "r1"
    assert line["event"] == "quiz_request"
    assert line["seconds"] == 1.5


def test_errors_are_marked_for_error_reporting():
    try:
        raise ValueError("boom")
    except ValueError:
        import sys

        line = json.loads(logs.JsonFormatter().format(record("failed", sys.exc_info())))
    assert line["@type"].endswith("ReportedErrorEvent")
    assert "Traceback" in line["message"]
    assert "ValueError: boom" in line["message"]


@pytest.mark.parametrize(
    "header,expected",
    [
        ("abc123/456;o=1", "projects/p/traces/abc123"),
        ("", ""),
    ],
)
def test_trace_ids_link_log_lines_to_cloud_trace(header, expected):
    assert logs.trace_of(header, "p") == expected


def test_each_quiz_request_logs_its_outcome_and_time(client, caplog):
    with caplog.at_level(logging.INFO, logger="coach"):
        client.post("/api/quiz/text", json={"text": LONG_TEXT})
    finished = [r for r in caplog.records if getattr(r, "event", "") == "quiz_request"]
    assert len(finished) == 1
    assert finished[0].kind == "text"
    assert finished[0].status == 200
    assert finished[0].seconds >= 0


def test_a_refused_quiz_logs_its_status(client, caplog):
    with caplog.at_level(logging.INFO, logger="coach"):
        client.post("/api/quiz/text", json={"text": "too short"})
    finished = [r for r in caplog.records if getattr(r, "event", "") == "quiz_request"]
    assert finished[0].status == 422


def test_visitor_material_never_reaches_the_logs(client, caplog):
    secret = "Confidential material that must not be logged. " * 10
    with caplog.at_level(logging.DEBUG):
        client.post("/api/quiz/text", json={"text": secret})
    assert "Confidential" not in caplog.text


@pytest.mark.parametrize("path", ["/app.js", "/app.css", "/config.js", "/privacy.html", "/terms.html"])
def test_the_service_serves_the_whole_site(stranger, path):
    """So staging, on Cloud Run alone, is a complete copy of the site."""
    assert stranger.get(path).status_code == 200


@pytest.mark.parametrize("path", ["/fonts/geist-latin.woff2", "/fonts/geist-mono-latin.woff2"])
def test_the_fonts_are_served_from_this_site(stranger, path):
    response = stranger.get(path)
    assert response.status_code == 200
    assert response.headers["content-type"] == "font/woff2"
    assert "immutable" in response.headers["cache-control"]


@pytest.mark.parametrize("path", ["/fonts/OFL.txt", "/fonts/..%2F..%2Fapp%2Fmain.py", "/fonts/missing.woff2"])
def test_only_font_files_are_served_from_the_fonts_folder(stranger, path):
    assert stranger.get(path).status_code == 404


@pytest.mark.parametrize("path", ["/main.py", "/..%2Fapp%2Fmain.py", "/missing.js", "/_headers"])
def test_only_site_files_are_served(stranger, path):
    assert stranger.get(path).status_code == 404


def test_settings_come_from_the_environment(monkeypatch):
    monkeypatch.setenv("PUBLIC_SITE", "https://staging.example")
    monkeypatch.setenv("FIRESTORE_PREFIX", "staging-")
    monkeypatch.setenv("APP_VERSION", "v1.2.3")
    loaded = config.load()
    assert loaded.public_site == "https://staging.example"
    assert loaded.firestore_prefix == "staging-"
    assert loaded.version == "v1.2.3"


def test_settings_default_to_production(monkeypatch):
    for name in ["PUBLIC_SITE", "API_URL", "FIRESTORE_PREFIX", "APP_ENV", "K_SERVICE"]:
        monkeypatch.delenv(name, raising=False)
    loaded = config.load()
    assert loaded.public_site == "https://coach.devesh-singh.com"
    assert loaded.firestore_prefix == ""
    assert loaded.environment == "local"
