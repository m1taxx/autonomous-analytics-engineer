"""Executable LLM-first multi-step research loop runner with strict safeguards."""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

from aae.agent.handlers import TOOL_HANDLERS
from aae.agent.models import AgentLimits, ToolExecutionRecord
from aae.agent.research import call_signature, decide_next_research_step
from aae.agent.schema import (
    build_table_schema_metadata,
    build_warehouse_schema_metadata,
)
from aae.agent.tools import validate_tool_call
from aae.analytics import AnalyticsTable
from aae.llm import DisabledProvider, LLMProvider

ToolEventCallback = Callable[[dict[str, Any]], None]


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


def run_research_loop(
    table: AnalyticsTable,
    message: str,
    *,
    provider: LLMProvider,
    warehouse_tables: dict[str, AnalyticsTable] | None = None,
    history: Sequence[dict[str, str]] | None = None,
    limits: AgentLimits | None = None,
    on_tool_event: ToolEventCallback | None = None,
) -> ResearchLoopResult:
    """Execute a bounded LLM-first observe -> decide -> act research loop.

    All intermediate tool events emitted via ``on_tool_event`` explicitly carry
    ``verified=False``; only an independent post-execution validator may mark
    findings as verified.
    """
    cfg = limits or AgentLimits()
    if isinstance(provider, DisabledProvider):
        return ResearchLoopResult(
            plan_mode="deterministic_fallback",
            iterations=0,
            used_fallback=True,
            fallback_reason="LLM provider is disabled.",
        )

    schema = build_table_schema_metadata(table)
    tables_schema = (
        build_warehouse_schema_metadata(warehouse_tables)
        if warehouse_tables
        else None
    )
    ctx: dict[str, Any] = {
        "source_name": table.source_name,
        "warehouse_tables": warehouse_tables or {"dataset": table},
    }
    history_list = list(history or [])[-cfg.max_history :] if cfg.max_history else []
    observations: list[dict[str, Any]] = []
    executed_tools: list[str] = []
    tool_records: list[ToolExecutionRecord] = []
    seen_signatures: set[str] = set()
    prior_errors: list[str] = []

    started_at = time.monotonic()
    iterations = 0
    retries = 0
    duplicates_blocked = 0
    tool_calls_used = 0

    while (
        iterations < cfg.max_iterations
        and tool_calls_used < cfg.max_tool_calls
    ):
        elapsed = time.monotonic() - started_at
        if elapsed >= cfg.timeout_s:
            return ResearchLoopResult(
                plan_mode="llm_research_timeout",
                iterations=iterations,
                executed_tools=executed_tools,
                tool_records=tool_records,
                observations=observations,
                ctx=ctx,
                used_fallback=not executed_tools,
                fallback_reason=(
                    f"Research loop reached timeout_s={cfg.timeout_s:.1f}s."
                ),
                duplicates_blocked=duplicates_blocked,
                retries=retries,
            )

        iterations += 1
        step_timeout = min(cfg.llm_timeout_s, max(1.0, cfg.timeout_s - elapsed))
        decision, err = decide_next_research_step(
            provider,
            message=message,
            schema=schema,
            tables_schema=tables_schema,
            observations=observations,
            history=history_list,
            prior_errors=prior_errors or None,
            timeout_s=step_timeout,
        )

        if decision is None:
            prior_errors.append(err or "Invalid research decision.")
            if retries < cfg.max_plan_retries:
                retries += 1
                continue
            return ResearchLoopResult(
                plan_mode=(
                    "llm_research" if executed_tools else "deterministic_fallback"
                ),
                iterations=iterations,
                executed_tools=executed_tools,
                tool_records=tool_records,
                observations=observations,
                ctx=ctx,
                used_fallback=not executed_tools,
                fallback_reason=err,
                duplicates_blocked=duplicates_blocked,
                retries=retries,
            )

        prior_errors = []
        action = decision["action"]

        if action == "clarify":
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
            )

        if action == "finish":
            return ResearchLoopResult(
                plan_mode="llm_research",
                iterations=iterations,
                executed_tools=executed_tools,
                tool_records=tool_records,
                observations=observations,
                ctx=ctx,
                used_fallback=False,
                duplicates_blocked=duplicates_blocked,
                retries=retries,
            )

        # action == "call_tool"
        planned, val_err = validate_tool_call(decision["tool"], decision["params"])
        if val_err is not None or planned is None:
            prior_errors.append(val_err or "Tool validation failed.")
            if retries < cfg.max_plan_retries:
                retries += 1
                continue
            break

        sig = call_signature(planned.tool, planned.params)
        if sig in seen_signatures:
            duplicates_blocked += 1
            prior_errors.append(
                f"Duplicate call blocked: '{planned.tool}' with same params "
                "was already executed."
            )
            if retries < cfg.max_plan_retries:
                retries += 1
                continue
            break

        handler = TOOL_HANDLERS.get(planned.tool)
        if handler is None:
            prior_errors.append(f"No handler registered for '{planned.tool}'.")
            continue

        seen_signatures.add(sig)
        tool_calls_used += 1
        try:
            summary = handler(table, planned.params, ctx)
            status = "ok"
        except Exception as exc:
            summary = f"Tool '{planned.tool}' failed: {exc}"
            status = "error"
            prior_errors.append(summary)

        rec = ToolExecutionRecord(tool=planned.tool, status=status, summary=summary)
        tool_records.append(rec)
        if status == "ok":
            executed_tools.append(planned.tool)

        obs = {
            "step": len(observations) + 1,
            "tool": planned.tool,
            "params": planned.params,
            "status": status,
            "summary": summary,
            "verified": False,
        }
        observations.append(obs)
        if on_tool_event is not None:
            on_tool_event(obs)

    return ResearchLoopResult(
        plan_mode="llm_research" if executed_tools else "deterministic_fallback",
        iterations=iterations,
        executed_tools=executed_tools,
        tool_records=tool_records,
        observations=observations,
        ctx=ctx,
        used_fallback=not executed_tools,
        fallback_reason=(
            None if executed_tools else "No tools executed during research loop."
        ),
        duplicates_blocked=duplicates_blocked,
        retries=retries,
    )
