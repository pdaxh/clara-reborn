"""The learning flow through MCP, as a client (later the agent) would use it."""

import json

import pytest
from mcp import Client

from mcp_server.learning.session import LearningSession
from mcp_server.server import create_server

pytestmark = pytest.mark.anyio

LEARNING_TOOLS = {
    "save_student_profile",
    "get_study_plan",
    "start_studying",
    "start_quiz",
    "submit_answer",
    "finish_quiz",
    "continue_after_assessment",
    "get_learning_progress",
}


def new_server():
    session = LearningSession(seed=1)
    return create_server(session), session


async def call(client, name, **arguments):
    result = await client.call_tool(name, arguments)
    if result.is_error:
        return {"error": result.content[0].text}
    return result.structured_content


async def read_json(client, uri):
    return json.loads((await client.read_resource(uri)).contents[0].text)


async def test_learning_tools_are_listed_with_described_arguments():
    server, _ = new_server()
    async with Client(server) as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}

    assert LEARNING_TOOLS <= set(tools)
    profile_schema = tools["save_student_profile"].input_schema
    assert profile_schema["properties"]["grade"]["type"] == "integer"
    assert "6-9" in profile_schema["properties"]["grade"]["description"]


async def test_full_section_flow_through_mcp():
    server, session = new_server()
    async with Client(server) as client:
        plan = await call(client, "save_student_profile", grade=8, goal="Klara bråkprovet")
        assert len(plan["sections"]) == 5

        section = await call(client, "start_studying")
        assert section["number"] == 1

        quiz = await call(client, "start_quiz")
        assert quiz["state"] == "QUIZZING"
        progress = await call(client, "get_learning_progress")
        assert progress["current_question"]["number"] == 1

        unreadable = await call(client, "submit_answer", answer="hmm")
        assert unreadable["recorded"] is False

        # Answer correctly using the server-side expected values (the "student").
        for question in session.current_attempt.questions:
            expected = question.expected
            result = await call(
                client, "submit_answer", answer=f"{expected.numerator}/{expected.denominator}"
            )
            assert result["question"] == question.text
            assert result["correct"] is True
        assert result["next_question"] is None

        assessment = await call(client, "finish_quiz")
        assert assessment["mastered"] is True

        moved = await call(client, "continue_after_assessment")
        assert moved["state"] == "TEACHING"
        assert moved["section"]["number"] == 2

        current = await read_json(client, "clara://study/current-section")
        assert current["state"] == "TEACHING"
        assert current["section"]["number"] == 2

        plan = await read_json(client, "clara://study/current-plan")
        assert [s["mastered"] for s in plan["sections"]] == [True, False, False, False, False]


async def test_flow_errors_are_returned_as_tool_errors():
    server, session = new_server()
    async with Client(server) as client:
        too_early = await call(client, "start_quiz")
        bad_profile = await call(client, "save_student_profile", grade=3, goal="mål")
        current = await read_json(client, "clara://study/current-section")

    assert "Not allowed in state ONBOARDING" in too_early["error"]
    assert "Grade must be 6-9" in bad_profile["error"]
    assert current == {"state": "ONBOARDING", "section": None}
    assert session.state == "ONBOARDING"


async def test_wrong_type_is_rejected_by_schema_validation():
    server, session = new_server()
    async with Client(server) as client:
        result = await call(client, "save_student_profile", grade="åtta", goal="mål")

    assert "grade" in result["error"]
    assert session.state == "ONBOARDING"


async def test_each_server_has_its_own_session():
    first, first_session = new_server()
    second, second_session = new_server()
    async with Client(first) as client:
        await call(client, "save_student_profile", grade=7, goal="mål")

    assert first_session.state == "STUDY_PLANNING"
    assert second_session.state == "ONBOARDING"
