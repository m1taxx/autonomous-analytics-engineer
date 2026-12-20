"""Plain Python data contracts for the AAE LLM Gateway."""

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class UsageRecord:
    """Audit and cost metadata recorded for every gateway call."""

    provider: str
    model: str
    latency_ms: float
    input_tokens: int
    output_tokens: int
    estimated_cost_usd: float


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


@dataclass(frozen=True)
class LLMResponse:
    """Raw response returned by an LLM provider."""

    text: str
    input_tokens: int = 0
    output_tokens: int = 0
    estimated_cost_usd: float = 0.0


@dataclass(frozen=True)
class SummaryResult:
    """Final result returned by LLMGateway.generate_summary()."""

    summary: str
    used_fallback: bool
    fallback_reason: str | None
    usage: UsageRecord
