"""CLI to ask one or more questions in a single conversation against the real LLM.

Usage (from apps/api):
    uv run python -m scripts.ask "How much did I spend on food this month?" "And the month before?"
"""

from __future__ import annotations

import json
import sys
import uuid

from app.agent.runner import run_agent
from app.config import get_settings
from app.db.session import get_session_factory
from app.llm.openai_compat import OpenAICompatClient


def main(argv: list[str]) -> int:
    if not argv:
        print(
            'Usage: uv run python -m scripts.ask "question 1" ["question 2" ...]', file=sys.stderr
        )
        return 2
    settings = get_settings()
    if not settings.llm_api_key.get_secret_value():
        print("LLM_API_KEY is not set in .env.", file=sys.stderr)
        return 1
    llm = OpenAICompatClient(
        base_url=settings.llm_base_url,
        api_key=settings.llm_api_key.get_secret_value(),
        model=settings.llm_model,
        timeout_s=settings.llm_timeout_s,
        max_retries=settings.llm_max_retries,
    )
    conversation_id: uuid.UUID | None = None
    with get_session_factory()() as session:
        for question in argv:
            result = run_agent(
                session=session,
                llm=llm,
                settings=settings,
                user_message=question,
                conversation_id=conversation_id,
            )
            conversation_id = result.conversation_id
            print(f"\nQ: {question}")
            print(f"A: {result.answer}")
            print(f"Tools: {json.dumps(result.tool_calls)}")
            print(
                f"Stats: {result.latency_ms}ms | "
                f"in={result.input_tokens} out={result.output_tokens} | "
                f"cost=${result.cost_usd} | model={result.model}"
            )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
