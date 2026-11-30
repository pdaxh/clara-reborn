import json

import pytest

from core.agent_loop import AgentLoopError, ToolCallRecord, TurnResult
from core.llm import LLMError
from interfaces import cli
from interfaces.cli import (
    MAX_HISTORY_MESSAGES,
    MAX_INPUT_CHARS,
    describe_status,
    describe_tool_call,
    run_chat,
)

pytestmark = pytest.mark.anyio


def scripted_input(*lines):
    """Return an input function that yields the given lines, then raises EOFError."""
    remaining = list(lines)

    async def input_fn(prompt):
        if not remaining:
            raise EOFError
        item = remaining.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item

    return input_fn


class FakeModel:
    """Records the messages it receives and replies with a numbered answer."""

    def __init__(self, fail_on_call=None, error=LLMError, tool_calls=()):
        self.received = []
        self.fail_on_call = fail_on_call
        self.error = error
        self.tool_calls = list(tool_calls)

    async def __call__(self, messages):
        self.received.append([dict(m) for m in messages])
        if len(self.received) == self.fail_on_call:
            raise self.error("boom")
        return TurnResult(reply=f"svar {len(self.received)}", tool_calls=self.tool_calls)


async def test_conversation_builds_history_and_prints_replies():
    model = FakeModel()
    output = []

    history = await run_chat(model, input_fn=scripted_input("Hej", "Vad är 2+2?", "avsluta"),
                       output_fn=output.append)

    assert history == [
        {"role": "user", "content": "Hej"},
        {"role": "assistant", "content": "svar 1"},
        {"role": "user", "content": "Vad är 2+2?"},
        {"role": "assistant", "content": "svar 2"},
    ]
    # The second request includes the earlier turn, so the model sees context.
    assert len(model.received[1]) == 3
    assert any("svar 2" in line for line in output)


@pytest.mark.parametrize("command", ["exit", "QUIT", "avsluta"])
async def test_exit_commands_stop_without_calling_model(command):
    model = FakeModel()

    history = await run_chat(model, input_fn=scripted_input(command), output_fn=lambda _: None)

    assert history == []
    assert model.received == []


@pytest.mark.parametrize("interrupt", [EOFError(), KeyboardInterrupt()])
async def test_ctrl_d_and_ctrl_c_exit_gracefully(interrupt):
    history = await run_chat(FakeModel(), input_fn=scripted_input(interrupt),
                       output_fn=lambda _: None)

    assert history == []


async def test_empty_and_too_long_input_is_not_sent():
    model = FakeModel()
    output = []

    await run_chat(model, input_fn=scripted_input("   ", "x" * (MAX_INPUT_CHARS + 1)),
             output_fn=output.append)

    assert model.received == []
    assert any("för långt" in line for line in output)


@pytest.mark.parametrize("error", [LLMError, AgentLoopError])
async def test_model_error_is_reported_and_unanswered_message_dropped(error):
    model = FakeModel(fail_on_call=1, error=error)
    output = []

    history = await run_chat(model, input_fn=scripted_input("Först", "Sedan"),
                       output_fn=output.append)

    assert history == [
        {"role": "user", "content": "Sedan"},
        {"role": "assistant", "content": "svar 2"},
    ]
    assert any("Kunde inte" in line for line in output)


async def test_only_recent_history_is_sent():
    model = FakeModel()
    lines = [f"fråga {i}" for i in range(MAX_HISTORY_MESSAGES)]

    await run_chat(model, input_fn=scripted_input(*lines), output_fn=lambda _: None)

    assert len(model.received[-1]) == MAX_HISTORY_MESSAGES
    assert model.received[-1][-1]["content"] == lines[-1]


async def test_english_texts_are_used():
    output = []

    await run_chat(FakeModel(), language="en", input_fn=scripted_input("exit"),
             output_fn=output.append)

    assert "Clara" in output[0] and "learn" in output[0]


def test_main_returns_error_code_on_missing_config(monkeypatch, capsys):
    # Prevent reading the developer's real .env file.
    monkeypatch.setattr("core.config.load_dotenv", lambda: False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    assert cli.main() == 1
    assert "OPENAI_API_KEY" in capsys.readouterr().err


CALCULATOR_RECORD = ToolCallRecord(
    name="fraction_calculator",
    arguments=json.dumps({"left": "1/2", "operator": "+", "right": "1/4"}),
    output=json.dumps({"result": "3/4"}),
)


async def test_tool_calls_are_shown_but_not_stored_in_history():
    model = FakeModel(tool_calls=[CALCULATOR_RECORD])
    output = []

    history = await run_chat(model, input_fn=scripted_input("1/2 + 1/4?"), output_fn=output.append)

    assert "[tool: fraction_calculator 1/2 + 1/4 -> 3/4]" in output
    assert [m["role"] for m in history] == ["user", "assistant"]


def test_describe_tool_call_shows_errors_and_survives_bad_json():
    error_record = ToolCallRecord("fraction_calculator", "not json", json.dumps({"error": "bad"}))

    assert describe_tool_call(error_record) == "[tool: fraction_calculator not json -> bad]"


async def test_read_line_returns_input_from_thread(monkeypatch):
    monkeypatch.setattr("builtins.input", lambda prompt: f"svar på {prompt.strip()}")

    assert await cli.read_line("Du:") == "svar på Du:"


async def test_read_line_propagates_eof(monkeypatch):
    def raise_eof(prompt):
        raise EOFError

    monkeypatch.setattr("builtins.input", raise_eof)

    with pytest.raises(EOFError):
        await cli.read_line("Du:")


async def test_status_line_is_printed_after_each_reply():
    output = []

    async def status_fn():
        return "[TEACHING · 1/5 Simplifying]"

    await run_chat(FakeModel(), input_fn=scripted_input("Hej"), output_fn=output.append,
                   status_fn=status_fn)

    assert output.index("[TEACHING · 1/5 Simplifying]") == output.index("\nClara: svar 1") + 1


@pytest.mark.parametrize(
    "resource_text, expected",
    [
        ('{"state": "ONBOARDING", "section": null}', "[ONBOARDING]"),
        ('{"state": "QUIZZING", "section": {"number": 2, "of": 5, "title": "Same"}}',
         "[QUIZZING · 2/5 Same]"),
        (None, None),
        ("not json", None),
        ("{}", None),
    ],
)
def test_describe_status(resource_text, expected):
    assert describe_status(resource_text) == expected


@pytest.mark.parametrize(
    "name, arguments, output, expected",
    [
        ("submit_answer", {"answer": "3/4"}, {"correct": True, "question": "1/2 + 1/4"},
         "[tool: submit_answer 3/4 -> correct=True]"),
        ("submit_answer", {"answer": "hmm"}, {"recorded": False},
         "[tool: submit_answer hmm -> recorded=False]"),
        ("start_quiz", {}, {"question_count": 5, "next_question": {"text": "x"}},
         "[tool: start_quiz -> ok]"),
        ("continue_after_assessment", {}, {"state": "RETEACHING"},
         "[tool: continue_after_assessment -> RETEACHING]"),
        ("start_quiz", {}, {"error": "Not allowed"}, "[tool: start_quiz -> Not allowed]"),
    ],
)
def test_describe_tool_call_summaries(name, arguments, output, expected):
    record = ToolCallRecord(name, json.dumps(arguments), json.dumps(output))

    assert describe_tool_call(record) == expected


class FakeQuiz:
    """Active for `answers` inputs, then finishes with a note for the model."""

    def __init__(self, answers=2, start_after_reply=1):
        self.remaining = answers
        self.replies_seen = 0
        self.start_after_reply = start_after_reply
        self.received = []

    async def is_active(self):
        return self.replies_seen >= self.start_after_reply and self.remaining > 0

    async def current_question_line(self):
        self.replies_seen += 1
        return "Fråga 1/2: 1/2 + 1/4 = ?" if self.replies_seen == self.start_after_reply else None

    async def answer(self, text):
        from core.quiz_flow import QuizStep

        self.received.append(text)
        self.remaining -= 1
        if self.remaining:
            return QuizStep(lines=["✓ Rätt!", "Fråga 2/2: 1/3 + 1/3 = ?"])
        return QuizStep(lines=["Resultat: 2 av 2 rätt."], model_note="QUIZ RESULT NOTE")


async def test_quiz_answers_bypass_the_model_and_result_goes_to_model():
    model = FakeModel()
    quiz = FakeQuiz()
    output = []

    history = await run_chat(
        model, input_fn=scripted_input("Kan vi köra quiz?", "3/4", "2/3"),
        output_fn=output.append, quiz=quiz,
    )

    # The model answered "Kan vi köra quiz?" and the final feedback; not the quiz answers.
    assert len(model.received) == 2
    assert quiz.received == ["3/4", "2/3"]
    assert "Fråga 1/2: 1/2 + 1/4 = ?" in output
    assert output.index("Fråga 2/2: 1/3 + 1/3 = ?") < output.index("Resultat: 2 av 2 rätt.")
    assert model.received[1][-1] == {"role": "developer", "content": "QUIZ RESULT NOTE"}
    assert [m["role"] for m in history] == ["user", "assistant", "developer", "assistant"]


async def test_session_ends_at_model_turn_limit():
    model = FakeModel()
    output = []

    history = await run_chat(model, input_fn=scripted_input("ett", "två", "tre"),
                             output_fn=output.append, max_model_turns=2)

    assert len(model.received) == 2
    assert [m["content"] for m in history if m["role"] == "user"] == ["ett", "två"]
    assert "gräns på 2 svar" in output[-1]


async def test_quiz_answers_do_not_count_towards_turn_limit():
    model = FakeModel()
    quiz = FakeQuiz(answers=2)

    await run_chat(model, input_fn=scripted_input("Kan vi köra quiz?", "3/4", "2/3"),
                   output_fn=lambda _: None, quiz=quiz, max_model_turns=2)

    # Two model turns (the request and the feedback); both quiz answers were still graded.
    assert len(model.received) == 2
    assert quiz.received == ["3/4", "2/3"]
