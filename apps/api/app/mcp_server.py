"""MCP stdio server exposing the exact same 8 tools from `app.tools.registry`.

Run with:
    python -m app.mcp_server

All logs go to stderr so stdout carries only MCP JSON-RPC frames.
"""

from __future__ import annotations

import asyncio
import json
import logging
import sys

from mcp import types as mcp_types
from mcp.server.context import ServerRequestContext
from mcp.server.lowlevel.server import Server
from mcp.server.stdio import stdio_server

from app.config import get_settings
from app.db.session import get_session_factory
from app.tools.registry import ToolExecutionError, execute_tool, mcp_tools

logger = logging.getLogger("app.mcp_server")


def _configure_stderr_logging() -> None:
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(logging.Formatter("%(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(logging.INFO)


def create_server() -> Server[dict[str, object]]:
    async def on_list_tools(
        _ctx: ServerRequestContext[dict[str, object]],
        _params: mcp_types.PaginatedRequestParams | None,
    ) -> mcp_types.ListToolsResult:
        return mcp_types.ListToolsResult(tools=mcp_tools())

    async def on_call_tool(
        _ctx: ServerRequestContext[dict[str, object]],
        params: mcp_types.CallToolRequestParams,
    ) -> mcp_types.CallToolResult:
        settings = get_settings()
        try:
            with get_session_factory()() as session:
                result, _duration_ms = execute_tool(
                    session, params.name, params.arguments, settings
                )
        except ToolExecutionError as exc:
            return mcp_types.CallToolResult(
                content=[mcp_types.TextContent(type="text", text=str(exc))],
                is_error=True,
            )
        except Exception:
            logger.exception("mcp_tool_failed", extra={"tool": params.name})
            return mcp_types.CallToolResult(
                content=[
                    mcp_types.TextContent(
                        type="text",
                        text="Tool execution failed due to an internal error.",
                    )
                ],
                is_error=True,
            )
        return mcp_types.CallToolResult(
            content=[mcp_types.TextContent(type="text", text=json.dumps(result))],
            structured_content=result,
            is_error=False,
        )

    return Server(
        name="finagent",
        version="0.1.0",
        instructions=(
            "Read-only personal finance tools over synthetic ILS transactions "
            "(amounts in integer agorot; 100 agorot = 1 ILS)."
        ),
        on_list_tools=on_list_tools,
        on_call_tool=on_call_tool,
    )


async def run_stdio() -> None:
    _configure_stderr_logging()
    server = create_server()
    async with stdio_server() as (read_stream, write_stream):
        await server.run(
            read_stream,
            write_stream,
            server.create_initialization_options(),
        )


if __name__ == "__main__":
    asyncio.run(run_stdio())
