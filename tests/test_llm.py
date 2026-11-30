from types import SimpleNamespace

import pytest
from openai import OpenAIError

from core.config import Settings
from core.llm import LLMError, create_client, generate_reply


class FakeResponses:
    """Stands in for `client.responses`; records the request instead of calling OpenAI."""

    def __init__(self, output_text="Hej! Vad vill du lära dig?", error=None):
        self.output_text = output_text
        self.error = error
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        return SimpleNamespace(output_text=self.output_text)


def make_client(**kwargs):
    return SimpleNamespace(responses=FakeResponses(**kwargs))


MESSAGES = [{"role": "user", "content": "Hej Clara"}]


def test_reply_text_is_returned_and_stripped():
    client = make_client(output_text="  Hej!  \n")

    assert generate_reply(client, "test-model", "Be kind.", MESSAGES) == "Hej!"


def test_request_contains_model_instructions_and_messages():
    client = make_client()

    generate_reply(client, "test-model", "Be kind.", MESSAGES)

    [call] = client.responses.calls
    assert call["model"] == "test-model"
    assert call["instructions"] == "Be kind."
    assert call["input"] == MESSAGES
    assert call["store"] is False


def test_sdk_error_is_wrapped():
    client = make_client(error=OpenAIError("secret details"))

    with pytest.raises(LLMError) as exc_info:
        generate_reply(client, "test-model", "Be kind.", MESSAGES)

    assert "secret details" not in str(exc_info.value)


def test_empty_reply_raises():
    client = make_client(output_text="   ")

    with pytest.raises(LLMError, match="empty"):
        generate_reply(client, "test-model", "Be kind.", MESSAGES)


def test_empty_messages_raises():
    with pytest.raises(ValueError):
        generate_reply(make_client(), "test-model", "Be kind.", [])


def test_create_client_applies_limits_without_network():
    settings = Settings(
        openai_api_key="sk-test-not-a-real-key",
        openai_model="test-model",
        language="sv",
        timeout_seconds=12.0,
        max_retries=1,
    )

    client = create_client(settings)

    assert client.timeout == 12.0
    assert client.max_retries == 1
