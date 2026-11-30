"""Application configuration for Clara.

Settings are read from environment variables. A local `.env` file is loaded
first (if present) so developers do not need to export variables manually.
The API key is never printed: it is excluded from the dataclass repr.
"""

import os
from collections.abc import Mapping
from dataclasses import dataclass, field

from dotenv import load_dotenv

SUPPORTED_LANGUAGES = ("sv", "en")

DEFAULT_MODEL = "gpt-4o-mini"
DEFAULT_LANGUAGE = "sv"
DEFAULT_TIMEOUT_SECONDS = 30.0
DEFAULT_MAX_RETRIES = 2
DEFAULT_MAX_TOOL_ITERATIONS = 5
DEFAULT_MCP_TIMEOUT_SECONDS = 10.0
DEFAULT_MAX_SESSION_TURNS = 60


class ConfigError(Exception):
    """Raised when required configuration is missing or invalid."""


@dataclass(frozen=True)
class Settings:
    openai_api_key: str = field(repr=False)
    openai_model: str
    language: str
    timeout_seconds: float
    max_retries: int
    max_tool_iterations: int
    mcp_timeout_seconds: float
    max_session_turns: int


def load_settings(environ: Mapping[str, str] | None = None) -> Settings:
    """Build validated settings.

    If `environ` is None, the local `.env` file is loaded and `os.environ`
    is used. Tests pass an explicit mapping to stay isolated from the
    developer's real environment.
    """
    if environ is None:
        load_dotenv()
        environ = os.environ

    api_key = environ.get("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise ConfigError(
            "OPENAI_API_KEY is not set. Copy .env.example to .env and add your key."
        )

    model = environ.get("OPENAI_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL

    language = environ.get("CLARA_LANGUAGE", DEFAULT_LANGUAGE).strip().lower()
    if language not in SUPPORTED_LANGUAGES:
        raise ConfigError(
            f"CLARA_LANGUAGE must be one of {SUPPORTED_LANGUAGES}, got {language!r}."
        )

    timeout_seconds = _parse_positive_float(
        environ, "OPENAI_TIMEOUT_SECONDS", DEFAULT_TIMEOUT_SECONDS
    )
    max_retries = _parse_int(
        environ, "OPENAI_MAX_RETRIES", DEFAULT_MAX_RETRIES, minimum=0
    )
    max_tool_iterations = _parse_int(
        environ, "CLARA_MAX_TOOL_ITERATIONS", DEFAULT_MAX_TOOL_ITERATIONS, minimum=1
    )
    mcp_timeout_seconds = _parse_positive_float(
        environ, "CLARA_MCP_TIMEOUT_SECONDS", DEFAULT_MCP_TIMEOUT_SECONDS
    )
    max_session_turns = _parse_int(
        environ, "CLARA_MAX_SESSION_TURNS", DEFAULT_MAX_SESSION_TURNS, minimum=1
    )

    return Settings(
        openai_api_key=api_key,
        openai_model=model,
        language=language,
        timeout_seconds=timeout_seconds,
        max_retries=max_retries,
        max_tool_iterations=max_tool_iterations,
        mcp_timeout_seconds=mcp_timeout_seconds,
        max_session_turns=max_session_turns,
    )


def _parse_positive_float(environ, name, default):
    raw = environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        value = float(raw)
    except ValueError:
        raise ConfigError(f"{name} must be a number, got {raw!r}.") from None
    if value <= 0:
        raise ConfigError(f"{name} must be greater than 0, got {value}.")
    return value


def _parse_int(environ, name, default, minimum):
    raw = environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        value = int(raw)
    except ValueError:
        raise ConfigError(f"{name} must be an integer, got {raw!r}.") from None
    if value < minimum:
        raise ConfigError(f"{name} must be {minimum} or greater, got {value}.")
    return value
