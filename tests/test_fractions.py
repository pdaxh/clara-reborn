import pytest

from mcp_server.tools.fractions import FractionInputError, calculate


@pytest.mark.parametrize(
    "left, operator, right, expected, decimal",
    [
        ("1/2", "+", "1/4", "3/4", "0.75"),
        ("2/3", "+", "3/4", "17/12", "1.41667"),
        ("1", "-", "3/2", "-1/2", "-0.5"),
        ("2/3", "*", "3/4", "1/2", "0.5"),
        ("1/2", "/", "1/4", "2", "2"),
        ("0.5", "+", "1/4", "3/4", "0.75"),
        (" 4/8 ", "+", "0", "1/2", "0.5"),
    ],
)
def test_calculations(left, operator, right, expected, decimal):
    result = calculate(left, operator, right)

    assert result["result"] == expected
    assert result["decimal"] == decimal


@pytest.mark.parametrize(
    "left, operator, right, message",
    [
        ("abc", "+", "1", "must be a number"),
        ("1/0", "+", "1", "zero denominator"),
        ("1", "/", "0", "Division by zero"),
        ("1", "%", "1", "Unsupported operator"),
        ("1e999999", "+", "1", "must be a number"),
        ("1" * 13, "+", "1", "must be a number"),
    ],
)
def test_invalid_input_raises(left, operator, right, message):
    with pytest.raises(FractionInputError, match=message):
        calculate(left, operator, right)
