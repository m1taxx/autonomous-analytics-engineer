"""Live API adapter connecting the LLM-first research loop to /api/v1/agent*."""

from __future__ import annotations

import json
import queue
import threading
from collections.abc import Callable, Iterator, Sequence
from typing import Any

from aae.agent.evidence import EvidenceStore, populate_evidence_from_payload
from aae.agent.graph import run_agent_turn, stream_agent_live
from aae.agent.models import (
    AgentLimits,
    ExecutionBudget,
    ValidationCheck,
    normalize_research_mode,
    research_mode_limits,
)
from aae.agent.research_runner import ResearchLoopResult, run_research_loop
from aae.agent.synthesis import synthesize_research_answer
from aae.agent.validator import validate_agent_results
from aae.analytics import AnalyticsTable
from aae.llm import DisabledProvider, LLMProvider

HEARTBEAT_INTERVAL_S = 5.0


def _sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _resolve_local_provider(
    *,
    use_llm: bool,
    llm_provider_factory: Callable[[], LLMProvider] | None,
) -> LLMProvider | None:
    if not use_llm or llm_provider_factory is None:
        return None
    provider = llm_provider_factory()
    if isinstance(provider, DisabledProvider):
        return None
    if getattr(provider, "is_external", False):
        return None
    return provider


def _build_research_payload(
    table: AnalyticsTable,
    result: ResearchLoopResult,
) -> dict[str, Any]:
    ctx = result.ctx
    return {
        "source_name": table.source_name,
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
) -> dict[str, Any]:
    """Run LLM-first research loop on /api/v1/agent with global budget."""
    mode_enabled = bool(research_mode)
    mode_name = normalize_research_mode(
        research_mode if isinstance(research_mode, str) else "fast"
    )
    active_limits = research_mode_limits(mode_name, base=limits)
    budget = ExecutionBudget(
        timeout_s=active_limits.timeout_s,
        cancel_event=cancel_event or threading.Event(),
    )
    provider = (
        _resolve_local_provider(
            use_llm=use_llm,
            llm_provider_factory=llm_provider_factory,
        )
        if mode_enabled
        else None
    )
    if provider is None:
        return run_agent_turn(
            table,
            message,
            history=history,
            limits=active_limits,
            use_llm=use_llm,
            llm_provider_factory=llm_provider_factory,
            extra_tables=extra_tables,
            memory=memory,
        )

    result = run_research_loop(
        table,
        message,
        provider=provider,
        warehouse_tables=extra_tables,
        history=history,
        limits=active_limits,
        budget=budget,
        memory=memory,
    )
    if result.used_fallback and not result.clarifying_question and (
        result.plan_mode not in {"cancelled", "budget_exhausted"}
    ):
        return run_agent_turn(
            table,
            message,
            history=history,
            limits=active_limits,
            use_llm=False,
            llm_provider_factory=llm_provider_factory,
            extra_tables=extra_tables,
            memory=memory,
        )

    payload = _build_research_payload(table, result)
    store = EvidenceStore()
    populate_evidence_from_payload(store, payload, result.executed_tools)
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
        history=history,
        timeout_s=active_limits.llm_timeout_s,
        budget=budget,
    )
    checks.extend(synthesis.checks)
    is_verified = bool(
        validation_ok
        and synthesis.verified
        and not result.clarifying_question
        and result.plan_mode != "cancelled"
    )

    return {
        "reply": synthesis.text,
        "source_name": table.source_name,
        "rows": payload["rows"],
        "columns": payload["columns"],
        "plan_mode": result.plan_mode,
        "research_mode": mode_name,
        "synthesis_mode": synthesis.mode,
        "synthesis_repaired": synthesis.used_repair,
        "iterations": result.iterations,
        "retries": result.retries,
        "duplicates_blocked": result.duplicates_blocked,
        "tool_calls_used": len(result.tool_records),
        "tools": [
            {**r.to_dict(), "verified": False} for r in result.tool_records
        ],
        "validation": [c.to_dict() for c in checks],
        "validation_ok": validation_ok,
        "verified": is_verified,
        "cancelled": result.plan_mode == "cancelled",
        "clarifying_question": result.clarifying_question,
        "evidence": store.to_list(),
        "charts": result.ctx.get("charts") or [],
        "workspace_results": payload["workspace_results"],
        "used_fallback": result.used_fallback or synthesis.used_fallback,
        "fallback_reason": result.fallback_reason,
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
) -> Iterator[str]:
    """Stream non-buffered SSE events with phases, heartbeats, and cancellation.

    Intermediate ``tool`` events and streamed ``token`` deltas always carry
    ``verified: false``. If verification fails and repair/fallback produces a
    different answer, an ``event: replace`` supersedes the preliminary text.
    """
    mode_enabled = bool(research_mode)
    mode_name = normalize_research_mode(
        research_mode if isinstance(research_mode, str) else "fast"
    )
    active_limits = research_mode_limits(mode_name, base=limits)
    budget = ExecutionBudget(
        timeout_s=active_limits.timeout_s,
        cancel_event=cancel_event or threading.Event(),
    )
    provider = (
        _resolve_local_provider(
            use_llm=use_llm,
            llm_provider_factory=llm_provider_factory,
        )
        if mode_enabled
        else None
    )
    if provider is None:
        yield from stream_agent_live(
            table,
            message,
            history=history,
            limits=active_limits,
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
            "mode": "llm_research",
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
        events_q.put(
            ("phase", {"phase": "tool", "label": phase_label})
        )
        events_q.put(
            (
                "tool",
                {
                    "tool": tool_name,
                    "status": obs.get("status", "ok"),
                    "summary": obs.get("summary", ""),
                    "verified": False,
                },
            )
        )

    def _run_worker() -> None:
        try:
            res = run_research_loop(
                table,
                message,
                provider=provider,
                warehouse_tables=extra_tables,
                history=history,
                limits=active_limits,
                budget=budget,
                memory=memory,
                on_tool_event=_on_tool,
            )
            holder["result"] = res
        except Exception as exc:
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

        if result.used_fallback and not result.clarifying_question and (
            result.plan_mode != "budget_exhausted"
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
            )
            return

        yield _sse("phase", {"phase": "validating", "label": "Validating results"})
        payload = _build_research_payload(table, result)
        store = EvidenceStore()
        populate_evidence_from_payload(store, payload, result.executed_tools)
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

        yield _sse("phase", {"phase": "generating", "label": "Generating answer"})
        synth_q: queue.Queue[tuple[str, Any]] = queue.Queue()
        synth_holder: dict[str, Any] = {}

        def _on_token(delta: str) -> None:
            synth_q.put(("token", {"text": delta, "verified": False}))

        def _run_synth() -> None:
            try:
                synth_holder["result"] = synthesize_research_answer(
                    provider
                    if (validation_ok and not result.clarifying_question)
                    else None,
                    question=message,
                    result=result,
                    store=store,
                    history=history,
                    timeout_s=active_limits.llm_timeout_s,
                    budget=budget,
                    on_token=_on_token,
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

        for check in synthesis.checks:
            yield _sse("validation", check.to_dict())

        is_verified = bool(
            validation_ok
            and synthesis.verified
            and not result.clarifying_question
        )
        if synthesis.streamed_preliminary:
            if synthesis.used_repair or synthesis.used_fallback or not is_verified:
                yield _sse(
                    "replace",
                    {"text": synthesis.text, "verified": is_verified},
                )
        else:
            yield _sse("token", {"text": synthesis.text, "verified": is_verified})

        yield _sse(
            "done",
            {
                "source_name": table.source_name,
                "rows": payload["rows"],
                "columns": payload["columns"],
                "plan_mode": result.plan_mode,
                "research_mode": mode_name,
                "synthesis_mode": synthesis.mode,
                "synthesis_repaired": synthesis.used_repair,
                "iterations": result.iterations,
                "retries": result.retries,
                "tool_calls_used": len(result.tool_records),
                "validation_ok": validation_ok,
                "verified": is_verified,
                "cancelled": False,
                "used_fallback": result.used_fallback or synthesis.used_fallback,
                "fallback_reason": result.fallback_reason,
                "elapsed_s": round(budget.elapsed(), 3),
                "provider": getattr(provider, "provider_name", "ollama"),
                "model": getattr(provider, "model", "local"),
            },
        )
    except GeneratorExit:
        budget.cancel()
        raise
