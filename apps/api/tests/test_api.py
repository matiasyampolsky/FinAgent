"""HTTP API integration tests: auth, chat, conversations, summary, validation, rate limits, CORS."""

from __future__ import annotations

import uuid
from datetime import date

from fastapi.testclient import TestClient

from app.config import Settings
from app.llm.base import LLMResponse, ToolCall
from app.llm.fake import FakeLLM
from app.main import create_app

HEADERS = {"X-API-Key": "test-api-key"}


def _make_client(
    llm: FakeLLM,
    *,
    rate_limit_chat_per_minute: int = 10,
    daily_chat_cap: int = 300,
) -> TestClient:
    settings = Settings(
        env="test",
        reference_date=date(2026, 12, 31),
        currency="ILS",
        api_key="test-api-key",  # type: ignore[arg-type]
        cors_origins="http://localhost:3000",
        rate_limit_chat_per_minute=rate_limit_chat_per_minute,
        daily_chat_cap=daily_chat_cap,
    )
    return TestClient(create_app(settings=settings, llm_client=llm))


def test_api_key_required() -> None:
    client = _make_client(FakeLLM([]))
    assert client.get("/api/summary").status_code == 401
    assert client.get("/api/summary", headers={"X-API-Key": "wrong"}).status_code == 401
    assert client.post("/api/chat", json={"message": "hi"}).status_code == 401
    assert client.get(f"/api/conversations/{uuid.uuid4()}").status_code == 401


def test_chat_and_conversation_round_trip() -> None:
    llm = FakeLLM(
        [
            LLMResponse(
                content=None,
                tool_calls=[
                    ToolCall(
                        id="c1",
                        name="get_spending_total",
                        arguments={
                            "start_date": "2026-12-01",
                            "end_date": "2026-12-31",
                            "category": "Food",
                        },
                    )
                ],
            ),
            LLMResponse(content="Food spending in December 2026 is calculated."),
        ]
    )
    client = _make_client(llm)
    resp = client.post(
        "/api/chat",
        headers=HEADERS,
        json={"message": "How much did I spend on food this month?"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["answer"] == "Food spending in December 2026 is calculated."
    assert len(body["tool_calls"]) == 1
    assert body["data"]["currency"] == "ILS"
    assert isinstance(body["latency_ms"], int)
    conv_id = body["conversation_id"]

    conv = client.get(f"/api/conversations/{conv_id}", headers=HEADERS)
    assert conv.status_code == 200
    conv_body = conv.json()
    assert conv_body["id"] == conv_id
    assert [m["role"] for m in conv_body["messages"]] == ["user", "assistant"]
    assert len(conv_body["messages"][1]["tool_calls"]) == 1


def test_chat_validation_and_unknown_conversation() -> None:
    client = _make_client(FakeLLM([]))
    assert client.post("/api/chat", headers=HEADERS, json={"message": "   "}).status_code == 422
    assert client.post("/api/chat", headers=HEADERS, json={"message": "x" * 501}).status_code == 422
    not_found = client.post(
        "/api/chat",
        headers=HEADERS,
        json={"conversation_id": str(uuid.uuid4()), "message": "hi"},
    )
    assert not_found.status_code == 404
    assert not_found.json()["error"]["code"] == "not_found"


def test_summary_default_explicit_and_invalid_month() -> None:
    client = _make_client(FakeLLM([]))
    hdr = {**HEADERS, "X-Forwarded-For": "198.51.100.55"}
    default_resp = client.get("/api/summary", headers=hdr)
    assert default_resp.status_code == 200
    assert default_resp.json()["month"] == "2026-12"
    assert default_resp.json()["total_income_cents"] == 1_960_000

    nov_resp = client.get("/api/summary?month=2026-11", headers=hdr)
    assert nov_resp.status_code == 200
    assert nov_resp.json()["month"] == "2026-11"
    assert nov_resp.json()["end_date"] == "2026-11-30"

    assert client.get("/api/summary?month=2026-13", headers=hdr).status_code == 422
    assert client.get("/api/summary?month=bad", headers=hdr).status_code == 422


def test_rate_limit_and_daily_cap() -> None:
    llm = FakeLLM([LLMResponse(content="a"), LLMResponse(content="b")])
    client = _make_client(llm, rate_limit_chat_per_minute=2)
    rl_headers = {**HEADERS, "X-Forwarded-For": "198.51.100.77"}
    assert client.post("/api/chat", headers=rl_headers, json={"message": "1"}).status_code == 200
    assert client.post("/api/chat", headers=rl_headers, json={"message": "2"}).status_code == 200
    limited = client.post("/api/chat", headers=rl_headers, json={"message": "3"})
    assert limited.status_code == 429
    assert limited.json()["error"]["code"] == "rate_limited"
    assert "retry-after" in limited.headers

    # Daily cap of 1 should immediately block when agent_runs already exist today.
    capped_client = _make_client(FakeLLM([]), daily_chat_cap=1)
    cap_headers = {**HEADERS, "X-Forwarded-For": "198.51.100.78"}
    capped = capped_client.post("/api/chat", headers=cap_headers, json={"message": "blocked"})
    assert capped.status_code == 429
    assert capped.json()["error"]["code"] == "daily_cap_reached"


def test_cors_allows_only_configured_origin() -> None:
    client = _make_client(FakeLLM([]))
    ok = client.options(
        "/api/summary",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "X-API-Key",
        },
    )
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:3000"

    blocked = client.options(
        "/api/summary",
        headers={
            "Origin": "https://evil.example",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert blocked.headers.get("access-control-allow-origin") is None
