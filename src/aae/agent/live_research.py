"""Live API adapter connecting the LLM-first research loop to /api/v1/agent*."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator, Sequence
from typing import Any

from aae.agent.evidence import EvidenceStore, populate_evidence_from_payload
from aae.agent.graph import run_agent_turn, stream_agent_live
from aae.agent.models import AgentLimits, ValidationCheck
from aae.agent.research_runner import ResearchLoopResult, run_research_loop
from aae.agent.synthesis import synthesize_research_answer
from aae.agent.validator import validate_agent_results
from aae.analytics import AnalyticsTable
from aae.llm import DisabledProvider, LLMProvider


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


def _format_research_reply(result: ResearchLoopResult) -> str:
    if result.clarifying_question:
        return result.clarifying_question
    lines = [
        f"- **{r.tool}** ({r.status}): {r.summary}"
        for r in result.tool_records
    ]
    return "\n".join(lines) if lines else "No analytical steps were executed."


def run_live_research_turn(
    table: AnalyticsTable,
    message: str,
    *,
    history: Sequence[dict[str, str]] | None = None,
    limits: AgentLimits | None = None,
    use_llm: bool = True,
    research_mode: bool = True,
    llm_provider_factory: Callable[[], LLMProvider] | None = None,
    extra_tables: dict[str, AnalyticsTable] | None = None,
    memory: Any = None,
) -> dict[str, Any]:
    """Run LLM-first research loop on /api/v1/agent with safe fallback."""
    provider = (
        _resolve_local_provider(
            use_llm=use_llm,
            llm_provider_factory=llm_provider_factory,
        )
        if research_mode
        else None
    )
    if provider is None:
        return run_agent_turn(
            table,
            message,
            history=history,
            limits=limits,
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
        limits=limits,
        memory=memory,
    )
    if result.used_fallback and not result.clarifying_question:
        return run_agent_turn(
            table,
            message,
            history=history,
            limits=limits,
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
        provider if (validation_ok and not result.clarifying_question) else None,
        question=message,
        result=result,
        store=store,
        history=history,
        timeout_s=(limits or AgentLimits()).llm_timeout_s,
    )
    checks.extend(synthesis.checks)
    is_verified = bool(
        validation_ok and synthesis.verified and not result.clarifying_question
    )

    return {
        "reply": synthesis.text,
        "source_name": table.source_name,
        "rows": payload["rows"],
        "columns": payload["columns"],
        "plan_mode": result.plan_mode,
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
        "clarifying_question": result.clarifying_question,
        "evidence": store.to_list(),
        "charts": result.ctx.get("charts") or [],
        "workspace_results": payload["workspace_results"],
        "used_fallback": result.used_fallback or synthesis.used_fallback,
        "fallback_reason": result.fallback_reason,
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
    research_mode: bool = True,
    llm_provider_factory: Callable[[], LLMProvider] | None = None,
    extra_tables: dict[str, AnalyticsTable] | None = None,
    memory: Any = None,
) -> Iterator[str]:
    """Stream SSE events from the live LLM-first research loop.

    Intermediate ``tool`` events always carry ``verified: false``. Only after
    independent validation succeeds does ``done`` carry ``verified: true``.
    """
    provider = (
        _resolve_local_provider(
            use_llm=use_llm,
            llm_provider_factory=llm_provider_factory,
        )
        if research_mode
        else None
    )
    if provider is None:
        yield from stream_agent_live(
            table,
            message,
            history=history,
            limits=limits,
            use_llm=use_llm,
            llm_provider_factory=llm_provider_factory,
            extra_tables=extra_tables,
            memory=memory,
        )
        return

    yield _sse(
        "plan",
        {
            "mode": "llm_research",
            "iterations": 0,
            "retries": 0,
            "tool_calls_used": 0,
            "verified": False,
        },
    )

    emitted_events: list[dict[str, Any]] = []
    result = run_research_loop(
        table,
        message,
        provider=provider,
        warehouse_tables=extra_tables,
        history=history,
        limits=limits,
        memory=memory,
        on_tool_event=emitted_events.append,
    )

    if result.used_fallback and not result.clarifying_question:
        yield from stream_agent_live(
            table,
            message,
            history=history,
            limits=limits,
            use_llm=False,
            llm_provider_factory=llm_provider_factory,
            extra_tables=extra_tables,
            memory=memory,
        )
        return

    for event in emitted_events:
        yield _sse(
            "tool",
            {
                "tool": event["tool"],
                "status": event["status"],
                "summary": event["summary"],
                "verified": False,
            },
        )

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

    synthesis = synthesize_research_answer(
        provider if (validation_ok and not result.clarifying_question) else None,
        question=message,
        result=result,
        store=store,
        history=history,
        timeout_s=(limits or AgentLimits()).llm_timeout_s,
    )
    for check in synthesis.checks:
        yield _sse("validation", check.to_dict())

    yield _sse("token", {"text": synthesis.text})
    yield _sse(
        "done",
        {
            "source_name": table.source_name,
            "rows": payload["rows"],
            "columns": payload["columns"],
            "plan_mode": result.plan_mode,
            "synthesis_mode": synthesis.mode,
            "synthesis_repaired": synthesis.used_repair,
            "iterations": result.iterations,
            "retries": result.retries,
            "tool_calls_used": len(result.tool_records),
            "validation_ok": validation_ok,
            "verified": bool(
                validation_ok
                and synthesis.verified
                and not result.clarifying_question
            ),
            "used_fallback": result.used_fallback or synthesis.used_fallback,
            "fallback_reason": result.fallback_reason,
            "provider": getattr(provider, "provider_name", "ollama"),
            "model": getattr(provider, "model", "local"),
        },
    )
