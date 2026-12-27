"""Deterministic FakeLLM strictly for automated tests (never used in production)."""

from __future__ import annotations

from collections import deque
from collections.abc import Iterable
from typing import Any

from app.llm.base import LLMResponse


class FakeLLM:
    def __init__(
        self,
        responses: Iterable[LLMResponse | Exception],
        *,
        model: str = "fake-llm",
    ) -> None:
        self._queue: deque[LLMResponse | Exception] = deque(responses)
        self.model = model
        self.calls: list[tuple[list[dict[str, Any]], list[dict[str, Any]] | None]] = []

    def chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        *,
        timeout_s: float | None = None,
    ) -> LLMResponse:
        del timeout_s
        # Copy messages so tests inspect the exact snapshot passed on each iteration.
        self.calls.append(([dict(m) for m in messages], tools))
        if not self._queue:
            raise AssertionError("FakeLLM received an unexpected extra call.")
        item = self._queue.popleft()
        if isinstance(item, Exception):
            raise item
        return item
