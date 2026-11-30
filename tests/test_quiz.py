"""Checking what the model wrote, marking in code, and the per-visitor limit."""

import pytest

from app.coach import (
    DailyLimitReached,
    NoValidQuiz,
    QuizNotFound,
    VisitorLimitReached,
    WrongAnswerCount,
    keep_valid,
    problems_with,
)
from tests.helpers import (
    LONG_TEXT,
    USER,
    Clock,
    CountingWriter,
    good_quiz,
    make_coach,
    question,
)


@pytest.mark.parametrize(
    "changes",
    [
        {"answer": "E"},
        {"options": ["A", "B", "C"]},
        {"options": ["A", "B", "C", "D", "B"]},
        {"options": ["A", "B", "B", "D"]},
        {"options": ["A", "B", " ", "D"]},
        {"options": "ABCD"},
        {"question": "  "},
        {"explanation": ""},
    ],
)
def test_bad_questions_are_rejected(changes):
    assert problems_with(question(**changes))


def test_good_question_passes():
    assert problems_with(question()) == []


def test_repeated_questions_are_dropped():
    assert len(keep_valid([question(1), question(1), question(2)])) == 2


def test_retries_until_enough_questions_pass():
    replies = iter([[question(1)], good_quiz()])
    writer = CountingWriter(lambda *_: next(replies))
    quiz = make_coach(writer).quiz_from_material(LONG_TEXT, USER)
    assert writer.calls == 2
    assert len(quiz["questions"]) == 5


def test_gives_up_after_the_allowed_attempts():
    writer = CountingWriter(lambda *_: [question(1, answer="E")])
    with pytest.raises(NoValidQuiz):
        make_coach(writer, attempts_per_quiz=3).quiz_from_material(LONG_TEXT, USER)
    assert writer.calls == 3


def test_quiz_for_players_contains_no_answers():
    quiz = make_coach().quiz_from_material(LONG_TEXT, USER)
    assert all(set(q) == {"question", "options"} for q in quiz["questions"])


def test_daily_limit_stops_model_calls_then_resets_next_day():
    writer, clock = CountingWriter(), Clock()
    coach = make_coach(writer, clock, daily_model_calls=2)
    coach.quiz_from_material(LONG_TEXT, USER)
    clock.now += 1
    coach.quiz_from_material(LONG_TEXT, USER)
    clock.now += 1
    with pytest.raises(DailyLimitReached):
        coach.quiz_from_material(LONG_TEXT, USER)
    assert writer.calls == 2
    clock.now += 86_400
    coach.quiz_from_material(LONG_TEXT, USER)
    assert writer.calls == 3


def test_failed_attempts_count_against_the_daily_limit():
    writer = CountingWriter(lambda *_: [])
    coach = make_coach(writer, daily_model_calls=2, attempts_per_quiz=5)
    with pytest.raises(DailyLimitReached):
        coach.quiz_from_material(LONG_TEXT, USER)
    assert writer.calls == 2


def test_grading_is_done_by_code():
    coach = make_coach()
    quiz = coach.quiz_from_material(LONG_TEXT, USER)
    result = coach.grade(quiz["quiz_id"], ["B", "B", "A", None, "B"])
    assert (result["score"], result["total"]) == (3, 5)
    assert [r["correct"] for r in result["results"]] == [True, True, False, False, True]
    assert result["results"][2]["correct_answer"] == "B"


def test_shuffling_options_does_not_break_grading():
    coach = make_coach()
    quiz = coach.quiz_from_material(LONG_TEXT, USER)
    assert quiz["questions"][0]["options"] == ["D", "C", "B", "A"]
    assert coach.grade(quiz["quiz_id"], ["B"] * 5)["score"] == 5


def test_wrong_number_of_answers_is_refused():
    coach = make_coach()
    quiz = coach.quiz_from_material(LONG_TEXT, USER)
    with pytest.raises(WrongAnswerCount):
        coach.grade(quiz["quiz_id"], ["B"])


def test_quiz_expires():
    clock = Clock()
    coach = make_coach(clock=clock, quiz_lifetime_seconds=60)
    quiz = coach.quiz_from_material(LONG_TEXT, USER)
    clock.now += 61
    with pytest.raises(QuizNotFound):
        coach.grade(quiz["quiz_id"], ["B"] * 5)


def test_stored_quizzes_are_capped():
    clock = Clock()
    coach = make_coach(clock=clock, max_stored_quizzes=2)
    oldest = coach.quiz_from_material(LONG_TEXT, USER)
    for _ in range(2):
        clock.now += 1
        coach.quiz_from_material(LONG_TEXT, USER)
    with pytest.raises(QuizNotFound):
        coach.grade(oldest["quiz_id"], ["B"] * 5)


def test_visitor_limit_resets_after_an_hour():
    clock = Clock()
    coach = make_coach(clock=clock, visitor_quizzes_per_hour=2)
    coach.check_visitor("a")
    coach.check_visitor("a")
    coach.check_visitor("b")
    with pytest.raises(VisitorLimitReached):
        coach.check_visitor("a")
    clock.now += 3_601
    coach.check_visitor("a")
