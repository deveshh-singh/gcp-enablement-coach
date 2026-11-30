"""Fakes for the model, the reader and Firebase, and builders for a test app."""

from fastapi.testclient import TestClient

from app.auth import NotSignedIn
from app.budget import MemoryBudget
from app.coach import (
    Coach,
    Limits,
)
from app.main import create_app

USER = "user-1"
TOKEN = {"Authorization": "Bearer good-token"}
LONG_TEXT = "Service accounts give workloads an identity of their own. " * 10


def question(number=1, **changes):
    base = {
        "question": f"Question {number}?",
        "options": ["A", "B", "C", "D"],
        "answer": "B",
        "explanation": "Because B.",
    }
    return {**base, **changes}


def good_quiz(*_):
    return [question(n) for n in range(1, 6)]


SAMPLES = {
    "sample-one": {"topic": "sample", "questions": good_quiz(), "job": None},
    "sample-job": {
        "topic": "sample",
        "questions": good_quiz(),
        "job": {"role": "AI Engineer", "topics": ["RAG"], "sources": [], "closed": False},
    },
}


class Clock:
    def __init__(self, now=1_000_000.0):
        self.now = now

    def __call__(self):
        return self.now


class CountingWriter:
    def __init__(self, reply=good_quiz):
        self.calls = 0
        self.reply = reply
        self.material = None

    def __call__(self, title, material, count):
        self.calls += 1
        self.material = material
        return self.reply(title, material, count)


class FakeReader:
    def __init__(self):
        self.links = []
        self.pdfs = []
        self.searches = []

    def read_link(self, link):
        self.links.append(link)
        return LONG_TEXT * 2

    def find_link(self, link):
        self.searches.append(link)
        return LONG_TEXT

    def read_pdf(self, data):
        self.pdfs.append(data)
        return LONG_TEXT


class FakePreparer:
    def __init__(self, job=True, research_fails=False):
        self.job = job
        self.research_fails = research_fails
        self.researched = None
        self.job_writes = 0

    def analyse(self, material):
        if not self.job:
            return {"is_job_posting": False, "role": "", "topics": []}
        return {"is_job_posting": True, "role": "AI Engineer", "topics": ["RAG", "Agents"]}

    def research(self, role, topics):
        if self.research_fails:
            raise RuntimeError("search down")
        self.researched = (role, topics)
        return {
            "notes": LONG_TEXT,
            "sources": [
                {"title": "example.com", "url": "https://example.com/a"},
                {"title": "bad", "url": "javascript:alert(1)"},
            ],
        }

    def write_job_questions(self, role, notes, count):
        self.job_writes += 1
        return good_quiz()


class FakeTokens:
    """Stands in for Firebase. Only "good-token" and "other-token" are accepted."""

    def user_of(self, token):
        users = {"good-token": USER, "other-token": "user-2"}
        if token not in users:
            raise NotSignedIn()
        return users[token]


def make_coach(writer=None, clock=None, daily_model_calls=200, preparer=None, user_model_calls=30, **limits):
    clock = clock or Clock()
    return Coach(
        writer or CountingWriter(),
        MemoryBudget(daily_model_calls, clock, user_calls=user_model_calls),
        Limits(**limits),
        clock=clock,
        shuffle=lambda options: options.reverse(),
        preparer=preparer,
        samples=SAMPLES,
    )


def guest(coach=None, reader=None):
    app = create_app(coach or make_coach(), reader or FakeReader(), FakeTokens())
    return TestClient(app, raise_server_exceptions=False)


def signed_in(coach=None, reader=None):
    client = guest(coach, reader)
    client.headers.update(TOKEN)
    return client


SITE = "https://coach.devesh-singh.com"


def preflight(client, origin):
    return client.options(
        "/api/quiz/link",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization, content-type",
        },
    )
