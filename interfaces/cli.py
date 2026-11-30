"""Terminal interface for Clara.

`run_chat` is the conversation loop. It only depends on an async
`reply_fn` and an async `input_fn`, so it can be tested with fakes and does
not know about OpenAI or MCP.

`main` wires everything together: configuration, instructions, the OpenAI
client, the MCP server (started as a subprocess for the whole session) and
the agent loop.
"""

import asyncio
import json
import sys
import threading
from collections.abc import Awaitable, Callable
from pathlib import Path

from core.agent_loop import AgentLoopError, ToolCallRecord, TurnResult, run_turn
from core.config import ConfigError, Settings, load_settings
from core.instructions import InstructionsError, load_instructions
from core.llm import LLMError, Message, create_client
from core.quiz_flow import APP_CONTROLLED_TOOLS, QuizFlow
from mcp_client.client import clara_server_parameters, connect_toolbox

EXIT_COMMANDS = {"exit", "quit", "avsluta"}
MAX_INPUT_CHARS = 4000
# Only the most recent messages are sent to the model, to bound request size and cost.
MAX_HISTORY_MESSAGES = 20
# The MCP server's stderr (its logs) goes here instead of into the chat.
MCP_SERVER_LOG = Path(__file__).resolve().parent.parent / "logs" / "mcp_server.log"
STATUS_RESOURCE = "clara://study/current-section"

TEXTS = {
    "sv": {
        "greeting": "Hej! Jag är Clara, din studiehandledare. Vad vill du lära dig idag?\n"
        "(Skriv 'avsluta' för att sluta.)",
        "prompt": "\nDu: ",
        "goodbye": "Hej då! Lycka till med studierna.",
        "too_long": f"Meddelandet är för långt (max {MAX_INPUT_CHARS} tecken).",
        "error": "Kunde inte få svar från modellen. Försök igen.",
        "turn_limit": "Sessionens gräns på {limit} svar från Clara är nådd. "
        "Starta programmet igen för att fortsätta (framstegen sparas inte).",
    },
    "en": {
        "greeting": "Hi! I'm Clara, your study tutor. What would you like to learn today?\n"
        "(Type 'exit' to quit.)",
        "prompt": "\nYou: ",
        "goodbye": "Goodbye! Good luck with your studies.",
        "too_long": f"The message is too long (max {MAX_INPUT_CHARS} characters).",
        "error": "Could not get a reply from the model. Please try again.",
        "turn_limit": "The session limit of {limit} replies from Clara has been reached. "
        "Start the program again to continue (progress is not saved).",
    },
}

ReplyFn = Callable[[list[Message]], Awaitable[TurnResult]]
InputFn = Callable[[str], Awaitable[str]]
StatusFn = Callable[[], Awaitable[str | None]]


async def read_line(prompt: str) -> str:
    """Read a line from the terminal without blocking the event loop.

    `input()` blocks, so it runs in a daemon thread. A daemon thread does not
    keep the program alive if the user presses Ctrl+C while it is waiting.
    """
    loop = asyncio.get_running_loop()
    future: asyncio.Future[str] = loop.create_future()

    def deliver(setter, value):
        if not future.done():
            setter(value)

    def worker():
        try:
            line = input(prompt)
        except BaseException as exc:  # EOFError (Ctrl+D) or KeyboardInterrupt
            callback, value = future.set_exception, exc
        else:
            callback, value = future.set_result, line
        try:
            loop.call_soon_threadsafe(deliver, callback, value)
        except RuntimeError:
            pass  # The event loop has already closed.

    threading.Thread(target=worker, daemon=True).start()
    return await future


def describe_status(resource_text: str | None) -> str | None:
    """Format the learning state resource as one status line, e.g. [TEACHING · 2/5 ...]."""
    if not resource_text:
        return None
    try:
        status = json.loads(resource_text)
        state = status["state"]
        section = status.get("section")
    except (json.JSONDecodeError, KeyError, TypeError):
        return None
    if not section:
        return f"[{state}]"
    return f"[{state} · {section['number']}/{section['of']} {section['title']}]"


MAX_TOOL_LINE_PART = 80


def _summarize_output(output: object) -> str:
    """Pick the most informative field of a tool result for display."""
    if not isinstance(output, dict):
        return str(output)
    for key in ("error", "result"):
        if key in output:
            return str(output[key])
    if "correct" in output:
        return f"correct={output['correct']}"
    if "recorded" in output:
        return f"recorded={output['recorded']}"
    if "state" in output:
        return str(output["state"])
    return "ok"


def describe_tool_call(record: ToolCallRecord) -> str:
    """Format a tool call as one short line, so the mechanism is visible."""
    try:
        args = json.loads(record.arguments)
        shown_args = " ".join(str(value) for value in args.values())
    except (json.JSONDecodeError, AttributeError):
        shown_args = record.arguments
    try:
        shown_output = _summarize_output(json.loads(record.output))
    except json.JSONDecodeError:
        shown_output = record.output
    shown_args = shown_args[:MAX_TOOL_LINE_PART]
    shown_output = shown_output[:MAX_TOOL_LINE_PART]
    return f"[tool: {record.name} {shown_args} -> {shown_output}]".replace("  ", " ")


async def run_chat(
    reply_fn: ReplyFn,
    language: str = "sv",
    input_fn: InputFn = read_line,
    output_fn: Callable[[str], None] = print,
    status_fn: StatusFn | None = None,
    quiz: QuizFlow | None = None,
    max_model_turns: int | None = None,
) -> list[Message]:
    """Run the conversation loop until the user exits. Returns the history.

    While a quiz is active, answers go to `quiz` (graded in code) instead of
    the model. When the quiz finishes, the server's result is added to the
    history as a developer message and the model gives feedback.

    `max_model_turns` bounds the number of model turns (the cost) per session;
    quiz answers graded in code do not count.
    """
    texts = TEXTS[language]
    history: list[Message] = []
    model_turns = 0
    output_fn(texts["greeting"])

    while True:
        try:
            user_text = (await input_fn(texts["prompt"])).strip()
        except (EOFError, KeyboardInterrupt):
            output_fn("\n" + texts["goodbye"])
            return history

        if not user_text:
            continue
        if user_text.lower() in EXIT_COMMANDS:
            output_fn(texts["goodbye"])
            return history
        if len(user_text) > MAX_INPUT_CHARS:
            output_fn(texts["too_long"])
            continue

        if quiz is not None and await quiz.is_active():
            step = await quiz.answer(user_text)
            for line in step.lines:
                output_fn(line)
            if step.model_note is None:
                continue  # Next question already shown; no model call during the quiz.
            # Quiz finished: let the model give feedback based on the server's result.
            history.append({"role": "developer", "content": step.model_note})
        else:
            history.append({"role": "user", "content": user_text})

        if max_model_turns is not None and model_turns >= max_model_turns:
            if history[-1]["role"] == "user":
                history.pop()  # it will not be answered
            output_fn(texts["turn_limit"].format(limit=max_model_turns))
            return history
        model_turns += 1
        try:
            result = await reply_fn(history[-MAX_HISTORY_MESSAGES:])
        except (LLMError, AgentLoopError):
            # Drop an unanswered user message so history stays user/assistant pairs.
            # A quiz result note is kept so the model still gets it next time.
            if history[-1]["role"] == "user":
                history.pop()
            output_fn(texts["error"])
            continue

        for record in result.tool_calls:
            output_fn(describe_tool_call(record))
        # Only the final text is kept; tool call items live within the turn.
        history.append({"role": "assistant", "content": result.reply})
        output_fn(f"\nClara: {result.reply}")
        if status_fn is not None:
            status = await status_fn()
            if status:
                output_fn(status)
        if quiz is not None:
            # The model started a quiz: the application shows the first question.
            question = await quiz.current_question_line()
            if question:
                output_fn(question)


async def run_session(settings: Settings, instructions: str) -> None:
    """Start the MCP server, run the chat, and stop the server afterwards."""
    client = create_client(settings)
    MCP_SERVER_LOG.parent.mkdir(exist_ok=True)

    with MCP_SERVER_LOG.open("a", encoding="utf-8") as server_log:
        async with connect_toolbox(
            clara_server_parameters(),
            settings.mcp_timeout_seconds,
            errlog=server_log,
            hidden_tools=APP_CONTROLLED_TOOLS,
        ) as toolbox:

            async def reply_fn(messages: list[Message]) -> TurnResult:
                return await run_turn(
                    client,
                    settings.openai_model,
                    instructions,
                    messages,
                    toolbox,
                    settings.max_tool_iterations,
                )

            async def status_fn() -> str | None:
                return describe_status(await toolbox.read_resource_text(STATUS_RESOURCE))

            quiz = QuizFlow(toolbox, settings.language)
            await run_chat(
                reply_fn,
                language=settings.language,
                status_fn=status_fn,
                quiz=quiz,
                max_model_turns=settings.max_session_turns,
            )


def main() -> int:
    """Entry point: load configuration, then start the session. Returns an exit code."""
    try:
        settings = load_settings()
        instructions = load_instructions(settings.language)
    except (ConfigError, InstructionsError) as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 1

    try:
        asyncio.run(run_session(settings, instructions))
    except KeyboardInterrupt:
        # Ctrl+C cancels the session; the MCP server is stopped on the way out.
        print("\n" + TEXTS[settings.language]["goodbye"])
    except Exception as exc:
        # Most likely the MCP server could not be started or stopped responding.
        print(
            f"Session error ({type(exc).__name__}). See {MCP_SERVER_LOG} for server logs.",
            file=sys.stderr,
        )
        return 1
    return 0
