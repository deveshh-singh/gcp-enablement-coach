"""Sign-in is checked on the server, and fails closed."""

import pytest
from fastapi.testclient import TestClient
from firebase_admin.auth import ExpiredIdTokenError, InvalidIdTokenError

from app.auth import FirebaseTokens, NotSignedIn, bearer_token
from app.main import create_app
from tests.helpers import (
    LONG_TEXT,
    SITE,
    TOKEN,
    make_coach,
)


@pytest.mark.parametrize(
    "header,token",
    [("Bearer abc", "abc"), ("bearer abc", "abc"), ("Bearer  abc ", "abc")],
)
def test_token_is_read_from_the_header(header, token):
    assert bearer_token(header) == token


@pytest.mark.parametrize("header", ["", "Bearer", "Bearer ", "Basic abc", "abc"])
def test_a_missing_or_odd_header_is_not_signed_in(header):
    with pytest.raises(NotSignedIn):
        bearer_token(header)


@pytest.mark.parametrize("problem", [ValueError("bad"), InvalidIdTokenError("bad"), ExpiredIdTokenError("old", None)])
def test_a_token_firebase_rejects_is_not_signed_in(problem):
    def reject(token):
        raise problem

    with pytest.raises(NotSignedIn):
        FirebaseTokens(verify=reject).user_of("token")


def test_a_token_firebase_accepts_gives_the_user_id():
    assert FirebaseTokens(verify=lambda token: {"uid": "abc"}).user_of("token") == "abc"


def test_a_token_with_no_user_id_is_not_signed_in():
    with pytest.raises(NotSignedIn):
        FirebaseTokens(verify=lambda token: {"uid": ""}).user_of("token")


GATED = [
    ("/api/quiz/text", {"json": {"text": LONG_TEXT}}),
    ("/api/quiz/link", {"json": {"link": "example.com"}}),
    ("/api/quiz/file", {"files": {"file": ("notes.txt", LONG_TEXT.encode())}}),
]


@pytest.mark.parametrize("path,request_body", GATED)
def test_own_material_needs_sign_in(stranger, reader, writer, path, request_body):
    response = stranger.post(path, **request_body)
    assert response.status_code == 401
    assert "sign in" in response.json()["detail"].lower()
    assert response.headers["www-authenticate"] == "Bearer"
    assert writer.calls == 0
    assert reader.links == []


@pytest.mark.parametrize("path,request_body", GATED)
def test_a_forged_token_is_refused(stranger, writer, path, request_body):
    response = stranger.post(path, headers={"Authorization": "Bearer forged"}, **request_body)
    assert response.status_code == 401
    assert writer.calls == 0


def test_the_token_is_checked_before_the_body(stranger):
    assert stranger.post("/api/quiz/text", json={"wrong": "shape"}).status_code == 401


def test_a_new_api_address_needs_sign_in_by_default(stranger):
    assert stranger.post("/api/chat", json={}).status_code == 401
    assert stranger.get("/api/anything").status_code == 401


def test_the_old_model_route_is_gone(client, writer):
    response = client.post("/api/quiz", json={"topic": "google-cloud-basics"})
    assert response.status_code == 404
    assert writer.calls == 0


def test_the_browser_may_read_a_refusal_on_the_public_site(stranger):
    response = stranger.post("/api/quiz/text", json={"text": LONG_TEXT}, headers={"Origin": SITE})
    assert response.status_code == 401
    assert response.headers["access-control-allow-origin"] == SITE


def test_a_refusal_keeps_the_security_headers(stranger):
    response = stranger.post("/api/quiz/text", json={"text": LONG_TEXT})
    assert response.headers["x-content-type-options"] == "nosniff"


def test_sign_in_fails_closed_when_it_cannot_be_checked(reader, writer):
    class BrokenTokens:
        def user_of(self, token):
            raise RuntimeError("certificates unreachable")

    app = create_app(make_coach(writer), reader, BrokenTokens())
    client = TestClient(app, raise_server_exceptions=False)
    response = client.post("/api/quiz/text", json={"text": LONG_TEXT}, headers=TOKEN)
    assert response.status_code == 503
    assert "certificates" not in response.text
    assert writer.calls == 0
