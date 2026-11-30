"""Runs the real app, with a fake model and fake sign-in, on a local port.

Run these with `pytest -m e2e`. They need Playwright's Chromium:
`playwright install chromium`.
"""

import socket
import threading
import time

import pytest
import uvicorn

from app.budget import MemoryBudget
from app.coach import Coach
from app.main import create_app
from tests.helpers import CountingWriter, FakeReader, FakeTokens

# Stands in for Firebase's two modules, so a test can be "signed in" without Google.
# The fake user's token is one FakeTokens accepts.
FAKE_FIREBASE_APP = "export function initializeApp(config) { return { config }; }"
FAKE_FIREBASE_AUTH = """
const user = { displayName: "Test Person", getIdToken: async () => "good-token" };
let listener = null;
export function getAuth() { return {}; }
export class GoogleAuthProvider {}
export function onAuthStateChanged(auth, callback) { listener = callback; callback(null); }
export async function signInWithPopup() { listener(user); return { user }; }
export async function signOut() { listener(null); }
"""


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@pytest.fixture(scope="session")
def writer():
    return CountingWriter()


@pytest.fixture(scope="session")
def site(writer):
    """The address of a running copy of the app, with the real sample quizzes."""
    app = create_app(Coach(writer, MemoryBudget()), FakeReader(), FakeTokens())
    port = free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started:
        if time.monotonic() > deadline:
            raise RuntimeError("the test server didn't start")
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=5)


@pytest.fixture
def problems(page):
    """Collects console errors, failed scripts and CSP violations from the page."""
    found: list[str] = []
    page.on("console", lambda message: message.type == "error" and found.append(message.text))
    page.on("pageerror", lambda error: found.append(str(error)))
    return found


@pytest.fixture
def fake_firebase(page):
    def serve(route):
        body = FAKE_FIREBASE_AUTH if route.request.url.endswith("firebase-auth.js") else FAKE_FIREBASE_APP
        route.fulfill(status=200, content_type="text/javascript", body=body, headers={"Access-Control-Allow-Origin": "*"})

    page.route("https://www.gstatic.com/firebasejs/**", serve)
