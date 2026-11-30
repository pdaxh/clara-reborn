from types import SimpleNamespace

import pytest
from openai import OpenAIError

from core.config import Settings
from core.llm import LLMError, create_client, create_response

pytestmark = pytest.mark.anyio


class FakeResponses:
    """Stands in for `client.responses`; records the request instead of calling OpenAI."""

    def __init__(self, error=None):
        self.error = error
        self.calls = []

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        return SimpleNamespace(output=[], output_text="Hej!")


def make_client(**kwargs):
    return SimpleNamespace(responses=FakeResponses(**kwargs))


MESSAGES = [{"role": "user", "content": "Hej Clara"}]
TOOLS = [{"type": "function", "name": "noop"}]


async def test_response_object_is_returned():
    response = await create_response(make_client(), "test-model", "Be kind.", MESSAGES)

    assert response.output_text == "Hej!"


async def test_request_contains_model_instructions_input_and_store_false():
    client = make_client()

    await create_response(client, "test-model", "Be kind.", MESSAGES)

    [call] = client.responses.calls
    assert call["model"] == "test-model"
    assert call["instructions"] == "Be kind."
    assert call["input"] == MESSAGES
    assert call["store"] is False
    assert "tools" not in call


async def test_tools_are_sent_when_given():
    client = make_client()

    await create_response(client, "test-model", "Be kind.", MESSAGES, tools=TOOLS)

    assert client.responses.calls[0]["tools"] == TOOLS


async def test_sdk_error_is_wrapped_without_details():
    client = make_client(error=OpenAIError("secret details"))

    with pytest.raises(LLMError) as exc_info:
        await create_response(client, "test-model", "Be kind.", MESSAGES)

    assert "secret details" not in str(exc_info.value)


async def test_empty_input_raises():
    with pytest.raises(ValueError):
        await create_response(make_client(), "test-model", "Be kind.", [])


def test_create_client_applies_limits_without_network():
    settings = Settings(
        openai_api_key="sk-test-not-a-real-key",
        openai_model="test-model",
        language="sv",
        timeout_seconds=12.0,
        max_retries=1,
        max_tool_iterations=5,
        mcp_timeout_seconds=10.0,
        max_session_turns=60,
    )

    client = create_client(settings)

    assert client.timeout == 12.0
    assert client.max_retries == 1
