"""Frozen contracts and configurable autonomy limits for the AAE agent."""

import math
from dataclasses import dataclass
from typing import Any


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


@dataclass(frozen=True)
class EvidenceRef:
    """Verified numeric or categorical fact produced by a deterministic tool."""

    id: str
    label: str
    value: Any
    display: str
    source: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "label": self.label,
            "value": self.value,
            "display": self.display,
            "source": self.source,
        }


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
