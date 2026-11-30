"""Job postings get researched practice questions."""

import pytest

from app.coach import (
    DailyLimitReached,
)
from tests.helpers import (
    LONG_TEXT,
    USER,
    CountingWriter,
    FakePreparer,
    make_coach,
)


def test_job_posting_gets_researched_questions():
    writer, preparer = CountingWriter(), FakePreparer()
    quiz = make_coach(writer, preparer=preparer).quiz_from_material(LONG_TEXT, USER)
    assert preparer.researched == ("AI Engineer", ["RAG", "Agents"])
    assert preparer.job_writes == 1
    assert writer.calls == 0
    assert quiz["job"]["role"] == "AI Engineer"


def test_other_material_gets_an_ordinary_quiz_without_a_search():
    writer, preparer = CountingWriter(), FakePreparer(job=False)
    quiz = make_coach(writer, preparer=preparer).quiz_from_material(LONG_TEXT, USER)
    assert preparer.researched is None
    assert writer.calls == 1
    assert quiz["job"] is None


def test_failed_search_falls_back_to_an_ordinary_quiz():
    writer = CountingWriter()
    preparer = FakePreparer(research_fails=True)
    quiz = make_coach(writer, preparer=preparer).quiz_from_material(LONG_TEXT, USER)
    assert writer.calls == 1
    assert quiz["job"] is None


def test_only_safe_source_links_are_kept():
    coach = make_coach(preparer=FakePreparer())
    sources = coach.quiz_from_material(LONG_TEXT, USER)["job"]["sources"]
    assert sources == [{"title": "example.com", "url": "https://example.com/a"}]


def test_research_input_is_cut_down():
    class Noisy(FakePreparer):
        def analyse(self, material):
            return {"is_job_posting": True, "role": "R" * 500, "topics": ["T" * 200] * 9}

    preparer = Noisy()
    make_coach(preparer=preparer).quiz_from_material(LONG_TEXT, USER)
    role, topics = preparer.researched
    assert len(role) == 120
    assert len(topics) == 5
    assert all(len(topic) == 80 for topic in topics)


def test_job_research_is_limited_by_the_budget():
    preparer = FakePreparer()
    coach = make_coach(preparer=preparer, daily_model_calls=5)
    with pytest.raises(DailyLimitReached):
        coach.quiz_from_material(LONG_TEXT, USER)
    assert preparer.researched is None


def test_closed_role_is_reported():
    class Closed(FakePreparer):
        def analyse(self, material):
            return {**super().analyse(material), "is_closed": True}

    quiz = make_coach(preparer=Closed()).quiz_from_material(LONG_TEXT, USER)
    assert quiz["job"]["closed"] is True


def test_grading_reports_the_job_and_sources():
    coach = make_coach(preparer=FakePreparer())
    quiz = coach.quiz_from_material(LONG_TEXT, USER)
    assert coach.grade(quiz["quiz_id"], ["B"] * 5)["job"]["role"] == "AI Engineer"
