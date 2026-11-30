import random
from fractions import Fraction

import pytest

from mcp_server.learning.curriculum import FRACTIONS_CURRICULUM
from mcp_server.learning.quiz import Question, generate_quiz, grade, parse_answer


@pytest.mark.parametrize(
    "answer, value, lowest",
    [
        ("3/4", Fraction(3, 4), True),
        (" 6/8 ", Fraction(3, 4), False),
        ("-1/2", Fraction(-1, 2), True),
        ("2", Fraction(2), True),
        ("4/2", Fraction(2), False),
        ("0.75", Fraction(3, 4), True),
        ("0,75", Fraction(3, 4), True),
        ("1 5/12", Fraction(17, 12), True),
        ("1  10/24", Fraction(17, 12), False),
    ],
)
def test_parse_answer(answer, value, lowest):
    assert parse_answer(answer) == (value, lowest)


@pytest.mark.parametrize("answer", ["", "abc", "1/0", "3/4/5", "1e9", "x" * 40, "1 1/0"])
def test_unreadable_answers(answer):
    assert parse_answer(answer) is None


def test_grade_accepts_equivalent_forms():
    question = Question(id="q", text="2/3 + 3/4", expected=Fraction(17, 12))

    assert grade(question, "17/12").correct
    assert grade(question, "1 5/12").correct
    assert grade(question, "34/24").correct
    assert grade(question, "5/7").reason == "wrong_value"
    assert grade(question, "vet inte").reason == "unreadable"


def test_grade_requires_lowest_terms_when_asked():
    question = Question(id="q", text="Simplify 6/8", expected=Fraction(3, 4), require_lowest_terms=True)

    assert grade(question, "3/4").correct
    assert grade(question, "6/8").reason == "not_lowest_terms"


@pytest.mark.parametrize("section", FRACTIONS_CURRICULUM, ids=lambda s: s.id)
def test_generated_questions_are_answerable_and_distinct(section):
    rng = random.Random(1)

    questions = generate_quiz(section.quiz_kind, section.quiz_size, rng, section.id)

    assert len(questions) == section.quiz_size
    assert len({q.text for q in questions}) == section.quiz_size
    assert len({q.id for q in questions}) == section.quiz_size
    for q in questions:
        # The expected answer, written as a fraction, is always graded as correct.
        assert grade(q, f"{q.expected.numerator}/{q.expected.denominator}").correct


def test_generation_is_reproducible_with_a_seed():
    first = generate_quiz("different_denominators", 5, random.Random(42), "x")
    second = generate_quiz("different_denominators", 5, random.Random(42), "x")

    assert first == second


def test_subtraction_never_gives_negative_results():
    rng = random.Random(7)
    for kind in ("same_denominator", "different_denominators"):
        for q in generate_quiz(kind, 5, rng, kind) + generate_quiz(kind, 5, rng, kind + "b"):
            assert q.expected >= 0
