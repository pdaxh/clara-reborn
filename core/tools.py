"""Local tools that the model can ask Clara to run.

Each tool has two parts:
- a JSON Schema definition, sent to the model so it knows the tool exists
- a Python function that does the actual work

The model only *requests* a tool call. Our code decides whether to run it,
and the arguments are treated as untrusted input and validated here.
Results and errors are returned as JSON strings, which is what the model
receives back.
"""

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from fractions import Fraction
from typing import Any

MAX_ARGUMENTS_CHARS = 1000

# Integers, fractions ("3/4") or decimals ("0.5"), optionally negative.
# Digit counts are capped so huge numbers cannot be used to exhaust resources.
_NUMBER_PATTERN = re.compile(r"-?\d{1,12}(?:/\d{1,12}|\.\d{1,12})?")


class ToolError(Exception):
    """Raised for invalid tool input. The message is sent back to the model."""


@dataclass(frozen=True)
class Tool:
    definition: dict[str, Any]
    function: Callable[..., dict[str, Any]]


def _parse_number(name: str, value: str) -> Fraction:
    text = value.strip()
    if not _NUMBER_PATTERN.fullmatch(text):
        raise ToolError(f"{name} must be a number like '3', '1/2' or '0.5', got {value!r}.")
    try:
        return Fraction(text)
    except ZeroDivisionError:
        raise ToolError(f"{name} has a zero denominator.") from None


def fraction_calculator(left: str, operator: str, right: str) -> dict[str, Any]:
    """Compute `left <operator> right` exactly using fractions."""
    a = _parse_number("left", left)
    b = _parse_number("right", right)

    if operator == "+":
        result = a + b
    elif operator == "-":
        result = a - b
    elif operator == "*":
        result = a * b
    elif operator == "/":
        if b == 0:
            raise ToolError("Division by zero is not allowed.")
        result = a / b
    else:
        raise ToolError(f"Unsupported operator: {operator!r}.")

    return {
        "expression": f"{left.strip()} {operator} {right.strip()}",
        "result": str(result),
        "decimal": format(float(result), ".6g"),
    }


FRACTION_CALCULATOR = Tool(
    definition={
        "type": "function",
        "name": "fraction_calculator",
        "description": (
            "Exactly compute one arithmetic operation on two numbers, which may be "
            "integers, fractions like '3/4' or decimals like '0.5'. Returns the "
            "simplified fraction and a decimal value. Use it to verify calculations."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "left": {"type": "string", "description": "First number, e.g. '1/2'."},
                "operator": {"type": "string", "enum": ["+", "-", "*", "/"]},
                "right": {"type": "string", "description": "Second number, e.g. '1/4'."},
            },
            "required": ["left", "operator", "right"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    function=fraction_calculator,
)

TOOLS: dict[str, Tool] = {
    FRACTION_CALCULATOR.definition["name"]: FRACTION_CALCULATOR,
}


def tool_definitions() -> list[dict[str, Any]]:
    """Definitions to send to the model in the `tools` request parameter."""
    return [tool.definition for tool in TOOLS.values()]


def execute_tool(name: str, arguments_json: str) -> str:
    """Validate and run a tool requested by the model. Always returns a JSON string."""
    try:
        tool = TOOLS.get(name)
        if tool is None:
            raise ToolError(f"Unknown tool: {name!r}.")
        arguments = _parse_arguments(tool, arguments_json)
        result = tool.function(**arguments)
    except ToolError as exc:
        return json.dumps({"error": str(exc)})
    return json.dumps(result)


def _parse_arguments(tool: Tool, arguments_json: str) -> dict[str, Any]:
    """Check the arguments against the tool's schema (a small subset of JSON Schema)."""
    if len(arguments_json) > MAX_ARGUMENTS_CHARS:
        raise ToolError("Arguments are too long.")
    try:
        arguments = json.loads(arguments_json)
    except json.JSONDecodeError:
        raise ToolError("Arguments are not valid JSON.") from None
    if not isinstance(arguments, dict):
        raise ToolError("Arguments must be a JSON object.")

    schema = tool.definition["parameters"]
    properties = schema["properties"]

    missing = set(schema["required"]) - arguments.keys()
    if missing:
        raise ToolError(f"Missing arguments: {sorted(missing)}.")
    unexpected = arguments.keys() - properties.keys()
    if unexpected:
        raise ToolError(f"Unexpected arguments: {sorted(unexpected)}.")

    for key, value in arguments.items():
        rules = properties[key]
        if rules.get("type") == "string" and not isinstance(value, str):
            raise ToolError(f"{key} must be a string.")
        if "enum" in rules and value not in rules["enum"]:
            raise ToolError(f"{key} must be one of {rules['enum']}.")

    return arguments
