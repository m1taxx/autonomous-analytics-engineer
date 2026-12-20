"""Typed plain-data workflow state for the LangGraph orchestrator."""

from typing import Any, Literal, TypedDict

WorkflowTask = Literal["profile", "ab", "retention", "autonomous"]
VALID_TASKS: frozenset[str] = frozenset({"profile", "ab", "retention", "autonomous"})


class WorkflowState(TypedDict, total=False):
    """Plain Python state passed across orchestrator graph nodes.

    Contains only scalars, dicts, lists, and strings (no DataFrames or DB objects).
    """

    file_path: str
    sheet_name: str | int | None
    task: str
    question: str | None
    schema: dict[str, Any] | None
    ab_params: dict[str, Any] | None
    retention_params: dict[str, Any] | None
    summarize: bool

    profile_report: dict[str, Any] | None
    validation_report: dict[str, Any] | None
    ab_report: dict[str, Any] | None
    retention_report: dict[str, Any] | None
    autonomous_report: dict[str, Any] | None
    summary: dict[str, Any] | None

    errors: list[str]
    executed_steps: list[str]
