"""Exact fraction arithmetic: pure business logic.

This module knows nothing about MCP or OpenAI. The MCP server (and, until
Phase 4, the agent's local tool) wrap it.
"""

import re
from fractions import Fraction
from typing import Any

OPERATORS = ("+", "-", "*", "/")

# Integers, fractions ("3/4") or decimals ("0.5"), optionally negative.
# Digit counts are capped so huge numbers cannot be used to exhaust resources.
_NUMBER_PATTERN = re.compile(r"-?\d{1,12}(?:/\d{1,12}|\.\d{1,12})?")


class FractionInputError(ValueError):
    """Raised for invalid input. The message is safe to show to a model or user."""


def parse_number(name: str, value: str) -> Fraction:
    text = value.strip()
    if not _NUMBER_PATTERN.fullmatch(text):
        raise FractionInputError(
            f"{name} must be a number like '3', '1/2' or '0.5', got {value!r}."
        )
    try:
        return Fraction(text)
    except ZeroDivisionError:
        raise FractionInputError(f"{name} has a zero denominator.") from None


def calculate(left: str, operator: str, right: str) -> dict[str, Any]:
    """Compute `left <operator> right` exactly and return result and decimal value."""
    a = parse_number("left", left)
    b = parse_number("right", right)

    if operator == "+":
        result = a + b
    elif operator == "-":
        result = a - b
    elif operator == "*":
        result = a * b
    elif operator == "/":
        if b == 0:
            raise FractionInputError("Division by zero is not allowed.")
        result = a / b
    else:
        raise FractionInputError(f"Unsupported operator: {operator!r}.")

    return {
        "expression": f"{left.strip()} {operator} {right.strip()}",
        "result": str(result),
        "decimal": format(float(result), ".6g"),
    }
