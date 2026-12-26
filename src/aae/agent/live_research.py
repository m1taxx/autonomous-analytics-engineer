"""Live API adapter connecting Fast deterministic + Deep LLM-first loops."""

from __future__ import annotations

import json
import queue
import re
import threading
import time
from collections.abc import Callable, Iterator, Sequence
from typing import Any

from aae.agent.artifacts import ChartSpec, build_artifacts_from_turn
from aae.agent.dashboard import requested_dashboard
from aae.agent.evidence import (
    EvidenceStore,
    merge_research_evidence,
    populate_evidence_from_payload,
)
from aae.agent.graph import (
    _deterministic_plan,
    run_agent_turn,
    stream_agent_live,
)
from aae.agent.handlers import TOOL_HANDLERS
from aae.agent.models import (
    AgentLimits,
    ExecutionBudget,
    ToolExecutionRecord,
    ValidationCheck,
    normalize_research_mode,
    research_mode_limits,
)
from aae.agent.reports import requested_report
from aae.agent.research_runner import (
    ResearchLoopResult,
    _snapshot_tool_ctx,
    extract_structured_observation,
    requested_chart,
    run_research_loop,
)
from aae.agent.synthesis import synthesize_research_answer
from aae.agent.tools import validate_tool_call
from aae.agent.validator import validate_agent_results
from aae.analytics import AnalyticsTable
from aae.chat import normalize_history
from aae.llm import LLMProvider

HEARTBEAT_INTERVAL_S = 5.0
_CYRILLIC_RE = re.compile(r"[а-яА-ЯёЁ]")


def _sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _resolve_local_provider(
    *,
    use_llm: bool,
    llm_provider_factory: Callable[[], LLMProvider] | None,
    allow_external: bool = False,
) -> LLMProvider | None:
    from aae.llm.security import is_provider_call_allowed

    if not use_llm or llm_provider_factory is None:
        return None
    provider = llm_provider_factory()
    allowed, _reason = is_provider_call_allowed(provider, allow_external=allow_external)
    if not allowed:
        return None
    return provider


def _build_research_payload(
    table: AnalyticsTable,
    result: ResearchLoopResult,
) -> dict[str, Any]:
    ctx = result.ctx
    return {
        "source_name": table.source_name,
        "dataset_fingerprint": str(ctx.get("dataset_fingerprint") or "") or None,
        "execution_id": str(ctx.get("execution_id") or "") or None,
        "research_scope": str(ctx.get("research_scope") or "") or None,
        "rows": ctx.get("rows", len(table.rows)),
        "columns": ctx.get("columns", len(table.columns)),
        "duplicate_rows": ctx.get("duplicate_rows", 0),
        "numeric_columns": list(ctx.get("numeric_columns", ())),
        "categorical_columns": list(ctx.get("categorical_columns", ())),
        "binary_columns": list(ctx.get("binary_columns", ())),
        "quality_findings": ctx.get("quality_findings", []),
        "anomalies": ctx.get("anomalies", []),
        "correlations": ctx.get("correlations", []),
        "selected_tests": [],
        "ab_report": ctx.get("ab_report"),
        "retention_report": ctx.get("retention_report"),
        "workspace_results": ctx.get("workspace_results", {}),
        "execution_notes": [r.summary for r in result.tool_records],
    }


def _append_claim_timeline_steps(
    result: ResearchLoopResult,
    synthesis: Any,
) -> list[dict[str, Any]]:
    """Append verified/rejected claim steps to timeline and return them."""
    added: list[dict[str, Any]] = []
    if getattr(synthesis, "claims_verified", None):
        v_idx = len(result.timeline_steps) + 1
        step = {
            "step_id": f"step_synth_verified_claims_{v_idx}",
            "index": v_idx,
            "action": "verify_claims",
            "tool": None,
            "params": None,
            "status": "verified_claim",
            "duration_ms": 0,
            "summary": (
                f"{len(synthesis.claims_verified)} structured claim(s) verified "
                "against EvidenceStore."
            ),
            "verified": True,
        }
        result.timeline_steps.append(step)
        added.append(step)
    if getattr(synthesis, "claims_rejected", None):
        r_idx = len(result.timeline_steps) + 1
        step = {
            "step_id": f"step_synth_rejected_claims_{r_idx}",
            "index": r_idx,
            "action": "verify_claims",
            "tool": None,
            "params": None,
            "status": "rejected_claim",
            "duration_ms": 0,
            "summary": (
                f"{len(synthesis.claims_rejected)} structured claim(s) rejected "
                "during verification."
            ),
            "warnings": [
                f"{r.get('reason')}: {r.get('detail')}"
                for r in synthesis.claims_rejected[:4]
            ],
            "verified": False,
        }
        result.timeline_steps.append(step)
        added.append(step)
    return added


def _needs_deep_research_hint(result: ResearchLoopResult) -> bool:
    if not result.executed_tools or result.plan_mode in {
        "incomplete_research", "research_incomplete", "budget_exhausted"
    }:
        return True
    for rec in result.tool_records:
        if rec.status == "error" or rec.summary.startswith("Skipped "):
            return True
    return False


def _record_missing_chart(
    result: ResearchLoopResult, artifacts: list[dict[str, Any]], question: str
) -> str:
    """Check the requested artifact after server-side chart validation."""
    dashboard_requested = requested_dashboard(question)
    if requested_report(question) and not result.clarifying_question and not any(
        a.get("kind") == "report" and a.get("versions")
        and a["versions"][-1].get("report") for a in artifacts
    ):
        assessment = dict(result.completion_assessment or {})
        assessment.update(evidence_sufficient=False, needs_more_checks=True)
        assessment["remaining_parts"] = [*(assessment.get("remaining_parts") or []),
                                         "Requested evidence-bound report"]
        result.completion_assessment = assessment
        if result.plan_mode == "llm_research":
            result.plan_mode = "research_incomplete"
        return ("\n\nЗапрошенный аналитический отчёт не был построен."
                if _CYRILLIC_RE.search(question) else
                "\n\nThe requested evidence-bound report was not produced.")
    if not (requested_chart(question) or dashboard_requested) or (
        result.clarifying_question
    ):
        return ""
    if not dashboard_requested and any(
        a.get("kind") == "report" and a.get("versions")
        and (a["versions"][-1].get("report") or {}).get("visuals")
        for a in artifacts
    ):
        return ""
    accepted_kinds = {"dashboard"} if dashboard_requested else {"chart", "dashboard"}
    if any(
        art.get("kind") in accepted_kinds
        and art.get("versions")
        and art["versions"][-1].get("verified") is True
        for art in artifacts
    ):
        return ""
    assessment = dict(result.completion_assessment or {})
    remaining = list(assessment.get("remaining_parts") or [])
    missing = (
        "Requested verified dashboard" if dashboard_requested
        else "Requested verified visualization"
    )
    if missing not in remaining:
        remaining.append(missing)
    assessment.update(
        remaining_parts=remaining, evidence_sufficient=False, needs_more_checks=True
    )
    result.completion_assessment = assessment
    if result.research_state is not None:
        result.research_state["completion_assessment"] = assessment
    if result.plan_mode == "llm_research":
        result.plan_mode = "research_incomplete"
    if dashboard_requested:
        if _CYRILLIC_RE.search(question):
            return "\n\nЗапрошенный проверенный дашборд не был построен."
        return "\n\nThe requested verified dashboard was not produced."
    if _CYRILLIC_RE.search(question):
        return "\n\nЗапрошенный проверенный график не был построен."
    return "\n\nThe requested verified chart was not produced."


def _deep_research_hint_text(question: str) -> str:
    if _CYRILLIC_RE.search(question):
        return (
            "\n\nДанных или стандартных инструментов оказалось недостаточно "
            "для полного ответа — попробуйте режим **Deep Research** "
            "для многошагового исследования и SQL."
        )
    return (
        "\n\nStandard tools did not have enough coverage for a complete answer — "
        "try **Deep Research** mode for multi-step investigation and SQL."
    )


def run_deterministic_fast_tools(
    table: AnalyticsTable,
    message: str,
    *,
    warehouse_tables: dict[str, AnalyticsTable] | None = None,
    history: Sequence[dict[str, str]] | None = None,
    budget: ExecutionBudget | None = None,
    memory: Any = None,
    on_tool_event: Callable[[dict[str, Any]], None] | None = None,
) -> ResearchLoopResult:
    """Collect analytical tool results deterministically for Fast Mode.

    Makes ZERO LLM calls, respects ``budget.cancel_event``, reuses validated
    ``AnalysisCache`` entries, and attaches compact structured observations for
    the single follow-up conversational synthesis call.
    """
    active_budget = budget or ExecutionBudget(timeout_s=60.0)
    tables_map = dict(warehouse_tables) if warehouse_tables else {}
    tables_map.setdefault("dataset", table)
    ctx: dict[str, Any] = {
        "source_name": table.source_name,
        "warehouse_tables": tables_map,
        "question": message,
    }
    history_msgs = normalize_history(list(history) if history else None)
    planned_raw = _deterministic_plan(message, history_msgs, tables_map)
    if not planned_raw:
        planned_raw = [{"tool": "profile", "params": {}}]

    observations: list[dict[str, Any]] = []
    executed_tools: list[str] = []
    tool_records: list[ToolExecutionRecord] = []

    for step in planned_raw:
        if active_budget.is_cancelled():
            return ResearchLoopResult(
                plan_mode="cancelled",
                iterations=1,
                executed_tools=executed_tools,
                tool_records=tool_records,
                observations=observations,
                ctx=ctx,
                fallback_reason="Fast mode cancelled by user.",
            )
        if active_budget.is_exhausted():
            return ResearchLoopResult(
                plan_mode="budget_exhausted",
                iterations=1,
                executed_tools=executed_tools,
                tool_records=tool_records,
                observations=observations,
                ctx=ctx,
                fallback_reason=(
                    f"Global budget ({active_budget.timeout_s:.1f}s) exhausted."
                ),
            )
        planned, val_err = validate_tool_call(
            str(step.get("tool", "")), step.get("params") or {}
        )
        if val_err is not None or planned is None:
            continue
        handler = TOOL_HANDLERS.get(planned.tool)
        if handler is None:
            continue

        cached_hit = False
        cache_key: str | None = None
        cacheable = planned.tool not in {"chart", "charts", "text_to_sql"}
        if cacheable and memory is not None and hasattr(memory, "key"):
            try:
                cache_key = memory.key(
                    planned.tool, planned.params, [bool(history_msgs)]
                )
                cached = memory.cache.get(cache_key)
            except Exception:
                cached = None
            if (
                isinstance(cached, dict)
                and cached.get("validated") is True
                and isinstance(cached.get("summary"), str)
            ):
                summary = f"{cached['summary']} (cached)"
                saved_ctx = cached.get("ctx")
                if isinstance(saved_ctx, dict):
                    for k, v in saved_ctx.items():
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
                if (
                    cacheable
                    and memory is not None
                    and cache_key is not None
                    and not active_budget.is_cancelled()
                ):
                    saved_ctx = _snapshot_tool_ctx(planned.tool, ctx)
                    if saved_ctx:
                        try:
                            memory.cache.put(
                                cache_key,
                                {
                                    "validated": True,
                                    "summary": summary,
                                    "ctx": saved_ctx,
                                },
                            )
                        except Exception:
                            pass
            except Exception as exc:
                summary = f"Tool '{planned.tool}' failed: {exc}"
                status = "error"

        rec = ToolExecutionRecord(tool=planned.tool, status=status, summary=summary)
        tool_records.append(rec)
        if status == "ok":
            executed_tools.append(planned.tool)

        obs: dict[str, Any] = {
            "step": len(observations) + 1,
            "tool": planned.tool,
            "params": planned.params,
            "status": status,
            "summary": summary,
            "verified": False,
        }
        structured = extract_structured_observation(planned.tool, ctx)
        if structured is not None:
            obs["data"] = structured
        observations.append(obs)
        if on_tool_event is not None:
            on_tool_event(obs)

    return ResearchLoopResult(
        plan_mode="fast_deterministic",
        iterations=1,
        executed_tools=executed_tools,
        tool_records=tool_records,
        observations=observations,
        ctx=ctx,
    )


def _collect_chart_specs(
    result: ResearchLoopResult,
    synthesis_spec: dict[str, Any] | None,
) -> list[ChartSpec]:
    specs: list[ChartSpec] = []
    seen: set[str] = set()
    for raw in [*result.chart_specs, *([synthesis_spec] if synthesis_spec else [])]:
        if not isinstance(raw, dict):
            continue
        spec, err = ChartSpec.from_dict(raw)
        if spec is None or err is not None:
            continue
        sig = json.dumps(spec.to_dict(), sort_keys=True, ensure_ascii=False)
        if sig in seen:
            continue
        seen.add(sig)
        specs.append(spec)
    return specs


def run_live_research_turn(
    table: AnalyticsTable,
    message: str,
    *,
    history: Sequence[dict[str, str]] | None = None,
    limits: AgentLimits | None = None,
    use_llm: bool = True,
    research_mode: bool | str = "fast",
    llm_provider_factory: Callable[[], LLMProvider] | None = None,
    extra_tables: dict[str, AnalyticsTable] | None = None,
    memory: Any = None,
    cancel_event: threading.Event | None = None,
    active_artifacts: list[dict[str, Any]] | None = None,
    allow_external: bool = False,
    usage_sink: Any = None,
    limit_tracker: Any = None,
    max_output_tokens: int | None = None,
) -> dict[str, Any]:
    """Run Deterministic (0 LLM), Fast (1 LLM call), or Deep LLM-first mode."""
    mode_enabled = bool(research_mode)
    mode_name = normalize_research_mode(
        research_mode if isinstance(research_mode, str) else "fast"
    )
    active_limits = research_mode_limits(mode_name, base=limits)
    budget = ExecutionBudget(
        timeout_s=active_limits.timeout_s,
        cancel_event=cancel_event or threading.Event(),
    )
    if mode_name == "deterministic":
        resp = run_agent_turn(
            table,
            message,
            history=history,
            limits=active_limits,
            use_llm=False,
            llm_provider_factory=None,
            extra_tables=extra_tables,
            memory=memory,
        )
        resp["research_mode"] = "deterministic"
        resp.setdefault("timeline", [])
        resp.setdefault("artifacts", [])
        resp.setdefault("artifact_warnings", [])
        return resp

    provider = (
        _resolve_local_provider(
            use_llm=use_llm,
            llm_provider_factory=llm_provider_factory,
            allow_external=allow_external,
        )
        if mode_enabled
        else None
    )
    if provider is None:
        resp = run_agent_turn(
            table,
            message,
            history=history,
            limits=active_limits,
            use_llm=use_llm,
            llm_provider_factory=llm_provider_factory,
            extra_tables=extra_tables,
            memory=memory,
        )
        resp.setdefault("timeline", [])
        resp.setdefault("artifacts", [])
        resp.setdefault("artifact_warnings", [])
        return resp

    result = run_research_loop(
        table,
        message,
        provider=provider,
        warehouse_tables=extra_tables,
        history=history,
        limits=active_limits,
        budget=budget.research_window(
            active_limits.llm_timeout_s,
            reserve_fraction=0.45 if mode_name == "fast" else 0.35,
        ),
        memory=memory,
        active_artifacts=active_artifacts,
        allow_external=allow_external,
        usage_sink=usage_sink,
        limit_tracker=limit_tracker,
        max_output_tokens=max_output_tokens,
        research_mode=mode_name,
    )
    max_repairs = 0 if mode_name == "fast" else 1

    if (
        result.used_fallback
        and not result.clarifying_question
        and result.plan_mode not in {
            "cancelled", "budget_exhausted", "research_incomplete"
        }
    ):
        resp = run_agent_turn(
            table,
            message,
            history=history,
            limits=active_limits,
            use_llm=False,
            llm_provider_factory=llm_provider_factory,
            extra_tables=extra_tables,
            memory=memory,
        )
        resp["fallback_reason"] = result.fallback_reason
        resp["verified"] = False
        resp["used_fallback"] = True
        resp.setdefault("timeline", result.timeline_steps)
        resp.setdefault("artifacts", [])
        resp.setdefault("artifact_warnings", [])
        return resp

    payload = _build_research_payload(table, result)
    store = EvidenceStore()
    populate_evidence_from_payload(store, payload, result.executed_tools)
    store = merge_research_evidence(
        store, result.ctx.get("step_evidence", {}),
        execution_id=payload.get("execution_id"),
        dataset_fingerprint=payload.get("dataset_fingerprint"),
    )
    checks: list[ValidationCheck] = []
    validation_ok = False
    if result.executed_tools:
        checks, validation_ok = validate_agent_results(
            payload, result.executed_tools, store
        )

    synthesis = synthesize_research_answer(
        provider
        if (
            validation_ok
            and not result.clarifying_question
            and result.plan_mode != "cancelled"
        )
        else None,
        question=message,
        result=result,
        store=store,
        payload=payload,
        history=history,
        timeout_s=active_limits.llm_timeout_s,
        max_repair_attempts=max_repairs,
        allow_optional_chart=mode_name != "fast" or requested_chart(message),
        budget=budget,
        active_artifacts=active_artifacts,
        allow_external=allow_external,
        usage_sink=usage_sink,
        limit_tracker=limit_tracker,
        max_output_tokens=max_output_tokens,
    )
    checks.extend(synthesis.checks)
    reply_text = synthesis.text
    suggest_deep = mode_name == "fast" and _needs_deep_research_hint(result)
    if suggest_deep:
        reply_text += _deep_research_hint_text(message)

    is_verified = bool(
        validation_ok
        and synthesis.verified
        and not result.clarifying_question
        and result.plan_mode not in {
            "cancelled",
            "budget_exhausted",
            "research_incomplete",
            "incomplete_research",
        }
        and synthesis.mode not in {"cancelled", "budget_exhausted", "timeout"}
    )
    fallback_reason = synthesis.fallback_reason or result.fallback_reason

    _append_claim_timeline_steps(result, synthesis)

    chart_specs = _collect_chart_specs(result, synthesis.chart_spec)
    result.ctx["report_validation_ok"] = validation_ok
    artifacts, artifact_warnings = build_artifacts_from_turn(
        ctx=result.ctx,
        chart_specs=chart_specs,
        reply_text=reply_text,
        active_artifacts=active_artifacts,
        change_note=message[:120] or "Follow-up update",
        evidence_store=store,
    )
    missing_chart = _record_missing_chart(result, artifacts, message)
    if missing_chart:
        is_verified = False
        reply_text += missing_chart
        fallback_reason = fallback_reason or (
            "requested_report_not_produced" if requested_report(message)
            else "requested_dashboard_not_verified" if requested_dashboard(message)
            else "requested_chart_not_verified"
        )
    charts_out = list(result.ctx.get("charts") or [])
    for art in artifacts:
        if art.get("kind") == "chart" and art.get("versions"):
            latest = art["versions"][-1]
            if isinstance(latest, dict) and latest.get("figure"):
                charts_out.append(latest["figure"])

    return {
        "reply": reply_text,
        "source_name": table.source_name,
        "dataset_fingerprint": payload.get("dataset_fingerprint"),
        "knowledge_scope": result.ctx.get("knowledge_scope"),
        "rows": payload["rows"],
        "columns": payload["columns"],
        "plan_mode": result.plan_mode,
        "research_mode": mode_name,
        "suggest_deep_research": suggest_deep,
        "synthesis_mode": synthesis.mode,
        "synthesis_repaired": synthesis.used_repair,
        "partial_preserved": synthesis.partial_preserved,
        "diagnostics": synthesis.diagnostics,
        "claims_verified": synthesis.claims_verified,
        "claims_rejected": synthesis.claims_rejected,
        "has_hypotheses": synthesis.has_hypotheses,
        "has_recommendations": synthesis.has_recommendations,
        "iterations": result.iterations,
        "retries": result.retries,
        "duplicates_blocked": result.duplicates_blocked,
        "tool_calls_used": len(result.tool_records),
        "tools": [{**r.to_dict(), "verified": False} for r in result.tool_records],
        "validation": [c.to_dict() for c in checks],
        "validation_ok": validation_ok,
        "verified": is_verified,
        "cancelled": result.plan_mode == "cancelled",
        "clarifying_question": result.clarifying_question,
        "evidence": store.to_list(),
        "charts": charts_out,
        "artifacts": artifacts,
        "artifact_warnings": artifact_warnings,
        "timeline": result.timeline_steps,
        "research_state": (
            {k: v for k, v in result.research_state.items()
             if k != "confirmed_knowledge"}
            if result.research_state is not None else None
        ),
        "completion_assessment": result.completion_assessment,
        "workspace_results": payload["workspace_results"],
        "used_fallback": result.used_fallback or synthesis.used_fallback,
        "fallback_reason": fallback_reason,
        "elapsed_s": round(budget.elapsed(), 3),
        "provider": getattr(provider, "provider_name", "ollama"),
        "model": getattr(provider, "model", "local"),
    }


def stream_live_research(
    table: AnalyticsTable,
    message: str,
    *,
    history: Sequence[dict[str, str]] | None = None,
    limits: AgentLimits | None = None,
    use_llm: bool = True,
    research_mode: bool | str = "fast",
    llm_provider_factory: Callable[[], LLMProvider] | None = None,
    extra_tables: dict[str, AnalyticsTable] | None = None,
    memory: Any = None,
    cancel_event: threading.Event | None = None,
    heartbeat_interval_s: float = HEARTBEAT_INTERVAL_S,
    active_artifacts: list[dict[str, Any]] | None = None,
    allow_external: bool = False,
    usage_sink: Any = None,
    limit_tracker: Any = None,
    max_output_tokens: int | None = None,
) -> Iterator[str]:
    """Stream non-buffered SSE events for Deterministic, Fast, or Deep mode."""
    mode_enabled = bool(research_mode)
    mode_name = normalize_research_mode(
        research_mode if isinstance(research_mode, str) else "fast"
    )
    active_limits = research_mode_limits(mode_name, base=limits)
    budget = ExecutionBudget(
        timeout_s=active_limits.timeout_s,
        cancel_event=cancel_event or threading.Event(),
    )
    if mode_name == "deterministic":
        yield from stream_agent_live(
            table,
            message,
            history=history,
            limits=active_limits,
            use_llm=False,
            llm_provider_factory=None,
            extra_tables=extra_tables,
            memory=memory,
        )
        return

    provider = (
        _resolve_local_provider(
            use_llm=use_llm,
            llm_provider_factory=llm_provider_factory,
            allow_external=allow_external,
        )
        if mode_enabled
        else None
    )
    if provider is None:
        fallback_limits = research_mode_limits("deterministic", base=active_limits)
        yield from stream_agent_live(
            table,
            message,
            history=history,
            limits=fallback_limits,
            use_llm=use_llm,
            llm_provider_factory=llm_provider_factory,
            extra_tables=extra_tables,
            memory=memory,
        )
        return

    yield _sse("phase", {"phase": "planning", "label": "Planning"})
    yield _sse(
        "plan",
        {
            "mode": "llm_research_fast" if mode_name == "fast" else "llm_research",
            "research_mode": mode_name,
            "timeout_s": active_limits.timeout_s,
            "iterations": 0,
            "retries": 0,
            "tool_calls_used": 0,
            "verified": False,
        },
    )

    events_q: queue.Queue[tuple[str, Any]] = queue.Queue()
    holder: dict[str, ResearchLoopResult] = {}

    def _on_tool(obs: dict[str, Any]) -> None:
        tool_name = str(obs.get("tool", ""))
        phase_label = (
            "Querying data"
            if tool_name in {"sql_query", "text_to_sql"}
            else "Executing tools"
        )
        events_q.put(("phase", {"phase": "tool", "label": phase_label}))
        events_q.put(
            (
                "tool",
                {
                    "tool": tool_name,
                    "step_id": obs.get("step_id"),
                    "status": obs.get("status", "ok"),
                    "summary": obs.get("summary", ""),
                    "duration_ms": obs.get("duration_ms"),
                    "verified": False,
                },
            )
        )

    def _on_timeline_step(step: dict[str, Any]) -> None:
        events_q.put(("timeline_step", step))

    def _run_worker() -> None:
        try:
            res = run_research_loop(
                table,
                message,
                provider=provider,
                warehouse_tables=extra_tables,
                history=history,
                limits=active_limits,
                budget=budget.research_window(
                    active_limits.llm_timeout_s,
                    reserve_fraction=0.45 if mode_name == "fast" else 0.35,
                ),
                memory=memory,
                on_tool_event=_on_tool,
                on_timeline_step=_on_timeline_step,
                active_artifacts=active_artifacts,
                allow_external=allow_external,
                usage_sink=usage_sink,
                limit_tracker=limit_tracker,
                max_output_tokens=max_output_tokens,
                research_mode=mode_name,
            )
            holder["result"] = res
        except Exception as exc:
            events_q.put(
                (
                    "timeline_step",
                    {
                        "step_id": "step_error",
                        "index": 999,
                        "action": "error",
                        "tool": None,
                        "status": "error",
                        "duration_ms": int(round(budget.elapsed() * 1000)),
                        "summary": str(exc),
                        "warnings": [str(exc)],
                        "verified": False,
                    },
                )
            )
            events_q.put(("error", {"message": str(exc)}))
        finally:
            events_q.put(("__loop_done__", None))

    worker = threading.Thread(target=_run_worker, daemon=True)
    worker.start()

    try:
        while True:
            try:
                kind, data = events_q.get(timeout=max(0.05, heartbeat_interval_s))
            except queue.Empty:
                if budget.is_cancelled():
                    break
                yield _sse(
                    "heartbeat",
                    {"elapsed_s": round(budget.elapsed(), 2)},
                )
                continue
            if kind == "__loop_done__":
                break
            if kind == "error":
                yield _sse("error", data)
                return
            yield _sse(kind, data)

        result = holder.get("result")
        if result is None or budget.is_cancelled() or result.plan_mode == "cancelled":
            yield _sse(
                "done",
                {
                    "source_name": table.source_name,
                    "plan_mode": "cancelled",
                    "research_mode": mode_name,
                    "cancelled": True,
                    "verified": False,
                    "validation_ok": False,
                    "elapsed_s": round(budget.elapsed(), 3),
                },
            )
            return

        if (
            result.used_fallback
            and not result.clarifying_question
            and (result.plan_mode != "budget_exhausted")
        ):
            yield from stream_agent_live(
                table,
                message,
                history=history,
                limits=active_limits,
                use_llm=False,
                llm_provider_factory=llm_provider_factory,
                extra_tables=extra_tables,
                memory=memory,
                fallback_reason=result.fallback_reason,
            )
            return

        yield _sse("phase", {"phase": "validating", "label": "Validating results"})
        val_started = time.perf_counter()
        payload = _build_research_payload(table, result)
        store = EvidenceStore()
        populate_evidence_from_payload(store, payload, result.executed_tools)
        store = merge_research_evidence(
            store, result.ctx.get("step_evidence", {}),
            execution_id=payload.get("execution_id"),
            dataset_fingerprint=payload.get("dataset_fingerprint"),
        )
        if store.all():
            yield _sse("evidence", {"items": store.to_list()})

        checks: list[ValidationCheck] = []
        validation_ok = False
        if result.executed_tools:
            checks, validation_ok = validate_agent_results(
                payload, result.executed_tools, store
            )
            for check in checks:
                yield _sse("validation", check.to_dict())
        val_step = {
            "step_id": f"step_validating_{len(result.timeline_steps) + 1}",
            "index": len(result.timeline_steps) + 1,
            "action": "validating",
            "tool": None,
            "status": "ok" if validation_ok else "warn",
            "duration_ms": int(round((time.perf_counter() - val_started) * 1000)),
            "summary": (
                f"Validated {len(checks)} check(s) across "
                f"{len(result.executed_tools)} tool(s)."
            ),
            "verified": validation_ok,
        }
        result.timeline_steps.append(val_step)
        yield _sse("timeline_step", val_step)

        yield _sse("phase", {"phase": "generating", "label": "Generating answer"})
        gen_started = time.perf_counter()
        synth_q: queue.Queue[tuple[str, Any]] = queue.Queue()
        synth_holder: dict[str, Any] = {}
        max_repairs = 0 if mode_name == "fast" else 1

        def _on_token(delta: str) -> None:
            synth_q.put(
                ("token", {"text": delta, "verified": False, "preliminary": True})
            )

        def _run_synth() -> None:
            try:
                synth_holder["result"] = synthesize_research_answer(
                    provider
                    if (validation_ok and not result.clarifying_question)
                    else None,
                    question=message,
                    result=result,
                    store=store,
                    payload=payload,
                    history=history,
                    timeout_s=active_limits.llm_timeout_s,
                    max_repair_attempts=max_repairs,
                    allow_optional_chart=(
                        mode_name != "fast" or requested_chart(message)
                    ),
                    budget=budget,
                    on_token=_on_token,
                    active_artifacts=active_artifacts,
                    allow_external=allow_external,
                    usage_sink=usage_sink,
                    limit_tracker=limit_tracker,
                    max_output_tokens=max_output_tokens,
                )
            finally:
                synth_q.put(("__synth_done__", None))

        synth_thread = threading.Thread(target=_run_synth, daemon=True)
        synth_thread.start()

        while True:
            try:
                kind, data = synth_q.get(timeout=max(0.05, heartbeat_interval_s))
            except queue.Empty:
                if budget.is_cancelled():
                    break
                yield _sse("heartbeat", {"elapsed_s": round(budget.elapsed(), 2)})
                continue
            if kind == "__synth_done__":
                break
            yield _sse(kind, data)

        synthesis = synth_holder.get("result")
        if synthesis is None or budget.is_cancelled():
            was_cancelled = budget.is_cancelled()
            cancel_step = {
                "step_id": f"step_cancelled_{len(result.timeline_steps) + 1}",
                "index": len(result.timeline_steps) + 1,
                "action": "cancelled" if was_cancelled else "error",
                "tool": None,
                "status": "warn" if was_cancelled else "error",
                "duration_ms": int(round((time.perf_counter() - gen_started) * 1000)),
                "summary": (
                    "Generation cancelled by user."
                    if was_cancelled
                    else "Synthesis interrupted before completion."
                ),
                "verified": False,
            }
            result.timeline_steps.append(cancel_step)
            yield _sse("timeline_step", cancel_step)
            chart_specs = _collect_chart_specs(result, None)
            artifacts, artifact_warnings = build_artifacts_from_turn(
                ctx=result.ctx,
                chart_specs=chart_specs,
                reply_text="",
                active_artifacts=active_artifacts,
                change_note=message[:120] or "Partial results",
                evidence_store=store,
            )
            for art in artifacts:
                yield _sse("artifact", art)
            yield _sse(
                "done",
                {
                    "source_name": table.source_name,
                    "dataset_fingerprint": payload.get("dataset_fingerprint"),
                    "plan_mode": "cancelled" if was_cancelled else result.plan_mode,
                    "research_mode": mode_name,
                    "cancelled": was_cancelled,
                    "verified": False,
                    "validation_ok": False,
                    "elapsed_s": round(budget.elapsed(), 3),
                    "timeline": result.timeline_steps,
                    "artifacts": artifacts,
                    "artifact_warnings": artifact_warnings,
                },
            )
            return

        is_incomplete = synthesis.mode in {
            "budget_exhausted",
            "cancelled",
            "timeout",
        }
        gen_status = (
            "warn"
            if (
                is_incomplete
                or synthesis.used_fallback
                or not synthesis.verified
                or result.plan_mode in {"research_incomplete", "incomplete_research"}
            )
            else "ok"
        )
        gen_summary = (
            "Synthesis incomplete (budget_exhausted); verified tool artifacts kept."
            if synthesis.mode == "budget_exhausted"
            else f"Synthesis finished ({synthesis.mode})."
        )
        gen_step = {
            "step_id": f"step_generating_{len(result.timeline_steps) + 1}",
            "index": len(result.timeline_steps) + 1,
            "action": "generating",
            "tool": None,
            "status": gen_status,
            "duration_ms": int(round((time.perf_counter() - gen_started) * 1000)),
            "summary": gen_summary,
            "verified": bool(synthesis.verified and not is_incomplete),
        }
        result.timeline_steps.append(gen_step)
        yield _sse("timeline_step", gen_step)
        for claim_step in _append_claim_timeline_steps(result, synthesis):
            yield _sse("timeline_step", claim_step)

        for check in synthesis.checks:
            yield _sse("validation", check.to_dict())

        final_text = synthesis.text
        suggest_deep = mode_name == "fast" and _needs_deep_research_hint(result)
        if suggest_deep:
            final_text += _deep_research_hint_text(message)

        is_verified = bool(
            validation_ok
            and synthesis.verified
            and not result.clarifying_question
            and result.plan_mode not in {
                "cancelled",
                "budget_exhausted",
                "research_incomplete",
                "incomplete_research",
            }
            and not is_incomplete
        )
        fallback_reason = synthesis.fallback_reason or result.fallback_reason
        chart_specs = _collect_chart_specs(result, synthesis.chart_spec)
        result.ctx["report_validation_ok"] = validation_ok
        artifacts, artifact_warnings = build_artifacts_from_turn(
            ctx=result.ctx,
            chart_specs=chart_specs,
            reply_text=final_text,
            active_artifacts=active_artifacts,
            change_note=message[:120] or "Follow-up update",
            evidence_store=store,
        )
        missing_chart = _record_missing_chart(result, artifacts, message)
        if missing_chart:
            is_verified = False
            final_text += missing_chart
            fallback_reason = fallback_reason or (
                "requested_report_not_produced" if requested_report(message)
                else "requested_dashboard_not_verified" if requested_dashboard(message)
                else "requested_chart_not_verified"
            )
        if synthesis.streamed_preliminary:
            if (
                synthesis.used_repair
                or synthesis.used_fallback
                or not is_verified
                or suggest_deep
                or final_text != synthesis.raw_streamed
            ):
                yield _sse(
                    "replace",
                    {
                        "text": final_text,
                        "verified": is_verified,
                        "preliminary": False,
                        "fallback_reason": fallback_reason,
                        "partial_preserved": synthesis.partial_preserved,
                        "diagnostics": synthesis.diagnostics,
                        "has_hypotheses": synthesis.has_hypotheses,
                        "has_recommendations": synthesis.has_recommendations,
                    },
                )
        else:
            yield _sse(
                "token",
                {"text": final_text, "verified": is_verified, "preliminary": False},
            )

        for art in artifacts:
            yield _sse("artifact", art)

        yield _sse(
            "done",
            {
                "source_name": table.source_name,
                "dataset_fingerprint": payload.get("dataset_fingerprint"),
                "knowledge_scope": result.ctx.get("knowledge_scope"),
                "rows": payload["rows"],
                "columns": payload["columns"],
                "plan_mode": result.plan_mode,
                "research_mode": mode_name,
                "suggest_deep_research": suggest_deep,
                "synthesis_mode": synthesis.mode,
                "synthesis_repaired": synthesis.used_repair,
                "partial_preserved": synthesis.partial_preserved,
                "diagnostics": synthesis.diagnostics,
                "claims_verified": synthesis.claims_verified,
                "claims_rejected": synthesis.claims_rejected,
                "has_hypotheses": synthesis.has_hypotheses,
                "has_recommendations": synthesis.has_recommendations,
                "iterations": result.iterations,
                "retries": result.retries,
                "tool_calls_used": len(result.tool_records),
                "validation_ok": validation_ok,
                "verified": is_verified,
                "cancelled": False,
                "used_fallback": result.used_fallback or synthesis.used_fallback,
                "fallback_reason": fallback_reason,
                "elapsed_s": round(budget.elapsed(), 3),
                "provider": getattr(provider, "provider_name", "ollama"),
                "model": getattr(provider, "model", "local"),
                "timeline": result.timeline_steps,
                "research_state": (
                    {k: v for k, v in result.research_state.items()
                     if k != "confirmed_knowledge"}
                    if result.research_state is not None else None
                ),
                "completion_assessment": result.completion_assessment,
                "artifacts": artifacts,
                "artifact_warnings": artifact_warnings,
            },
        )
    except GeneratorExit:
        budget.cancel()
        raise
