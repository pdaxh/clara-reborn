import json

import pytest
from mcp import Client
from mcp import types as mcp_types

from mcp_client.client import (
    McpToolbox,
    clara_server_parameters,
    connect_toolbox,
    format_tool_result,
    to_openai_tool,
)
from mcp_server.server import server

pytestmark = pytest.mark.anyio

ADD_ARGS = json.dumps({"left": "1/2", "operator": "+", "right": "1/4"})


def make_tool(name="calc", required=("a",), properties=("a",), **schema_extra):
    schema = {
        "type": "object",
        "properties": {p: {"type": "string"} for p in properties},
        "required": list(required),
        **schema_extra,
    }
    return mcp_types.Tool(name=name, description="A tool.", input_schema=schema)


# --- Schema translation ---------------------------------------------------


def test_tool_with_all_fields_required_becomes_strict():
    openai_tool = to_openai_tool(make_tool())

    assert openai_tool["type"] == "function"
    assert openai_tool["name"] == "calc"
    assert openai_tool["description"] == "A tool."
    assert openai_tool["strict"] is True
    assert openai_tool["parameters"]["additionalProperties"] is False


def test_tool_with_optional_field_is_not_strict():
    openai_tool = to_openai_tool(make_tool(required=("a",), properties=("a", "b")))

    assert openai_tool["strict"] is False
    assert "additionalProperties" not in openai_tool["parameters"]


def test_tool_allowing_additional_properties_is_not_strict():
    openai_tool = to_openai_tool(make_tool(additionalProperties=True))

    assert openai_tool["strict"] is False


def test_translation_does_not_modify_the_mcp_tool():
    tool = make_tool()

    to_openai_tool(tool)

    assert "additionalProperties" not in tool.input_schema


@pytest.mark.parametrize("name", ["has space", "dots.not.allowed", "x" * 65])
def test_tool_with_invalid_openai_name_is_skipped(name):
    assert to_openai_tool(make_tool(name=name)) is None


# --- Result formatting ----------------------------------------------------


def text_result(text, is_error=False, structured=None):
    return mcp_types.CallToolResult(
        content=[mcp_types.TextContent(type="text", text=text)],
        structured_content=structured,
        is_error=is_error,
    )


def test_structured_content_is_preferred():
    output = format_tool_result(text_result("ignored", structured={"result": "3/4"}))

    assert json.loads(output) == {"result": "3/4"}


def test_text_is_used_without_structured_content():
    assert format_tool_result(text_result("plain answer")) == "plain answer"


def test_error_result_becomes_error_json():
    output = format_tool_result(text_result("Division by zero", is_error=True))

    assert json.loads(output) == {"error": "Division by zero"}


def test_long_result_is_truncated():
    output = format_tool_result(text_result("x" * 10_000))

    assert len(output) < 4100
    assert output.endswith("[truncated]")


# --- Toolbox against the real server, in-process --------------------------


async def test_discover_and_execute_against_real_server():
    async with Client(server) as client:
        toolbox = await McpToolbox.discover(client.session, timeout_seconds=5)

        names = [t["name"] for t in toolbox.openai_tools]
        assert "fraction_calculator" in names and "submit_answer" in names
        # Every Clara tool schema is compatible with OpenAI strict mode.
        assert all(t["strict"] for t in toolbox.openai_tools)

        output = json.loads(await toolbox.execute("fraction_calculator", ADD_ARGS))
        assert output["result"] == "3/4"

        error = json.loads(
            await toolbox.execute(
                "fraction_calculator", json.dumps({"left": "1", "operator": "/", "right": "0"})
            )
        )
        assert "Division by zero" in error["error"]


class RecordingSession:
    """Fails the test if the toolbox forwards a call it should have rejected."""

    def __init__(self):
        self.calls = []

    async def call_tool(self, *args, **kwargs):
        self.calls.append(args)
        raise AssertionError("call_tool should not be reached")


@pytest.mark.parametrize(
    "name, arguments, message",
    [
        ("run_shell", ADD_ARGS, "Unknown tool"),
        ("fraction_calculator", "not json", "not valid JSON"),
        ("fraction_calculator", "[1]", "JSON object"),
        ("fraction_calculator", "x" * 3000, "too long"),
    ],
)
async def test_invalid_requests_are_rejected_before_reaching_server(name, arguments, message):
    session = RecordingSession()
    toolbox = McpToolbox(session, [to_openai_tool(make_tool("fraction_calculator"))], 5)

    output = json.loads(await toolbox.execute(name, arguments))

    assert message in output["error"]
    assert session.calls == []


async def test_failing_session_returns_error_instead_of_raising():
    class BrokenSession:
        async def call_tool(self, *args, **kwargs):
            raise TimeoutError

    toolbox = McpToolbox(BrokenSession(), [to_openai_tool(make_tool("calc"))], 5)

    output = json.loads(await toolbox.execute("calc", json.dumps({"a": "1"})))

    assert "TimeoutError" in output["error"]


# --- Toolbox against the real server over STDIO ---------------------------


async def test_connect_toolbox_over_stdio():
    async with connect_toolbox(clara_server_parameters(), timeout_seconds=20) as toolbox:
        output = json.loads(await toolbox.execute("fraction_calculator", ADD_ARGS))

    assert output["result"] == "3/4"


async def test_read_resource_text_against_real_server():
    async with Client(server) as client:
        toolbox = await McpToolbox.discover(client.session, timeout_seconds=5)

        text = await toolbox.read_resource_text("clara://study/current-section")
        missing = await toolbox.read_resource_text("clara://does-not-exist")

    assert json.loads(text)["state"] in {"ONBOARDING", "STUDY_PLANNING", "TEACHING",
                                         "QUIZZING", "ASSESSMENT", "RETEACHING", "COMPLETED"}
    assert missing is None
