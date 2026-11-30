import pytest

from mcp_server.learning.curriculum import FRACTIONS_CURRICULUM
from mcp_server.learning.session import LearningSession
from mcp_server.learning.state import (
    ALLOWED_TRANSITIONS,
    LearningFlowError,
    LearningState,
    check_transition,
)

S = LearningState


def answer_quiz(session, correct_count):
    """Answer the current quiz with `correct_count` right answers, the rest wrong."""
    attempt = session.current_attempt
    for index, question in enumerate(attempt.questions):
        value = question.expected if index < correct_count else question.expected + 1
        session.submit_answer(f"{value.numerator}/{value.denominator}")


def session_in_teaching():
    session = LearningSession(seed=1)
    session.save_profile(grade=8, goal="Förstå bråk inför provet")
    session.start_studying()
    return session


# --- State machine ----------------------------------------------------------


def test_every_state_has_a_transition_entry():
    assert set(ALLOWED_TRANSITIONS) == set(LearningState)


@pytest.mark.parametrize(
    "current, target",
    [(S.ONBOARDING, S.TEACHING), (S.TEACHING, S.ASSESSMENT), (S.QUIZZING, S.TEACHING),
     (S.RETEACHING, S.TEACHING), (S.COMPLETED, S.TEACHING)],
)
def test_disallowed_transitions_raise(current, target):
    with pytest.raises(LearningFlowError):
        check_transition(current, target)


# --- Onboarding and planning -------------------------------------------------


def test_profile_moves_to_planning_and_returns_plan():
    session = LearningSession(seed=1)

    plan = session.save_profile(grade=7, goal="Bli säkrare på bråk")

    assert session.state == S.STUDY_PLANNING
    assert [s["id"] for s in plan["sections"]] == [s.id for s in FRACTIONS_CURRICULUM]


@pytest.mark.parametrize("grade, goal", [(5, "mål"), (10, "mål"), (8, "  "), (8, "x" * 201)])
def test_invalid_profile_is_rejected_and_state_unchanged(grade, goal):
    session = LearningSession(seed=1)

    with pytest.raises(LearningFlowError):
        session.save_profile(grade=grade, goal=goal)

    assert session.state == S.ONBOARDING


def test_actions_out_of_order_are_rejected():
    session = LearningSession(seed=1)

    for action in (session.start_studying, session.start_quiz, session.finish_quiz,
                   session.continue_after_assessment):
        with pytest.raises(LearningFlowError):
            action()

    assert session.state == S.ONBOARDING


# --- Quiz and assessment -----------------------------------------------------


def test_quiz_gives_one_question_at_a_time_without_answers():
    session = session_in_teaching()

    quiz = session.start_quiz()

    assert session.state == S.QUIZZING
    assert quiz["question_count"] == 5
    assert "next_question" not in quiz
    assert session.progress()["current_question"] == {
        "number": 1, "of": 5, "text": session.current_attempt.questions[0].text
    }
    assert "expected" not in str(quiz)


def test_answers_are_graded_in_order_and_return_the_next_question():
    session = session_in_teaching()
    session.start_quiz()
    first, second = session.current_attempt.questions[:2]

    result = session.submit_answer(str(first.expected))

    assert result["question"] == first.text
    assert result["correct"] is True
    assert result["next_question"] == {"number": 2, "of": 5, "text": second.text}
    assert session.progress()["current_question"]["number"] == 2


def test_unreadable_answer_is_not_recorded():
    session = session_in_teaching()
    session.start_quiz()
    first = session.current_attempt.questions[0]

    result = session.submit_answer("vet inte")

    assert result["recorded"] is False
    assert result["question"] == first.text
    assert session.current_attempt.results == {}


def test_no_answers_after_last_question():
    session = session_in_teaching()
    session.start_quiz()
    answer_quiz(session, correct_count=5)

    with pytest.raises(LearningFlowError, match="All questions are answered"):
        session.submit_answer("1/2")


def test_quiz_cannot_be_finished_with_unanswered_questions():
    session = session_in_teaching()
    session.start_quiz()

    with pytest.raises(LearningFlowError, match="unanswered"):
        session.finish_quiz()

    assert session.state == S.QUIZZING


def test_mastery_moves_to_next_section():
    session = session_in_teaching()
    session.start_quiz()
    answer_quiz(session, correct_count=4)

    assessment = session.finish_quiz()
    result = session.continue_after_assessment()

    assert assessment["mastered"] is True
    assert result["state"] == S.TEACHING
    assert session.current_section.id == FRACTIONS_CURRICULUM[1].id
    assert session.mastered_sections == [FRACTIONS_CURRICULUM[0].id]


def test_insufficient_result_leads_to_reteaching_and_a_new_quiz():
    session = session_in_teaching()
    session.start_quiz()
    first_quiz_ids = [q.id for q in session.current_attempt.questions]
    answer_quiz(session, correct_count=3)

    assessment = session.finish_quiz()
    session.continue_after_assessment()

    assert assessment["mastered"] is False
    assert session.state == S.RETEACHING
    assert session.current_section.id == FRACTIONS_CURRICULUM[0].id
    assert session.mastered_sections == []

    session.start_quiz()
    assert session.current_attempt.questions[0].id != first_quiz_ids[0]


def test_assessment_reveals_expected_answers_after_quiz():
    session = session_in_teaching()
    session.start_quiz()
    answer_quiz(session, correct_count=0)

    assessment = session.finish_quiz()

    assert all(not q["correct"] and q["expected"] for q in assessment["questions"])


def test_full_course_ends_in_completed():
    session = session_in_teaching()

    for _ in FRACTIONS_CURRICULUM:
        session.start_quiz()
        answer_quiz(session, correct_count=5)
        session.finish_quiz()
        result = session.continue_after_assessment()

    assert result["state"] == S.COMPLETED
    assert session.mastered_sections == [s.id for s in FRACTIONS_CURRICULUM]
    with pytest.raises(LearningFlowError):
        session.start_quiz()


def test_progress_reports_attempts_and_knowledge_gaps():
    session = session_in_teaching()
    session.start_quiz()
    answer_quiz(session, correct_count=3)
    session.finish_quiz()

    progress = session.progress()

    assert progress["grade"] == 8
    assert progress["quiz_attempts"] == [{"section_id": "simplify", "correct": 3, "total": 5}]
    assert len(progress["knowledge_gaps"]["simplify"]) == 2
