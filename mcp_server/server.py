"""Clara's private MCP server.

The server exposes capabilities; it is not the agent. It knows nothing
about OpenAI or the conversation, and any MCP client (MCP Inspector,
Claude Desktop, tests, Clara's own agent) can use it.

With STDIO each client starts its own server process, so the in-memory
`LearningSession` below is one student's session. Persistence comes later.

Run over STDIO:  uv run python -m mcp_server.server

With STDIO, stdout carries the JSON-RPC protocol. Never print() here;
diagnostics must go to stderr (the SDK's logging already does).
"""

import json
import logging
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from mcp_server.learning.session import LearningSession
from mcp_server.learning.state import LearningFlowError, LearningState
from mcp_server.tools.fractions import FractionInputError, calculate

MAX_PROMPT_ARGUMENT_CHARS = 100

logger = logging.getLogger(__name__)

FRACTIONS_GUIDE = """\
# Fractions: key rules

- A fraction a/b has numerator a and denominator b. The denominator is never 0.
- Simplify by dividing numerator and denominator by their greatest common divisor: 6/8 = 3/4.
- Add or subtract: rewrite with a common denominator first: 1/2 + 1/4 = 2/4 + 1/4 = 3/4.
- Multiply: numerator times numerator, denominator times denominator: 2/3 * 3/4 = 6/12 = 1/2.
- Divide: multiply by the reciprocal: 1/2 / 1/4 = 1/2 * 4/1 = 2.
- Common mistake: adding numerators and denominators separately (1/2 + 1/4 is not 2/6).
"""


def _flow(action, *args: Any) -> dict[str, Any]:
    """Run a session action; report flow errors to the client as tool errors."""
    try:
        return action(*args)
    except LearningFlowError as exc:
        raise ToolError(str(exc)) from None


def create_server(session: LearningSession | None = None) -> MCPServer:
    """Build the server. Tests pass their own session to stay isolated."""
    session = session or LearningSession()
    server = MCPServer(
        name="clara",
        instructions=(
            "Tools and learning material for Clara, a personal AI tutor. "
            "The learning tools enforce the order onboarding -> plan -> teaching -> "
            "quiz -> assessment, and grade quiz answers in code."
        ),
    )

    # --- Calculator ---------------------------------------------------------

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

    # --- Learning flow -------------------------------------------------------

    @server.tool()
    def save_student_profile(
        grade: Annotated[int, Field(description="School grade, 6-9.")],
        goal: Annotated[str, Field(description="The student's own learning goal, briefly.")],
    ) -> dict[str, Any]:
        """Save the student's grade and goal (no names or other personal data).

        Allowed during ONBOARDING. Returns the study plan and moves to STUDY_PLANNING.
        """
        return _flow(session.save_profile, grade, goal)

    @server.tool()
    def get_study_plan() -> dict[str, Any]:
        """Return the fractions study plan: sections, objectives and mastery criteria."""
        return session.study_plan()

    @server.tool()
    def start_studying() -> dict[str, Any]:
        """Confirm the plan and start teaching section 1 (STUDY_PLANNING -> TEACHING)."""
        return _flow(session.start_studying)

    @server.tool()
    def start_quiz() -> dict[str, Any]:
        """Start a quiz for the current section (TEACHING or RETEACHING -> QUIZZING).

        The questions are not returned here. The current question is available
        from get_learning_progress, and each submit_answer returns the next one.
        """
        return _flow(session.start_quiz)

    @server.tool()
    def submit_answer(
        answer: Annotated[
            str, Field(description="The student's answer exactly as they wrote it.")
        ],
    ) -> dict[str, Any]:
        """Grade the student's answer to the current quiz question and return the next one.

        Only submit what the student actually answered; never answer on their behalf.
        An unreadable answer is not recorded, so the student can try again.
        """
        return _flow(session.submit_answer, answer)

    @server.tool()
    def finish_quiz() -> dict[str, Any]:
        """Finish the quiz when all questions are answered (QUIZZING -> ASSESSMENT).

        Returns the score, whether mastery was reached, and the expected answers.
        """
        return _flow(session.finish_quiz)

    @server.tool()
    def continue_after_assessment() -> dict[str, Any]:
        """Move on after an assessment. The server decides based on the quiz result:
        next section or COMPLETED if mastered, otherwise RETEACHING of the same section.
        """
        return _flow(session.continue_after_assessment)

    @server.tool()
    def get_learning_progress() -> dict[str, Any]:
        """Return the current state, section, quiz results and knowledge gaps."""
        return session.progress()

    # --- Resources ---------------------------------------------------------------

    @server.resource(
        "clara://guides/fractions",
        name="fractions_guide",
        description="Short reference of fraction rules and a common mistake.",
        mime_type="text/markdown",
    )
    def fractions_guide() -> str:
        return FRACTIONS_GUIDE

    @server.resource(
        "clara://study/current-plan",
        name="current_plan",
        description="The study plan with mastery status per section.",
        mime_type="application/json",
    )
    def current_plan() -> str:
        return json.dumps(session.study_plan())

    @server.resource(
        "clara://study/current-section",
        name="current_section",
        description="The learning state and the section currently being studied.",
        mime_type="application/json",
    )
    def current_section() -> str:
        not_started = session.state in (LearningState.ONBOARDING, LearningState.STUDY_PLANNING)
        section = None if not_started else session.current_section_info()
        return json.dumps({"state": session.state, "section": section})

    # --- Prompts -----------------------------------------------------------------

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

    return server


# The server used when started as a process (one learning session per process).
server = create_server()


def main() -> None:
    logger.info("Starting Clara MCP server over STDIO")
    server.run("stdio")


if __name__ == "__main__":
    main()
