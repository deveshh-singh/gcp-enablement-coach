"""Guests take stored samples, which cost nothing."""

import json

import pytest

from app.coach import (
    SampleNotFound,
    load_samples,
)
from tests.helpers import (
    LONG_TEXT,
    USER,
    Clock,
    FakePreparer,
    guest,
    make_coach,
    question,
)


@pytest.mark.parametrize("sample", ["sample-one", "sample-job"])
def test_a_guest_can_take_a_sample_with_no_model_call(stranger, writer, sample):
    quiz = stranger.get(f"/api/samples/{sample}")
    assert quiz.status_code == 200
    assert '"answer"' not in quiz.text
    answers = {"quiz_id": quiz.json()["quiz_id"], "answers": ["B"] * 5}
    graded = stranger.post("/api/grade", json=answers)
    assert graded.json()["score"] == 5
    assert writer.calls == 0


def test_guests_spend_none_of_the_daily_budget(reader):
    coach = make_coach(daily_model_calls=0)
    client = guest(coach, reader)
    assert client.get("/api/samples/sample-one").status_code == 200
    assert client.post("/api/grade", json={"quiz_id": "sample-one", "answers": ["B"] * 5}).status_code == 200


def test_the_job_sample_shows_its_job(stranger):
    assert stranger.get("/api/samples/sample-job").json()["job"]["role"] == "AI Engineer"


def test_an_unknown_sample_is_refused():
    with pytest.raises(SampleNotFound):
        make_coach().sample("nope")


def test_sample_traffic_cannot_push_out_a_quiz_in_progress():
    coach = make_coach(max_stored_quizzes=2)
    mine = coach.quiz_from_material(LONG_TEXT, USER)
    for _ in range(100):
        coach.sample("sample-one")
    assert coach.grade(mine["quiz_id"], ["B"] * 5)["score"] == 5


def test_samples_do_not_expire():
    clock = Clock()
    coach = make_coach(clock=clock, quiz_lifetime_seconds=60)
    clock.now += 86_400
    assert coach.grade("sample-one", ["B"] * 5)["score"] == 5


def test_a_saved_quiz_can_be_exported_with_its_answers():
    coach = make_coach(preparer=FakePreparer())
    quiz = coach.quiz_from_material(LONG_TEXT, USER)
    saved = coach.full_quiz(quiz["quiz_id"])
    assert saved["questions"][0]["answer"] == "B"
    assert saved["job"]["role"] == "AI Engineer"


def test_a_sample_with_a_bad_question_stops_the_app(tmp_path):
    bad = {"questions": [question(n, answer="E") for n in range(1, 6)], "job": None}
    (tmp_path / "bad.json").write_text(json.dumps(bad))
    with pytest.raises(ValueError):
        load_samples(tmp_path)


def test_the_published_samples_are_valid():
    samples = load_samples()
    assert set(samples) == {"google-cloud-basics", "sample-job-posting"}
    assert samples["google-cloud-basics"]["job"] is None
    job = samples["sample-job-posting"]["job"]
    assert job["role"] and job["topics"] and job["sources"]
    assert all(source["url"].startswith("https://") for source in job["sources"])
