import json

import pytest

from core.tools import TOOLS, execute_tool, tool_definitions


def run(arguments, name="fraction_calculator"):
    raw = arguments if isinstance(arguments, str) else json.dumps(arguments)
    return json.loads(execute_tool(name, raw))


def args(left, operator, right):
    return {"left": left, "operator": operator, "right": right}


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
    result = run(args(left, operator, right))

    assert result["result"] == expected
    assert result["decimal"] == decimal


@pytest.mark.parametrize(
    "arguments, message",
    [
        ("not json", "not valid JSON"),
        ("[1, 2]", "JSON object"),
        ("x" * 2000, "too long"),
        ({"left": "1/2", "operator": "+"}, "Missing"),
        ({**args("1", "+", "1"), "extra": "x"}, "Unexpected"),
        (args(1, "+", "1"), "must be a string"),
        (args("1", "%", "1"), "must be one of"),
        (args("abc", "+", "1"), "must be a number"),
        (args("1/0", "+", "1"), "zero denominator"),
        (args("1", "/", "0"), "Division by zero"),
        (args("1e999999", "+", "1"), "must be a number"),
        (args("1" * 13, "+", "1"), "must be a number"),
    ],
)
def test_invalid_input_returns_error(arguments, message):
    result = run(arguments)

    assert set(result) == {"error"}
    assert message in result["error"]


def test_unknown_tool_returns_error():
    result = run(args("1", "+", "1"), name="delete_everything")

    assert "Unknown tool" in result["error"]


def test_definitions_match_registry_and_strict_mode_rules():
    definitions = tool_definitions()

    assert [d["name"] for d in definitions] == list(TOOLS)
    for definition in definitions:
        params = definition["parameters"]
        # OpenAI strict mode requires every property to be required
        # and no additional properties to be allowed.
        assert definition["strict"] is True
        assert set(params["required"]) == set(params["properties"])
        assert params["additionalProperties"] is False
