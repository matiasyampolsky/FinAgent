"""MCP stdio server E2E test: spawns `python -m app.mcp_server`, lists 8 tools, calls them."""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

from app.config import get_settings
from app.tools.registry import TOOLS

API_DIR = Path(__file__).resolve().parents[1]


def test_mcp_stdio_list_and_call() -> None:
    settings = get_settings()
    env = dict(os.environ)
    env["DATABASE_URL"] = settings.database_url
    env["REFERENCE_DATE"] = settings.reference_date.isoformat()
    env["CURRENCY"] = settings.currency

    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "app.mcp_server"],
        cwd=str(API_DIR),
        env=env,
    )

    async def _run() -> None:
        async with (
            stdio_client(params) as (read_stream, write_stream),
            ClientSession(read_stream, write_stream) as session,
        ):
            init = await session.initialize()
            assert init.server_info.name == "finagent"

            listed = await session.list_tools()
            names = {t.name for t in listed.tools}
            assert names == {t.name for t in TOOLS}
            assert len(names) == 8

            cat_res = await session.call_tool("list_categories", {})
            assert cat_res.is_error is False
            cat_payload = json.loads(cat_res.content[0].text)  # type: ignore[union-attr]
            assert "Food" in cat_payload["categories"]
            assert len(cat_payload["categories"]) == 11

            spend_res = await session.call_tool(
                "get_spending_total",
                {"start_date": "2026-12-01", "end_date": "2026-12-31", "category": "Food"},
            )
            assert spend_res.is_error is False
            spend_payload = json.loads(spend_res.content[0].text)  # type: ignore[union-attr]
            assert spend_payload["total_cents"] > 0
            assert spend_payload["currency"] == "ILS"

            bad_res = await session.call_tool("get_spending_total", {"category": "Nope"})
            assert bad_res.is_error is True

    asyncio.run(_run())
