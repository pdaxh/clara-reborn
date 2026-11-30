"""MCP client: connects Clara's agent to an MCP server over STDIO.

Responsibilities:
- start the server as a subprocess and run the MCP handshake (`initialize`)
- discover tools (`tools/list`) and translate their schemas to OpenAI's format
- execute tool calls requested by the model (`tools/call`) and turn the
  results into strings for `function_call_output`

The agent loop only sees `openai_tools` and `execute`; it does not know
that the tools come from MCP.
"""

import copy
import json
import logging
import re
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, TextIO

from mcp import ClientSession, StdioServerParameters
from mcp import types as mcp_types
from mcp.client.stdio import stdio_client

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parent.parent

# OpenAI function names must match this pattern.
_OPENAI_TOOL_NAME = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")
MAX_ARGUMENTS_CHARS = 2000
MAX_RESULT_CHARS = 4000
MAX_TOOL_LIST_PAGES = 10


def clara_server_parameters() -> StdioServerParameters:
    """How to launch Clara's own MCP server as a subprocess."""
    # The subprocess only inherits a minimal environment (HOME, PATH, ...),
    # so secrets such as OPENAI_API_KEY are not passed to the server.
    return StdioServerParameters(
        command=sys.executable,
        args=["-m", "mcp_server.server"],
        cwd=PROJECT_ROOT,
    )


def to_openai_tool(tool: mcp_types.Tool) -> dict[str, Any] | None:
    """Translate an MCP tool definition to an OpenAI function tool.

    Returns None if the tool cannot be offered to OpenAI (invalid name).
    """
    if not _OPENAI_TOOL_NAME.fullmatch(tool.name):
        logger.warning("Skipping MCP tool with unsupported name: %r", tool.name)
        return None

    parameters = copy.deepcopy(tool.input_schema)
    properties = parameters.get("properties", {})
    required = set(parameters.get("required", []))

    # OpenAI strict mode requires every property to be required and no
    # additional properties. Use it only when the schema already allows that.
    strict = (
        parameters.get("type") == "object"
        and set(properties) == required
        and parameters.get("additionalProperties", False) is False
    )
    if strict:
        parameters["additionalProperties"] = False

    return {
        "type": "function",
        "name": tool.name,
        "description": tool.description or "",
        "parameters": parameters,
        "strict": strict,
    }


def format_tool_result(result: mcp_types.CallToolResult) -> str:
    """Turn an MCP tool result into the string sent back to the model."""
    text = "\n".join(
        block.text for block in result.content if isinstance(block, mcp_types.TextContent)
    )
    if result.is_error:
        return _error(text or "Tool failed.")
    if result.structured_content is not None:
        output = json.dumps(result.structured_content, ensure_ascii=False)
    else:
        output = text
    if len(output) > MAX_RESULT_CHARS:
        output = output[:MAX_RESULT_CHARS] + " [truncated]"
    return output


def _error(message: str) -> str:
    return json.dumps({"error": message[:MAX_RESULT_CHARS]}, ensure_ascii=False)


class McpToolbox:
    """Discovered MCP tools, exposed in the shape the agent loop expects.

    `hidden_tools` are not offered to the model. The application can still
    call them with `call_internal`, e.g. to grade quiz answers in code.
    """

    def __init__(
        self,
        session: Any,
        openai_tools: list[dict[str, Any]],
        timeout_seconds: float,
        hidden_tools: frozenset[str] = frozenset(),
    ):
        # `session` is a ClientSession, or in tests any object with `call_tool`.
        self._session = session
        self._timeout_seconds = timeout_seconds
        self._all_names = {tool["name"] for tool in openai_tools}
        self.openai_tools = [t for t in openai_tools if t["name"] not in hidden_tools]
        self._model_names = {tool["name"] for tool in self.openai_tools}

    @classmethod
    async def discover(
        cls, session: Any, timeout_seconds: float, hidden_tools: frozenset[str] = frozenset()
    ) -> "McpToolbox":
        """List the server's tools (following pagination) and translate them."""
        tools: list[mcp_types.Tool] = []
        cursor = None
        for _ in range(MAX_TOOL_LIST_PAGES):
            params = mcp_types.PaginatedRequestParams(cursor=cursor) if cursor else None
            page = await session.list_tools(params=params)
            tools.extend(page.tools)
            cursor = page.next_cursor
            if not cursor:
                break

        openai_tools = [t for t in (to_openai_tool(tool) for tool in tools) if t is not None]
        return cls(session, openai_tools, timeout_seconds, hidden_tools)

    async def execute(self, name: str, arguments_json: str) -> str:
        """Run a tool requested by the model. Always returns a string, never raises."""
        if name not in self._model_names:
            return _error(f"Unknown tool: {name!r}.")
        if len(arguments_json) > MAX_ARGUMENTS_CHARS:
            return _error("Arguments are too long.")
        try:
            arguments = json.loads(arguments_json)
        except json.JSONDecodeError:
            return _error("Arguments are not valid JSON.")
        if not isinstance(arguments, dict):
            return _error("Arguments must be a JSON object.")
        return await self._call(name, arguments)

    async def call_internal(self, name: str, arguments: dict[str, Any]) -> str:
        """Call any discovered tool from application code (not from the model)."""
        if name not in self._all_names:
            return _error(f"Unknown tool: {name!r}.")
        return await self._call(name, arguments)

    async def _call(self, name: str, arguments: dict[str, Any]) -> str:
        try:
            result = await self._session.call_tool(
                name, arguments, read_timeout_seconds=self._timeout_seconds
            )
        except Exception as exc:
            # Timeouts, a crashed server or protocol errors must not crash the turn.
            logger.warning("MCP tool call %r failed: %s", name, type(exc).__name__)
            return _error(f"Tool call failed ({type(exc).__name__}).")
        return format_tool_result(result)

    async def read_resource_text(self, uri: str) -> str | None:
        """Read a text resource from the server, or None if it is unavailable."""
        try:
            result = await self._session.read_resource(uri)
        except Exception as exc:
            logger.warning("Reading MCP resource %r failed: %s", uri, type(exc).__name__)
            return None
        texts = [c.text for c in getattr(result, "contents", []) if hasattr(c, "text")]
        return "\n".join(texts) if texts else None


@asynccontextmanager
async def connect_toolbox(
    params: StdioServerParameters,
    timeout_seconds: float,
    errlog: TextIO = sys.stderr,
    hidden_tools: frozenset[str] = frozenset(),
) -> AsyncIterator[McpToolbox]:
    """Start the server, run the handshake and yield a toolbox.

    The server process is stopped when the context exits. `errlog` receives
    the server's stderr (its logs), keeping them out of the chat if needed.
    """
    async with stdio_client(params, errlog=errlog) as (read_stream, write_stream):
        async with ClientSession(
            read_stream, write_stream, read_timeout_seconds=timeout_seconds
        ) as session:
            await session.initialize()
            yield await McpToolbox.discover(session, timeout_seconds, hidden_tools)
