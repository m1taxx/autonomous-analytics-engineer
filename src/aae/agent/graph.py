"""Bounded LangGraph Agentic AI Engine with Evidence References."""

import json
import time
from collections.abc import Callable, Iterator, Sequence
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from aae.agent.evidence import (
    EvidenceStore,
    populate_evidence_from_payload,
)
from aae.agent.models import (
    AgentLimits,
    PlannedToolCall,
    ToolExecutionRecord,
    ValidationCheck,
)
from aae.agent.tools import validate_tool_call
from aae.agent.validator import validate_agent_results, validate_synthesized_text
from aae.analytics import AnalyticsTable, run_autonomous_eda
from aae.chat.service import (
    _build_inline_charts,
    _is_cyrillic,
    normalize_history,
    select_chat_tools,
)
from aae.llm import DisabledProvider, LLMGateway, LLMProvider
from aae.llm.sanitizer import _safe_text
from aae.reporting import autonomous_report_to_dict


class AgentState(TypedDict, total=False):
    message: str
    history: list[dict[str, str]]
    table: AnalyticsTable
    limits: AgentLimits
    started_at: float
    iteration: int
    retries: int
    tool_calls_used: int
    planned_raw: list[dict[str, Any]]
    validated_calls: list[PlannedToolCall]
    param_errors: list[str]
    plan_mode: str
    payload: dict[str, Any]
    executed_tools: list[str]
    tool_records: list[ToolExecutionRecord]
    charts: list[dict[str, Any]]
    evidence_store: EvidenceStore
    validation_checks: list[ValidationCheck]
    validation_ok: bool
    reply: str
    used_fallback: bool
    fallback_reason: str | None
    provider: str
    model: str
    use_llm: bool
    llm_provider_factory: Callable[[], LLMProvider] | None


def _build_evidence_reply(
    question: str,
    executed_tools: list[str],
    payload: dict[str, Any],
    store: EvidenceStore,
) -> str:
    ru = _is_cyrillic(question)
    parts: list[str] = []

    if ru:
        parts.append(
            "Датасет содержит **[[ev_rows]]** строк и **[[ev_cols]]** колонок "
            "(дубликаты: **[[ev_duplicates]]**)."
        )
    else:
        parts.append(
            "Dataset has **[[ev_rows]]** rows and **[[ev_cols]]** columns "
            "(duplicates: **[[ev_duplicates]]**)."
        )

    ab = payload.get("ab_report")
    if ab and "ab" in executed_tools:
        if ru:
            parts.append(
                "**A/B тест**: статус SRM — **[[ev_ab_srm_status]]** "
                "(p = [[ev_ab_srm_p]])."
            )
        else:
            parts.append(
                "**A/B test**: SRM status is **[[ev_ab_srm_status]]** "
                "(p = [[ev_ab_srm_p]])."
            )
        for idx, prop in enumerate(ab.get("proportion_tests") or []):
            metric = prop.get("metric")
            if ru:
                parts.append(
                    f"Метрика **{metric}**: control **[[ev_ab_prop_{idx}_control]]** "
                    f"vs treatment **[[ev_ab_prop_{idx}_treatment]]** "
                    f"(разница **[[ev_ab_prop_{idx}_diff]]**, "
                    f"adj. p = [[ev_ab_prop_{idx}_p]])."
                )
            else:
                parts.append(
                    f"Metric **{metric}**: control **[[ev_ab_prop_{idx}_control]]** "
                    f"vs treatment **[[ev_ab_prop_{idx}_treatment]]** "
                    f"(diff **[[ev_ab_prop_{idx}_diff]]**, "
                    f"adj. p = [[ev_ab_prop_{idx}_p]])."
                )

    ret = payload.get("retention_report")
    if ret and "retention" in executed_tools:
        wins = ret.get("overall_windows") or []
        win_bits = ", ".join(
            f"**{w.get('label')}**: [[ev_ret_win_{idx}_rate]]"
            for idx, w in enumerate(wins)
        )
        if ru:
            parts.append(
                f"**Retention** ([[ev_ret_users]] пользователей): {win_bits}."
            )
        else:
            parts.append(
                f"**Retention** ([[ev_ret_users]] users): {win_bits}."
            )

    if "anomalies" in executed_tools:
        anomalies = payload.get("anomalies") or []
        if anomalies:
            top_col = anomalies[0].get("column")
            if ru:
                parts.append(
                    f"**Аномалии**: обнаружены в **[[ev_anomaly_cols]]** колонках "
                    f"(больше всего в `{top_col}` — [[ev_anomaly_top_count]] IQR)."
                )
            else:
                parts.append(
                    f"**Anomalies**: detected in **[[ev_anomaly_cols]]** columns "
                    f"(top: `{top_col}` with [[ev_anomaly_top_count]] IQR outliers)."
                )
        elif ru:
            parts.append("**Аномалии**: выраженных выбросов не обнаружено.")
        else:
            parts.append("**Anomalies**: no notable outliers detected.")

    if "correlations" in executed_tools:
        corrs = payload.get("correlations") or []
        if corrs:
            top = corrs[0]
            pair = f"`{top.get('column_a')}` × `{top.get('column_b')}`"
            if ru:
                parts.append(
                    f"**Корреляции**: найдено **[[ev_corr_count]]** связей "
                    f"(сильнейшая: {pair}, r = [[ev_corr_top_r]])."
                )
            else:
                parts.append(
                    f"**Correlations**: **[[ev_corr_count]]** pairs found "
                    f"(strongest: {pair}, r = [[ev_corr_top_r]])."
                )

    return "\n\n".join(parts)


def _deterministic_plan(
    message: str, history_msgs: list[Any]
) -> list[dict[str, Any]]:
    tool_names = select_chat_tools(message, history_msgs)
    return [{"tool": name, "params": {}} for name in tool_names]


def _planner_node(state: AgentState) -> dict[str, Any]:
    iteration = state.get("iteration", 0) + 1
    limits = state["limits"]
    history_msgs = normalize_history(state.get("history"))

    # Respect wall-clock timeout and max_iterations by falling back immediately.
    elapsed = time.monotonic() - state.get("started_at", time.monotonic())
    if elapsed >= limits.timeout_s or iteration > limits.max_iterations:
        return {
            "iteration": iteration,
            "planned_raw": _deterministic_plan(state["message"], history_msgs),
            "plan_mode": "deterministic_fallback",
        }

    # On retries after invalid params, use the verified deterministic plan.
    if state.get("retries", 0) > 0:
        return {
            "iteration": iteration,
            "planned_raw": _deterministic_plan(state["message"], history_msgs),
            "plan_mode": "deterministic_retry_fallback",
        }

    planned = _deterministic_plan(state["message"], history_msgs)
    return {
        "iteration": iteration,
        "planned_raw": planned,
        "plan_mode": "deterministic",
    }


def _param_validator_node(state: AgentState) -> dict[str, Any]:
    limits = state["limits"]
    raw_calls = state.get("planned_raw") or []
    validated: list[PlannedToolCall] = []
    errors: list[str] = []

    for item in raw_calls:
        if len(validated) >= limits.max_tool_calls:
            break
        if not isinstance(item, dict) or not isinstance(item.get("tool"), str):
            errors.append("Tool call entry must include string 'tool'.")
            continue
        call, err = validate_tool_call(item["tool"], item.get("params"))
        if err is not None:
            errors.append(err)
        elif call is not None:
            validated.append(call)

    return {
        "validated_calls": validated,
        "param_errors": errors,
    }


def _after_param_validation(state: AgentState) -> str:
    limits = state["limits"]
    errors = state.get("param_errors") or []
    if errors and state.get("retries", 0) < limits.max_plan_retries:
        return "retry"
    return "execute"


def _retry_node(state: AgentState) -> dict[str, Any]:
    return {"retries": state.get("retries", 0) + 1}


def _tool_executor_node(state: AgentState) -> dict[str, Any]:
    limits = state["limits"]
    calls = state.get("validated_calls") or [
        PlannedToolCall(tool="profile", params={})
    ]
    bounded = calls[: limits.max_tool_calls]
    table = state["table"]

    report = run_autonomous_eda(table, question=state["message"])
    payload = autonomous_report_to_dict(report)

    executed_names = [c.tool for c in bounded]
    chart_tools = ["chart" if n == "charts" else n for n in executed_names]
    charts = _build_inline_charts(chart_tools, payload)

    store = EvidenceStore()
    populate_evidence_from_payload(store, payload, executed_names)

    records = [
        ToolExecutionRecord(
            tool=c.tool,
            status="ok",
            summary=f"Executed allowlisted tool '{c.tool}' on {table.source_name}.",
        )
        for c in bounded
    ]

    return {
        "payload": payload,
        "executed_tools": executed_names,
        "tool_records": records,
        "charts": charts,
        "evidence_store": store,
        "tool_calls_used": state.get("tool_calls_used", 0) + len(bounded),
    }


def _result_validator_node(state: AgentState) -> dict[str, Any]:
    store = state.get("evidence_store") or EvidenceStore()
    checks, is_valid = validate_agent_results(
        state.get("payload") or {},
        state.get("executed_tools") or [],
        store,
    )
    return {
        "validation_checks": checks,
        "validation_ok": is_valid,
    }


def _synthesizer_node(state: AgentState) -> dict[str, Any]:
    store = state.get("evidence_store") or EvidenceStore()
    payload = state.get("payload") or {}
    executed_tools = state.get("executed_tools") or []

    template_text = _build_evidence_reply(
        state["message"], executed_tools, payload, store
    )
    resolved_text, grounding_check = validate_synthesized_text(template_text, store)
    checks = [*(state.get("validation_checks") or []), grounding_check]

    used_fallback = True
    fallback_reason: str | None = "Deterministic tool-grounded agent response."
    provider_name = "deterministic"
    model_name = "aae-agent-v1"

    factory = state.get("llm_provider_factory")
    if state.get("use_llm") and factory is not None:
        provider = factory()
        if not isinstance(provider, DisabledProvider):
            gateway = LLMGateway(provider)
            summary_result = gateway.generate_autonomous_summary(payload)
            if not summary_result.used_fallback:
                resolved_text = (
                    f"{resolved_text}\n\n"
                    f"**AI Interpretation:**\n{summary_result.text}"
                )
                used_fallback = False
                fallback_reason = None
            else:
                fallback_reason = summary_result.fallback_reason
            provider_name = summary_result.usage.provider
            model_name = summary_result.usage.model

    return {
        "reply": resolved_text,
        "validation_checks": checks,
        "used_fallback": used_fallback,
        "fallback_reason": fallback_reason,
        "provider": provider_name,
        "model": model_name,
    }


def build_agent_graph() -> Any:
    """Compile the bounded LangGraph agent workflow."""
    builder = StateGraph(AgentState)
    builder.add_node("planner", _planner_node)
    builder.add_node("param_validator", _param_validator_node)
    builder.add_node("retry", _retry_node)
    builder.add_node("tool_executor", _tool_executor_node)
    builder.add_node("result_validator", _result_validator_node)
    builder.add_node("synthesizer", _synthesizer_node)

    builder.add_edge(START, "planner")
    builder.add_edge("planner", "param_validator")
    builder.add_conditional_edges(
        "param_validator",
        _after_param_validation,
        {"retry": "retry", "execute": "tool_executor"},
    )
    builder.add_edge("retry", "planner")
    builder.add_edge("tool_executor", "result_validator")
    builder.add_edge("result_validator", "synthesizer")
    builder.add_edge("synthesizer", END)
    return builder.compile()


_AGENT_GRAPH = build_agent_graph()


def run_agent_turn(
    table: AnalyticsTable,
    message: str,
    *,
    history: Sequence[dict[str, str]] | None = None,
    limits: AgentLimits | None = None,
    use_llm: bool = False,
    llm_provider_factory: Callable[[], LLMProvider] | None = None,
) -> dict[str, Any]:
    """Execute one bounded agentic turn with Evidence References and validation."""
    cfg = limits or AgentLimits()
    clean_message = _safe_text(message.strip()[:1000])
    if not clean_message:
        raise ValueError("message must be non-empty.")

    trimmed_history = list(history or [])[-cfg.max_history :] if cfg.max_history else []
    initial: AgentState = {
        "message": clean_message,
        "history": trimmed_history,
        "table": table,
        "limits": cfg,
        "started_at": time.monotonic(),
        "iteration": 0,
        "retries": 0,
        "tool_calls_used": 0,
        "use_llm": use_llm,
        "llm_provider_factory": llm_provider_factory,
    }
    final = _AGENT_GRAPH.invoke(initial)
    store: EvidenceStore = final.get("evidence_store") or EvidenceStore()
    payload: dict[str, Any] = final.get("payload") or {}
    records: list[ToolExecutionRecord] = final.get("tool_records") or []
    checks: list[ValidationCheck] = final.get("validation_checks") or []

    return {
        "reply": final.get("reply", ""),
        "source_name": table.source_name,
        "rows": payload.get("rows", 0),
        "columns": payload.get("columns", 0),
        "plan_mode": final.get("plan_mode", "deterministic"),
        "iterations": final.get("iteration", 1),
        "retries": final.get("retries", 0),
        "tool_calls_used": final.get("tool_calls_used", len(records)),
        "tools": [r.to_dict() for r in records],
        "validation": [c.to_dict() for c in checks],
        "validation_ok": bool(final.get("validation_ok", True)),
        "evidence": store.to_list(),
        "charts": final.get("charts") or [],
        "used_fallback": bool(final.get("used_fallback", True)),
        "fallback_reason": final.get("fallback_reason"),
        "provider": final.get("provider", "deterministic"),
        "model": final.get("model", "aae-agent-v1"),
    }


def _sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def stream_agent_events(result: dict[str, Any]) -> Iterator[str]:
    """Stream structured agent status events (no hidden chain-of-thought)."""
    yield _sse(
        "plan",
        {
            "mode": result.get("plan_mode"),
            "iterations": result.get("iterations"),
            "retries": result.get("retries"),
            "tool_calls_used": result.get("tool_calls_used"),
        },
    )
    for tool in result.get("tools") or []:
        yield _sse("tool", tool)
    for check in result.get("validation") or []:
        yield _sse("validation", check)
    for chart in result.get("charts") or []:
        yield _sse("chart", chart)
    if result.get("evidence"):
        yield _sse("evidence", {"items": result["evidence"]})

    text = str(result.get("reply", ""))
    words = text.split(" ")
    chunk_size = 6
    for i in range(0, len(words), chunk_size):
        piece = " ".join(words[i : i + chunk_size])
        if i + chunk_size < len(words):
            piece += " "
        yield _sse("token", {"text": piece})

    yield _sse(
        "done",
        {
            "source_name": result.get("source_name"),
            "rows": result.get("rows"),
            "columns": result.get("columns"),
            "validation_ok": result.get("validation_ok"),
            "used_fallback": result.get("used_fallback"),
            "fallback_reason": result.get("fallback_reason"),
            "provider": result.get("provider"),
            "model": result.get("model"),
        },
    )
