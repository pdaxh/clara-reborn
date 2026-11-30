"""Quiz questions for the fractions curriculum, generated and graded in code.

The server knows the correct answer to every question it creates, so
grading never depends on the model's arithmetic.
"""

import random
import re
from dataclasses import dataclass
from fractions import Fraction

MAX_ANSWER_CHARS = 30

# Accepted answer formats: "3", "-3/4", "0.75", "1 5/12" (mixed number), "1,5" (Swedish decimal comma).
_INTEGER = re.compile(r"-?\d{1,9}")
_FRACTION = re.compile(r"-?\d{1,9}/\d{1,9}")
_DECIMAL = re.compile(r"-?\d{1,9}[.,]\d{1,9}")
_MIXED = re.compile(r"(-?)(\d{1,9}) (\d{1,9})/(\d{1,9})")


@dataclass(frozen=True)
class Question:
    id: str
    text: str
    expected: Fraction
    require_lowest_terms: bool = False


@dataclass(frozen=True)
class GradedAnswer:
    correct: bool
    reason: str  # "correct", "wrong_value", "not_lowest_terms" or "unreadable"


def parse_answer(answer: str) -> tuple[Fraction, bool] | None:
    """Parse a student's answer.

    Returns (value, written_in_lowest_terms), or None if it cannot be read.
    """
    text = " ".join(answer.strip().split())
    if not text or len(text) > MAX_ANSWER_CHARS:
        return None
    try:
        if _INTEGER.fullmatch(text):
            return Fraction(int(text)), True
        if _FRACTION.fullmatch(text):
            numerator, denominator = (int(part) for part in text.split("/"))
            value = Fraction(numerator, denominator)
            return value, abs(numerator) == abs(value.numerator) and denominator == value.denominator
        if _DECIMAL.fullmatch(text):
            return Fraction(text.replace(",", ".")), True
        mixed = _MIXED.fullmatch(text)
        if mixed:
            sign, whole, numerator, denominator = mixed.groups()
            fraction_part = Fraction(int(numerator), int(denominator))
            value = int(whole) + fraction_part
            lowest = fraction_part < 1 and fraction_part.denominator == int(denominator)
            return (-value if sign else value), lowest
    except ZeroDivisionError:
        return None
    return None


def grade(question: Question, answer: str) -> GradedAnswer:
    parsed = parse_answer(answer)
    if parsed is None:
        return GradedAnswer(correct=False, reason="unreadable")
    value, lowest_terms = parsed
    if value != question.expected:
        return GradedAnswer(correct=False, reason="wrong_value")
    if question.require_lowest_terms and not lowest_terms:
        return GradedAnswer(correct=False, reason="not_lowest_terms")
    return GradedAnswer(correct=True, reason="correct")


def _proper_fraction(rng: random.Random, max_denominator: int = 12) -> tuple[int, int]:
    denominator = rng.randint(2, max_denominator)
    return rng.randint(1, denominator - 1), denominator


def _make_question(kind: str, rng: random.Random) -> tuple[str, Fraction, bool]:
    """Return (text, expected value, require_lowest_terms) for one question."""
    if kind == "simplify":
        while True:
            numerator, denominator = _proper_fraction(rng, 9)
            factor = rng.randint(2, 5)
            if Fraction(numerator, denominator).denominator == denominator:
                break  # start from a fraction already in lowest terms
        return (
            f"Simplify {numerator * factor}/{denominator * factor}",
            Fraction(numerator, denominator),
            True,
        )

    if kind == "same_denominator":
        denominator = rng.randint(3, 12)
        a, b = rng.randint(1, denominator - 1), rng.randint(1, denominator - 1)
        if rng.random() < 0.5 or a <= b:
            return f"{a}/{denominator} + {b}/{denominator}", Fraction(a + b, denominator), False
        return f"{a}/{denominator} - {b}/{denominator}", Fraction(a - b, denominator), False

    if kind == "different_denominators":
        while True:
            (a, b), (c, d) = _proper_fraction(rng, 10), _proper_fraction(rng, 10)
            if b != d:
                break
        x, y = Fraction(a, b), Fraction(c, d)
        if rng.random() < 0.5 or x <= y:
            return f"{a}/{b} + {c}/{d}", x + y, False
        return f"{a}/{b} - {c}/{d}", x - y, False

    if kind == "multiplication":
        (a, b), (c, d) = _proper_fraction(rng, 9), _proper_fraction(rng, 9)
        return f"{a}/{b} * {c}/{d}", Fraction(a, b) * Fraction(c, d), False

    if kind == "division":
        (a, b), (c, d) = _proper_fraction(rng, 9), _proper_fraction(rng, 9)
        return f"{a}/{b} / {c}/{d}", Fraction(a, b) / Fraction(c, d), False

    raise ValueError(f"Unknown quiz kind: {kind!r}")


def generate_quiz(kind: str, size: int, rng: random.Random, id_prefix: str) -> list[Question]:
    """Create `size` distinct questions of the given kind."""
    questions: list[Question] = []
    seen: set[str] = set()
    while len(questions) < size:
        text, expected, lowest = _make_question(kind, rng)
        if text in seen:
            continue
        seen.add(text)
        questions.append(
            Question(
                id=f"{id_prefix}-{len(questions) + 1}",
                text=text,
                expected=expected,
                require_lowest_terms=lowest,
            )
        )
    return questions
