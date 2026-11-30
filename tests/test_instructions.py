import pytest

from core.config import SUPPORTED_LANGUAGES
from core.instructions import InstructionsError, load_instructions


@pytest.mark.parametrize("language", SUPPORTED_LANGUAGES)
def test_bundled_instructions_exist_and_mention_clara(language):
    text = load_instructions(language)

    assert "Clara" in text


def test_unsupported_language_raises():
    with pytest.raises(InstructionsError, match="Unsupported"):
        load_instructions("de")


def test_missing_file_raises(tmp_path):
    with pytest.raises(InstructionsError, match="not found"):
        load_instructions("sv", prompts_dir=tmp_path)


def test_empty_file_raises(tmp_path):
    (tmp_path / "clara_sv.md").write_text("   \n", encoding="utf-8")

    with pytest.raises(InstructionsError, match="empty"):
        load_instructions("sv", prompts_dir=tmp_path)
