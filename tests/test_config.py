import pytest

from core.config import (
    DEFAULT_LANGUAGE,
    DEFAULT_MAX_RETRIES,
    DEFAULT_MAX_SESSION_TURNS,
    DEFAULT_MAX_TOOL_ITERATIONS,
    DEFAULT_MCP_TIMEOUT_SECONDS,
    DEFAULT_MODEL,
    DEFAULT_TIMEOUT_SECONDS,
    ConfigError,
    load_settings,
)

FAKE_KEY = "sk-test-not-a-real-key"


def test_defaults_are_applied_when_only_key_is_set():
    settings = load_settings({"OPENAI_API_KEY": FAKE_KEY})

    assert settings.openai_api_key == FAKE_KEY
    assert settings.openai_model == DEFAULT_MODEL
    assert settings.language == DEFAULT_LANGUAGE
    assert settings.timeout_seconds == DEFAULT_TIMEOUT_SECONDS
    assert settings.max_retries == DEFAULT_MAX_RETRIES
    assert settings.max_tool_iterations == DEFAULT_MAX_TOOL_ITERATIONS
    assert settings.mcp_timeout_seconds == DEFAULT_MCP_TIMEOUT_SECONDS
    assert settings.max_session_turns == DEFAULT_MAX_SESSION_TURNS


def test_values_are_read_from_environment():
    settings = load_settings(
        {
            "OPENAI_API_KEY": FAKE_KEY,
            "OPENAI_MODEL": "some-model",
            "CLARA_LANGUAGE": "EN",
            "OPENAI_TIMEOUT_SECONDS": "12.5",
            "OPENAI_MAX_RETRIES": "0",
            "CLARA_MAX_TOOL_ITERATIONS": "3",
            "CLARA_MCP_TIMEOUT_SECONDS": "4",
            "CLARA_MAX_SESSION_TURNS": "7",
        }
    )

    assert settings.openai_model == "some-model"
    assert settings.language == "en"
    assert settings.timeout_seconds == 12.5
    assert settings.max_retries == 0
    assert settings.max_tool_iterations == 3
    assert settings.mcp_timeout_seconds == 4.0
    assert settings.max_session_turns == 7


@pytest.mark.parametrize("environ", [{}, {"OPENAI_API_KEY": "   "}])
def test_missing_api_key_raises(environ):
    with pytest.raises(ConfigError, match="OPENAI_API_KEY"):
        load_settings(environ)


def test_unsupported_language_raises():
    with pytest.raises(ConfigError, match="CLARA_LANGUAGE"):
        load_settings({"OPENAI_API_KEY": FAKE_KEY, "CLARA_LANGUAGE": "de"})


@pytest.mark.parametrize("value", ["abc", "0", "-5"])
def test_invalid_timeout_raises(value):
    with pytest.raises(ConfigError, match="OPENAI_TIMEOUT_SECONDS"):
        load_settings({"OPENAI_API_KEY": FAKE_KEY, "OPENAI_TIMEOUT_SECONDS": value})


@pytest.mark.parametrize("value", ["two", "-1", "1.5"])
def test_invalid_max_retries_raises(value):
    with pytest.raises(ConfigError, match="OPENAI_MAX_RETRIES"):
        load_settings({"OPENAI_API_KEY": FAKE_KEY, "OPENAI_MAX_RETRIES": value})


def test_api_key_is_not_in_repr():
    settings = load_settings({"OPENAI_API_KEY": FAKE_KEY})

    assert FAKE_KEY not in repr(settings)
    assert FAKE_KEY not in str(settings)


@pytest.mark.parametrize("value", ["many", "0", "-1"])
def test_invalid_max_tool_iterations_raises(value):
    with pytest.raises(ConfigError, match="CLARA_MAX_TOOL_ITERATIONS"):
        load_settings({"OPENAI_API_KEY": FAKE_KEY, "CLARA_MAX_TOOL_ITERATIONS": value})


@pytest.mark.parametrize("value", ["soon", "0"])
def test_invalid_mcp_timeout_raises(value):
    with pytest.raises(ConfigError, match="CLARA_MCP_TIMEOUT_SECONDS"):
        load_settings({"OPENAI_API_KEY": FAKE_KEY, "CLARA_MCP_TIMEOUT_SECONDS": value})


@pytest.mark.parametrize("value", ["lots", "0"])
def test_invalid_max_session_turns_raises(value):
    with pytest.raises(ConfigError, match="CLARA_MAX_SESSION_TURNS"):
        load_settings({"OPENAI_API_KEY": FAKE_KEY, "CLARA_MAX_SESSION_TURNS": value})
