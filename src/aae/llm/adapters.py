"""Stdlib-only adapters for OpenAI-compatible, Anthropic, and Gemini APIs."""

from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
from collections.abc import Callable
from typing import Any

from aae.llm.models import (
    ConnectionTestResult,
    LLMRequest,
    LLMResponse,
    ModelInfo,
    NormalizedLLMError,
    ProviderCapabilities,
)
from aae.llm.security import (
    normalize_http_error,
    redact_secrets,
    safe_urlopen,
    validate_endpoint_url,
)


def _is_cancelled(cancel_event: Any) -> bool:
    return cancel_event is not None and bool(
        getattr(cancel_event, "is_set", lambda: False)()
    )


def _parse_int(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def _build_user_content(request: LLMRequest) -> str:
    payload_json = json.dumps(
        request.payload, ensure_ascii=False, separators=(",", ":")
    )
    return f"{request.prompt}\n\nData:\n{payload_json}"


def _extract_max_tokens(request: LLMRequest, default: int | None) -> int | None:
    if request.max_tokens is not None and request.max_tokens > 0:
        return int(request.max_tokens)
    if request.num_predict is not None and request.num_predict > 0:
        return int(request.num_predict)
    if default is not None and default > 0:
        return int(default)
    return None


def _parse_cost_field(usage: dict[str, Any] | None) -> tuple[float | None, bool]:
    if not isinstance(usage, dict):
        return None, False
    for key in ("cost", "estimated_cost_usd", "total_cost"):
        raw = usage.get(key)
        if isinstance(raw, (int, float)) and not isinstance(raw, bool) and raw >= 0:
            return float(raw), True
    return None, False


class OpenAICompatibleProvider:
    """Shared adapter for LM Studio, OpenAI, OpenRouter, and Custom OpenAI APIs."""

    def __init__(
        self,
        *,
        provider_id: str,
        model: str,
        base_url: str,
        api_key: str | None = None,
        is_external: bool = True,
        max_output_tokens: int | None = None,
        allowed_endpoints: list[str] | None = None,
        extra_headers: dict[str, str] | None = None,
        capabilities: ProviderCapabilities | None = None,
    ) -> None:
        self.name = provider_id
        self.model = model
        self.is_external = is_external
        self._api_key = (api_key or "").strip() or None
        self._max_output_tokens = max_output_tokens
        self._extra_headers = dict(extra_headers or {})
        self.base_url = validate_endpoint_url(
            base_url,
            allow_loopback=not is_external,
            allowed_endpoints=allowed_endpoints,
        )
        self.capabilities = capabilities or ProviderCapabilities(
            streaming=True,
            model_listing=True,
            tool_calling=True,
            json_mode=True,
            is_local=not is_external,
            requires_api_key=is_external,
            supports_custom_endpoint=provider_id in {"lm_studio", "custom_openai"},
        )

    def _headers(self) -> dict[str, str]:
        headers: dict[str, str] = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        if self.name == "openrouter":
            headers.setdefault(
                "HTTP-Referer",
                "https://github.com/m1taxx/autonomous-analytics-engineer",
            )
            headers.setdefault("X-Title", "Autonomous Analytics Engineer")
        headers.update(self._extra_headers)
        return headers

    def _secrets(self) -> tuple[str, ...]:
        return (self._api_key,) if self._api_key else ()

    def _build_body(self, request: LLMRequest, *, stream: bool) -> bytes:
        # Never forward Ollama-specific options (num_ctx, keep_alive, num_predict).
        body: dict[str, Any] = {
            "model": self.model,
            "messages": [{"role": "user", "content": _build_user_content(request)}],
            "stream": stream,
        }
        if stream and self.name in {"openai", "openrouter"}:
            body["stream_options"] = {"include_usage": True}
        max_tokens = _extract_max_tokens(request, self._max_output_tokens)
        if max_tokens is not None:
            body["max_tokens"] = max_tokens
        if request.temperature is not None:
            body["temperature"] = request.temperature
        return json.dumps(body, ensure_ascii=False).encode("utf-8")

    def list_models(self, *, timeout_s: float = 5.0) -> list[ModelInfo]:
        endpoint = f"{self.base_url}/models"
        req = urllib.request.Request(endpoint, headers=self._headers(), method="GET")
        try:
            with safe_urlopen(req, timeout=timeout_s) as resp:
                data = json.loads(resp.read(2_097_152).decode("utf-8"))
        except Exception as exc:
            raise normalize_http_error(
                exc, provider_name=self.name, secret_values=self._secrets()
            ) from exc
        items = data.get("data", []) if isinstance(data, dict) else []
        models: list[ModelInfo] = []
        for item in items:
            if not isinstance(item, dict):
                continue
            mid = str(item.get("id") or "").strip()
            if not mid:
                continue
            ctx = _parse_int(item.get("context_length"))
            models.append(
                ModelInfo(id=mid, name=item.get("name") or mid, context_length=ctx)
            )
        return models

    def test_connection(self, *, timeout_s: float = 5.0) -> ConnectionTestResult:
        started = time.perf_counter()
        if self.capabilities.requires_api_key and not self._api_key:
            return ConnectionTestResult(
                ok=False,
                provider=self.name,
                model=self.model,
                status="auth_error",
                error_code="auth_error",
                message=f"API key is required for {self.name}.",
            )
        try:
            models = self.list_models(timeout_s=timeout_s)
            ids = [m.id for m in models]
            latency_ms = (time.perf_counter() - started) * 1000.0
            status = (
                "ready"
                if (not self.model or not ids or self.model in ids)
                else "model_missing"
            )
            return ConnectionTestResult(
                ok=True,
                provider=self.name,
                model=self.model,
                status=status,
                latency_ms=latency_ms,
                models=ids[:100],
                message=f"Connected to {self.name} ({len(ids)} model(s) listed).",
            )
        except NormalizedLLMError as exc:
            latency_ms = (time.perf_counter() - started) * 1000.0
            return ConnectionTestResult(
                ok=False,
                provider=self.name,
                model=self.model,
                status=exc.code,
                latency_ms=latency_ms,
                error_code=exc.code,
                message=redact_secrets(str(exc), self._secrets()),
            )

    def generate(self, request: LLMRequest) -> LLMResponse:
        if _is_cancelled(request.cancel_event):
            raise NormalizedLLMError(
                "Request cancelled before start.", code="cancelled"
            )
        endpoint = f"{self.base_url}/chat/completions"
        http_req = urllib.request.Request(
            endpoint,
            data=self._build_body(request, stream=False),
            headers=self._headers(),
            method="POST",
        )
        try:
            with safe_urlopen(http_req, timeout=request.timeout_s) as resp:
                raw_bytes = resp.read()
        except Exception as exc:
            raise normalize_http_error(
                exc, provider_name=self.name, secret_values=self._secrets()
            ) from exc

        try:
            data = json.loads(raw_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise NormalizedLLMError(
                f"Invalid JSON from {self.name}: {exc}", code="invalid_response"
            ) from exc

        choices = data.get("choices") if isinstance(data, dict) else None
        if not isinstance(choices, list) or not choices:
            raise NormalizedLLMError(
                f"{self.name} returned no choices.", code="invalid_response"
            )
        message = choices[0].get("message") if isinstance(choices[0], dict) else None
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str) or not content.strip():
            raise NormalizedLLMError(
                f"{self.name} returned empty message content.", code="invalid_response"
            )

        usage = data.get("usage") if isinstance(data, dict) else None
        in_tok = (
            _parse_int(usage.get("prompt_tokens")) if isinstance(usage, dict) else None
        )
        out_tok = (
            _parse_int(usage.get("completion_tokens"))
            if isinstance(usage, dict)
            else None
        )
        usage_known = in_tok is not None or out_tok is not None
        cost, cost_known = _parse_cost_field(usage if isinstance(usage, dict) else None)
        return LLMResponse(
            text=content.strip(),
            input_tokens=in_tok or 0,
            output_tokens=out_tok or 0,
            estimated_cost_usd=cost,
            cost_known=cost_known,
            usage_known=usage_known,
            raw_usage=usage if isinstance(usage, dict) else None,
        )

    def generate_stream(
        self,
        request: LLMRequest,
        *,
        on_token: Callable[[str], None] | None = None,
        cancel_event: Any = None,
    ) -> LLMResponse:
        active_cancel = (
            cancel_event if cancel_event is not None else request.cancel_event
        )
        if _is_cancelled(active_cancel):
            raise NormalizedLLMError("Stream cancelled before start.", code="cancelled")
        endpoint = f"{self.base_url}/chat/completions"
        http_req = urllib.request.Request(
            endpoint,
            data=self._build_body(request, stream=True),
            headers=self._headers(),
            method="POST",
        )
        chunks: list[str] = []
        in_tok: int | None = None
        out_tok: int | None = None
        cost: float | None = None
        cost_known = False
        raw_usage: dict[str, Any] | None = None
        started = time.perf_counter()
        ttft_ms: float | None = None
        deadline = time.monotonic() + max(0.1, float(request.timeout_s))

        try:
            with safe_urlopen(http_req, timeout=request.timeout_s) as resp:
                for raw_line in resp:
                    if _is_cancelled(active_cancel):
                        raise NormalizedLLMError("Stream cancelled.", code="cancelled")
                    if time.monotonic() >= deadline:
                        raise NormalizedLLMError(
                            f"{self.name} stream exceeded deadline "
                            f"({request.timeout_s:.1f}s).",
                            code="timeout",
                            retryable=True,
                        )
                    line = raw_line.decode("utf-8", errors="replace").strip()
                    if not line or line.startswith(":"):
                        # Skip blank lines and SSE keep-alive comments (OpenRouter).
                        continue
                    if not line.startswith("data:"):
                        continue
                    payload_str = line[5:].strip()
                    if payload_str == "[DONE]":
                        break
                    try:
                        chunk = json.loads(payload_str)
                    except json.JSONDecodeError as exc:
                        raise NormalizedLLMError(
                            f"Invalid SSE JSON from {self.name}: {exc}",
                            code="invalid_response",
                        ) from exc
                    if not isinstance(chunk, dict):
                        continue
                    if isinstance(chunk.get("usage"), dict):
                        raw_usage = chunk["usage"]
                        in_tok = _parse_int(raw_usage.get("prompt_tokens"))
                        out_tok = _parse_int(raw_usage.get("completion_tokens"))
                        cost, cost_known = _parse_cost_field(raw_usage)
                    choices = chunk.get("choices")
                    if isinstance(choices, list) and choices:
                        delta = (
                            choices[0].get("delta")
                            if isinstance(choices[0], dict)
                            else None
                        )
                        text_part = (
                            delta.get("content") if isinstance(delta, dict) else None
                        )
                        if isinstance(text_part, str) and text_part:
                            if ttft_ms is None:
                                ttft_ms = (time.perf_counter() - started) * 1000.0
                            chunks.append(text_part)
                            if on_token is not None:
                                on_token(text_part)
        except Exception as exc:
            raise normalize_http_error(
                exc, provider_name=self.name, secret_values=self._secrets()
            ) from exc

        text = "".join(chunks).strip()
        if not text:
            raise NormalizedLLMError(
                f"{self.name} stream returned an empty response.",
                code="invalid_response",
            )
        return LLMResponse(
            text=text,
            input_tokens=in_tok or 0,
            output_tokens=out_tok or 0,
            estimated_cost_usd=cost,
            cost_known=cost_known,
            usage_known=(in_tok is not None or out_tok is not None),
            ttft_ms=ttft_ms,
            raw_usage=raw_usage,
        )


class AnthropicProvider:
    """Dedicated adapter for the Anthropic Messages API (/v1/messages)."""

    name = "anthropic"
    is_external = True
    ANTHROPIC_VERSION = "2023-06-01"

    def __init__(
        self,
        *,
        model: str,
        base_url: str = "https://api.anthropic.com/v1",
        api_key: str | None = None,
        max_output_tokens: int | None = 1024,
        allowed_endpoints: list[str] | None = None,
    ) -> None:
        self.model = model
        self._api_key = (api_key or "").strip() or None
        self._max_output_tokens = max_output_tokens or 1024
        self.base_url = validate_endpoint_url(
            base_url, allow_loopback=False, allowed_endpoints=allowed_endpoints
        )
        self.capabilities = ProviderCapabilities(
            streaming=True,
            model_listing=True,
            tool_calling=True,
            json_mode=False,
            is_local=False,
            requires_api_key=True,
            supports_custom_endpoint=False,
        )

    def _headers(self) -> dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "anthropic-version": self.ANTHROPIC_VERSION,
        }
        if self._api_key:
            headers["x-api-key"] = self._api_key
        return headers

    def _secrets(self) -> tuple[str, ...]:
        return (self._api_key,) if self._api_key else ()

    def _build_body(self, request: LLMRequest, *, stream: bool) -> bytes:
        max_tokens = _extract_max_tokens(request, self._max_output_tokens) or 1024
        body: dict[str, Any] = {
            "model": self.model,
            "max_tokens": max_tokens,
            "messages": [{"role": "user", "content": _build_user_content(request)}],
            "stream": stream,
        }
        if request.temperature is not None:
            body["temperature"] = request.temperature
        return json.dumps(body, ensure_ascii=False).encode("utf-8")

    def list_models(self, *, timeout_s: float = 5.0) -> list[ModelInfo]:
        req = urllib.request.Request(
            f"{self.base_url}/models", headers=self._headers(), method="GET"
        )
        try:
            with safe_urlopen(req, timeout=timeout_s) as resp:
                data = json.loads(resp.read(2_097_152).decode("utf-8"))
        except Exception as exc:
            raise normalize_http_error(
                exc, provider_name=self.name, secret_values=self._secrets()
            ) from exc
        items = data.get("data", []) if isinstance(data, dict) else []
        return [
            ModelInfo(
                id=str(item["id"]),
                name=str(item.get("display_name") or item["id"]),
            )
            for item in items
            if isinstance(item, dict) and item.get("id")
        ]

    def test_connection(self, *, timeout_s: float = 5.0) -> ConnectionTestResult:
        started = time.perf_counter()
        if not self._api_key:
            return ConnectionTestResult(
                ok=False,
                provider=self.name,
                model=self.model,
                status="auth_error",
                error_code="auth_error",
                message="API key is required for Anthropic.",
            )
        try:
            models = self.list_models(timeout_s=timeout_s)
            ids = [m.id for m in models]
            latency_ms = (time.perf_counter() - started) * 1000.0
            status = (
                "ready"
                if (not self.model or not ids or self.model in ids)
                else "model_missing"
            )
            return ConnectionTestResult(
                ok=True,
                provider=self.name,
                model=self.model,
                status=status,
                latency_ms=latency_ms,
                models=ids[:100],
                message=f"Connected to Anthropic ({len(ids)} model(s) listed).",
            )
        except NormalizedLLMError as exc:
            latency_ms = (time.perf_counter() - started) * 1000.0
            return ConnectionTestResult(
                ok=False,
                provider=self.name,
                model=self.model,
                status=exc.code,
                latency_ms=latency_ms,
                error_code=exc.code,
                message=redact_secrets(str(exc), self._secrets()),
            )

    def generate(self, request: LLMRequest) -> LLMResponse:
        if _is_cancelled(request.cancel_event):
            raise NormalizedLLMError(
                "Request cancelled before start.", code="cancelled"
            )
        http_req = urllib.request.Request(
            f"{self.base_url}/messages",
            data=self._build_body(request, stream=False),
            headers=self._headers(),
            method="POST",
        )
        try:
            with safe_urlopen(http_req, timeout=request.timeout_s) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except Exception as exc:
            raise normalize_http_error(
                exc, provider_name=self.name, secret_values=self._secrets()
            ) from exc

        blocks = data.get("content") if isinstance(data, dict) else None
        text_parts = [
            str(b.get("text", ""))
            for b in (blocks or [])
            if isinstance(b, dict) and b.get("type") == "text"
        ]
        text = "".join(text_parts).strip()
        if not text:
            raise NormalizedLLMError(
                "Anthropic returned empty content blocks.", code="invalid_response"
            )
        usage = data.get("usage") if isinstance(data, dict) else None
        in_tok = (
            _parse_int(usage.get("input_tokens")) if isinstance(usage, dict) else None
        )
        out_tok = (
            _parse_int(usage.get("output_tokens")) if isinstance(usage, dict) else None
        )
        return LLMResponse(
            text=text,
            input_tokens=in_tok or 0,
            output_tokens=out_tok or 0,
            estimated_cost_usd=None,
            cost_known=False,
            usage_known=(in_tok is not None or out_tok is not None),
            raw_usage=usage if isinstance(usage, dict) else None,
        )

    def generate_stream(
        self,
        request: LLMRequest,
        *,
        on_token: Callable[[str], None] | None = None,
        cancel_event: Any = None,
    ) -> LLMResponse:
        active_cancel = (
            cancel_event if cancel_event is not None else request.cancel_event
        )
        if _is_cancelled(active_cancel):
            raise NormalizedLLMError("Stream cancelled before start.", code="cancelled")
        http_req = urllib.request.Request(
            f"{self.base_url}/messages",
            data=self._build_body(request, stream=True),
            headers=self._headers(),
            method="POST",
        )
        chunks: list[str] = []
        in_tok: int | None = None
        out_tok: int | None = None
        started = time.perf_counter()
        ttft_ms: float | None = None
        deadline = time.monotonic() + max(0.1, float(request.timeout_s))

        try:
            with safe_urlopen(http_req, timeout=request.timeout_s) as resp:
                for raw_line in resp:
                    if _is_cancelled(active_cancel):
                        raise NormalizedLLMError("Stream cancelled.", code="cancelled")
                    if time.monotonic() >= deadline:
                        raise NormalizedLLMError(
                            "Anthropic stream exceeded deadline "
                            f"({request.timeout_s:.1f}s).",
                            code="timeout",
                            retryable=True,
                        )
                    line = raw_line.decode("utf-8", errors="replace").strip()
                    if not line.startswith("data:"):
                        continue
                    payload_str = line[5:].strip()
                    if not payload_str:
                        continue
                    try:
                        event = json.loads(payload_str)
                    except json.JSONDecodeError as exc:
                        raise NormalizedLLMError(
                            f"Invalid SSE JSON from Anthropic: {exc}",
                            code="invalid_response",
                        ) from exc
                    if not isinstance(event, dict):
                        continue
                    etype = event.get("type")
                    if etype == "message_start":
                        msg_usage = (event.get("message") or {}).get("usage")
                        if isinstance(msg_usage, dict):
                            in_tok = _parse_int(msg_usage.get("input_tokens"))
                    elif etype == "content_block_delta":
                        delta = event.get("delta")
                        if (
                            isinstance(delta, dict)
                            and delta.get("type") == "text_delta"
                        ):
                            piece = delta.get("text")
                            if isinstance(piece, str) and piece:
                                if ttft_ms is None:
                                    ttft_ms = (time.perf_counter() - started) * 1000.0
                                chunks.append(piece)
                                if on_token is not None:
                                    on_token(piece)
                    elif etype == "message_delta":
                        d_usage = event.get("usage")
                        if isinstance(d_usage, dict):
                            out_tok = _parse_int(d_usage.get("output_tokens"))
                    elif etype == "message_stop":
                        break
        except Exception as exc:
            raise normalize_http_error(
                exc, provider_name=self.name, secret_values=self._secrets()
            ) from exc

        text = "".join(chunks).strip()
        if not text:
            raise NormalizedLLMError(
                "Anthropic stream returned an empty response.", code="invalid_response"
            )
        return LLMResponse(
            text=text,
            input_tokens=in_tok or 0,
            output_tokens=out_tok or 0,
            estimated_cost_usd=None,
            cost_known=False,
            usage_known=(in_tok is not None or out_tok is not None),
            ttft_ms=ttft_ms,
        )


class GeminiProvider:
    """Dedicated adapter for Google Gemini REST API using x-goog-api-key header."""

    name = "gemini"
    is_external = True

    def __init__(
        self,
        *,
        model: str,
        base_url: str = "https://generativelanguage.googleapis.com/v1beta",
        api_key: str | None = None,
        max_output_tokens: int | None = None,
        allowed_endpoints: list[str] | None = None,
    ) -> None:
        self.model = model
        self._api_key = (api_key or "").strip() or None
        self._max_output_tokens = max_output_tokens
        self.base_url = validate_endpoint_url(
            base_url, allow_loopback=False, allowed_endpoints=allowed_endpoints
        )
        self.capabilities = ProviderCapabilities(
            streaming=True,
            model_listing=True,
            tool_calling=True,
            json_mode=True,
            is_local=False,
            requires_api_key=True,
            supports_custom_endpoint=False,
        )

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self._api_key:
            # Header avoids placing API keys in URL query strings or server logs.
            headers["x-goog-api-key"] = self._api_key
        return headers

    def _secrets(self) -> tuple[str, ...]:
        return (self._api_key,) if self._api_key else ()

    def _build_body(self, request: LLMRequest) -> bytes:
        body: dict[str, Any] = {
            "contents": [
                {"role": "user", "parts": [{"text": _build_user_content(request)}]}
            ]
        }
        gen_cfg: dict[str, Any] = {}
        max_tokens = _extract_max_tokens(request, self._max_output_tokens)
        if max_tokens is not None:
            gen_cfg["maxOutputTokens"] = max_tokens
        if request.temperature is not None:
            gen_cfg["temperature"] = request.temperature
        if gen_cfg:
            body["generationConfig"] = gen_cfg
        return json.dumps(body, ensure_ascii=False).encode("utf-8")

    def list_models(self, *, timeout_s: float = 5.0) -> list[ModelInfo]:
        req = urllib.request.Request(
            f"{self.base_url}/models", headers=self._headers(), method="GET"
        )
        try:
            with safe_urlopen(req, timeout=timeout_s) as resp:
                data = json.loads(resp.read(2_097_152).decode("utf-8"))
        except Exception as exc:
            raise normalize_http_error(
                exc, provider_name=self.name, secret_values=self._secrets()
            ) from exc
        items = data.get("models", []) if isinstance(data, dict) else []
        models: list[ModelInfo] = []
        for item in items:
            if not isinstance(item, dict):
                continue
            raw_name = str(item.get("name") or "").strip()
            if not raw_name:
                continue
            model_id = raw_name.removeprefix("models/")
            models.append(
                ModelInfo(
                    id=model_id,
                    name=str(item.get("displayName") or model_id),
                    context_length=_parse_int(item.get("inputTokenLimit")),
                )
            )
        return models

    def test_connection(self, *, timeout_s: float = 5.0) -> ConnectionTestResult:
        started = time.perf_counter()
        if not self._api_key:
            return ConnectionTestResult(
                ok=False,
                provider=self.name,
                model=self.model,
                status="auth_error",
                error_code="auth_error",
                message="API key is required for Google Gemini.",
            )
        try:
            models = self.list_models(timeout_s=timeout_s)
            ids = [m.id for m in models]
            latency_ms = (time.perf_counter() - started) * 1000.0
            status = (
                "ready"
                if (not self.model or not ids or self.model in ids)
                else "model_missing"
            )
            return ConnectionTestResult(
                ok=True,
                provider=self.name,
                model=self.model,
                status=status,
                latency_ms=latency_ms,
                models=ids[:100],
                message=f"Connected to Google Gemini ({len(ids)} model(s) listed).",
            )
        except NormalizedLLMError as exc:
            latency_ms = (time.perf_counter() - started) * 1000.0
            return ConnectionTestResult(
                ok=False,
                provider=self.name,
                model=self.model,
                status=exc.code,
                latency_ms=latency_ms,
                error_code=exc.code,
                message=redact_secrets(str(exc), self._secrets()),
            )

    @staticmethod
    def _extract_text(data: dict[str, Any]) -> str:
        candidates = data.get("candidates")
        if not isinstance(candidates, list) or not candidates:
            return ""
        content = (
            candidates[0].get("content") if isinstance(candidates[0], dict) else None
        )
        parts = content.get("parts") if isinstance(content, dict) else None
        if not isinstance(parts, list):
            return ""
        return "".join(
            str(p.get("text", ""))
            for p in parts
            if isinstance(p, dict) and p.get("text")
        )

    def generate(self, request: LLMRequest) -> LLMResponse:
        if _is_cancelled(request.cancel_event):
            raise NormalizedLLMError(
                "Request cancelled before start.", code="cancelled"
            )
        encoded_model = urllib.parse.quote(self.model, safe=".-_")
        endpoint = f"{self.base_url}/models/{encoded_model}:generateContent"
        http_req = urllib.request.Request(
            endpoint,
            data=self._build_body(request),
            headers=self._headers(),
            method="POST",
        )
        try:
            with safe_urlopen(http_req, timeout=request.timeout_s) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except Exception as exc:
            raise normalize_http_error(
                exc, provider_name=self.name, secret_values=self._secrets()
            ) from exc

        text = self._extract_text(data if isinstance(data, dict) else {}).strip()
        if not text:
            raise NormalizedLLMError(
                "Gemini returned empty candidate text.", code="invalid_response"
            )
        usage = data.get("usageMetadata") if isinstance(data, dict) else None
        in_tok = (
            _parse_int(usage.get("promptTokenCount"))
            if isinstance(usage, dict)
            else None
        )
        out_tok = (
            _parse_int(usage.get("candidatesTokenCount"))
            if isinstance(usage, dict)
            else None
        )
        return LLMResponse(
            text=text,
            input_tokens=in_tok or 0,
            output_tokens=out_tok or 0,
            estimated_cost_usd=None,
            cost_known=False,
            usage_known=(in_tok is not None or out_tok is not None),
            raw_usage=usage if isinstance(usage, dict) else None,
        )

    def generate_stream(
        self,
        request: LLMRequest,
        *,
        on_token: Callable[[str], None] | None = None,
        cancel_event: Any = None,
    ) -> LLMResponse:
        active_cancel = (
            cancel_event if cancel_event is not None else request.cancel_event
        )
        if _is_cancelled(active_cancel):
            raise NormalizedLLMError("Stream cancelled before start.", code="cancelled")
        encoded_model = urllib.parse.quote(self.model, safe=".-_")
        endpoint = (
            f"{self.base_url}/models/{encoded_model}:streamGenerateContent?alt=sse"
        )
        http_req = urllib.request.Request(
            endpoint,
            data=self._build_body(request),
            headers=self._headers(),
            method="POST",
        )
        chunks: list[str] = []
        in_tok: int | None = None
        out_tok: int | None = None
        started = time.perf_counter()
        ttft_ms: float | None = None
        deadline = time.monotonic() + max(0.1, float(request.timeout_s))

        try:
            with safe_urlopen(http_req, timeout=request.timeout_s) as resp:
                for raw_line in resp:
                    if _is_cancelled(active_cancel):
                        raise NormalizedLLMError("Stream cancelled.", code="cancelled")
                    if time.monotonic() >= deadline:
                        raise NormalizedLLMError(
                            "Gemini stream exceeded deadline "
                            f"({request.timeout_s:.1f}s).",
                            code="timeout",
                            retryable=True,
                        )
                    line = raw_line.decode("utf-8", errors="replace").strip()
                    if not line.startswith("data:"):
                        continue
                    payload_str = line[5:].strip()
                    if not payload_str or payload_str == "[DONE]":
                        continue
                    try:
                        chunk = json.loads(payload_str)
                    except json.JSONDecodeError as exc:
                        raise NormalizedLLMError(
                            f"Invalid SSE JSON from Gemini: {exc}",
                            code="invalid_response",
                        ) from exc
                    if not isinstance(chunk, dict):
                        continue
                    piece = self._extract_text(chunk)
                    if piece:
                        if ttft_ms is None:
                            ttft_ms = (time.perf_counter() - started) * 1000.0
                        chunks.append(piece)
                        if on_token is not None:
                            on_token(piece)
                    usage = chunk.get("usageMetadata")
                    if isinstance(usage, dict):
                        in_tok = _parse_int(usage.get("promptTokenCount"))
                        out_tok = _parse_int(usage.get("candidatesTokenCount"))
        except Exception as exc:
            raise normalize_http_error(
                exc, provider_name=self.name, secret_values=self._secrets()
            ) from exc

        text = "".join(chunks).strip()
        if not text:
            raise NormalizedLLMError(
                "Gemini stream returned an empty response.", code="invalid_response"
            )
        return LLMResponse(
            text=text,
            input_tokens=in_tok or 0,
            output_tokens=out_tok or 0,
            estimated_cost_usd=None,
            cost_known=False,
            usage_known=(in_tok is not None or out_tok is not None),
            ttft_ms=ttft_ms,
        )
