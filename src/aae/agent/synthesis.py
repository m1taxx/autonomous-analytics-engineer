"""Conversational synthesis with streaming, verification, and self-repair."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

from aae.agent.evidence import EvidenceStore
from aae.agent.models import ValidationCheck
from aae.agent.research_runner import ResearchLoopResult
from aae.agent.validator import validate_synthesized_text, verify_claims_with_context
from aae.llm import DisabledProvider, LLMProvider
from aae.llm.models import LLMRequest

_SYNTHESIS_PROMPT = (
    "You are an insightful senior data analyst answering the user's question in a "
    "natural, conversational style (match the language of the user's question). "
    "Write a concise, direct answer grounded strictly in the provided structured "
    "observations and verified evidence. "
    "Never dump raw tool lists or invent numbers, trends, units, or group winners. "
    "Bind every numeric figure accurately to its exact metric and group."
)

_REPAIR_PROMPT = (
    "Revise the draft analytical answer to fix ONLY the listed verification issues. "
    "Match the language of the user's question and preserve natural prose. "
    "Use strictly the exact numbers, signs, units, metrics, and groups from the "
    "verified evidence. Remove any claim that cannot be supported."
)


@dataclass
class SynthesisResult:
    """Result of synthesizing and verifying a conversational analytical answer."""

    text: str
    mode: str
    verified: bool
    checks: list[ValidationCheck] = field(default_factory=list)
    issues: list[str] = field(default_factory=list)
    used_repair: bool = False
    used_fallback: bool = False
    streamed_preliminary: bool = False


def _deterministic_summary(result: ResearchLoopResult) -> str:
    if result.clarifying_question:
        return result.clarifying_question
    lines = [
        f"- **{r.tool}** ({r.status}): {r.summary}"
        for r in result.tool_records
    ]
    return "\n".join(lines) if lines else "No analytical steps were executed."


def _check_draft(
    raw_text: str, store: EvidenceStore
) -> tuple[str, list[ValidationCheck], list[str], bool]:
    resolved, ground_check = validate_synthesized_text(raw_text, store)
    issues, ctx_check = verify_claims_with_context(resolved, store)
    checks = [ground_check, ctx_check]
    all_issues = list(issues)
    if ground_check.status != "ok":
        all_issues.append(ground_check.message)
    ok = ground_check.status == "ok" and ctx_check.status == "ok"
    return resolved, checks, all_issues, ok


def synthesize_research_answer(
    provider: LLMProvider | None,
    *,
    question: str,
    result: ResearchLoopResult,
    store: EvidenceStore,
    history: Sequence[dict[str, str]] | None = None,
    timeout_s: float = 30.0,
    max_repair_attempts: int = 1,
    budget: Any = None,
    on_token: Callable[[str], None] | None = None,
) -> SynthesisResult:
    """Generate a natural, verified answer from research observations."""
    fallback_text = _deterministic_summary(result)
    if result.clarifying_question:
        return SynthesisResult(
            text=result.clarifying_question,
            mode="clarify",
            verified=False,
        )
    if budget is not None and budget.is_cancelled():
        return SynthesisResult(
            text=fallback_text,
            mode="cancelled",
            verified=False,
        )
    if (
        provider is None
        or isinstance(provider, DisabledProvider)
        or getattr(provider, "is_external", False)
    ):
        return SynthesisResult(
            text=fallback_text,
            mode="deterministic_fallback",
            verified=True,
            used_fallback=True,
        )
    if budget is not None and budget.is_exhausted():
        return SynthesisResult(
            text=fallback_text,
            mode="budget_exhausted",
            verified=bool(result.executed_tools),
            used_fallback=True,
            checks=[
                ValidationCheck(
                    name="execution_budget",
                    status="warn",
                    message=(
                        "Global budget exhausted before synthesis; "
                        "returned verified tool summary."
                    ),
                )
            ],
        )

    compact_evidence = store.to_list()[:32]
    payload: dict[str, Any] = {
        "question": question[:600],
        "history": list(history or [])[-4:],
        "observations": result.observations[-6:],
        "evidence": compact_evidence,
    }
    step_timeout = (
        max(0.5, budget.step_timeout(timeout_s)) if budget is not None else timeout_s
    )
    cancel_event = getattr(budget, "cancel_event", None) if budget is not None else None
    streamed = False

    req = LLMRequest(
        task_type="conversational_synthesis",
        prompt=_SYNTHESIS_PROMPT,
        payload=payload,
        timeout_s=step_timeout,
        num_predict=512,
        num_ctx=4096,
        keep_alive="10m",
        cancel_event=cancel_event,
    )

    try:
        stream_fn = getattr(provider, "generate_stream", None)
        if on_token is not None and callable(stream_fn):
            streamed = True
            resp = stream_fn(req, on_token=on_token, cancel_event=cancel_event)
        else:
            resp = provider.generate(req)
        draft = resp.text.strip()
    except Exception:
        return SynthesisResult(
            text=fallback_text,
            mode="cancelled"
            if (budget is not None and budget.is_cancelled())
            else "deterministic_fallback",
            verified=False,
            used_fallback=True,
            streamed_preliminary=streamed,
            checks=[
                ValidationCheck(
                    name="synthesis_error",
                    status="warn",
                    message="Conversational synthesis failed; used verified summary.",
                )
            ],
        )

    if not draft:
        return SynthesisResult(
            text=fallback_text,
            mode="deterministic_fallback",
            verified=False,
            used_fallback=True,
            streamed_preliminary=streamed,
        )

    resolved, checks, issues, ok = _check_draft(draft, store)
    if ok:
        return SynthesisResult(
            text=resolved,
            mode="llm_synthesis",
            verified=True,
            checks=checks,
            streamed_preliminary=streamed,
        )

    repaired_text = resolved
    used_repair = False
    for _ in range(max(0, max_repair_attempts)):
        if budget is not None and (budget.is_cancelled() or budget.is_exhausted()):
            break
        used_repair = True
        repair_timeout = (
            max(0.5, budget.step_timeout(timeout_s))
            if budget is not None
            else timeout_s
        )
        repair_payload: dict[str, Any] = {
            "question": question[:600],
            "draft_answer": repaired_text,
            "issues_to_fix": issues[:6],
            "evidence": compact_evidence,
        }
        try:
            repair_resp = provider.generate(
                LLMRequest(
                    task_type="conversational_synthesis_repair",
                    prompt=_REPAIR_PROMPT,
                    payload=repair_payload,
                    timeout_s=repair_timeout,
                    num_predict=512,
                    num_ctx=4096,
                    keep_alive="10m",
                    cancel_event=cancel_event,
                )
            )
            candidate = repair_resp.text.strip()
        except Exception:
            break
        if not candidate:
            break
        repaired_text, checks, issues, ok = _check_draft(candidate, store)
        if ok:
            return SynthesisResult(
                text=repaired_text,
                mode="llm_synthesis_repaired",
                verified=True,
                checks=checks,
                used_repair=True,
                streamed_preliminary=streamed,
            )

    return SynthesisResult(
        text=fallback_text,
        mode="deterministic_fallback",
        verified=False,
        checks=checks,
        issues=issues,
        used_repair=used_repair,
        used_fallback=True,
        streamed_preliminary=streamed,
    )
