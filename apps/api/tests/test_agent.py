"""Tests for the agent tool-calling loop, memory, prompt, cost, and OpenAICompatClient."""

from __future__ import annotations

import json
import uuid
from datetime import date
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.prompt import build_system_prompt
from app.agent.runner import compute_cost_usd, run_agent
from app.config import Settings
from app.db.models import AgentRun, Message
from app.errors import ApiError
from app.llm.base import LLMError, LLMResponse, ToolCall
from app.llm.fake import FakeLLM
from app.llm.openai_compat import OpenAICompatClient


def _settings(**overrides: object) -> Settings:
    base: dict[str, object] = {
        "reference_date": date(2026, 12, 31),
        "currency": "ILS",
        "llm_price_input_per_mtok": Decimal("0.30"),
        "llm_price_output_per_mtok": Decimal("2.50"),
        "agent_max_iterations": 6,
        "agent_timeout_s": 30.0,
        "agent_memory_messages": 10,
    }
    base.update(overrides)
    return Settings(**base)  # type: ignore[arg-type]


def test_system_prompt_has_date_currency_and_injection_guard() -> None:
    prompt = build_system_prompt(date(2026, 12, 31), "ILS")
    assert "2026-12-31" in prompt
    assert "ILS" in prompt
    assert "agorot" in prompt
    assert "untrusted data" in prompt
    assert "off-topic" in prompt


def test_compute_cost_usd() -> None:
    settings = _settings()
    cost = compute_cost_usd(1_000_000, 1_000_000, settings)
    assert cost == Decimal("2.800000")
    assert compute_cost_usd(1000, 200, settings) == Decimal("0.000800")


def test_single_tool_call_and_run_logging(session: Session) -> None:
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
                input_tokens=100,
                output_tokens=25,
                model="fake-1",
            ),
            LLMResponse(
                content="You spent money on Food in December 2026.",
                input_tokens=150,
                output_tokens=20,
                model="fake-1",
            ),
        ]
    )
    res = run_agent(session, llm, _settings(), "How much did I spend on food this month?")
    assert res.answer == "You spent money on Food in December 2026."
    assert len(res.tool_calls) == 1
    assert res.tool_calls[0]["name"] == "get_spending_total"
    assert res.input_tokens == 250
    assert res.output_tokens == 45
    assert res.data["currency"] == "ILS"
    assert res.data["tool_outputs"][0]["result"]["total_cents"] > 0

    run_row = session.execute(select(AgentRun).order_by(AgentRun.id.desc()).limit(1)).scalar_one()
    assert run_row.status == "ok"
    assert run_row.model == "fake-1"
    assert run_row.input_tokens == 250
    assert run_row.output_tokens == 45
    assert run_row.cost_usd == Decimal("0.000188")

    # Verify tool result was passed back to the LLM on the second call.
    second_messages = llm.calls[1][0]
    assert second_messages[-1]["role"] == "tool"
    payload = json.loads(second_messages[-1]["content"])
    assert payload["total_cents"] == res.data["tool_outputs"][0]["result"]["total_cents"]


def test_tool_validation_error_recovers_in_loop(session: Session) -> None:
    llm = FakeLLM(
        [
            LLMResponse(
                content=None,
                tool_calls=[
                    ToolCall(
                        id="bad",
                        name="get_spending_total",
                        arguments={
                            "start_date": "2026-12-01",
                            "end_date": "2026-12-31",
                            "category": "Crypto",
                        },
                    )
                ],
            ),
            LLMResponse(
                content=None,
                tool_calls=[ToolCall(id="ok", name="list_categories", arguments={})],
            ),
            LLMResponse(content="Crypto is not a category in your data."),
        ]
    )
    res = run_agent(session, llm, _settings(), "How much on Crypto?")
    assert "error" in res.tool_calls[0]
    assert "Crypto" in res.tool_calls[0]["error"]
    assert res.tool_calls[1]["name"] == "list_categories"
    assert "not a category" in res.answer


def test_memory_capped_at_ten_messages(session: Session) -> None:
    llm1 = FakeLLM([LLMResponse(content="ok")])
    first = run_agent(session, llm1, _settings(), "msg 0")
    conv_id = first.conversation_id

    # Seed 12 extra messages (total 14 in DB).
    for i in range(1, 13):
        role = "user" if i % 2 == 1 else "assistant"
        session.add(Message(conversation_id=conv_id, role=role, content=f"hist {i}"))
    session.commit()

    llm2 = FakeLLM([LLMResponse(content="follow up answer")])
    run_agent(session, llm2, _settings(agent_memory_messages=10), "And the month before?", conv_id)

    sent = llm2.calls[0][0]
    # 1 system + 10 history + 1 current user message = 12.
    assert len(sent) == 12
    assert sent[0]["role"] == "system"
    assert sent[-1]["content"] == "And the month before?"
    assert sent[1]["content"] == "hist 3"
    assert sent[-2]["content"] == "hist 12"


def test_max_iterations_logs_failed_run(session: Session) -> None:
    loop_resp = LLMResponse(
        content=None,
        tool_calls=[ToolCall(id="x", name="list_categories", arguments={})],
    )
    llm = FakeLLM([loop_resp, loop_resp])
    with pytest.raises(ApiError) as exc_info:
        run_agent(session, llm, _settings(agent_max_iterations=2), "loop forever")
    assert exc_info.value.code == "agent_max_iterations"
    assert exc_info.value.status_code == 502

    run_row = session.execute(select(AgentRun).order_by(AgentRun.id.desc()).limit(1)).scalar_one()
    assert run_row.status == "error"
    assert run_row.error is not None
    assert "agent_max_iterations" in run_row.error


def test_llm_error_and_empty_answer_and_timeout_logged(session: Session) -> None:
    llm_fail = FakeLLM([LLMError("upstream down", retryable=True)])
    with pytest.raises(ApiError) as exc_info:
        run_agent(session, llm_fail, _settings(), "hello")
    assert exc_info.value.code == "llm_error"
    run_row = session.execute(select(AgentRun).order_by(AgentRun.id.desc()).limit(1)).scalar_one()
    assert run_row.status == "error"
    assert run_row.error == "upstream down"

    llm_empty = FakeLLM([LLMResponse(content="   ")])
    with pytest.raises(ApiError) as exc_info2:
        run_agent(session, llm_empty, _settings(), "hello2")
    assert exc_info2.value.code == "llm_error"

    llm_timeout = FakeLLM([])
    with pytest.raises(ApiError) as exc_info3:
        run_agent(session, llm_timeout, _settings(agent_timeout_s=0.0), "hello3")
    assert exc_info3.value.code == "agent_timeout"


def test_unknown_conversation_raises_404(session: Session) -> None:
    llm = FakeLLM([])
    with pytest.raises(ApiError) as exc_info:
        run_agent(session, llm, _settings(), "hello", conversation_id=uuid.uuid4())
    assert exc_info.value.status_code == 404


def test_openai_compat_retries_transient_then_succeeds() -> None:
    attempts = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts < 2:
            return httpx.Response(429, json={"error": "rate limited"})
        return httpx.Response(
            200,
            json={
                "model": "gemini-test",
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": None,
                            "tool_calls": [
                                {
                                    "id": "tc1",
                                    "type": "function",
                                    "function": {
                                        "name": "list_categories",
                                        "arguments": "{}",
                                    },
                                }
                            ],
                        }
                    }
                ],
                "usage": {"prompt_tokens": 11, "completion_tokens": 7},
            },
        )

    client = OpenAICompatClient(
        base_url="https://example.test/v1",
        api_key="sk-test",
        model="gemini-test",
        max_retries=2,
        backoff_base_s=0.0,
        transport=httpx.MockTransport(handler),
    )
    res = client.chat([{"role": "user", "content": "hi"}], tools=[])
    assert attempts == 2
    assert res.model == "gemini-test"
    assert res.input_tokens == 11
    assert res.output_tokens == 7
    assert res.tool_calls[0].name == "list_categories"


def test_tool_call_extra_content_round_trips(session: Session) -> None:
    sig = {"google": {"thought_signature": "sig-abc"}}
    llm = FakeLLM(
        [
            LLMResponse(
                content=None,
                tool_calls=[
                    ToolCall(id="c1", name="list_categories", arguments={}, extra_content=sig)
                ],
            ),
            LLMResponse(content="Done."),
        ]
    )
    run_agent(session, llm, _settings(), "List categories")
    assistant_msg = llm.calls[1][0][-2]
    assert assistant_msg["tool_calls"][0]["extra_content"] == sig


def test_openai_compat_error_paths() -> None:
    missing_key = OpenAICompatClient(base_url="https://example.test", api_key="", model="m")
    with pytest.raises(LLMError, match="not configured"):
        missing_key.chat([{"role": "user", "content": "hi"}])

    def bad_status(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": "bad key"})

    client_401 = OpenAICompatClient(
        base_url="https://example.test",
        api_key="bad",
        model="m",
        backoff_base_s=0.0,
        transport=httpx.MockTransport(bad_status),
    )
    with pytest.raises(LLMError, match="HTTP 401") as exc:
        client_401.chat([{"role": "user", "content": "hi"}])
    assert exc.value.retryable is False

    def always_500(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(500)

    client_500 = OpenAICompatClient(
        base_url="https://example.test",
        api_key="k",
        model="m",
        max_retries=1,
        backoff_base_s=0.0,
        transport=httpx.MockTransport(always_500),
    )
    with pytest.raises(LLMError, match="HTTP 500") as exc500:
        client_500.chat([{"role": "user", "content": "hi"}])
    assert exc500.value.retryable is True

    def bad_json_args(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "tool_calls": [
                                {"id": "1", "function": {"name": "foo", "arguments": "{bad"}}
                            ]
                        }
                    }
                ]
            },
        )

    client_bad_args = OpenAICompatClient(
        base_url="https://example.test",
        api_key="k",
        model="m",
        transport=httpx.MockTransport(bad_json_args),
    )
    with pytest.raises(LLMError, match="invalid JSON arguments"):
        client_bad_args.chat([{"role": "user", "content": "hi"}])

    def no_choices(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": []})

    client_empty = OpenAICompatClient(
        base_url="https://example.test",
        api_key="k",
        model="m",
        transport=httpx.MockTransport(no_choices),
    )
    with pytest.raises(LLMError, match="did not contain any choices"):
        client_empty.chat([{"role": "user", "content": "hi"}])
