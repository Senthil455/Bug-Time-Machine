"""Provider-independent LLM abstraction.

Supports: mock (default, no network), openrouter, ollama, groq, and any
OpenAI-compatible endpoint. Credentials come exclusively from environment
variables and are never exposed to the frontend.

Structured outputs are requested as JSON and validated with Pydantic.
Usage metadata is recorded as unavailable (None) when a provider does not
report it — never fabricated.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from app.config import settings
from app.utils.logging import get_logger

logger = get_logger(__name__)

T = TypeVar("T", bound=BaseModel)

# Base URLs per provider (OpenAI-compatible chat completions APIs).
_PROVIDER_BASE_URLS = {
    "openrouter": "https://openrouter.ai/api/v1",
    "groq": "https://api.groq.com/openai/v1",
    "ollama": "http://localhost:11434/v1",
}


class LLMError(Exception):
    """Raised when a model call fails after retries."""


@dataclass
class LLMResponse:
    content: str
    provider: str
    model: str
    input_tokens: int | None = None  # None => unavailable
    output_tokens: int | None = None
    latency_ms: float = 0.0
    retry_count: int = 0
    raw: dict[str, Any] = field(default_factory=dict)

    @property
    def total_tokens(self) -> int | None:
        if self.input_tokens is None or self.output_tokens is None:
            return None
        return self.input_tokens + self.output_tokens


class LLMClient:
    """Chat completion client with timeout, retries and JSON parsing."""

    def __init__(self) -> None:
        self.provider = settings.llm_provider
        self.model = settings.llm_model
        self._calls = 0
        self._mock_handler: Any = None  # injectable for tests

    # -- configuration ----------------------------------------------------
    @property
    def _base_url(self) -> str:
        if settings.llm_base_url:
            return settings.llm_base_url.rstrip("/")
        if self.provider in _PROVIDER_BASE_URLS:
            return _PROVIDER_BASE_URLS[self.provider]
        raise LLMError(f"No base URL for provider '{self.provider}'")

    @property
    def _api_key(self) -> str:
        if self.provider == "ollama":
            return ""  # local inference needs no key
        if settings.llm_api_key:
            return settings.llm_api_key
        raise LLMError(f"LLM_API_KEY not configured for provider '{self.provider}'")

    @property
    def call_count(self) -> int:
        return self._calls

    def set_mock_handler(self, handler: Any) -> None:
        """Inject a deterministic handler: fn(messages, json_mode) -> str."""
        self._mock_handler = handler

    # -- core call --------------------------------------------------------
    def chat(
        self,
        messages: list[dict[str, str]],
        *,
        json_mode: bool = False,
        temperature: float = 0.0,
        max_tokens: int = 2048,
    ) -> LLMResponse:
        self._calls += 1
        # gen_ai.chat span: model, provider, messages in, tokens out.
        # Usage is recorded only when the provider actually reports it.
        from app.tracing.sentry import chat_span, record_chat_response

        with chat_span(
            model=self.model,
            provider=self.provider,
            json_mode=json_mode,
            messages=messages,
        ) as span:
            if self.provider == "mock":
                response = self._mock_chat(messages, json_mode=json_mode)
            else:
                response = self._http_chat(
                    messages, json_mode=json_mode, temperature=temperature, max_tokens=max_tokens
                )
            record_chat_response(
                span,
                model=response.model,
                content=response.content,
                input_tokens=response.input_tokens,
                output_tokens=response.output_tokens,
                total_tokens=response.total_tokens,
            )
            return response

    def chat_structured(
        self,
        messages: list[dict[str, str]],
        model: type[T],
        *,
        max_tokens: int = 4096,
    ) -> tuple[T, LLMResponse]:
        """Call the model requesting JSON and validate it against `model`.

        On malformed JSON, one repair attempt is made. Raises LLMError if
        the output still cannot be validated.
        """
        response = self.chat(
            [*messages, {"role": "system", "content": "Respond with valid JSON only."}],
            json_mode=True,
            max_tokens=max_tokens,
        )
        try:
            return model.model_validate_json(response.content), response
        except (ValidationError, ValueError):
            repair = self.chat(
                [
                    *messages,
                    {"role": "assistant", "content": response.content},
                    {
                        "role": "system",
                        "content": (
                            "Your previous reply was not valid JSON matching the schema. "
                            "Reply again with valid JSON only, no prose."
                        ),
                    },
                ],
                json_mode=True,
                max_tokens=max_tokens,
            )
            response.retry_count += 1
            try:
                return model.model_validate_json(repair.content), response
            except (ValidationError, ValueError) as exc:
                raise LLMError(f"Model output failed schema validation: {exc}") from exc

    # -- mock path (default; keeps dev/tests offline and deterministic) ---
    def _mock_chat(self, messages: list[dict[str, str]], *, json_mode: bool) -> LLMResponse:
        started = time.perf_counter()
        if self._mock_handler is not None:
            content = self._mock_handler(messages, json_mode)
        else:
            content = self._default_mock(messages, json_mode)
        return LLMResponse(
            content=content,
            provider="mock",
            model=self.model,
            input_tokens=sum(len(m.get("content", "")) // 4 for m in messages),
            output_tokens=len(content) // 4,
            latency_ms=(time.perf_counter() - started) * 1000,
        )

    @staticmethod
    def _default_mock(messages: list[dict[str, str]], json_mode: bool) -> str:
        """Deterministic fallback: echo a minimal JSON object."""
        if json_mode:
            return json.dumps({"status": "ok", "note": "mock response"})
        return "MOCK_RESPONSE: " + messages[-1].get("content", "")[:200]

    # -- HTTP path --------------------------------------------------------
    def _http_chat(
        self,
        messages: list[dict[str, str]],
        *,
        json_mode: bool,
        temperature: float,
        max_tokens: int,
    ) -> LLMResponse:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        headers = {"Content-Type": "application/json"}
        key = self._api_key
        if key:
            headers["Authorization"] = f"Bearer {key}"

        last_error: Exception | None = None
        started = time.perf_counter()
        for attempt in range(settings.llm_max_retries):
            try:
                with httpx.Client(timeout=settings.llm_request_timeout) as client:
                    resp = client.post(
                        f"{self._base_url}/chat/completions",
                        json=payload,
                        headers=headers,
                    )
                if resp.status_code >= 400:
                    # 4xx other than 429 are not retryable.
                    if resp.status_code != 429 and resp.status_code < 500:
                        raise LLMError(
                            f"Provider error {resp.status_code}: {resp.text[:500]}"
                        )
                    raise httpx.HTTPStatusError(
                        f"HTTP {resp.status_code}", request=resp.request, response=resp
                    )
                data = resp.json()
                content = data["choices"][0]["message"]["content"] or ""
                usage = data.get("usage") or {}
                return LLMResponse(
                    content=content,
                    provider=self.provider,
                    model=data.get("model", self.model),
                    # Missing usage => None (unavailable), never fabricated.
                    input_tokens=usage.get("prompt_tokens"),
                    output_tokens=usage.get("completion_tokens"),
                    latency_ms=(time.perf_counter() - started) * 1000,
                    retry_count=attempt,
                    raw={"id": data.get("id")},
                )
            except LLMError:
                raise
            except Exception as exc:  # noqa: BLE001 - network/parse errors
                last_error = exc
                if attempt < settings.llm_max_retries - 1:
                    time.sleep(min(2**attempt, 8))  # exponential backoff
        raise LLMError(f"LLM call failed after retries: {last_error}")


_client: LLMClient | None = None


def get_llm() -> LLMClient:
    global _client
    if _client is None:
        _client = LLMClient()
    return _client


def reset_llm() -> None:
    """Reset the singleton (tests)."""
    global _client
    _client = None
