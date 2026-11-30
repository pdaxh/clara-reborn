"""Loading of Clara's system instructions from the `prompts/` directory.

The instructions are kept in plain Markdown files so they can be read and
edited without touching Python code.
"""

from pathlib import Path

from core.config import SUPPORTED_LANGUAGES

PROMPTS_DIR = Path(__file__).resolve().parent.parent / "prompts"


class InstructionsError(Exception):
    """Raised when instructions cannot be loaded."""


def load_instructions(language: str, prompts_dir: Path = PROMPTS_DIR) -> str:
    """Return Clara's instructions for the given language code."""
    if language not in SUPPORTED_LANGUAGES:
        raise InstructionsError(f"Unsupported language: {language!r}.")

    path = prompts_dir / f"clara_{language}.md"
    try:
        text = path.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        raise InstructionsError(f"Instructions file not found: {path}") from None

    if not text:
        raise InstructionsError(f"Instructions file is empty: {path}")
    return text
