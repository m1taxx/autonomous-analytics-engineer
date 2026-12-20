"""Conversational synthesis with streaming, verification, and self-repair."""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

from aae.agent.evidence import EvidenceStore, resolve_evidence_refs
from aae.agent.graph import _build_evidence_reply
from aae.agent.models import ValidationCheck
from aae.agent.research_runner import ResearchLoopResult
from aae.agent.validator import (
    _split_sentences,
    validate_synthesized_text,
    verify_claims_with_context,
)
from aae.llm import DisabledProvider, LLMProvider
from aae.llm.models import LLMRequest

_CYRILLIC_RE = re.compile(r"[а-яА-ЯёЁ]")
_TERMINAL_PUNCT_RE = re.compile(r"[.!?…]\s*$")

_SYNTHESIS_PROMPT = (
    "You are an insightful senior data analyst answering the user's question in a "
    "natural, conversational style (match the language of the user's question). "
    "Keep the entire answer concise: 150-200 words maximum, no filler intros. "
    "Write a direct answer grounded strictly in the provided structured "
    "observations and verified evidence. "
    "Whenever you cite a number, rate, count, p-value, or metric from the evidence "
    "list, prefer its exact [[ev_id]] reference (for example [[ev_rows]] or "
    "[[ev_ret_cohort_0_win_0_rate]]) so exact verified values are substituted. "
    "Never dump raw tool lists or invent numbers, trends, units, or group winners. "
    "Bind every numeric figure accurately to its exact metric and group."
)

_REPAIR_PROMPT = (
    "Revise the draft analytical answer to fix ONLY the listed verification issues. "
    "Match the language of the user's question and preserve natural prose "
    "(150-200 words maximum). "
    "Use strictly the exact [[ev_id]] references or exact numbers, signs, units, "
    "metrics, and groups from the verified evidence. Remove any claim that cannot "
    "be supported."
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
    fallback_reason: str | None = None
    partial_preserved: bool = False
    raw_streamed: str = ""


def _is_ru(text: str) -> bool:
    return bool(_CYRILLIC_RE.search(text or ""))


def _is_timeout_error(exc: Exception) -> bool:
    if isinstance(exc, TimeoutError):
        return True
    msg = str(exc).lower()
    return "timed out" in msg or "timeout" in msg or "deadline" in msg


def _fallback_note(
    reason: str,
    *,
    ru: bool,
    partial_preserved: bool = False,
    issues: Sequence[str] = (),
) -> str:
    if reason == "timeout":
        if partial_preserved:
            return (
                "Генерация прервана по таймауту — выше сохранена проверенная часть "
                "ответа, ниже приведена подтверждённая сводка по данным."
                if ru
                else "Generation timed out — verified statements above were kept, "
                "followed by the verified data summary."
            )
        return (
            "Генерация ответа не уложилась в лимит времени (таймаут); "
            "ниже приведена проверенная аналитическая сводка."
            if ru
            else "Response generation timed out; showing the verified analytical "
            "summary below."
        )
    if reason == "budget_exhausted":
        return (
            "Общий бюджет времени исчерпан до завершения генерации; "
            "ниже приведена проверенная аналитическая сводка."
            if ru
            else "Global execution budget was exhausted before synthesis finished; "
            "showing the verified analytical summary below."
        )
    if reason == "provider_error":
        if partial_preserved:
            return (
                "Во время генерации произошла ошибка локальной модели — выше "
                "сохранена проверенная часть ответа."
                if ru
                else "A local model error interrupted generation — verified "
                "statements above were preserved."
            )
        return (
            "Ошибка локальной модели при генерации ответа; ниже приведена "
            "проверенная аналитическая сводка."
            if ru
            else "Local model error during synthesis; showing the verified "
            "analytical summary below."
        )
    if reason == "unverified_claim":
        if partial_preserved:
            return (
                "Неподтверждённые утверждения были удалены. "
                "Выше сохранены проверенные фрагменты ответа."
                if ru
                else "Unverified claim(s) were removed. "
                "Verified statements above were kept."
            )
        return (
            "Черновик ответа не прошёл проверку точности; "
            "ниже приведена проверенная аналитическая сводка."
            if ru
            else "Draft answer failed verification; "
            "showing the verified analytical summary below."
        )
    if reason == "empty_response":
        return (
            "Модель вернула пустой ответ; ниже приведена проверенная "
            "аналитическая сводка."
            if ru
            else "Model returned an empty response; showing the verified "
            "analytical summary below."
        )
    return ""


def _deterministic_summary(
    result: ResearchLoopResult,
    *,
    question: str = "",
    payload: dict[str, Any] | None = None,
    store: EvidenceStore | None = None,
) -> str:
    if result.clarifying_question:
        return result.clarifying_question
    ru = _is_ru(question)
    if payload is not None and result.executed_tools:
        raw_reply = _build_evidence_reply(
            question,
            list(result.executed_tools),
            payload,
            valid=True,
        )
        if store is not None and raw_reply.strip():
            resolved, _ = resolve_evidence_refs(raw_reply, store)
            if resolved.strip():
                return resolved.strip()
        if raw_reply.strip():
            return raw_reply.strip()

    summaries = [
        r.summary.strip()
        for r in result.tool_records
        if r.status == "ok" and r.summary and r.summary.strip()
    ]
    if summaries:
        intro = (
            "Краткая проверенная сводка по результатам анализа:"
            if ru
            else "Verified summary based on the completed analysis:"
        )
        return "\n\n".join([intro, *summaries])

    return (
        "Аналитические расчёты не были завершены."
        if ru
        else "No analytical steps were completed."
    )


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


_EMPTY_HEADING_RE = re.compile(r"^#{1,6}\s+[^.!?…]*$")
_BARE_LIST_ITEM_RE = re.compile(r"^\s*(?:\d+[.)]|[-*•])\s*$")
_DANGLING_LIST_RE = re.compile(r"^\s*(?:\d+[.)]|[-*•])\s*(?:\*\*[^*]*\*\*)?\s*:?\s*$")


def _is_discardable_fragment(sentence: str) -> bool:
    stripped = sentence.strip()
    if not stripped:
        return True
    if _BARE_LIST_ITEM_RE.match(stripped) or _DANGLING_LIST_RE.match(stripped):
        return True
    if _EMPTY_HEADING_RE.match(stripped):
        return True
    if stripped.endswith(":"):
        return True
    cleaned = re.sub(r"[\s*_`#\-•.:;!?,()]+", "", stripped)
    return len(cleaned) < 4


def _extract_verified_sentences(
    raw_text: str,
    store: EvidenceStore,
    *,
    partial: bool = False,
) -> tuple[str, int, int]:
    """Keep only completed, substantive sentences passing strict verification."""
    text = raw_text.strip()
    if not text:
        return "", 0, 0
    raw_lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not raw_lines:
        return "", 0, 0
    sentences: list[str] = []
    for line in raw_lines:
        sentences.extend(_split_sentences(line))
    if not sentences:
        return "", 0, 0
    if partial and not _TERMINAL_PUNCT_RE.search(sentences[-1]):
        sentences = sentences[:-1]
    if not sentences:
        return "", 0, 0

    kept: list[str] = []
    dropped = 0
    for sentence in sentences:
        if _is_discardable_fragment(sentence):
            dropped += 1
            continue
        resolved, _checks, _issues, ok = _check_draft(sentence, store)
        if ok and resolved.strip() and not _is_discardable_fragment(resolved):
            kept.append(resolved.strip())
        else:
            dropped += 1
    return " ".join(kept).strip(), len(kept), dropped


def _compose_partial_fallback(
    *,
    verified_part: str,
    summary_text: str,
    reason: str,
    ru: bool,
    issues: Sequence[str] = (),
) -> tuple[str, bool]:
    has_partial = bool(verified_part.strip())
    note = _fallback_note(
        reason,
        ru=ru,
        partial_preserved=has_partial,
        issues=issues,
    )
    sections: list[str] = []
    if has_partial:
        sections.append(verified_part.strip())
    if note:
        sections.append(f"*{note}*")
    if summary_text.strip() and (
        not has_partial or summary_text.strip() not in verified_part
    ):
        heading = (
            "**Проверенная сводка по данным:**"
            if ru
            else "**Verified data summary:**"
        )
        sections.append(f"{heading}\n\n{summary_text.strip()}")
    return "\n\n".join(sections), has_partial


def synthesize_research_answer(
    provider: LLMProvider | None,
    *,
    question: str,
    result: ResearchLoopResult,
    store: EvidenceStore,
    payload: dict[str, Any] | None = None,
    history: Sequence[dict[str, str]] | None = None,
    timeout_s: float = 30.0,
    max_repair_attempts: int = 1,
    budget: Any = None,
    on_token: Callable[[str], None] | None = None,
) -> SynthesisResult:
    """Generate a natural, verified answer from research observations."""
    ru = _is_ru(question)
    fallback_text = _deterministic_summary(
        result,
        question=question,
        payload=payload,
        store=store,
    )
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
            fallback_reason="cancelled",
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
            fallback_reason="deterministic",
        )
    if budget is not None and budget.is_exhausted():
        text, _ = _compose_partial_fallback(
            verified_part="",
            summary_text=fallback_text,
            reason="budget_exhausted",
            ru=ru,
        )
        return SynthesisResult(
            text=text,
            mode="budget_exhausted",
            verified=bool(result.executed_tools),
            used_fallback=True,
            fallback_reason="budget_exhausted",
            checks=[
                ValidationCheck(
                    name="execution_budget",
                    status="warn",
                    message=(
                        "Global budget exhausted before synthesis; "
                        "returned verified analytical summary."
                    ),
                )
            ],
        )

    compact_evidence = store.to_list()[:32]
    llm_payload: dict[str, Any] = {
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
    stream_chunks: list[str] = []

    def _capture_token(delta: str) -> None:
        stream_chunks.append(delta)
        if on_token is not None:
            on_token(delta)

    req = LLMRequest(
        task_type="conversational_synthesis",
        prompt=_SYNTHESIS_PROMPT,
        payload=llm_payload,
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
            resp = stream_fn(req, on_token=_capture_token, cancel_event=cancel_event)
        else:
            resp = provider.generate(req)
        draft = resp.text.strip()
    except Exception as exc:
        raw_partial = "".join(stream_chunks).strip()
        if budget is not None and budget.is_cancelled():
            verified_part, _, _ = _extract_verified_sentences(
                raw_partial, store, partial=True
            )
            return SynthesisResult(
                text=verified_part or fallback_text,
                mode="cancelled",
                verified=False,
                used_fallback=True,
                streamed_preliminary=streamed,
                fallback_reason="cancelled",
                partial_preserved=bool(verified_part),
                raw_streamed=raw_partial,
            )
        reason = "timeout" if _is_timeout_error(exc) else "provider_error"
        verified_part, kept, _ = _extract_verified_sentences(
            raw_partial, store, partial=True
        )
        composed, partial_ok = _compose_partial_fallback(
            verified_part=verified_part,
            summary_text=fallback_text,
            reason=reason,
            ru=ru,
        )
        msg = (
            f"Synthesis interrupted ({reason}); preserved {kept} verified "
            f"sentence(s) and attached verified analytical summary."
            if kept
            else f"Synthesis interrupted ({reason}); returned verified analytical "
            "summary."
        )
        return SynthesisResult(
            text=composed,
            mode="deterministic_fallback",
            verified=False,
            used_fallback=True,
            streamed_preliminary=streamed,
            fallback_reason=reason,
            partial_preserved=partial_ok,
            raw_streamed=raw_partial,
            checks=[
                ValidationCheck(
                    name="synthesis_error",
                    status="warn",
                    message=msg,
                )
            ],
        )

    raw_streamed = "".join(stream_chunks).strip() or draft
    if not draft:
        text, _ = _compose_partial_fallback(
            verified_part="",
            summary_text=fallback_text,
            reason="empty_response",
            ru=ru,
        )
        return SynthesisResult(
            text=text,
            mode="deterministic_fallback",
            verified=False,
            used_fallback=True,
            streamed_preliminary=streamed,
            fallback_reason="empty_response",
            raw_streamed=raw_streamed,
            checks=[
                ValidationCheck(
                    name="synthesis_error",
                    status="warn",
                    message="Model returned empty response; used verified summary.",
                )
            ],
        )

    resolved, checks, issues, ok = _check_draft(draft, store)
    if ok:
        return SynthesisResult(
            text=resolved,
            mode="llm_synthesis",
            verified=True,
            checks=checks,
            streamed_preliminary=streamed,
            raw_streamed=raw_streamed,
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
                raw_streamed=raw_streamed,
            )

    verified_part, _kept, _dropped = _extract_verified_sentences(
        draft, store, partial=False
    )
    composed, partial_ok = _compose_partial_fallback(
        verified_part=verified_part,
        summary_text=fallback_text,
        reason="unverified_claim",
        ru=ru,
        issues=issues,
    )
    return SynthesisResult(
        text=composed,
        mode="deterministic_fallback",
        verified=False,
        checks=checks,
        issues=issues,
        used_repair=used_repair,
        used_fallback=True,
        streamed_preliminary=streamed,
        fallback_reason="unverified_claim",
        partial_preserved=partial_ok,
        raw_streamed=raw_streamed,
    )
