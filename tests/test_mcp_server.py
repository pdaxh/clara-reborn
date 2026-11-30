"""In-process tests: the client talks to the server object directly, no subprocess."""

import json

import pytest
from mcp import Client, MCPError

from mcp_server.server import FRACTIONS_GUIDE, server

pytestmark = pytest.mark.anyio


async def test_tool_is_listed_with_schema():
    async with Client(server) as client:
        tools = (await client.list_tools()).tools

    tool = next(t for t in tools if t.name == "fraction_calculator")
    schema = tool.input_schema
    assert set(schema["required"]) == {"left", "operator", "right"}
    assert schema["properties"]["operator"]["enum"] == ["+", "-", "*", "/"]


async def test_tool_call_returns_result():
    async with Client(server) as client:
        result = await client.call_tool(
            "fraction_calculator", {"left": "1/2", "operator": "+", "right": "1/4"}
        )

    assert result.is_error is False
    assert result.structured_content["result"] == "3/4"
    assert json.loads(result.content[0].text)["result"] == "3/4"


@pytest.mark.parametrize(
    "arguments, message",
    [
        ({"left": "1", "operator": "/", "right": "0"}, "Division by zero"),
        ({"left": "abc", "operator": "+", "right": "1"}, "must be a number"),
        ({"left": "1", "operator": "%", "right": "1"}, "operator"),
        ({"left": "1", "operator": "+"}, "right"),
    ],
)
async def test_invalid_tool_input_is_reported_as_error_result(arguments, message):
    async with Client(server) as client:
        result = await client.call_tool("fraction_calculator", arguments)

    assert result.is_error is True
    assert message in result.content[0].text


async def test_resource_is_listed_and_readable():
    async with Client(server) as client:
        resources = (await client.list_resources()).resources
        content = await client.read_resource("clara://guides/fractions")

    assert {str(r.uri) for r in resources} == {
        "clara://guides/fractions",
        "clara://study/current-plan",
        "clara://study/current-section",
    }
    assert content.contents[0].text == FRACTIONS_GUIDE


async def test_prompt_is_rendered_with_arguments():
    async with Client(server) as client:
        prompts = (await client.list_prompts()).prompts
        result = await client.get_prompt("teach_concept", {"concept": "bråk", "grade": "8"})

    assert [p.name for p in prompts] == ["teach_concept"]
    [message] = result.messages
    assert message.role == "user"
    assert "'bråk'" in message.content.text
    assert "grade 8" in message.content.text


@pytest.mark.parametrize("arguments", [{"concept": "x" * 101, "grade": "8"}, {"concept": " ", "grade": "8"}])
async def test_prompt_rejects_invalid_arguments(arguments):
    async with Client(server) as client:
        with pytest.raises(MCPError):
            await client.get_prompt("teach_concept", arguments)
