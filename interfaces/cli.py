"""Terminal interface for Clara.

`run_chat` is the conversation loop. It only depends on a `reply_fn`
callable, so it can be tested with fakes and does not know about OpenAI.
`main` wires configuration, instructions, the OpenAI client and the agent
loop together.
"""

import json
import sys
from collections.abc import Callable

from core.agent_loop import AgentLoopError, ToolCallRecord, TurnResult, run_turn
from core.config import ConfigError, load_settings
from core.instructions import InstructionsError, load_instructions
from core.llm import LLMError, Message, create_client

EXIT_COMMANDS = {"exit", "quit", "avsluta"}
MAX_INPUT_CHARS = 4000
# Only the most recent messages are sent to the model, to bound request size and cost.
MAX_HISTORY_MESSAGES = 20

TEXTS = {
    "sv": {
        "greeting": "Hej! Jag är Clara, din studiehandledare. Vad vill du lära dig idag?\n"
        "(Skriv 'avsluta' för att sluta.)",
        "goodbye": "Hej då! Lycka till med studierna.",
        "too_long": f"Meddelandet är för långt (max {MAX_INPUT_CHARS} tecken).",
        "error": "Kunde inte få svar från modellen. Försök igen.",
    },
    "en": {
        "greeting": "Hi! I'm Clara, your study tutor. What would you like to learn today?\n"
        "(Type 'exit' to quit.)",
        "goodbye": "Goodbye! Good luck with your studies.",
        "too_long": f"The message is too long (max {MAX_INPUT_CHARS} characters).",
        "error": "Could not get a reply from the model. Please try again.",
    },
}

ReplyFn = Callable[[list[Message]], TurnResult]


def describe_tool_call(record: ToolCallRecord) -> str:
    """Format a tool call as one readable line, so the mechanism is visible."""
    try:
        args = json.loads(record.arguments)
        shown_args = " ".join(str(value) for value in args.values())
    except (json.JSONDecodeError, AttributeError):
        shown_args = record.arguments
    try:
        output = json.loads(record.output)
        shown_output = output.get("result") or output.get("error") or record.output
    except (json.JSONDecodeError, AttributeError):
        shown_output = record.output
    return f"[tool: {record.name} {shown_args} -> {shown_output}]"


def run_chat(
    reply_fn: ReplyFn,
    language: str = "sv",
    input_fn: Callable[[str], str] = input,
    output_fn: Callable[[str], None] = print,
) -> list[Message]:
    """Run the conversation loop until the user exits. Returns the history."""
    texts = TEXTS[language]
    history: list[Message] = []
    output_fn(texts["greeting"])

    while True:
        try:
            user_text = input_fn("\nDu: " if language == "sv" else "\nYou: ").strip()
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

        history.append({"role": "user", "content": user_text})
        try:
            result = reply_fn(history[-MAX_HISTORY_MESSAGES:])
        except (LLMError, AgentLoopError):
            # Drop the unanswered message so history stays user/assistant pairs.
            history.pop()
            output_fn(texts["error"])
            continue

        for record in result.tool_calls:
            output_fn(describe_tool_call(record))
        # Only the final text is kept; tool call items live within the turn.
        history.append({"role": "assistant", "content": result.reply})
        output_fn(f"\nClara: {result.reply}")


def main() -> int:
    """Entry point: load configuration, then start the chat. Returns an exit code."""
    try:
        settings = load_settings()
        instructions = load_instructions(settings.language)
    except (ConfigError, InstructionsError) as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 1

    client = create_client(settings)

    def reply_fn(messages: list[Message]) -> TurnResult:
        return run_turn(
            client,
            settings.openai_model,
            instructions,
            messages,
            settings.max_tool_iterations,
        )

    run_chat(reply_fn, language=settings.language)
    return 0
