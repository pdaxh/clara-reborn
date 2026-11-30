"""Direct communication with the OpenAI Responses API.

This module only knows how to send one request and return the raw response.
Interpreting the response (text or tool calls) is the agent loop's job.
"""

from typing import Any

from openai import AsyncOpenAI, OpenAIError

from core.config import Settings

# A message as sent to the Responses API:
# {"role": "user" | "assistant" | "developer", "content": str}
Message = dict[str, str]
# Anything that can go in `input`: messages, function calls and function call outputs.
InputItem = dict[str, Any]


class LLMError(Exception):
    """Raised when the model request fails or returns no usable text."""


def create_client(settings: Settings) -> AsyncOpenAI:
    """Create an async OpenAI client with explicit timeout and retry limits."""
    return AsyncOpenAI(
        api_key=settings.openai_api_key,
        timeout=settings.timeout_seconds,
        max_retries=settings.max_retries,
    )


async def create_response(
    client: Any,
    model: str,
    instructions: str,
    input_items: list[InputItem],
    tools: list[dict[str, Any]] | None = None,
) -> Any:
    """Send one request to the model and return the SDK response object.

    `client` is typed as Any so tests can pass a fake object that only
    implements an async `responses.create`.
    """
    if not input_items:
        raise ValueError("input_items must contain at least one item.")

    request: dict[str, Any] = {
        "model": model,
        "instructions": instructions,
        "input": input_items,
        # We keep conversation history locally, so OpenAI does not need
        # to store the response for later retrieval.
        "store": False,
    }
    if tools:
        request["tools"] = tools

    try:
        return await client.responses.create(**request)
    except OpenAIError as exc:
        # Only the exception type is exposed; details may contain request data.
        raise LLMError(f"Model request failed ({type(exc).__name__}).") from exc
