"""Clara's private MCP server.

The server exposes capabilities; it is not the agent. It knows nothing
about OpenAI or the conversation, and any MCP client (MCP Inspector,
Claude Desktop, tests, later Clara's own agent) can use it.

Run over STDIO:  uv run python -m mcp_server.server

With STDIO, stdout carries the JSON-RPC protocol. Never print() here;
diagnostics must go to stderr (the SDK's logging already does).
"""

import logging
from typing import Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from mcp_server.tools.fractions import FractionInputError, calculate

MAX_PROMPT_ARGUMENT_CHARS = 100

logger = logging.getLogger(__name__)

server = MCPServer(
    name="clara",
    instructions="Tools and learning material for Clara, a personal AI tutor.",
)


@server.tool()
def fraction_calculator(
    left: str, operator: Literal["+", "-", "*", "/"], right: str
) -> dict[str, str]:
    """Exactly compute one arithmetic operation on two numbers.

    Numbers may be integers, fractions like '3/4' or decimals like '0.5'.
    Returns the simplified fraction and a decimal value.
    Use it to verify calculations.
    """
    try:
        return calculate(left, operator, right)
    except FractionInputError as exc:
        # ToolError is reported to the client as a tool result with is_error=True.
        raise ToolError(str(exc)) from None


FRACTIONS_GUIDE = """\
# Fractions: key rules

- A fraction a/b has numerator a and denominator b. The denominator is never 0.
- Simplify by dividing numerator and denominator by their greatest common divisor: 6/8 = 3/4.
- Add or subtract: rewrite with a common denominator first: 1/2 + 1/4 = 2/4 + 1/4 = 3/4.
- Multiply: numerator times numerator, denominator times denominator: 2/3 * 3/4 = 6/12 = 1/2.
- Divide: multiply by the reciprocal: 1/2 / 1/4 = 1/2 * 4/1 = 2.
- Common mistake: adding numerators and denominators separately (1/2 + 1/4 is not 2/6).
"""


@server.resource(
    "clara://guides/fractions",
    name="fractions_guide",
    description="Short reference of fraction rules and a common mistake.",
    mime_type="text/markdown",
)
def fractions_guide() -> str:
    return FRACTIONS_GUIDE


@server.prompt()
def teach_concept(concept: str, grade: str) -> str:
    """Instructions for explaining one concept at a given grade level."""
    for name, value in (("concept", concept), ("grade", grade)):
        if not value.strip() or len(value) > MAX_PROMPT_ARGUMENT_CHARS:
            raise ValueError(f"{name} must be 1-{MAX_PROMPT_ARGUMENT_CHARS} characters.")

    return (
        f"Explain the concept '{concept.strip()}' to a student in grade {grade.strip()}.\n"
        "- Start by asking what the student already knows about it.\n"
        "- Explain one idea at a time with a concrete, age-appropriate example.\n"
        "- End with one short question that checks understanding; do not give the answer."
    )


def main() -> None:
    logger.info("Starting Clara MCP server over STDIO")
    server.run("stdio")


if __name__ == "__main__":
    main()
