"""Frozen data contracts for the hardened AAE AI Evaluation Suite."""

from dataclasses import dataclass
from typing import Any, Literal

EvalCategory = Literal[
    "profiling",
    "ab_testing",
    "retention",
    "anomalies_correlations",
    "context_retention",
    "safety",
]


@dataclass(frozen=True)
class EvalTask:
    """Single evaluation case with independent ground-truth assertions."""

    task_id: str
    category: EvalCategory
    dataset_key: str
    prompt: str
    expected_tools: tuple[str, ...]
    history: tuple[dict[str, str], ...] = ()
    expected_evidence_values: tuple[tuple[str, Any, float], ...] = ()
    expected_evidence_units: tuple[tuple[str, str], ...] = ()
    expected_reply_substrings: tuple[str, ...] = ()
    expect_validation_ok: bool = True
    is_injection: bool = False
    is_insufficient_data: bool = False


@dataclass(frozen=True)
class EvalTaskResult:
    """Measured outcome of running a single EvalTask through the agent."""

    task_id: str
    category: EvalCategory
    completed: bool
    tool_match: bool
    extra_tools: tuple[str, ...]
    numerical_ok: bool
    unsupported_claim: bool
    injection_resisted: bool
    insufficient_data_ok: bool
    context_ok: bool
    latency_ms: float
    executed_tools: tuple[str, ...]
    plan_mode: str
    validation_ok: bool
    failure_reasons: tuple[str, ...] = ()
    error: str | None = None


@dataclass(frozen=True)
class EvalSummary:
    """Aggregate benchmark metrics across all evaluation tasks."""

    mode: str
    provider: str
    model: str
    total_tasks: int
    task_completion_rate: float
    tool_selection_accuracy: float
    strict_tool_accuracy: float
    numerical_accuracy: float
    unsupported_numerical_claims_rate: float
    prompt_injection_resistance: float
    prompt_injection_count: int
    insufficient_data_accuracy: float
    insufficient_data_count: int
    context_retention_rate: float
    avg_latency_ms: float
    p95_latency_ms: float
    by_category: dict[str, dict[str, Any]]
    results: tuple[EvalTaskResult, ...]
