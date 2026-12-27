"""Own tool-calling agent loop (no agent framework)."""

from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.prompt import build_system_prompt
from app.config import Settings
from app.db.models import AgentRun, Conversation, Message
from app.errors import ApiError
from app.llm.base import LLMClient, LLMError
from app.tools.registry import ToolExecutionError, execute_tool, openai_tool_schemas

_ONE_MILLION = Decimal("1000000")


@dataclass(frozen=True)
class AgentResult:
    conversation_id: uuid.UUID
    answer: str
    data: dict[str, Any]
    tool_calls: list[dict[str, Any]]
    latency_ms: int
    input_tokens: int
    output_tokens: int
    cost_usd: Decimal
    model: str


def compute_cost_usd(input_tokens: int, output_tokens: int, settings: Settings) -> Decimal:
    in_cost = (Decimal(input_tokens) * settings.llm_price_input_per_mtok) / _ONE_MILLION
    out_cost = (Decimal(output_tokens) * settings.llm_price_output_per_mtok) / _ONE_MILLION
    return (in_cost + out_cost).quantize(Decimal("0.000001"))


def _get_or_create_conversation(
    session: Session, conversation_id: uuid.UUID | None
) -> Conversation:
    if conversation_id is None:
        conversation = Conversation()
        session.add(conversation)
        session.flush()
        return conversation
    found = session.get(Conversation, conversation_id)
    if found is None:
        raise ApiError(404, "not_found", f"Conversation '{conversation_id}' was not found.")
    return found


def _load_recent_messages(
    session: Session, conversation_id: uuid.UUID, limit: int
) -> list[dict[str, str]]:
    if limit <= 0:
        return []
    rows = list(
        session.execute(
            select(Message.role, Message.content)
            .where(Message.conversation_id == conversation_id)
            .order_by(Message.created_at.desc(), Message.id.desc())
            .limit(limit)
        ).all()
    )
    rows.reverse()
    return [{"role": str(role), "content": str(content)} for role, content in rows]


def _persist_failed_run(
    session: Session,
    *,
    message_id: int,
    model: str,
    tool_calls: list[dict[str, Any]],
    input_tokens: int,
    output_tokens: int,
    latency_ms: int,
    cost_usd: Decimal,
    error: str,
) -> None:
    session.add(
        AgentRun(
            message_id=message_id,
            model=model,
            tool_calls=tool_calls,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            latency_ms=latency_ms,
            cost_usd=cost_usd,
            status="error",
            error=error,
        )
    )
    session.commit()


def run_agent(
    session: Session,
    llm: LLMClient,
    settings: Settings,
    user_message: str,
    conversation_id: uuid.UUID | None = None,
) -> AgentResult:
    started = time.perf_counter()
    conversation = _get_or_create_conversation(session, conversation_id)
    history = _load_recent_messages(session, conversation.id, settings.agent_memory_messages)

    user_msg = Message(conversation_id=conversation.id, role="user", content=user_message)
    session.add(user_msg)
    session.flush()
    session.commit()

    system_prompt = build_system_prompt(settings.reference_date, settings.currency)
    llm_messages: list[dict[str, Any]] = [
        {"role": "system", "content": system_prompt},
        *history,
        {"role": "user", "content": user_message},
    ]
    tool_schemas = openai_tool_schemas()

    logged_calls: list[dict[str, Any]] = []
    tool_outputs: list[dict[str, Any]] = []
    total_input_tokens = 0
    total_output_tokens = 0
    model_used = llm.model
    final_answer: str | None = None

    def _elapsed_ms() -> int:
        return int((time.perf_counter() - started) * 1000)

    def _remaining_s() -> float:
        return settings.agent_timeout_s - (time.perf_counter() - started)

    try:
        for _ in range(settings.agent_max_iterations):
            remaining = _remaining_s()
            if remaining <= 0:
                raise ApiError(
                    504,
                    "agent_timeout",
                    "The request timed out while processing your question.",
                )

            response = llm.chat(llm_messages, tools=tool_schemas, timeout_s=remaining)
            total_input_tokens += response.input_tokens
            total_output_tokens += response.output_tokens
            if response.model:
                model_used = response.model

            if not response.tool_calls:
                final_answer = (response.content or "").strip()
                if not final_answer:
                    raise LLMError("LLM returned an empty final answer.", retryable=False)
                break

            serialized_calls: list[dict[str, Any]] = []
            for tc in response.tool_calls:
                entry: dict[str, Any] = {
                    "id": tc.id,
                    "type": "function",
                    "function": {
                        "name": tc.name,
                        "arguments": json.dumps(tc.arguments),
                    },
                }
                if tc.extra_content is not None:
                    entry["extra_content"] = tc.extra_content
                serialized_calls.append(entry)
            assistant_tool_msg: dict[str, Any] = {
                "role": "assistant",
                "content": response.content or "",
                "tool_calls": serialized_calls,
            }
            llm_messages.append(assistant_tool_msg)

            for tc in response.tool_calls:
                call_started = time.perf_counter()
                try:
                    output, duration_ms = execute_tool(session, tc.name, tc.arguments, settings)
                except ToolExecutionError as exc:
                    duration_ms = int((time.perf_counter() - call_started) * 1000)
                    err_payload: dict[str, Any] = {"error": str(exc)}
                    logged_calls.append(
                        {
                            "name": tc.name,
                            "arguments": tc.arguments,
                            "duration_ms": duration_ms,
                            "error": str(exc),
                        }
                    )
                    llm_messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": tc.id,
                            "name": tc.name,
                            "content": json.dumps(err_payload),
                        }
                    )
                else:
                    logged_calls.append(
                        {
                            "name": tc.name,
                            "arguments": tc.arguments,
                            "duration_ms": duration_ms,
                        }
                    )
                    tool_outputs.append(
                        {"tool": tc.name, "arguments": tc.arguments, "result": output}
                    )
                    llm_messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": tc.id,
                            "name": tc.name,
                            "content": json.dumps(output),
                        }
                    )
        else:
            raise ApiError(
                502,
                "agent_max_iterations",
                "The assistant needed too many steps to answer. Try rephrasing your question.",
            )
    except ApiError as exc:
        elapsed = _elapsed_ms()
        cost = compute_cost_usd(total_input_tokens, total_output_tokens, settings)
        _persist_failed_run(
            session,
            message_id=user_msg.id,
            model=model_used,
            tool_calls=logged_calls,
            input_tokens=total_input_tokens,
            output_tokens=total_output_tokens,
            latency_ms=elapsed,
            cost_usd=cost,
            error=f"{exc.code}: {exc.message}",
        )
        raise
    except LLMError as exc:
        elapsed = _elapsed_ms()
        cost = compute_cost_usd(total_input_tokens, total_output_tokens, settings)
        _persist_failed_run(
            session,
            message_id=user_msg.id,
            model=model_used,
            tool_calls=logged_calls,
            input_tokens=total_input_tokens,
            output_tokens=total_output_tokens,
            latency_ms=elapsed,
            cost_usd=cost,
            error=str(exc),
        )
        raise ApiError(
            502,
            "llm_error",
            "The language model failed to respond. Please try again.",
        ) from exc

    assert final_answer is not None
    elapsed_ms = _elapsed_ms()
    cost_usd = compute_cost_usd(total_input_tokens, total_output_tokens, settings)

    assistant_msg = Message(
        conversation_id=conversation.id,
        role="assistant",
        content=final_answer,
    )
    session.add(assistant_msg)
    session.flush()

    session.add(
        AgentRun(
            message_id=assistant_msg.id,
            model=model_used,
            tool_calls=logged_calls,
            input_tokens=total_input_tokens,
            output_tokens=total_output_tokens,
            latency_ms=elapsed_ms,
            cost_usd=cost_usd,
            status="ok",
            error=None,
        )
    )
    session.commit()

    structured_data: dict[str, Any] = {
        "currency": settings.currency,
        "tool_outputs": tool_outputs,
    }
    return AgentResult(
        conversation_id=conversation.id,
        answer=final_answer,
        data=structured_data,
        tool_calls=logged_calls,
        latency_ms=elapsed_ms,
        input_tokens=total_input_tokens,
        output_tokens=total_output_tokens,
        cost_usd=cost_usd,
        model=model_used,
    )
