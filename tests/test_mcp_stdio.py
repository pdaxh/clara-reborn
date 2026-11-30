"""Integration test: start the server as a real subprocess and talk over STDIO.

This verifies what in-process tests cannot: the server starts as its own
process and writes nothing but protocol messages to stdout.
"""

import sys
from pathlib import Path

import pytest
from mcp import Client, StdioServerParameters

PROJECT_ROOT = Path(__file__).resolve().parent.parent

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


async def test_server_over_stdio():
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "mcp_server.server"],
        cwd=PROJECT_ROOT,
    )

    async with Client(params, read_timeout_seconds=20) as client:
        tools = (await client.list_tools()).tools
        result = await client.call_tool(
            "fraction_calculator", {"left": "2/3", "operator": "+", "right": "3/4"}
        )

    assert [t.name for t in tools] == ["fraction_calculator"]
    assert result.is_error is False
    assert result.structured_content["result"] == "17/12"
