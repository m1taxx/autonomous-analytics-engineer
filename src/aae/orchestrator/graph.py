"""Deterministic LangGraph StateGraph orchestrator for AAE workflows."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

from langgraph.graph import END, START, StateGraph

from aae.analytics import (
    compute_cohort_retention,
    compute_retention_from_flags,
    evaluate_ab_experiment,
    load_analytics_table,
    run_autonomous_eda,
)
from aae.cli_helpers import summary_to_dict
from aae.data import profile_csv, profile_excel
from aae.llm import DisabledProvider, LLMGateway, LLMProvider
from aae.orchestrator.state import VALID_TASKS, WorkflowState
from aae.reporting import (
    ab_report_to_dict,
    autonomous_report_to_dict,
    profile_to_dict,
    retention_to_dict,
    validation_report_to_dict,
)
from aae.validation import schema_from_dict, validate_table_schema


def _append_step(state: WorkflowState, step: str) -> list[str]:
    return [*state.get("executed_steps", []), step]


def _append_error(state: WorkflowState, step: str, exc: Exception) -> list[str]:
    message = f"{step}: {type(exc).__name__}: {exc}"
    return [*state.get("errors", []), message]


def _profile_node(state: WorkflowState) -> dict[str, Any]:
    steps = _append_step(state, "profile")
    try:
        task = state.get("task", "profile")
        if task not in VALID_TASKS:
            allowed = ", ".join(sorted(VALID_TASKS))
            raise ValueError(f"Invalid task '{task}'. Allowed: {allowed}.")

        raw_path = state.get("file_path")
        if not raw_path:
            raise ValueError("file_path is required.")
        path = Path(raw_path)
        if path.suffix.lower() == ".xlsx":
            profile = profile_excel(path, sheet_name=state.get("sheet_name"))
        else:
            profile = profile_csv(path)
        return {
            "profile_report": profile_to_dict(profile),
            "executed_steps": steps,
        }
    except Exception as exc:
        return {
            "errors": _append_error(state, "profile", exc),
            "executed_steps": steps,
        }


def _validate_node(state: WorkflowState) -> dict[str, Any]:
    steps = _append_step(state, "validate")
    try:
        raw_schema = state.get("schema")
        if not raw_schema:
            raise ValueError("schema dict is required for validation.")
        schema = schema_from_dict(raw_schema)
        table = load_analytics_table(
            state["file_path"], sheet_name=state.get("sheet_name")
        )
        report = validate_table_schema(table, schema)
        return {
            "validation_report": validation_report_to_dict(report),
            "executed_steps": steps,
        }
    except Exception as exc:
        return {
            "errors": _append_error(state, "validate", exc),
            "executed_steps": steps,
        }


def _ab_node(state: WorkflowState) -> dict[str, Any]:
    steps = _append_step(state, "ab")
    try:
        params = state.get("ab_params") or {}
        table = load_analytics_table(
            state["file_path"], sheet_name=state.get("sheet_name")
        )
        report = evaluate_ab_experiment(
            table,
            group_column=params["group_column"],
            control_group=params["control_group"],
            treatment_group=params["treatment_group"],
            proportion_metrics=params.get("proportion_metrics", ()),
            continuous_metrics=params.get("continuous_metrics", ()),
            expected_ratio=params.get("expected_ratio"),
            alpha=params.get("alpha", 0.05),
            correction_method=params.get("correction_method", "holm"),
        )
        return {
            "ab_report": ab_report_to_dict(report),
            "executed_steps": steps,
        }
    except Exception as exc:
        return {
            "errors": _append_error(state, "ab", exc),
            "executed_steps": steps,
        }


def _retention_node(state: WorkflowState) -> dict[str, Any]:
    steps = _append_step(state, "retention")
    try:
        params = state.get("retention_params") or {}
        table = load_analytics_table(
            state["file_path"], sheet_name=state.get("sheet_name")
        )
        if "flag_columns" in params and params["flag_columns"] is not None:
            report = compute_retention_from_flags(
                table,
                params["flag_columns"],
                cohort_column=params.get("cohort_column"),
            )
        else:
            report = compute_cohort_retention(
                table,
                user_column=params["user_column"],
                cohort_column=params["cohort_column"],
                event_column=params.get("event_column"),
                offset_column=params.get("offset_column"),
                windows=params.get("windows", (1, 7)),
            )
        return {
            "retention_report": retention_to_dict(report),
            "executed_steps": steps,
        }
    except Exception as exc:
        return {
            "errors": _append_error(state, "retention", exc),
            "executed_steps": steps,
        }


def _route_after_profile(state: WorkflowState) -> str:
    if state.get("errors"):
        return END
    if state.get("schema") is not None:
        return "validate"
    return _route_to_task_or_summary(state)


def _route_after_validate(state: WorkflowState) -> str:
    if state.get("errors"):
        return END
    validation = state.get("validation_report") or {}
    if not validation.get("is_valid", False):
        return END
    return _route_to_task_or_summary(state)


def _autonomous_node(state: WorkflowState) -> dict[str, Any]:
    steps = _append_step(state, "autonomous")
    try:
        table = load_analytics_table(
            state["file_path"], sheet_name=state.get("sheet_name")
        )
        report = run_autonomous_eda(table, question=state.get("question"))
        return {
            "autonomous_report": autonomous_report_to_dict(report),
            "executed_steps": steps,
        }
    except Exception as exc:
        return {
            "errors": _append_error(state, "autonomous", exc),
            "executed_steps": steps,
        }


def _route_to_task_or_summary(state: WorkflowState) -> str:
    task = state.get("task", "profile")
    if task == "ab":
        return "ab"
    if task == "retention":
        return "retention"
    if task == "autonomous":
        return "autonomous"
    if state.get("summarize"):
        return "summarize"
    return END


def _route_after_analytics(state: WorkflowState) -> str:
    if state.get("errors"):
        return END
    if state.get("summarize"):
        return "summarize"
    return END


def build_analytics_graph(
    *,
    llm_provider_factory: Callable[[], LLMProvider] | None = None,
) -> Any:
    """Compile and return the deterministic AAE LangGraph workflow."""

    def _summarize_node(state: WorkflowState) -> dict[str, Any]:
        steps = _append_step(state, "summarize")
        try:
            provider = (
                llm_provider_factory()
                if llm_provider_factory is not None
                else DisabledProvider()
            )
            gateway = LLMGateway(provider)
            if state.get("autonomous_report") is not None:
                result = gateway.generate_autonomous_summary(
                    state["autonomous_report"]
                )
            elif state.get("ab_report") is not None:
                result = gateway.generate_ab_summary(state["ab_report"])
            elif state.get("retention_report") is not None:
                result = gateway.generate_retention_summary(state["retention_report"])
            else:
                result = gateway.generate_summary(state.get("profile_report") or {})
            return {
                "summary": summary_to_dict(result),
                "executed_steps": steps,
            }
        except Exception as exc:
            return {
                "errors": _append_error(state, "summarize", exc),
                "executed_steps": steps,
            }

    builder: StateGraph[WorkflowState] = StateGraph(WorkflowState)
    builder.add_node("profile", _profile_node)
    builder.add_node("validate", _validate_node)
    builder.add_node("ab", _ab_node)
    builder.add_node("retention", _retention_node)
    builder.add_node("autonomous", _autonomous_node)
    builder.add_node("summarize", _summarize_node)

    builder.add_edge(START, "profile")
    builder.add_conditional_edges(
        "profile",
        _route_after_profile,
        {
            "validate": "validate",
            "ab": "ab",
            "retention": "retention",
            "autonomous": "autonomous",
            "summarize": "summarize",
            END: END,
        },
    )
    builder.add_conditional_edges(
        "validate",
        _route_after_validate,
        {
            "ab": "ab",
            "retention": "retention",
            "autonomous": "autonomous",
            "summarize": "summarize",
            END: END,
        },
    )
    builder.add_conditional_edges(
        "ab",
        _route_after_analytics,
        {"summarize": "summarize", END: END},
    )
    builder.add_conditional_edges(
        "retention",
        _route_after_analytics,
        {"summarize": "summarize", END: END},
    )
    builder.add_conditional_edges(
        "autonomous",
        _route_after_analytics,
        {"summarize": "summarize", END: END},
    )
    builder.add_edge("summarize", END)
    return builder.compile()


def run_analytics_workflow(
    file_path: str | Path,
    *,
    task: str = "profile",
    sheet_name: str | int | None = None,
    question: str | None = None,
    schema: dict[str, Any] | None = None,
    ab_params: dict[str, Any] | None = None,
    retention_params: dict[str, Any] | None = None,
    summarize: bool = False,
    llm_provider_factory: Callable[[], LLMProvider] | None = None,
) -> WorkflowState:
    """Execute the compiled AAE LangGraph workflow and return final plain state."""
    graph = build_analytics_graph(llm_provider_factory=llm_provider_factory)
    initial_state: WorkflowState = {
        "file_path": str(file_path),
        "sheet_name": sheet_name,
        "task": task,
        "question": question,
        "schema": schema,
        "ab_params": ab_params,
        "retention_params": retention_params,
        "summarize": summarize,
        "profile_report": None,
        "validation_report": None,
        "ab_report": None,
        "retention_report": None,
        "autonomous_report": None,
        "summary": None,
        "errors": [],
        "executed_steps": [],
    }
    return graph.invoke(initial_state)


def run_autonomous_workflow(
    file_path: str | Path,
    *,
    question: str | None = None,
    sheet_name: str | int | None = None,
    schema: dict[str, Any] | None = None,
    summarize: bool = False,
    llm_provider_factory: Callable[[], LLMProvider] | None = None,
) -> WorkflowState:
    """Execute the autonomous EDA workflow through LangGraph."""
    return run_analytics_workflow(
        file_path,
        task="autonomous",
        sheet_name=sheet_name,
        question=question,
        schema=schema,
        summarize=summarize,
        llm_provider_factory=llm_provider_factory,
    )
