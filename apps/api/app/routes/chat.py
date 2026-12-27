"""POST /api/chat route."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.agent.runner import run_agent
from app.config import Settings
from app.db.session import get_session
from app.llm.base import LLMClient
from app.security import (
    check_daily_chat_cap,
    check_db_rate_limit,
    client_ip,
    get_app_settings,
    require_api_key,
)

router = APIRouter(prefix="/api", dependencies=[Depends(require_api_key)])


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    conversation_id: uuid.UUID | None = None
    message: str = Field(min_length=1, max_length=500)


class ChatResponse(BaseModel):
    conversation_id: uuid.UUID
    answer: str
    data: dict[str, Any]
    tool_calls: list[dict[str, Any]]
    latency_ms: int


def get_llm_client(request: Request) -> LLMClient:
    client: LLMClient = request.app.state.llm_client
    return client


@router.post("/chat", response_model=ChatResponse)
def chat(
    body: ChatRequest,
    request: Request,
    session: Session = Depends(get_session),  # noqa: B008
    settings: Settings = Depends(get_app_settings),  # noqa: B008
    llm: LLMClient = Depends(get_llm_client),  # noqa: B008
) -> ChatResponse:
    ip = client_ip(request)
    check_db_rate_limit(
        session,
        bucket="chat",
        key=ip,
        limit=settings.rate_limit_chat_per_minute,
        window_s=60,
    )
    check_daily_chat_cap(session, settings)
    result = run_agent(
        session=session,
        llm=llm,
        settings=settings,
        user_message=body.message,
        conversation_id=body.conversation_id,
    )
    return ChatResponse(
        conversation_id=result.conversation_id,
        answer=result.answer,
        data=result.data,
        tool_calls=result.tool_calls,
        latency_ms=result.latency_ms,
    )
