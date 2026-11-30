import json

import pytest
from mcp import Client

from core.quiz_flow import APP_CONTROLLED_TOOLS, QuizFlow, localize_question
from mcp_client.client import McpToolbox
from mcp_server.learning.session import LearningSession
from mcp_server.server import create_server

pytestmark = pytest.mark.anyio


def as_text(value):
    return f"{value.numerator}/{value.denominator}"


async def start_quiz(toolbox):
    await toolbox.call_internal("save_student_profile", {"grade": 8, "goal": "Bråk"})
    await toolbox.call_internal("start_studying", {})
    await toolbox.call_internal("start_quiz", {})


@pytest.mark.parametrize(
    "text, language, expected",
    [
        ("Simplify 8/20", "sv", "Förkorta 8/20 så långt det går"),
        ("Simplify 8/20", "en", "Simplify 8/20 as far as possible"),
        ("2/3 + 1/4", "sv", "2/3 + 1/4 = ?"),
        ("2/3 * 1/4", "sv", "2/3 · 1/4 = ?"),
        ("3/4 / 5/7", "sv", "3/4 ÷ 5/7 = ?"),
    ],
)
def test_localize_question(text, language, expected):
    assert localize_question(text, language) == expected


async def test_quiz_tools_are_hidden_from_the_model_but_callable_by_the_app():
    session = LearningSession(seed=1)
    async with Client(create_server(session)) as client:
        toolbox = await McpToolbox.discover(client.session, 5, APP_CONTROLLED_TOOLS)
        model_names = {t["name"] for t in toolbox.openai_tools}

        model_attempt = json.loads(await toolbox.execute("submit_answer", '{"answer": "1/2"}'))
        await start_quiz(toolbox)
        app_attempt = json.loads(await toolbox.call_internal("submit_answer", {"answer": "1/2"}))

    assert not model_names & APP_CONTROLLED_TOOLS
    assert "start_quiz" in model_names
    assert "Unknown tool" in model_attempt["error"]
    assert app_attempt["recorded"] is True


async def test_full_quiz_graded_in_code_leads_to_reteaching():
    session = LearningSession(seed=1)
    async with Client(create_server(session)) as client:
        toolbox = await McpToolbox.discover(client.session, 5, APP_CONTROLLED_TOOLS)
        quiz = QuizFlow(toolbox, "sv")
        assert await quiz.is_active() is False

        await start_quiz(toolbox)
        questions = session.current_attempt.questions
        assert await quiz.is_active() is True
        assert (await quiz.current_question_line()).startswith("Fråga 1/5: Förkorta")

        unreadable = await quiz.answer("vet inte")
        assert unreadable.lines[0].startswith("Jag kunde inte läsa svaret")
        assert unreadable.lines[1].startswith("Fråga 1/5")

        steps = []
        for index, question in enumerate(questions):
            value = question.expected if index < 3 else question.expected + 1
            steps.append(await quiz.answer(as_text(value)))

    assert steps[0].lines == ["✓ Rätt!", steps[0].lines[1]]
    assert steps[0].lines[1].startswith("Fråga 2/5")
    assert steps[3].lines[0] == "✗ Inte rätt."
    assert all(step.model_note is None for step in steps[:4])

    final = steps[4]
    assert final.lines[-1] == "Resultat: 3 av 5 rätt."
    assert "RETEACHING" in final.model_note
    assert '"mastered": false' in final.model_note
    assert session.state == "RETEACHING"


async def test_not_lowest_terms_is_explained():
    session = LearningSession(seed=1)
    async with Client(create_server(session)) as client:
        toolbox = await McpToolbox.discover(client.session, 5, APP_CONTROLLED_TOOLS)
        quiz = QuizFlow(toolbox, "sv")
        await start_quiz(toolbox)
        expected = session.current_attempt.questions[0].expected

        step = await quiz.answer(f"{expected.numerator * 2}/{expected.denominator * 2}")

    assert step.lines[0] == "✗ Värdet stämmer, men bråket kan förkortas mer."


async def test_answer_outside_quiz_reports_error():
    async with Client(create_server(LearningSession(seed=1))) as client:
        toolbox = await McpToolbox.discover(client.session, 5, APP_CONTROLLED_TOOLS)
        quiz = QuizFlow(toolbox, "sv")

        step = await quiz.answer("1/2")
        line = await quiz.current_question_line()

    assert step.lines[0].startswith("Något gick fel med quizet")
    assert line is None
