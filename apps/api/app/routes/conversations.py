"""GET /api/conversations/{conversation_id} route."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import AgentRun, Conversation, Message
from app.db.session import get_session
from app.errors import ApiError
from app.security import check_db_rate_limit, client_ip, get_app_settings, require_api_key

router = APIRouter(prefix="/api", dependencies=[Depends(require_api_key)])


class ConversationMessageOut(BaseModel):
    id: int
    role: str
    content: str
    created_at: datetime
    tool_calls: list[dict[str, Any]]
    latency_ms: int | None


class ConversationOut(BaseModel):
    id: uuid.UUID
    created_at: datetime
    messages: list[ConversationMessageOut]


@router.get("/conversations/{conversation_id}", response_model=ConversationOut)
def get_conversation(
    conversation_id: uuid.UUID,
    request: Request,
    session: Session = Depends(get_session),  # noqa: B008
    settings: Settings = Depends(get_app_settings),  # noqa: B008
) -> ConversationOut:
    check_db_rate_limit(
        session,
        bucket="other",
        key=client_ip(request),
        limit=settings.rate_limit_other_per_minute,
        window_s=60,
    )
    conversation = session.get(Conversation, conversation_id)
    if conversation is None:
        raise ApiError(404, "not_found", f"Conversation '{conversation_id}' was not found.")

    stmt = (
        select(Message, AgentRun.tool_calls, AgentRun.latency_ms)
        .outerjoin(AgentRun, AgentRun.message_id == Message.id)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.created_at.asc(), Message.id.asc())
    )
    rows = session.execute(stmt).all()
    messages = [
        ConversationMessageOut(
            id=msg.id,
            role=msg.role,
            content=msg.content,
            created_at=msg.created_at,
            tool_calls=list(tool_calls) if tool_calls is not None else [],
            latency_ms=int(latency_ms) if latency_ms is not None else None,
        )
        for msg, tool_calls, latency_ms in rows
    ]
    return ConversationOut(
        id=conversation.id,
        created_at=conversation.created_at,
        messages=messages,
    )
