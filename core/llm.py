"""Direct communication with the OpenAI Responses API.

This module only knows how to send instructions plus a list of messages to
the model and return the reply text. It does not manage conversation
history, tools or learning state; those belong to other modules.
"""

from typing import Any

from openai import OpenAI, OpenAIError

from core.config import Settings

# A message as sent to the Responses API: {"role": "user" | "assistant", "content": str}
Message = dict[str, str]


class LLMError(Exception):
    """Raised when the model request fails or returns no usable text."""


def create_client(settings: Settings) -> OpenAI:
    """Create an OpenAI client with explicit timeout and retry limits."""
    return OpenAI(
        api_key=settings.openai_api_key,
        timeout=settings.timeout_seconds,
        max_retries=settings.max_retries,
    )


def generate_reply(
    client: Any,
    model: str,
    instructions: str,
    messages: list[Message],
) -> str:
    """Send one request to the model and return the reply text.

    `client` is typed as Any so tests can pass a fake object that only
    implements `responses.create`.
    """
    if not messages:
        raise ValueError("messages must contain at least one message.")

    try:
        response = client.responses.create(
            model=model,
            instructions=instructions,
            input=messages,
            # We keep conversation history locally, so OpenAI does not need
            # to store the response for later retrieval.
            store=False,
        )
    except OpenAIError as exc:
        # Only the exception type is exposed; details may contain request data.
        raise LLMError(f"Model request failed ({type(exc).__name__}).") from exc

    text = response.output_text.strip()
    if not text:
        raise LLMError("Model returned an empty reply.")
    return text
