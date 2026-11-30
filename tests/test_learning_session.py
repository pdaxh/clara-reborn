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
        session.submit_answer(question.id, f"{value.numerator}/{value.denominator}")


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


def test_quiz_questions_do_not_reveal_answers():
    session = session_in_teaching()

    quiz = session.start_quiz()

    assert session.state == S.QUIZZING
    assert all(set(q) == {"id", "text"} for q in quiz["questions"])


def test_answers_are_graded_in_code_and_only_once():
    session = session_in_teaching()
    session.start_quiz()
    question = session.current_attempt.questions[0]

    result = session.submit_answer(question.id, str(question.expected))

    assert result["correct"] is True
    with pytest.raises(LearningFlowError, match="already been answered"):
        session.submit_answer(question.id, "1/2")
    with pytest.raises(LearningFlowError, match="Unknown question"):
        session.submit_answer("made-up-id", "1/2")


def test_quiz_cannot_be_finished_with_unanswered_questions():
    session = session_in_teaching()
    session.start_quiz()

    with pytest.raises(LearningFlowError, match="Unanswered"):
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
    first_quiz = session.start_quiz()
    answer_quiz(session, correct_count=3)

    assessment = session.finish_quiz()
    session.continue_after_assessment()

    assert assessment["mastered"] is False
    assert session.state == S.RETEACHING
    assert session.current_section.id == FRACTIONS_CURRICULUM[0].id
    assert session.mastered_sections == []

    second_quiz = session.start_quiz()
    assert [q["id"] for q in second_quiz["questions"]] != [q["id"] for q in first_quiz["questions"]]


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
