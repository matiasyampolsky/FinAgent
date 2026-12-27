"""OpenAI-compatible Chat Completions client using httpx (Gemini by default)."""

from __future__ import annotations

import json
import time
from typing import Any

import httpx

from app.llm.base import LLMError, LLMResponse, ToolCall

_RETRYABLE_STATUS_CODES = frozenset({429, 500, 502, 503, 504})


class OpenAICompatClient:
    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        timeout_s: float = 30.0,
        max_retries: int = 2,
        backoff_base_s: float = 0.5,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.timeout_s = timeout_s
        self.max_retries = max_retries
        self.backoff_base_s = backoff_base_s
        self._transport = transport

    def chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        *,
        timeout_s: float | None = None,
    ) -> LLMResponse:
        if not self.api_key:
            raise LLMError("LLM_API_KEY is not configured.", retryable=False)

        url = f"{self.base_url}/chat/completions"
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": 0,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        effective_timeout = self.timeout_s if timeout_s is None else min(self.timeout_s, timeout_s)
        last_error: LLMError | None = None

        for attempt in range(self.max_retries + 1):
            response_retry_after: float | None = None
            try:
                with httpx.Client(timeout=effective_timeout, transport=self._transport) as client:
                    response = client.post(url, json=payload, headers=headers)
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_error = LLMError(f"LLM transport error: {type(exc).__name__}", retryable=True)
            else:
                if response.status_code == 200:
                    return self._parse_response(response.json())
                if response.status_code in _RETRYABLE_STATUS_CODES:
                    raw_retry = response.headers.get("retry-after")
                    if response.status_code == 429 and raw_retry:
                        try:
                            response_retry_after = max(0.0, float(raw_retry))
                        except ValueError:
                            response_retry_after = None
                    last_error = LLMError(
                        f"LLM returned transient HTTP {response.status_code}",
                        retryable=True,
                    )
                else:
                    raise LLMError(
                        f"LLM request failed with HTTP {response.status_code}",
                        retryable=False,
                    )

            if attempt < self.max_retries:
                delay = self.backoff_base_s * (2**attempt)
                if response_retry_after is not None and self.backoff_base_s > 0:
                    delay = max(delay, min(response_retry_after, effective_timeout))
                time.sleep(delay)

        assert last_error is not None
        raise last_error

    def _parse_response(self, data: dict[str, Any]) -> LLMResponse:
        choices = data.get("choices")
        if not isinstance(choices, list) or not choices:
            raise LLMError("LLM response did not contain any choices.", retryable=False)

        message = choices[0].get("message", {})
        if not isinstance(message, dict):
            raise LLMError("LLM response message was malformed.", retryable=False)

        raw_content = message.get("content")
        content = raw_content if isinstance(raw_content, str) else None

        parsed_calls: list[ToolCall] = []
        raw_calls = message.get("tool_calls") or []
        if isinstance(raw_calls, list):
            for idx, tc in enumerate(raw_calls):
                if not isinstance(tc, dict):
                    continue
                fn = tc.get("function", {})
                if not isinstance(fn, dict):
                    continue
                name = str(fn.get("name", ""))
                raw_args = fn.get("arguments", "{}")
                if isinstance(raw_args, str):
                    try:
                        args_obj = json.loads(raw_args) if raw_args.strip() else {}
                    except json.JSONDecodeError as exc:
                        raise LLMError(
                            f"LLM returned invalid JSON arguments for tool '{name}'.",
                            retryable=False,
                        ) from exc
                elif isinstance(raw_args, dict):
                    args_obj = raw_args
                else:
                    args_obj = {}
                if not isinstance(args_obj, dict):
                    raise LLMError(
                        f"LLM arguments for tool '{name}' must be a JSON object.",
                        retryable=False,
                    )
                raw_extra = tc.get("extra_content")
                extra_content = raw_extra if isinstance(raw_extra, dict) else None
                parsed_calls.append(
                    ToolCall(
                        id=str(tc.get("id") or f"call_{idx}"),
                        name=name,
                        arguments=args_obj,
                        extra_content=extra_content,
                    )
                )

        usage = data.get("usage") or {}
        input_tokens = int(usage.get("prompt_tokens", 0)) if isinstance(usage, dict) else 0
        output_tokens = int(usage.get("completion_tokens", 0)) if isinstance(usage, dict) else 0
        model_name = str(data.get("model") or self.model)
        return LLMResponse(
            content=content,
            tool_calls=parsed_calls,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            model=model_name,
        )
