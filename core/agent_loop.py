"""The agent loop: one conversation turn, including any tool calls.

For each turn:
1. Send the conversation (plus tool definitions) to the model.
2. If the model replies with text only, that is the final answer.
3. If the model requests tool calls, run them through the tool executor and
   send back the original `function_call` items plus a
   `function_call_output` for each, matched by `call_id`. Then go to step 1.

Because requests use `store=False`, OpenAI does not remember earlier
responses. We must therefore resend the model's own function calls
together with our outputs on every follow-up request.

The loop does not know where tools come from. In Clara the executor is an
MCP toolbox; in tests it is a fake. The loop is bounded by
`max_iterations` model requests per turn.
"""

from dataclasses import dataclass, field
from typing import Any, Protocol

from core.llm import InputItem, LLMError, Message, create_response


class ToolExecutor(Protocol):
    """What the agent loop needs from a tool provider."""

    openai_tools: list[dict[str, Any]]

    async def execute(self, name: str, arguments_json: str) -> str:
        """Run a tool and return its output as a string. Must not raise."""
        ...


class AgentLoopError(Exception):
    """Raised when the loop stops without producing a final answer."""


@dataclass(frozen=True)
class ToolCallRecord:
    name: str
    arguments: str
    output: str


@dataclass(frozen=True)
class TurnResult:
    reply: str
    tool_calls: list[ToolCallRecord] = field(default_factory=list)


async def run_turn(
    client: Any,
    model: str,
    instructions: str,
    messages: list[Message],
    tools: ToolExecutor,
    max_iterations: int,
) -> TurnResult:
    """Run one turn and return the final reply and the tool calls made."""
    # Copy so the caller's history is not modified with tool items.
    items: list[InputItem] = list(messages)
    records: list[ToolCallRecord] = []

    for _ in range(max_iterations):
        response = await create_response(client, model, instructions, items, tools.openai_tools)
        function_calls = [item for item in response.output if item.type == "function_call"]

        if not function_calls:
            text = response.output_text.strip()
            if not text:
                raise LLMError("Model returned an empty reply.")
            return TurnResult(reply=text, tool_calls=records)

        # First echo the model's calls, then add one output per call_id.
        for call in function_calls:
            items.append(
                {
                    "type": "function_call",
                    "call_id": call.call_id,
                    "name": call.name,
                    "arguments": call.arguments,
                }
            )
        for call in function_calls:
            output = await tools.execute(call.name, call.arguments)
            items.append({"type": "function_call_output", "call_id": call.call_id, "output": output})
            records.append(ToolCallRecord(name=call.name, arguments=call.arguments, output=output))

    raise AgentLoopError(f"No final answer after {max_iterations} model requests.")
