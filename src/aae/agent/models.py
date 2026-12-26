"""Frozen contracts and configurable autonomy limits for the AAE agent."""

import math
import os
import threading
import time
from dataclasses import dataclass, field
from typing import Any

FAST_BUDGET_CHOICES: tuple[int, ...] = (60, 90, 120)
DEFAULT_FAST_BUDGET_S = 90.0
DEFAULT_DEEP_BUDGET_S = 120.0
MAX_DEEP_BUDGET_S = 600.0


def resolve_fast_budget_s(explicit: float | int | None = None) -> float:
    """Resolve Fast Mode global budget from explicit arg or AAE_FAST_BUDGET_S."""
    if explicit is not None:
        val = int(explicit)
        if val not in FAST_BUDGET_CHOICES:
            raise ValueError(
                f"Fast Mode budget must be one of {FAST_BUDGET_CHOICES}, "
                f"got {explicit}."
            )
        return float(val)
    raw = os.getenv("AAE_FAST_BUDGET_S", "").strip()
    if raw:
        try:
            val = int(raw)
        except ValueError:
            return DEFAULT_FAST_BUDGET_S
        if val in FAST_BUDGET_CHOICES:
            return float(val)
    return DEFAULT_FAST_BUDGET_S


@dataclass(frozen=True)
class AgentLimits:
    """Configurable safety limits bounding agent autonomy."""

    max_iterations: int = 5
    max_tool_calls: int = 10
    max_plan_retries: int = 2
    timeout_s: float = 120.0
    max_history: int = 20
    llm_timeout_s: float = 30.0

    def __post_init__(self) -> None:
        if self.max_iterations < 1:
            raise ValueError("max_iterations must be >= 1.")
        if self.max_tool_calls < 1:
            raise ValueError("max_tool_calls must be >= 1.")
        if self.max_plan_retries < 0:
            raise ValueError("max_plan_retries must be >= 0.")
        for name in ("timeout_s", "llm_timeout_s"):
            value = getattr(self, name)
            if not math.isfinite(value) or value <= 0:
                raise ValueError(f"{name} must be finite and > 0.")
        if self.max_history < 0:
            raise ValueError("max_history must be >= 0.")


def normalize_research_mode(mode: str | None) -> str:
    """Normalize research mode to 'fast' (default), 'deep', or 'deterministic'."""
    if not mode:
        return "fast"
    normalized = str(mode).strip().lower()
    if normalized == "deep":
        return "deep"
    if normalized in {"deterministic", "det", "baseline"}:
        return "deterministic"
    return "fast"


def research_mode_limits(
    mode: str | None,
    base: AgentLimits | None = None,
    *,
    fast_timeout_s: float | int | None = None,
) -> AgentLimits:
    """Return AgentLimits tuned for Fast, Deep Research, or Deterministic mode."""
    normalized = normalize_research_mode(mode)
    if normalized == "deterministic":
        timeout_s = min(base.timeout_s, 60.0) if base else 60.0
        return AgentLimits(
            max_iterations=1,
            max_tool_calls=6,
            max_plan_retries=0,
            timeout_s=timeout_s,
            max_history=6,
            llm_timeout_s=1.0,
        )
    if normalized == "deep":
        # Match the configurable 600-second ceiling exposed in AI Settings.
        timeout_s = (
            min(base.timeout_s, MAX_DEEP_BUDGET_S)
            if base else DEFAULT_DEEP_BUDGET_S
        )
        # Respect user-configured llm_timeout_s from AI Settings, capped only
        # by the global turn deadline.
        llm_timeout_s = (
            min(base.llm_timeout_s, timeout_s) if base else min(timeout_s, 60.0)
        )
        return AgentLimits(
            max_iterations=5,
            max_tool_calls=10,
            max_plan_retries=2,
            timeout_s=timeout_s,
            max_history=12,
            llm_timeout_s=llm_timeout_s,
        )
    if fast_timeout_s is not None:
        timeout_s = resolve_fast_budget_s(fast_timeout_s)
    elif base is not None and float(base.timeout_s) in {
        float(v) for v in FAST_BUDGET_CHOICES
    }:
        timeout_s = float(base.timeout_s)
    else:
        configured_fast = resolve_fast_budget_s(None)
        timeout_s = min(base.timeout_s, configured_fast) if base else configured_fast
    # Fast Mode uses LLM-driven planning with tight iteration limits while
    # respecting the user-configured llm_timeout_s up to the global budget.
    llm_timeout_s = (
        min(base.llm_timeout_s, timeout_s) if base else min(timeout_s, 60.0)
    )
    return AgentLimits(
        max_iterations=2,
        max_tool_calls=2,
        max_plan_retries=1,
        timeout_s=timeout_s,
        max_history=6,
        llm_timeout_s=llm_timeout_s,
    )


@dataclass
class ExecutionBudget:
    """Single global deadline and cancellation signal shared across an agent turn."""

    timeout_s: float
    cancel_event: threading.Event = field(default_factory=threading.Event)
    started_at: float = field(default_factory=time.monotonic)

    @property
    def deadline(self) -> float:
        return self.started_at + max(0.0, float(self.timeout_s))

    def elapsed(self) -> float:
        return max(0.0, time.monotonic() - self.started_at)

    def remaining(self) -> float:
        return max(0.0, self.deadline - time.monotonic())

    def is_cancelled(self) -> bool:
        return self.cancel_event.is_set()

    def is_exhausted(self) -> bool:
        return self.remaining() <= 0.0

    def cancel(self) -> None:
        self.cancel_event.set()

    def research_window(
        self, llm_timeout_s: float, *, reserve_fraction: float = 0.35
    ) -> "ExecutionBudget":
        """Reserve synthesis time up front, sharing the original cancellation."""
        if not 0.0 <= reserve_fraction < 1.0:
            raise ValueError("reserve_fraction must be in [0, 1).")
        reserve = min(float(llm_timeout_s), self.timeout_s * reserve_fraction)
        return ExecutionBudget(
            timeout_s=self.timeout_s - reserve,
            cancel_event=self.cancel_event,
            started_at=self.started_at,
        )

    def step_timeout(self, cap_s: float) -> float:
        """Return bounded timeout for the next nested step."""
        rem = self.remaining()
        if rem <= 0.0:
            return 0.0
        return min(float(cap_s), rem)


@dataclass(frozen=True)
class EvidenceRef:
    """Verified numeric or categorical fact produced by a deterministic tool."""

    id: str
    label: str
    value: Any
    display: str
    source: str
    metric: str | None = None
    group: str | None = None
    unit: str | None = None
    conditions: str | None = None
    source_step_id: str | None = None
    execution_id: str | None = None
    dataset_fingerprint: str | None = None
    base_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "id": self.id,
            "label": self.label,
            "value": self.value,
            "display": self.display,
            "source": self.source,
        }
        if self.metric is not None:
            payload["metric"] = self.metric
        if self.group is not None:
            payload["group"] = self.group
        if self.unit is not None:
            payload["unit"] = self.unit
        if self.conditions is not None:
            payload["conditions"] = self.conditions
        for key in ("source_step_id", "execution_id", "dataset_fingerprint", "base_id"):
            value = getattr(self, key)
            if value is not None:
                payload[key] = value
        return payload


@dataclass(frozen=True)
class PlannedToolCall:
    """Validated tool call planned by the agent."""

    tool: str
    params: dict[str, Any]


@dataclass(frozen=True)
class ToolExecutionRecord:
    """Execution status emitted for an allowlisted tool call."""

    tool: str
    status: str
    summary: str

    def to_dict(self) -> dict[str, str]:
        return {
            "tool": self.tool,
            "status": self.status,
            "summary": self.summary,
        }


@dataclass(frozen=True)
class ValidationCheck:
    """Single deterministic check executed by ResultValidator."""

    name: str
    status: str  # "ok" | "warn" | "error"
    message: str

    def to_dict(self) -> dict[str, str]:
        return {
            "name": self.name,
            "status": self.status,
            "message": self.message,
        }
