"""The HTTP layer: routes, friendly errors and uploads."""

import pytest

from app.coach import (
    Coach,
)
from app.main import HEALTH_PATH
from app.sources import Unreadable
from tests.helpers import (
    LONG_TEXT,
    SAMPLES,
    CountingWriter,
    FakeReader,
    make_coach,
    signed_in,
)


def test_page_and_health_load(client):
    page = client.get("/")
    assert page.status_code == 200
    assert "Enablement Coach" in page.text
    assert page.headers["x-content-type-options"] == "nosniff"
    health = client.get(HEALTH_PATH).json()
    assert health["status"] == "ok"
    assert {"version", "environment"} <= set(health)
    assert client.get("/favicon.svg").status_code == 200


def test_quiz_and_grade_over_http(client):
    quiz = client.post("/api/quiz/text", json={"text": LONG_TEXT}).json()
    assert '"answer"' not in str(quiz).replace("'", '"')
    graded = client.post("/api/grade", json={"quiz_id": quiz["quiz_id"], "answers": ["B"] * 5})
    assert graded.json()["score"] == 5


def test_http_errors_are_friendly(client):
    assert client.get("/api/samples/nope").status_code == 404
    assert client.post("/api/grade", json={"quiz_id": "nope", "answers": []}).status_code == 404
    assert client.post("/api/quiz/text", json={}).status_code == 422


def test_model_failure_returns_502_without_details(reader):
    def broken(*_):
        raise RuntimeError("secret internal detail")

    client = signed_in(make_coach(broken), reader)
    response = client.post("/api/quiz/text", json={"text": LONG_TEXT})
    assert response.status_code == 502
    assert "secret" not in response.text


def test_budget_failure_refuses_the_quiz(reader):
    class BrokenBudget:
        def spend(self, user, units=1):
            raise RuntimeError("database down")

    writer = CountingWriter()
    coach = Coach(writer, BrokenBudget(), samples=SAMPLES)
    client = signed_in(coach, reader)
    assert client.post("/api/quiz/text", json={"text": LONG_TEXT}).status_code == 502
    assert writer.calls == 0


def test_daily_limit_returns_429(reader):
    coach = make_coach(daily_model_calls=0)
    client = signed_in(coach, reader)
    assert client.post("/api/quiz/text", json={"text": LONG_TEXT}).status_code == 429


def test_quiz_from_pasted_text(client, writer):
    response = client.post("/api/quiz/text", json={"text": LONG_TEXT})
    assert response.status_code == 200
    assert "Service accounts" in writer.material


def test_short_text_is_refused_without_a_model_call(client, writer):
    assert client.post("/api/quiz/text", json={"text": "Too short"}).status_code == 422
    assert writer.calls == 0


def test_quiz_from_link_is_read_by_the_reader(client, reader, writer):
    response = client.post("/api/quiz/link", json={"link": "example.com/page"})
    assert response.status_code == 200
    assert reader.links == ["https://example.com/page"]
    assert writer.calls == 1


@pytest.mark.parametrize(
    "link",
    [
        "http://169.254.169.254/computeMetadata/v1/",
        "http://metadata.google.internal/",
        "https://127.0.0.1/",
        "http://[::1]/",
        "http://localhost/",
        "file:///etc/passwd",
        "ftp://example.com/file",
        "https://user:pw@example.com/",
    ],
)
def test_private_and_odd_links_are_refused(client, reader, link):
    assert client.post("/api/quiz/link", json={"link": link}).status_code == 422
    assert reader.links == []


def test_unreadable_link_gets_a_helpful_message(writer):
    class BlockedReader(FakeReader):
        def read_link(self, link):
            raise Unreadable()

        def find_link(self, link):
            raise Unreadable()

    client = signed_in(make_coach(writer), BlockedReader())
    response = client.post("/api/quiz/link", json={"link": "example.com"})
    assert response.status_code == 422
    assert "pasting" in response.json()["detail"]
    assert writer.calls == 0


def upload(client, name, data):
    return client.post("/api/quiz/file", files={"file": (name, data)})


def test_text_and_markdown_uploads(client, writer):
    assert upload(client, "notes.txt", LONG_TEXT.encode()).status_code == 200
    assert upload(client, "notes.md", LONG_TEXT.encode()).status_code == 200
    assert writer.calls == 2


def test_pdf_upload_goes_to_the_reader(client, reader):
    assert upload(client, "notes.pdf", b"%PDF-1.7 content").status_code == 200
    assert reader.pdfs == [b"%PDF-1.7 content"]


def test_word_upload(client, writer):
    import io
    import zipfile

    body = (
        '<w:document><w:p><w:r><w:t xml:space="preserve">Fish &amp; chips. </w:t></w:r>'
        f"<w:r><w:t>{LONG_TEXT}</w:t></w:r></w:p><w:p><w:r><w:t>Second</w:t></w:r></w:p></w:document>"
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("word/document.xml", body)
    assert upload(client, "notes.docx", buffer.getvalue()).status_code == 200
    assert "Fish & chips." in writer.material
    assert "\nSecond" in writer.material


@pytest.mark.parametrize(
    "name,data,status",
    [
        ("notes.exe", b"MZ", 415),
        ("notes.pdf", b"not really a pdf", 415),
        ("notes.docx", b"not a zip", 415),
        ("notes.txt", b"\xff\xfe\xff", 415),
        ("notes.txt", b"short", 422),
        ("notes.txt", b"x" * (5 * 1024 * 1024 + 1), 413),
    ],
)
def test_bad_uploads_are_refused_without_a_model_call(client, reader, writer, name, data, status):
    assert upload(client, name, data).status_code == status
    assert writer.calls == 0
    assert reader.pdfs == []


def test_word_file_that_unpacks_too_large_is_refused(client, writer):
    import io
    import zipfile

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", b"a" * (21 * 1024 * 1024))
    assert upload(client, "bomb.docx", buffer.getvalue()).status_code == 415
    assert writer.calls == 0


def test_visitor_limit_returns_429(reader, writer):
    coach = make_coach(writer, visitor_quizzes_per_hour=1)
    client = signed_in(coach, reader)
    headers = {"x-forwarded-for": "6.6.6.6, 1.1.1.1"}
    first = client.post("/api/quiz/text", json={"text": LONG_TEXT}, headers=headers)
    assert first.status_code == 200
    spoofed = {"x-forwarded-for": "7.7.7.7, 1.1.1.1"}
    second = client.post("/api/quiz/text", json={"text": LONG_TEXT}, headers=spoofed)
    assert second.status_code == 429
    other = {"x-forwarded-for": "2.2.2.2"}
    assert client.post("/api/quiz/text", json={"text": LONG_TEXT}, headers=other).status_code == 200
