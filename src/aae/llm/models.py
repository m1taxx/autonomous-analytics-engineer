"""Plain Python data contracts for the AAE LLM Gateway."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ProviderCapabilities:
    """Declared feature flags for a configured LLM provider."""

    streaming: bool = False
    model_listing: bool = False
    tool_calling: bool = False
    json_mode: bool = False
    is_local: bool = False
    requires_api_key: bool = False
    supports_custom_endpoint: bool = False
    max_context_tokens: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "streaming": self.streaming,
            "model_listing": self.model_listing,
            "tool_calling": self.tool_calling,
            "json_mode": self.json_mode,
            "is_local": self.is_local,
            "requires_api_key": self.requires_api_key,
            "supports_custom_endpoint": self.supports_custom_endpoint,
            "max_context_tokens": self.max_context_tokens,
        }


@dataclass(frozen=True)
class ProviderConfig:
    """Typed configuration for a single LLM provider instance."""

    provider_id: str
    model: str
    base_url: str
    api_key: str | None = None
    timeout_s: float = 60.0
    max_output_tokens: int | None = None
    keep_alive: str | None = None
    extra_headers: dict[str, str] = field(default_factory=dict)

    def to_public_dict(self) -> dict[str, Any]:
        """Serialize non-secret config fields safely for UI/API responses."""
        return {
            "provider_id": self.provider_id,
            "model": self.model,
            "base_url": self.base_url,
            "api_key_configured": bool(self.api_key and self.api_key.strip()),
            "timeout_s": self.timeout_s,
            "max_output_tokens": self.max_output_tokens,
        }


@dataclass(frozen=True)
class ModelInfo:
    """Model metadata returned by a provider's model-listing endpoint."""

    id: str
    name: str | None = None
    context_length: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name or self.id,
            "context_length": self.context_length,
        }


@dataclass(frozen=True)
class ConnectionTestResult:
    """Normalized outcome of probing a provider's availability."""

    ok: bool
    provider: str
    model: str
    status: str
    latency_ms: float = 0.0
    models: list[str] = field(default_factory=list)
    error_code: str | None = None
    message: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "provider": self.provider,
            "model": self.model,
            "status": self.status,
            "latency_ms": round(self.latency_ms, 2),
            "models": list(self.models),
            "error_code": self.error_code,
            "message": self.message,
        }


class NormalizedLLMError(RuntimeError):
    """Error raised by LLM adapters with a stable, redacted error code."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "provider_error",
        status_code: int | None = None,
        retryable: bool = False,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.status_code = status_code
        self.retryable = retryable


@dataclass(frozen=True)
class UsageRecord:
    """Audit and cost metadata recorded for every gateway call."""

    provider: str
    model: str
    latency_ms: float
    input_tokens: int
    output_tokens: int
    estimated_cost_usd: float | None = 0.0
    total_tokens: int | None = None
    ttft_ms: float | None = None
    llm_calls: int = 1
    fallback_reason: str | None = None
    synthesis_mode: str | None = None
    verified: bool | None = None
    cost_known: bool = False
    usage_known: bool = False

    def __post_init__(self) -> None:
        if self.total_tokens is None:
            computed = self.input_tokens + self.output_tokens
            object.__setattr__(self, "total_tokens", computed)

    def to_dict(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "model": self.model,
            "latency_ms": round(self.latency_ms, 2),
            "ttft_ms": round(self.ttft_ms, 2) if self.ttft_ms is not None else None,
            "input_tokens": self.input_tokens if self.usage_known else None,
            "output_tokens": self.output_tokens if self.usage_known else None,
            "total_tokens": (self.total_tokens if self.usage_known else None),
            "estimated_cost_usd": (
                round(self.estimated_cost_usd, 6)
                if self.cost_known and self.estimated_cost_usd is not None
                else None
            ),
            "cost_known": self.cost_known,
            "usage_known": self.usage_known,
            "llm_calls": self.llm_calls,
            "fallback_reason": self.fallback_reason,
            "synthesis_mode": self.synthesis_mode,
            "verified": self.verified,
        }


@dataclass(frozen=True)
class LLMRequest:
    """Sanitized request payload passed to an LLM provider."""

    task_type: str
    prompt: str
    payload: dict[str, Any]
    timeout_s: float
    num_predict: int | None = None
    num_ctx: int | None = None
    keep_alive: str | None = None
    cancel_event: Any = None
    max_tokens: int | None = None
    temperature: float | None = None
    response_schema: dict[str, Any] | None = None


@dataclass(frozen=True)
class LLMResponse:
    """Raw response returned by an LLM provider."""

    text: str
    input_tokens: int = 0
    output_tokens: int = 0
    estimated_cost_usd: float | None = None
    cost_known: bool = False
    usage_known: bool = False
    ttft_ms: float | None = None
    raw_usage: dict[str, Any] | None = None
    finish_reason: str | None = None


@dataclass(frozen=True)
class SummaryResult:
    """Final result returned by LLMGateway.generate_summary()."""

    summary: str
    used_fallback: bool
    fallback_reason: str | None
    usage: UsageRecord
