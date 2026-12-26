"""Executable LLM-first multi-step research loop runner with strict safeguards."""

from __future__ import annotations

import re
import sqlite3
import time
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

from aae.agent.artifacts import (
    ChartSpec,
    canonical_chart_source,
    compute_dataset_fingerprint,
    validate_and_build_plotly_figure,
)
from aae.agent.dashboard import build_dashboard, dashboard_context, requested_dashboard
from aae.agent.handlers import TOOL_HANDLERS
from aae.agent.hypotheses import evaluate_hypothesis_criterion
from aae.agent.knowledge import schema_bound_knowledge, valid_knowledge_scope
from aae.agent.memory import MemoryScope
from aae.agent.models import AgentLimits, ToolExecutionRecord
from aae.agent.reports import build_report, requested_report
from aae.agent.research import call_signature, decide_next_research_step
from aae.agent.research_state import ResearchState
from aae.agent.schema import (
    build_candidate_join_hints,
    build_table_schema_metadata,
    build_warehouse_schema_metadata,
    profile_join_candidates,
)
from aae.agent.semantics import update_semantic_catalog
from aae.agent.text_to_sql import run_text_to_sql
from aae.agent.tools import validate_column_references, validate_tool_call
from aae.analytics import AnalyticsTable
from aae.llm import DisabledProvider, LLMProvider

ToolEventCallback = Callable[[dict[str, Any]], None]
TimelineEventCallback = Callable[[dict[str, Any]], None]

_MAX_OBS_ROWS = 20
_MAX_OBS_ITEMS = 15

# Only explicit, deterministic calculations; no raw-row or context-sensitive tools.
_REUSABLE_TOOLS = frozenset({
    "profile", "anomalies", "correlations", "group_agg", "distribution",
    "correlation_matrix", "segment_compare", "linear_regression", "time_series",
})


def _cap_list(value: Any, limit: int = _MAX_OBS_ITEMS) -> list[Any]:
    if not isinstance(value, (list, tuple)):
        return []
    return list(value[:limit])


def extract_structured_observation(
    tool: str, ctx: dict[str, Any]
) -> dict[str, Any] | None:
    """Return a compact, bounded structured result dict for LLM observations."""
    name = tool.strip().lower()
    if name == "profile":
        return {
            "rows": ctx.get("rows"),
            "columns": ctx.get("columns"),
            "duplicate_rows": ctx.get("duplicate_rows", 0),
            "numeric_columns": list(ctx.get("numeric_columns", ())),
            "categorical_columns": list(ctx.get("categorical_columns", ())),
            "binary_columns": list(ctx.get("binary_columns", ())),
            "quality_findings": _cap_list(ctx.get("quality_findings"), 10),
        }
    if name == "ab":
        report = ctx.get("ab_report")
        return dict(report) if isinstance(report, dict) else None
    if name == "retention":
        report = ctx.get("retention_report")
        if not isinstance(report, dict):
            return None
        out = dict(report)
        if isinstance(out.get("cohorts"), list):
            out["cohorts"] = out["cohorts"][:_MAX_OBS_ROWS]
        return out
    if name == "anomalies":
        items = ctx.get("anomalies")
        if not isinstance(items, list):
            return None
        compact = []
        for item in items[:10]:
            if isinstance(item, dict):
                entry = dict(item)
                if "sample_values" in entry:
                    entry["sample_values"] = _cap_list(entry["sample_values"], 3)
                compact.append(entry)
        return {"flagged_count": len(items), "items": compact}
    if name == "correlations":
        pairs = ctx.get("correlations")
        if not isinstance(pairs, list):
            return None
        return {
            "pair_count": len(pairs),
            "pairs": _cap_list(pairs, _MAX_OBS_ITEMS),
        }
    ws = ctx.get("workspace_results")
    if not isinstance(ws, dict):
        return None
    raw = ws.get(name)
    if not isinstance(raw, dict):
        return None
    if name == "sql_query":
        return {
            "engine": raw.get("engine"),
            "sql": raw.get("sql"),
            "row_count": raw.get("row_count"),
            "columns": list(raw.get("columns", ())),
            "rows": _cap_list(raw.get("rows"), _MAX_OBS_ROWS),
            "truncated": bool(raw.get("truncated", False)),
        }
    if name == "text_to_sql":
        out: dict[str, Any] = {
            "ok": bool(raw.get("ok")),
            "sql": raw.get("sql"),
            "attempts": raw.get("attempts"),
            "engine": raw.get("engine"),
            "errors": _cap_list(raw.get("errors"), 5),
        }
        qres = raw.get("result")
        if isinstance(qres, dict):
            out["row_count"] = qres.get("row_count")
            out["columns"] = list(qres.get("columns", ()))
            out["rows"] = _cap_list(qres.get("rows"), _MAX_OBS_ROWS)
            out["truncated"] = bool(qres.get("truncated", False))
        return out
    if name == "group_agg":
        out = dict(raw)
        if "groups" in out:
            out["groups"] = _cap_list(out["groups"], _MAX_OBS_ROWS)
        return out
    if name == "filter":
        out = dict(raw)
        for key in ("rows", "sample_rows"):
            if key in out:
                out[key] = _cap_list(out[key], 10)
        return out
    if name == "time_series":
        out = dict(raw)
        if "points" in out:
            out["points"] = _cap_list(out["points"], _MAX_OBS_ROWS)
        return out
    if name == "segment_compare":
        out = dict(raw)
        if "segments" in out:
            out["segments"] = _cap_list(out["segments"], _MAX_OBS_ROWS)
        return out
    if name == "distribution":
        out = dict(raw)
        if "bins" in out:
            out["bins"] = _cap_list(out["bins"], _MAX_OBS_ITEMS)
        return out
    return dict(raw)


def _snapshot_tool_ctx(tool: str, ctx: dict[str, Any]) -> dict[str, Any]:
    """Capture the minimal ctx keys written by a deterministic tool for caching."""
    name = tool.strip().lower()
    if name == "profile":
        return {
            "rows": ctx.get("rows"),
            "columns": ctx.get("columns"),
            "duplicate_rows": ctx.get("duplicate_rows", 0),
            "numeric_columns": list(ctx.get("numeric_columns", ())),
            "categorical_columns": list(ctx.get("categorical_columns", ())),
            "binary_columns": list(ctx.get("binary_columns", ())),
            "quality_findings": ctx.get("quality_findings", []),
        }
    if name == "ab":
        return {"ab_report": ctx.get("ab_report")}
    if name == "retention":
        return {
            "retention_report": ctx.get("retention_report"),
            "retention_flag_columns": ctx.get("retention_flag_columns"),
            "retention_group_column": ctx.get("retention_group_column"),
        }
    if name == "anomalies":
        return {"anomalies": ctx.get("anomalies", [])}
    if name == "correlations":
        return {"correlations": ctx.get("correlations", [])}
    ws = ctx.get("workspace_results")
    if isinstance(ws, dict) and name in ws:
        return {"workspace_results": {name: ws[name]}}
    return {}


@dataclass
class ResearchLoopResult:
    """Result of an LLM-first multi-step research investigation."""

    plan_mode: str
    iterations: int
    executed_tools: list[str] = field(default_factory=list)
    tool_records: list[ToolExecutionRecord] = field(default_factory=list)
    observations: list[dict[str, Any]] = field(default_factory=list)
    ctx: dict[str, Any] = field(default_factory=dict)
    clarifying_question: str | None = None
    used_fallback: bool = False
    fallback_reason: str | None = None
    duplicates_blocked: int = 0
    retries: int = 0
    chart_specs: list[dict[str, Any]] = field(default_factory=list)
    timeline_steps: list[dict[str, Any]] = field(default_factory=list)
    research_state: dict[str, Any] | None = None
    completion_assessment: dict[str, Any] | None = None


def _emit_timeline_step(
    timeline_steps: list[dict[str, Any]],
    on_timeline_step: TimelineEventCallback | None,
    *,
    step_id: str,
    action: str,
    status: str,
    duration_ms: int,
    plan_duration_ms: int | None = None,
    exec_duration_ms: int | None = None,
    summary: str = "",
    tool: str | None = None,
    params: dict[str, Any] | None = None,
    decision: dict[str, Any] | None = None,
    sql: str | None = None,
    warnings: list[str] | None = None,
    result_preview: Any = None,
    reused: bool = False,
    source_step_id: str | None = None,
    completed_parts: list[str] | None = None,
    remaining_parts: list[str] | None = None,
    limitations: list[str] | None = None,
    append: bool = True,
) -> dict[str, Any]:
    meta = decision or {}
    entry: dict[str, Any] = {
        "step_id": step_id,
        "index": len(timeline_steps) + 1,
        "action": action,
        "tool": tool,
        "params": params if isinstance(params, dict) else None,
        "status": status,
        "duration_ms": max(0, int(duration_ms)),
        "plan_duration_ms": (
            max(0, int(plan_duration_ms)) if plan_duration_ms is not None else None
        ),
        "exec_duration_ms": (
            max(0, int(exec_duration_ms)) if exec_duration_ms is not None else None
        ),
        "summary": summary,
        "goal": str(meta.get("goal", "") or "")[:300],
        "hypothesis": str(meta.get("hypothesis", "") or "")[:300],
        "rationale": str(meta.get("rationale", "") or "")[:400],
        "evidence_check": str(meta.get("evidence_check", "") or "")[:300],
        "plan_revision": str(meta.get("plan_revision", "") or "")[:300],
        "sql": sql[:1200] if isinstance(sql, str) and sql else None,
        "warnings": list(warnings or []),
        "result_preview": result_preview,
        "reused": bool(reused),
        "source_step_id": source_step_id,
        "completed_parts": list(completed_parts or []),
        "remaining_parts": list(remaining_parts or []),
        "limitations": list(limitations or []),
        "verified": False,
    }
    if append:
        timeline_steps.append(entry)
    if on_timeline_step is not None:
        on_timeline_step(entry)
    return entry


def _snapshot_rows_for_step(
    tool: str, ctx: dict[str, Any], step_id: str, params: dict[str, Any]
) -> dict[str, Any] | None:
    """Persist an immutable row snapshot bound to a unique tool step_id."""
    from aae.agent.artifacts import resolve_verified_rows

    # Read from the fresh workspace/ctx output directly (not prior snapshots)
    fresh_ctx = {k: v for k, v in ctx.items() if k != "result_snapshots"}
    rows, _err = resolve_verified_rows(tool, fresh_ctx)
    if not rows:
        return None
    ws = ctx.get("workspace_results") or {}
    sql_text = None
    if tool == "text_to_sql" and isinstance(ws, dict):
        sql_entry = ws.get("text_to_sql")
        if isinstance(sql_entry, dict):
            sql_entry["step_id"] = step_id
            sql_text = str(sql_entry.get("sql") or "") or None
    filters = {
        k: v
        for k, v in params.items()
        if k in {"filter", "filters", "where", "cohort", "group", "segment"}
    }
    snap = {
        "step_id": step_id,
        "execution_id": str(ctx.get("execution_id") or ""),
        "tool": tool,
        "dataset": str(ctx.get("source_name") or ""),
        "dataset_fingerprint": str(ctx.get("dataset_fingerprint") or ""),
        "research_scope": str(ctx.get("research_scope") or ""),
        "params": dict(params),
        "filters": filters or None,
        "sql": sql_text,
        "columns": tuple(rows[0].keys()),
        "row_count": len(rows),
        "rows": tuple(dict(r) for r in rows[:200]),
    }
    snaps = ctx.setdefault("result_snapshots", {})
    snaps[step_id] = snap
    return snap


_CHART_REQUEST_RE = re.compile(
    r"\b(?:chart\w*|plot\w*|visuali[sz]\w*|graph\w*|histogram\w*|"
    r"график\w*|графік\w*|диаграмм\w*|діаграм\w*|"
    r"визуализ\w*|візуаліз\w*|гистограмм\w*|гістограм\w*)\b|图表|绘图",
    re.IGNORECASE,
)


def requested_chart(message: str) -> bool:
    """Fast mode permits explicit visualization requests, not unsolicited charts."""
    if re.search(
        r"\b(?:no charts?|without charts?|do not plot|don't plot|"
        r"без график\w*|без графік\w*|не строй\w* график\w*)\b",
        message, re.IGNORECASE,
    ):
        return False
    return bool(_CHART_REQUEST_RE.search(message))


def run_research_loop(
    table: AnalyticsTable,
    message: str,
    *,
    provider: LLMProvider,
    warehouse_tables: dict[str, AnalyticsTable] | None = None,
    history: Sequence[dict[str, str]] | None = None,
    limits: AgentLimits | None = None,
    budget: Any = None,
    memory: Any = None,
    on_tool_event: ToolEventCallback | None = None,
    on_timeline_step: TimelineEventCallback | None = None,
    active_artifacts: list[dict[str, Any]] | None = None,
    allow_external: bool = False,
    usage_sink: Any = None,
    limit_tracker: Any = None,
    max_output_tokens: int | None = None,
    research_mode: str | None = None,
) -> ResearchLoopResult:
    """Execute a bounded LLM-first observe -> decide -> act research loop.

    All intermediate tool events emitted via ``on_tool_event`` explicitly carry
    ``verified=False``; only an independent post-execution validator may mark
    findings as verified.
    """
    from aae.agent.models import ExecutionBudget
    from aae.llm.security import (
        is_provider_call_allowed,
        is_provider_external_effective,
        sanitize_external_llm_payload,
    )

    cfg = limits or AgentLimits()
    active_budget = budget or ExecutionBudget(timeout_s=cfg.timeout_s)
    if isinstance(provider, DisabledProvider):
        return ResearchLoopResult(
            plan_mode="deterministic_fallback",
            iterations=0,
            used_fallback=True,
            fallback_reason="LLM provider is disabled.",
        )

    allowed, block_reason = is_provider_call_allowed(
        provider, allow_external=allow_external
    )
    if not allowed:
        return ResearchLoopResult(
            plan_mode="deterministic_fallback",
            iterations=0,
            used_fallback=True,
            fallback_reason=block_reason or "External LLM provider blocked.",
        )

    effective_ext = is_provider_external_effective(provider)
    execution_id = f"exec_{uuid.uuid4().hex[:12]}"
    dataset_fp = compute_dataset_fingerprint(
        table, extra_tables=warehouse_tables
    )
    memory = (
        memory.bind_dataset(dataset_fp) if isinstance(memory, MemoryScope) else None
    )
    previous_results = (
        memory.previous_results() if memory is not None and not effective_ext else []
    )
    previous_hypotheses = (
        memory.previous_hypotheses()
        if memory is not None and not effective_ext else []
    )
    research_scope = memory.scope_id if memory is not None else execution_id
    schema = build_table_schema_metadata(table)
    schema["dataset_fingerprint"] = dataset_fp
    tables_map = dict(warehouse_tables) if warehouse_tables else {}
    tables_map["dataset"] = table
    tables_schema = build_warehouse_schema_metadata(tables_map)
    join_started = time.perf_counter()
    relationship_hints = profile_join_candidates(
        tables_map, build_candidate_join_hints(tables_map, tables_schema),
        budget=active_budget,
    )
    ctx: dict[str, Any] = {
        "source_name": table.source_name,
        "dataset_fingerprint": dataset_fp,
        "execution_id": execution_id,
        "research_scope": research_scope,
        "warehouse_tables": tables_map,
    }
    history_list = list(history or [])[-cfg.max_history :] if cfg.max_history else []
    observations: list[dict[str, Any]] = []
    executed_tools: list[str] = []
    tool_records: list[ToolExecutionRecord] = []
    chart_specs: list[dict[str, Any]] = []
    timeline_steps: list[dict[str, Any]] = []
    if relationship_hints:
        warnings = []
        for hint in relationship_hints:
            pair = (
                f"{hint['left_table']}.{hint['left_column']} / "
                f"{hint['right_table']}.{hint['right_column']}"
            )
            if hint["scan"] == "sample_only":
                warnings.append(f"{pair}: sampled only, verify before joining.")
                continue
            if hint["repeats_left_rows"] or hint["repeats_right_rows"]:
                warnings.append(f"{pair}: check aggregation grain before summing.")
            if hint["left_unmatched_rows"] or hint["right_unmatched_rows"]:
                warnings.append(f"{pair}: inner join drops unmatched rows.")
        _emit_timeline_step(
            timeline_steps, on_timeline_step,
            step_id="join_context", action="join_context",
            status="warn" if warnings else "ok",
            duration_ms=round((time.perf_counter() - join_started) * 1000),
            summary=f"Inspected {len(relationship_hints)} candidate join keys.",
            result_preview=relationship_hints, warnings=warnings,
        )
    seen_signatures: set[str] = set()
    prior_errors: list[str] = []
    state = ResearchState(
        user_goal=message,
        dataset_fingerprint=dataset_fp,
        execution_id=execution_id,
        research_scope=research_scope,
    )

    if (
        memory is not None and memory.conversation_id and not effective_ext
        and valid_knowledge_scope(memory.conversation_id, memory.scope_id)
    ):
        ctx["knowledge_scope"] = memory.scope_id
        try:
            entries = memory.cache.knowledge.list(
                memory.conversation_id, memory.scope_id
            )
            state.confirmed_knowledge = schema_bound_knowledge(entries, tables_schema)
        except (ValueError, sqlite3.Error):
            state.confirmed_knowledge = {
                "warnings": ["Business knowledge unavailable."]
            }
        if any(state.confirmed_knowledge.values()):
            _emit_timeline_step(
                timeline_steps, on_timeline_step,
                step_id="knowledge_context", action="business_knowledge",
                status="warn" if state.confirmed_knowledge.get("warnings") else "ok",
                duration_ms=0,
                summary="Loaded user-confirmed definitions; not calculation evidence.",
                result_preview={
                    kind: len(state.confirmed_knowledge.get(kind, []))
                    for kind in ("fields", "metrics", "joins")
                },
                warnings=state.confirmed_knowledge.get("warnings", []),
            )

    iterations = 0
    retries = 0
    duplicates_blocked = 0
    tool_calls_used = 0
    last_reuse_key: str | None = None
    consecutive_reuses = 0
    adaptive = research_mode in {"fast", "deep"}
    chart_requested = requested_chart(message)
    dashboard_requested = requested_dashboard(message)
    report_requested = requested_report(message)
    allow_dashboard = research_mode != "fast" or dashboard_requested or report_requested
    allow_charts = research_mode != "fast" or chart_requested or dashboard_requested
    terminal_reason: str | None = None
    explicitly_finished = False
    last_plan_s = 0.0

    def evaluate_step_hypothesis(
        decision: dict[str, Any], step_id: str, source_step_id: str,
    ) -> bool:
        criterion = decision.get("hypothesis_test")
        if not isinstance(criterion, dict):
            return True
        refs = ctx.get("step_evidence", {}).get(source_step_id, ())
        outcome = evaluate_hypothesis_criterion(
            criterion, refs, execution_id=execution_id,
            dataset_fingerprint=dataset_fp, step_id=source_step_id,
        )
        hypothesis = state.record_hypothesis_outcome(step_id, outcome)
        if hypothesis is None:
            return False
        assessment = str(outcome["status"])
        checked = assessment != "inconclusive"
        if checked and memory is not None and not active_budget.is_cancelled():
            memory.remember_hypothesis(hypothesis)
        summary = {
            "criterion_met": "Observed comparison meets the stated criterion.",
            "criterion_not_met": "Observed comparison does not meet the criterion.",
            "inconclusive": "The stated criterion could not be evaluated.",
        }[assessment]
        _emit_timeline_step(
            timeline_steps, on_timeline_step,
            step_id=f"{step_id}_hypothesis", action="hypothesis_check",
            status="ok" if checked else "warn", duration_ms=0,
            summary=summary,
            decision=decision,
            result_preview=hypothesis,
            source_step_id=source_step_id,
            warnings=[str(outcome["reason"])] if outcome.get("reason") else [],
        )
        if not checked:
            prior_errors.append(
                f"Hypothesis criterion unevaluated: {outcome.get('reason')}. "
                "Choose an appropriate new computation or state the limitation."
            )
        return checked

    def mark_incomplete(reason: str) -> None:
        state.set_completion_assessment({
            **(state.completion_assessment or {}),
            "evidence_sufficient": False,
            "needs_more_checks": True,
            "limitations": [reason],
        })

    while (
        iterations < cfg.max_iterations
        and tool_calls_used < cfg.max_tool_calls
    ):
        if active_budget.is_cancelled():
            return ResearchLoopResult(
                plan_mode="cancelled",
                iterations=iterations,
                executed_tools=executed_tools,
                tool_records=tool_records,
                observations=observations,
                ctx=ctx,
                used_fallback=False,
                fallback_reason="Research loop cancelled by user.",
                duplicates_blocked=duplicates_blocked,
                retries=retries,
                chart_specs=chart_specs,
                timeline_steps=timeline_steps,
            )
        if active_budget.is_exhausted():
            if adaptive:
                mark_incomplete("Research time budget exhausted.")
            return ResearchLoopResult(
                plan_mode="budget_exhausted",
                iterations=iterations,
                executed_tools=executed_tools,
                tool_records=tool_records,
                observations=observations,
                ctx=ctx,
                used_fallback=not executed_tools,
                fallback_reason=(
                    f"Research budget ({active_budget.timeout_s:.1f}s) exhausted."
                ),
                duplicates_blocked=duplicates_blocked,
                retries=retries,
                chart_specs=chart_specs,
                timeline_steps=timeline_steps,
                research_state=state.to_compact_prompt_dict(),
                completion_assessment=state.completion_assessment,
            )

        if (
            adaptive and executed_tools and last_plan_s > 0
            and active_budget.remaining() < last_plan_s + 1.0
        ):
            terminal_reason = "Insufficient research time for another planning step."
            break

        iterations += 1
        iter_started = time.perf_counter()
        step_timeout = max(0.5, active_budget.step_timeout(cfg.llm_timeout_s))
        available_dashboard = (
            dashboard_context(ctx, external=effective_ext) if allow_dashboard else None
        )
        dashboard_ready = bool(available_dashboard and available_dashboard["ready"])
        decision, err = decide_next_research_step(
            provider,
            message=message,
            schema=schema,
            tables_schema=tables_schema,
            observations=observations,
            history=history_list,
            prior_errors=prior_errors or None,
            previous_results=previous_results,
            previous_hypotheses=previous_hypotheses,
            relationship_hints=relationship_hints,
            dashboard_context=available_dashboard,
            timeout_s=step_timeout,
            cancel_event=active_budget.cancel_event,
            active_artifacts=active_artifacts,
            research_state=state.to_compact_prompt_dict(),
            allow_external=allow_external,
            usage_sink=usage_sink,
            limit_tracker=limit_tracker,
            max_output_tokens=max_output_tokens,
            execution_policy=(
                {
                    "mode": research_mode,
                    "allow_charts": allow_charts,
                    "chart_requested": chart_requested,
                    "dashboard_requested": dashboard_requested,
                    "report_requested": report_requested,
                    "allow_dashboard": allow_dashboard and dashboard_ready,
                    "dashboard_ready": dashboard_ready,
                    "dashboard_already_designed": bool(ctx.get("dashboard_specs")),
                    "chart_already_designed": bool(chart_specs),
                    "remaining_research_s": round(active_budget.remaining(), 1),
                    "remaining_decisions": cfg.max_iterations - iterations + 1,
                    "remaining_tool_calls": cfg.max_tool_calls - tool_calls_used,
                }
                if adaptive else None
            ),
        )
        plan_duration_ms = int(round((time.perf_counter() - iter_started) * 1000))
        last_plan_s = plan_duration_ms / 1000.0
        if active_budget.is_cancelled():
            return ResearchLoopResult(
                plan_mode="cancelled",
                iterations=iterations,
                executed_tools=executed_tools,
                tool_records=tool_records,
                observations=observations,
                ctx=ctx,
                used_fallback=False,
                fallback_reason="Research loop cancelled by user.",
                duplicates_blocked=duplicates_blocked,
                retries=retries,
                chart_specs=chart_specs,
                timeline_steps=timeline_steps,
            )

        if active_budget.is_exhausted():
            if adaptive:
                mark_incomplete("Research time budget exhausted.")
            return ResearchLoopResult(
                plan_mode="budget_exhausted",
                iterations=iterations,
                executed_tools=executed_tools,
                tool_records=tool_records,
                observations=observations,
                ctx=ctx,
                used_fallback=not executed_tools,
                fallback_reason=err or "Research budget exhausted during planning.",
                duplicates_blocked=duplicates_blocked,
                retries=retries,
                chart_specs=chart_specs,
                timeline_steps=timeline_steps,
                research_state=state.to_compact_prompt_dict(),
                completion_assessment=state.completion_assessment,
            )

        if decision is None:
            error = err or "Invalid research decision."
            prior_errors.append(error)
            can_retry = (
                retries < cfg.max_plan_retries
                and iterations < cfg.max_iterations
                and not active_budget.is_exhausted()
            )
            _emit_timeline_step(
                timeline_steps,
                on_timeline_step,
                step_id=f"step_{iterations}_{len(timeline_steps) + 1}_planner_error",
                action="planning",
                status="warn",
                duration_ms=plan_duration_ms,
                summary=(
                    "Invalid research decision; retrying with validation feedback."
                    if can_retry
                    else "Research decision rejected; unable to continue planning."
                ),
                warnings=[error],
            )
            if can_retry:
                retries += 1
                continue
            if adaptive:
                mark_incomplete(error)
            return ResearchLoopResult(
                plan_mode=(
                    "research_incomplete"
                    if executed_tools else "deterministic_fallback"
                ),
                iterations=iterations,
                executed_tools=executed_tools,
                tool_records=tool_records,
                observations=observations,
                ctx=ctx,
                used_fallback=not executed_tools,
                fallback_reason=error,
                duplicates_blocked=duplicates_blocked,
                retries=retries,
                chart_specs=chart_specs,
                timeline_steps=timeline_steps,
                research_state=state.to_compact_prompt_dict(),
                completion_assessment=state.completion_assessment,
            )

        if prior_errors or decision.get("normalized_action"):
            _emit_timeline_step(
                timeline_steps,
                on_timeline_step,
                step_id=f"step_{iterations}_{len(timeline_steps) + 1}_planner_repair",
                action="planning",
                status="ok",
                duration_ms=plan_duration_ms,
                summary=(
                    "Normalized registered tool action; parameters validated."
                    if decision.get("normalized_action")
                    else "Planner returned a corrected decision."
                ),
                decision=decision,
            )
        prior_errors = []
        action = decision["action"]
        if "semantic_updates" in decision:
            catalog, semantic_warnings = update_semantic_catalog(
                state.semantic_catalog, decision["semantic_updates"], tables_schema
            )
            state.semantic_catalog = {**catalog, "warnings": semantic_warnings}
            _emit_timeline_step(
                timeline_steps,
                on_timeline_step,
                step_id=f"step_{iterations}_{len(timeline_steps) + 1}_semantics",
                action="semantic_context",
                status="warn" if semantic_warnings else "ok",
                duration_ms=0,
                summary="Proposed business glossary; not verified evidence.",
                warnings=semantic_warnings,
                result_preview=catalog,
            )

        if action == "clarify":
            dur_ms = int(round((time.perf_counter() - iter_started) * 1000))
            _emit_timeline_step(
                timeline_steps,
                on_timeline_step,
                step_id=f"step_{iterations}_{len(timeline_steps) + 1}_clarify",
                action="clarify",
                status="ok",
                duration_ms=dur_ms,
                summary=decision["question"],
                decision=decision,
            )
            return ResearchLoopResult(
                plan_mode="llm_research_clarify",
                iterations=iterations,
                executed_tools=executed_tools,
                tool_records=tool_records,
                observations=observations,
                ctx=ctx,
                clarifying_question=decision["question"],
                used_fallback=False,
                duplicates_blocked=duplicates_blocked,
                retries=retries,
                chart_specs=chart_specs,
                timeline_steps=timeline_steps,
            )

        if action == "finish":
            dur_ms = int(round((time.perf_counter() - iter_started) * 1000))
            state.set_completion_assessment(decision)
            assessment = state.completion_assessment or {}
            if report_requested:
                ctx["report_hypotheses"] = list(state.hypotheses)
                report, error = build_report(
                    decision.get("report_spec"), ctx, active_artifacts
                )
                if report is not None:
                    ctx["report_spec"] = decision["report_spec"]
                    _emit_timeline_step(
                        timeline_steps, on_timeline_step,
                        step_id=f"step_{iterations}_{len(timeline_steps)+1}_report",
                        action="design_report", status="ok", duration_ms=0,
                        summary="Report layout bound; validation pending.",
                    )
                else:
                    state.set_completion_assessment({
                        **assessment, "evidence_sufficient": False,
                        "needs_more_checks": True,
                        "remaining_parts": [*(assessment.get("remaining_parts") or []),
                                            "Requested evidence-bound report"],
                    })
                    assessment = state.completion_assessment or {}
                    prior_errors.append(f"Report rejected: {error}")
            if dashboard_requested and not ctx.get("dashboard_specs"):
                missing = "Requested verified dashboard"
                state.set_completion_assessment({
                    **assessment,
                    "evidence_sufficient": False,
                    "needs_more_checks": True,
                    "remaining_parts": [*(assessment.get("remaining_parts") or []),
                                        missing],
                })
                assessment = state.completion_assessment or {}
            if adaptive and not state.evidence_ids:
                state.set_completion_assessment({
                    **assessment,
                    "evidence_sufficient": False,
                    "limitations": ["No validated analytical evidence registered."],
                })
                assessment = state.completion_assessment or {}
            if (
                state.is_incomplete
                and not assessment.get("limitations")
                and adaptive
                and iterations < cfg.max_iterations
                and tool_calls_used < cfg.max_tool_calls
                and active_budget.remaining() > last_plan_s + 1.0
            ):
                prior_errors.append(
                    "Completion rejected: unresolved requirements remain. "
                    "Choose a new computation or requested visualization, or explain "
                    "a concrete blocker if no further check is possible."
                )
                _emit_timeline_step(
                    timeline_steps, on_timeline_step,
                    step_id=f"step_{iterations}_{len(timeline_steps) + 1}_continue",
                    action="finish", status="warn", duration_ms=dur_ms,
                    summary=prior_errors[-1], decision=decision,
                    remaining_parts=assessment.get("remaining_parts"),
                )
                continue
            finish_status = "incomplete_research" if state.is_incomplete else "ok"
            finish_mode = (
                "incomplete_research" if state.is_incomplete else "llm_research"
            )
            finish_summary = (
                "Research marked incomplete; proceeding with available evidence."
                if state.is_incomplete
                else "Research complete; proceeding to verified synthesis."
            )
            _emit_timeline_step(
                timeline_steps,
                on_timeline_step,
                step_id=f"step_{iterations}_{len(timeline_steps) + 1}_finish",
                action="finish",
                status=finish_status,
                duration_ms=dur_ms,
                summary=finish_summary,
                decision=decision,
                completed_parts=assessment.get("completed_parts"),
                remaining_parts=assessment.get("remaining_parts"),
                limitations=assessment.get("limitations"),
            )
            return ResearchLoopResult(
                plan_mode=finish_mode,
                iterations=iterations,
                executed_tools=executed_tools,
                tool_records=tool_records,
                observations=observations,
                ctx=ctx,
                used_fallback=False,
                duplicates_blocked=duplicates_blocked,
                retries=retries,
                chart_specs=chart_specs,
                timeline_steps=timeline_steps,
                research_state=state.to_compact_prompt_dict(),
                completion_assessment=assessment,
            )

        if action == "design_dashboard":
            raw = decision["dashboard_spec"]
            if not allow_dashboard:
                dashboard, error = None, "Dashboard not permitted in this mode."
            elif not dashboard_ready:
                dashboard, error = None, (
                    "No verified numeric chart source yet. Call an analytical tool "
                    "to produce question-relevant grouped, distribution, or SQL "
                    "results; profile counts alone are not a chart source."
                )
            else:
                dashboard, error = build_dashboard(
                    raw, ctx, active_artifacts=active_artifacts
                )
            step_id = f"step_{iterations}_{len(timeline_steps) + 1}_dashboard"
            if dashboard is not None:
                ctx["dashboard_specs"] = [raw]
                state.record_artifact({
                    "id": raw.get("target_artifact_id") or step_id,
                    "kind": "dashboard", "title": dashboard["title"],
                })
                status = "ok"
                summary = f"Designed dashboard with {len(dashboard['tiles'])} tiles."
            else:
                status = "warn"
                summary = f"Dashboard rejected: {error}"
                prior_errors.append(summary)
            obs_dashboard = {
                "step": len(observations) + 1, "step_id": step_id,
                "tool": "design_dashboard", "status": status,
                "summary": summary, "verified": False,
            }
            observations.append(obs_dashboard)
            _emit_timeline_step(
                timeline_steps, on_timeline_step, step_id=step_id,
                action="design_dashboard", tool="design_dashboard", status=status,
                duration_ms=int(round((time.perf_counter() - iter_started) * 1000)),
                summary=summary, decision=decision,
                warnings=[str(error)] if error else [],
            )
            if on_tool_event is not None:
                on_tool_event(obs_dashboard)
            if (
                dashboard is not None and decision.get("finish_after")
                and not report_requested
            ):
                explicitly_finished = True
                break
            continue

        if action == "design_chart" and not allow_charts:
            terminal_reason = "Optional chart skipped in Fast mode; answer first."
            prior_errors.append(terminal_reason)
            _emit_timeline_step(
                timeline_steps, on_timeline_step,
                step_id=f"step_{iterations}_{len(timeline_steps) + 1}_skip_chart",
                action="design_chart", status="warn", duration_ms=plan_duration_ms,
                summary=terminal_reason, decision=decision,
            )
            if executed_tools:
                break
            continue

        if action == "design_chart":
            spec_raw = decision.get("chart_spec")
            spec, spec_err = (
                ChartSpec.from_dict(spec_raw)
                if isinstance(spec_raw, dict)
                else (None, "chart_spec must be an object.")
            )
            warnings: list[str] = []
            if spec is not None and spec_err is None:
                spec = canonical_chart_source(spec, ctx)
                fig, fig_err = validate_and_build_plotly_figure(spec, ctx)
                if fig_err is None and fig is not None:
                    chart_specs.append(spec.to_dict())
                    status = "ok"
                    summary = f"Designed {spec.chart_type} chart: {spec.title}"
                    preview = {"chart_type": spec.chart_type, "title": spec.title}
                    state.record_artifact(
                        {
                            "id": (
                                spec.target_artifact_id
                                or f"{spec.data_ref}:{spec.source_step_id}"
                            ),
                            "kind": "chart",
                            "title": spec.title,
                            "source_step_id": spec.source_step_id,
                        }
                    )
                else:
                    status = "warn"
                    summary = f"Chart spec rejected: {fig_err}"
                    warnings.append(summary)
                    prior_errors.append(summary)
                    preview = None
            else:
                status = "warn"
                summary = f"Invalid chart_spec: {spec_err}"
                warnings.append(summary)
                prior_errors.append(summary)
                preview = None
            dur_ms = int(round((time.perf_counter() - iter_started) * 1000))
            step_id = f"step_{iterations}_{len(timeline_steps) + 1}_design_chart"
            obs_chart: dict[str, Any] = {
                "step": len(observations) + 1,
                "step_id": step_id,
                "tool": "design_chart",
                "params": spec_raw if isinstance(spec_raw, dict) else {},
                "status": status,
                "summary": summary,
                "verified": False,
            }
            observations.append(obs_chart)
            _emit_timeline_step(
                timeline_steps,
                on_timeline_step,
                step_id=step_id,
                action="design_chart",
                tool="design_chart",
                status=status,
                duration_ms=dur_ms,
                summary=summary,
                decision=decision,
                warnings=warnings,
                result_preview=preview,
            )
            if on_tool_event is not None:
                on_tool_event(obs_chart)
            if status == "ok" and decision.get("finish_after") and executed_tools:
                if report_requested:
                    prior_errors.append("Return finish with report_spec.")
                    continue
                if dashboard_requested and not ctx.get("dashboard_specs"):
                    prior_errors.append(
                        "Design the requested dashboard before finishing."
                    )
                    continue
                if adaptive and not state.evidence_ids:
                    prior_errors.append("Chart has no registered analytical evidence.")
                    continue
                explicitly_finished = True
                break
            continue

        # action == "call_tool"
        planned, val_err = validate_tool_call(decision["tool"], decision["params"])
        if val_err is not None or planned is None:
            prior_errors.append(val_err or "Tool validation failed.")
            if retries < cfg.max_plan_retries:
                retries += 1
                continue
            break

        column_error = validate_column_references(planned, table.columns)
        if column_error:
            prior_errors.append(column_error)
            _emit_timeline_step(
                timeline_steps, on_timeline_step,
                step_id=f"step_{iterations}_{len(timeline_steps) + 1}_column_check",
                action="planning", status="warn", duration_ms=plan_duration_ms,
                tool=planned.tool, params=planned.params, summary=column_error,
                decision=decision, warnings=[column_error],
            )
            if retries < cfg.max_plan_retries:
                retries += 1
                continue
            break

        if not allow_charts and planned.tool in {"chart", "charts"}:
            terminal_reason = "Optional chart tool skipped in Fast mode."
            prior_errors.append(terminal_reason)
            if executed_tools:
                break
            continue

        sig = call_signature(planned.tool, planned.params)
        reused = state.lookup_reusable(planned.tool, planned.params)
        if reused is not None or sig in seen_signatures:
            duplicates_blocked += 1
            if reused is not None:
                state.reused_calls += 1
                reuse_step_id = (
                    f"step_{iterations}_{len(timeline_steps) + 1}_{planned.tool}_reused"
                )
                orig_step_id = str(reused.get("step_id") or "")
                reuse_summary = (
                    f"Reused result for '{planned.tool}' from {orig_step_id}; "
                    "already computed for this dataset, scope, and filters."
                )
                reuse_obs: dict[str, Any] = {
                    "step": len(observations) + 1,
                    "step_id": reuse_step_id,
                    "source_step_id": orig_step_id,
                    "execution_id": execution_id,
                    "dataset_fingerprint": dataset_fp,
                    "tool": planned.tool,
                    "params": planned.params,
                    "filters": reused.get("filters"),
                    "row_count": reused.get("row_count"),
                    "status": "reused",
                    "reused": True,
                    "summary": reuse_summary,
                    "evidence_ids": list(reused.get("evidence_ids") or []),
                    "verified": False,
                }
                if reused.get("data") is not None:
                    reuse_obs["data"] = reused.get("data")
                observations.append(reuse_obs)
                state.record_action(
                    step_id=reuse_step_id,
                    tool=planned.tool,
                    params=planned.params,
                    status="reused",
                    summary=reuse_summary,
                    filters=reused.get("filters"),
                    source_step_id=orig_step_id,
                    data=reused.get("data"),
                    evidence_ids=list(reused.get("evidence_ids") or []),
                    row_count=reused.get("row_count"),
                    columns=list(reused.get("columns") or []),
                    decision=decision,
                    reused=True,
                )
                dur_ms = int(round((time.perf_counter() - iter_started) * 1000))
                _emit_timeline_step(
                    timeline_steps,
                    on_timeline_step,
                    step_id=reuse_step_id,
                    action="call_tool",
                    tool=planned.tool,
                    params=planned.params,
                    status="reused",
                    duration_ms=dur_ms,
                    plan_duration_ms=plan_duration_ms,
                    exec_duration_ms=0,
                    summary=reuse_summary,
                    decision=decision,
                    result_preview=reused.get("data"),
                    reused=True,
                    source_step_id=orig_step_id,
                )
                evaluate_step_hypothesis(decision, reuse_step_id, orig_step_id)
                if on_tool_event is not None:
                    on_tool_event(reuse_obs)
                reuse_key = state.result_key(planned.tool, planned.params)
                if reuse_key == last_reuse_key:
                    consecutive_reuses += 1
                else:
                    last_reuse_key = reuse_key
                    consecutive_reuses = 1
                if adaptive:
                    prior_errors.append(
                        "Result already available; inspect reused evidence. "
                        + ("Choose a new numeric computation for the dashboard."
                           if dashboard_requested and not ctx.get("dashboard_specs")
                           else "Return finish if sufficient, or choose a new check.")
                    )
                if consecutive_reuses >= 2:
                    if adaptive:
                        terminal_reason = (
                            "Repeated tool calls made no research progress."
                        )
                    break
                continue
            else:
                prior_errors.append(
                    f"Duplicate call blocked: '{planned.tool}' with same params "
                    "was already executed. Inspect the existing observation. "
                    "If it answers the question, return finish; otherwise choose "
                    "a genuinely different computation addressing missing evidence."
                )
            if retries < cfg.max_plan_retries:
                retries += 1
                continue
            break

        cached_hit = False
        cached: dict[str, Any] | None = None
        sql_text_for_step: str | None = None
        step_warnings: list[str] = []
        step_id = f"step_{iterations}_{len(timeline_steps) + 1}_{planned.tool}"
        exec_started = time.perf_counter()
        if on_timeline_step is not None:
            _emit_timeline_step(
                timeline_steps,
                on_timeline_step,
                step_id=step_id,
                action="call_tool",
                tool=planned.tool,
                params=planned.params,
                status="running",
                duration_ms=0,
                plan_duration_ms=plan_duration_ms,
                exec_duration_ms=0,
                summary=f"Running {planned.tool}...",
                decision=decision,
                append=False,
            )
        if planned.tool == "text_to_sql":
            seen_signatures.add(sig)
            tool_calls_used += 1
            step_sql_timeout = max(0.5, active_budget.step_timeout(10.0))
            step_llm_timeout = max(
                0.5, active_budget.step_timeout(cfg.llm_timeout_s)
            )
            sql_res = run_text_to_sql(
                provider,
                question=str(planned.params["question"]),
                tables=ctx["warehouse_tables"],
                relationship_hints=relationship_hints,
                history=history_list,
                max_retries=int(planned.params.get("max_retries", 2)),
                max_rows=int(planned.params.get("max_rows", 200)),
                timeout_s=step_sql_timeout,
                llm_timeout_s=step_llm_timeout,
                budget=active_budget,
                allow_external=allow_external,
                usage_sink=usage_sink,
                limit_tracker=limit_tracker,
                max_output_tokens=max_output_tokens,
            )
            ws = ctx.setdefault("workspace_results", {})
            sql_dict = sql_res.to_dict()
            sql_dict["step_id"] = step_id
            ws["text_to_sql"] = sql_dict
            ws.setdefault("sql_history", []).append(sql_dict)
            sql_text_for_step = sql_res.sql or None
            if sql_res.ok and sql_res.query_result is not None:
                status = "ok"
                engine_label = (sql_res.engine or "sql").upper()
                summary = (
                    f"Executed {engine_label} Text-to-SQL returning "
                    f"{sql_res.query_result.row_count} row(s) "
                    f"in {sql_res.attempts} attempt(s)."
                )
            else:
                status = "error"
                last_err = sql_res.errors[-1] if sql_res.errors else "SQL failed."
                summary = (
                    f"Text-to-SQL failed after {sql_res.attempts} attempt(s): "
                    f"{last_err}"
                )
                step_warnings.append(last_err)
                prior_errors.append(summary)
        else:
            handler = TOOL_HANDLERS.get(planned.tool)
            if handler is None:
                prior_errors.append(f"No handler registered for '{planned.tool}'.")
                continue

            seen_signatures.add(sig)
            tool_calls_used += 1
            if planned.tool in _REUSABLE_TOOLS and memory is not None:
                cached = memory.cache.get(
                    memory.research_key(planned.tool, planned.params)
                )
                if (
                    isinstance(cached, dict)
                    and cached.get("validated") is True
                    and isinstance(cached.get("summary"), str)
                    and isinstance(cached.get("ctx"), dict)
                ):
                    summary = f"{cached['summary']} (cached)"
                    for k, v in cached["ctx"].items():
                        if k == "workspace_results" and isinstance(v, dict):
                            ctx.setdefault("workspace_results", {}).update(v)
                        else:
                            ctx[k] = v
                    status = "ok"
                    cached_hit = True
            if not cached_hit:
                try:
                    summary = handler(table, planned.params, ctx)
                    status = "ok"
                except Exception as exc:
                    summary = f"Tool '{planned.tool}' failed: {exc}"
                    status = "error"
                    step_warnings.append(str(exc))
                    prior_errors.append(summary)

        rec = ToolExecutionRecord(tool=planned.tool, status=status, summary=summary)
        tool_records.append(rec)
        snap_created: dict[str, Any] | None = None
        if status == "ok":
            executed_tools.append(planned.tool)
            snap_created = _snapshot_rows_for_step(
                planned.tool, ctx, step_id, planned.params
            )

        exec_duration_ms = int(round((time.perf_counter() - exec_started) * 1000))
        dur_ms = int(round((time.perf_counter() - iter_started) * 1000))
        obs: dict[str, Any] = {
            "step": len(observations) + 1,
            "step_id": step_id,
            "source_step_id": step_id if snap_created is not None else None,
            "execution_id": execution_id,
            "dataset_fingerprint": dataset_fp,
            "tool": planned.tool,
            "params": planned.params,
            "filters": snap_created.get("filters") if snap_created else None,
            "row_count": snap_created.get("row_count") if snap_created else None,
            "status": status,
            "summary": summary,
            "duration_ms": dur_ms,
            "plan_duration_ms": plan_duration_ms,
            "exec_duration_ms": exec_duration_ms,
            "verified": False,
        }
        if cached_hit and cached is not None:
            obs["memory_reused"] = True
            obs["previous_execution_id"] = cached.get("execution_id")
            obs["previous_step_id"] = cached.get("step_id")
        if snap_created and snap_created.get("rows"):
            obs["chart_source"] = {
                "data_ref": planned.tool,
                "source_step_id": step_id,
                "columns": list(snap_created.get("columns") or []),
            }
        structured = extract_structured_observation(planned.tool, ctx)
        if structured is not None:
            obs["data"] = (
                sanitize_external_llm_payload(structured)
                if effective_ext
                else structured
            )
        observations.append(obs)
        step_ev_ids: list[str] = []
        if status == "ok":
            try:
                from aae.agent.evidence import (
                    EvidenceStore,
                    populate_evidence_from_payload,
                    scope_step_evidence,
                )
                from aae.agent.validator import validate_agent_results

                step_store = EvidenceStore()
                step_payload = {
                    "source_name": table.source_name,
                    "rows": ctx.get("rows", len(table.rows)),
                    "columns": ctx.get("columns", len(table.columns)),
                    "duplicate_rows": ctx.get("duplicate_rows", 0),
                    "quality_findings": ctx.get("quality_findings", []),
                    "anomalies": ctx.get("anomalies", []),
                    "correlations": ctx.get("correlations", []),
                    "ab_report": ctx.get("ab_report"),
                    "retention_report": ctx.get("retention_report"),
                    "workspace_results": ctx.get("workspace_results", {}),
                }
                populate_evidence_from_payload(step_store, step_payload, [planned.tool])
                _, step_valid = validate_agent_results(
                    step_payload, [planned.tool], step_store
                )
                if step_valid:
                    refs = scope_step_evidence(
                        step_store, tool=planned.tool, step_id=step_id,
                        execution_id=execution_id, dataset_fingerprint=dataset_fp,
                    )
                    ctx.setdefault("step_evidence", {})[step_id] = refs
                    step_ev_ids = [ref.id for ref in refs]
                    if (
                        refs
                        and planned.tool in {"sql_query", "text_to_sql"}
                        and memory is not None
                        and not active_budget.is_cancelled()
                    ):
                        query = sql_text_for_step or planned.params.get("sql")
                        if isinstance(query, str) and len(query) <= 4000:
                            memory.remember_query(
                                query,
                                max_rows=int(planned.params.get("max_rows", 200)),
                                goal=message,
                                summary=summary,
                            )
                    if (
                        refs
                        and planned.tool in _REUSABLE_TOOLS
                        and memory is not None
                        and not cached_hit
                        and not active_budget.is_cancelled()
                    ):
                        saved_ctx = _snapshot_tool_ctx(planned.tool, ctx)
                        if saved_ctx:
                            memory.remember_result(
                                planned.tool, planned.params,
                                ctx=saved_ctx,
                                summary=summary,
                                goal=message,
                                facts=[
                                    {
                                        "label": ref.label[:160],
                                        "display": ref.display[:100],
                                        "metric": ref.metric,
                                        "group": ref.group,
                                        "unit": ref.unit,
                                        "conditions": ref.conditions,
                                    }
                                    for ref in refs[:6]
                                ],
                                execution_id=execution_id,
                                step_id=step_id,
                            )
            except Exception:
                step_ev_ids = []
        obs["evidence_ids"] = step_ev_ids
        state.record_action(
            step_id=step_id,
            tool=planned.tool,
            params=planned.params,
            status=status,
            summary=summary,
            filters=snap_created.get("filters") if snap_created else None,
            source_step_id=step_id if snap_created is not None else None,
            data=obs.get("data"),
            evidence_ids=step_ev_ids,
            row_count=snap_created.get("row_count") if snap_created else None,
            columns=list(snap_created.get("columns") or []) if snap_created else None,
            decision=decision,
        )
        last_reuse_key = None
        consecutive_reuses = 0
        _emit_timeline_step(
            timeline_steps,
            on_timeline_step,
            step_id=step_id,
            action="call_tool",
            tool=planned.tool,
            params=planned.params,
            status=status,
            duration_ms=dur_ms,
            plan_duration_ms=plan_duration_ms,
            exec_duration_ms=exec_duration_ms,
            summary=summary,
            decision=decision,
            sql=sql_text_for_step,
            reused=cached_hit,
            warnings=step_warnings,
            result_preview=obs.get("data"),
            source_step_id=step_id if snap_created is not None else None,
        )
        criterion_checked = evaluate_step_hypothesis(decision, step_id, step_id)
        if on_tool_event is not None:
            on_tool_event(obs)
        if status == "ok" and decision.get("finish_after") and criterion_checked:
            if report_requested:
                prior_errors.append("Return finish with report_spec.")
                continue
            if dashboard_requested and not ctx.get("dashboard_specs"):
                prior_errors.append("Design the requested dashboard before finishing.")
                continue
            if adaptive and not state.evidence_ids:
                prior_errors.append(
                    "No validated evidence registered; continue research."
                )
                continue
            explicitly_finished = True
            break

    if adaptive:
        if explicitly_finished and executed_tools:
            state.set_completion_assessment({
                "evidence_sufficient": True,
                "needs_more_checks": False,
                "completed_parts": ["Planner declared the final action complete."],
            })
            terminal_reason = None
            prior_errors = []
        else:
            terminal_reason = terminal_reason or (
                prior_errors[-1]
                if prior_errors else "Research iteration/tool limit reached."
            )
            mark_incomplete(terminal_reason)

    return ResearchLoopResult(
        plan_mode=(
            (
                "research_incomplete"
                if (
                    prior_errors or state.is_incomplete
                    or (adaptive and not explicitly_finished)
                )
                else "llm_research"
            )
            if executed_tools
            else "deterministic_fallback"
        ),
        iterations=iterations,
        executed_tools=executed_tools,
        tool_records=tool_records,
        observations=observations,
        ctx=ctx,
        used_fallback=not executed_tools,
        fallback_reason=(
            terminal_reason or (prior_errors[-1] if prior_errors else (
                None if executed_tools else "No tools executed during research loop."
            ))
        ),
        duplicates_blocked=duplicates_blocked,
        retries=retries,
        chart_specs=chart_specs,
        timeline_steps=timeline_steps,
        research_state=state.to_compact_prompt_dict(),
        completion_assessment=state.completion_assessment,
    )
