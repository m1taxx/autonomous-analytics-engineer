"""Conversational synthesis with streaming, verification, and diagnostics."""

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
_EMPTY_HEADING_RE = re.compile(r"^#{1,6}\s+[^.!?…]*$")
_BARE_LIST_ITEM_RE = re.compile(r"^\s*(?:\d+[.)]|[-*•])\s*$")
_DANGLING_LIST_RE = re.compile(r"^\s*(?:\d+[.)]|[-*•])\s*(?:\*\*[^*]*\*\*)?\s*:?\s*$")

_HYPOTHESIS_RE = re.compile(
    r"\b("
    r"hypothesi[sz]|might|could|may\s+(?:explain|indicate|reflect|suggest|be)|"
    r"likely\s+due|possibly|potentially|worth\s+testing|one\s+possibility|"
    r"it\s+is\s+possible|could\s+be\s+driven|"
    r"гипотез\w*|возможно|вероятн\w*|предполож\w*|может\s+быть|"
    r"потенциальн\w*|не\s+исключено|стоит\s+проверить|могла?\s+бы|"
    r"одна\s+из\s+возможн\w*"
    r")",
    re.IGNORECASE,
)

_RECOMMENDATION_RE = re.compile(
    r"\b("
    r"recommend\w*|next\s+step|suggest\s+(?:running|checking|segmenting|testing)|"
    r"consider\s+(?:running|testing|checking|segmenting|investigating)|"
    r"run\s+an?\s+a/b|segment\s+by|investigate\s+whether|check\s+whether|"
    r"follow\s+up|you\s+should|would\s+propose|"
    r"рекоменду\w*|предлага\w*|предложил\w*|следующ\w*\s+шаг|"
    r"стоит\s+(?:провести|сегментировать|сравнить|проанализировать|разобрать)|"
    r"проверьте|сегментируйте|проведите\s+a/b|целесообразно\s+проверить"
    r")",
    re.IGNORECASE,
)

_STAT_SIGNIFICANT_RE = re.compile(
    r"\b("
    r"statistically\s+significant|significant\s+difference|significantly\s+"
    r"(?:higher|lower|better|worse|different|outperform\w*)|"
    r"статистически\s+значим\w*|значим\w*\s+различи\w*|значимо\s+"
    r"(?:выше|ниже|лучше|хуже|отличается)"
    r")",
    re.IGNORECASE,
)

_STAT_NEGATION_RE = re.compile(
    r"\b(not|no|never|without|insignificant|не|нет|незначим\w*)\s+"
    r"(?:\w+\s+){0,2}(?:statistically\s+|статистически\s+)?$",
    re.IGNORECASE,
)

_SYNTHESIS_PROMPT = (
    "You are an insightful senior data analyst answering the user's question in a "
    "natural, conversational style (match the language of the user's question). "
    "Keep the entire answer concise: 150-200 words maximum, no filler intros. "
    "Maintain dialogue context, explain what the data actually shows, and suggest "
    "useful next analyses instead of listing tool names. "
    "Clearly distinguish three types of statements:\n"
    "1. Verified facts grounded strictly in the provided evidence and analytical "
    "context. For every number, rate, count, or p-value from evidence, use its "
    "exact [[ev_id]] placeholder (e.g. [[ev_rows]]) — double square brackets only.\n"
    "2. Hypotheses explicitly framed as tentative assumptions (e.g. 'Hypothesis:' / "
    "'Гипотеза:', 'could be', 'might explain', 'возможно') grounded in context.\n"
    "3. Recommendations for next analytical steps (e.g. 'Next step:' / "
    "'Рекомендую проверить').\n"
    "Never invent numbers, trends, units, or group winners, and never disguise an "
    "unverified factual claim as a hypothesis."
)

_REPAIR_PROMPT = (
    "Revise the draft analytical answer to fix ONLY the listed verification issues. "
    "Match the language of the user's question and preserve natural prose "
    "(150-200 words maximum). "
    "Use exact [[ev_id]] references (double brackets) for numbers from evidence. "
    "Keep valid hypotheses and recommendations clearly framed as assumptions or "
    "next steps, and remove any unsupported factual claim."
)


@dataclass
class SynthesisResult:
    """Result of synthesizing and verifying a conversational analytical answer."""

    text: str
    mode: str
    verified: bool
    checks: list[ValidationCheck] = field(default_factory=list)
    issues: list[str] = field(default_factory=list)
    diagnostics: list[dict[str, Any]] = field(default_factory=list)
    used_repair: bool = False
    used_fallback: bool = False
    streamed_preliminary: bool = False
    fallback_reason: str | None = None
    partial_preserved: bool = False
    raw_streamed: str = ""
    has_hypotheses: bool = False
    has_recommendations: bool = False


def _is_ru(text: str) -> bool:
    return bool(_CYRILLIC_RE.search(text or ""))


def _is_timeout_error(exc: Exception) -> bool:
    if isinstance(exc, TimeoutError):
        return True
    msg = str(exc).lower()
    return "timed out" in msg or "timeout" in msg or "deadline" in msg


def classify_sentence(sentence: str) -> str:
    """Classify a sentence as factual_claim, hypothesis, or recommendation."""
    s = sentence.strip()
    if _HYPOTHESIS_RE.search(s):
        return "hypothesis"
    if _RECOMMENDATION_RE.search(s):
        return "recommendation"
    return "factual_claim"


def build_compact_analytical_context(
    payload: dict[str, Any] | None,
    result: ResearchLoopResult,
    store: EvidenceStore,
) -> dict[str, Any]:
    """Build universal, compact structured context for open-ended questions.

    Contains metadata, aggregates, anomalies, correlations, groupings, and
    concise prior tool summaries — never the full raw dataset.
    """
    src = payload or {}
    ctx: dict[str, Any] = {
        "source_name": src.get("source_name") or result.ctx.get("source_name"),
        "row_count": src.get("rows", result.ctx.get("rows")),
        "column_count": src.get("columns", result.ctx.get("columns")),
        "duplicate_rows": src.get(
            "duplicate_rows", result.ctx.get("duplicate_rows", 0)
        ),
        "columns": {
            "numeric": list(src.get("numeric_columns") or ())[:20],
            "categorical": list(src.get("categorical_columns") or ())[:20],
            "binary": list(src.get("binary_columns") or ())[:20],
        },
    }
    quality = src.get("quality_findings") or []
    if quality:
        ctx["missing_and_quality"] = [
            {
                "column": q.get("column"),
                "code": q.get("code"),
                "severity": q.get("severity"),
                "message": str(q.get("message", ""))[:120],
                "metric_value": q.get("metric_value"),
            }
            for q in quality[:8]
            if isinstance(q, dict)
        ]
    anomalies = src.get("anomalies") or []
    if anomalies:
        ctx["anomalies"] = [
            {
                "column": a.get("column"),
                "iqr_outliers": a.get("iqr_outlier_count"),
                "zscore_outliers": a.get("zscore_outlier_count"),
                "mean": a.get("mean"),
                "std": a.get("std"),
                "severity": a.get("severity"),
            }
            for a in anomalies[:6]
            if isinstance(a, dict)
        ]
    correlations = src.get("correlations") or []
    if correlations:
        ctx["correlations"] = [
            {
                "column_a": c.get("column_a"),
                "column_b": c.get("column_b"),
                "pearson_r": c.get("pearson_r"),
                "strength": c.get("strength"),
            }
            for c in correlations[:6]
            if isinstance(c, dict)
        ]
    groupings: list[dict[str, Any]] = []
    ab = src.get("ab_report")
    if isinstance(ab, dict):
        groupings.append(
            {
                "type": "ab_test",
                "control": ab.get("control_group"),
                "treatment": ab.get("treatment_group"),
                "srm_status": (ab.get("srm") or {}).get("status"),
            }
        )
    ret = src.get("retention_report")
    if isinstance(ret, dict):
        cohorts = [
            str(c.get("cohort_key"))
            for c in (ret.get("cohorts") or [])[:6]
            if isinstance(c, dict) and c.get("cohort_key") not in (None, "<missing>")
        ]
        if cohorts:
            groupings.append({"type": "retention_cohorts", "groups": cohorts})
    ws = src.get("workspace_results") or {}
    gagg = ws.get("group_agg")
    if isinstance(gagg, dict) and gagg.get("groups"):
        groupings.append(
            {
                "type": "group_agg",
                "metric": gagg.get("metric"),
                "agg": gagg.get("agg"),
                "groups": [
                    {
                        "group": g.get("group"),
                        "value": g.get("value"),
                        "count": g.get("count"),
                    }
                    for g in (gagg.get("groups") or [])[:8]
                    if isinstance(g, dict)
                ],
            }
        )
    if groupings:
        ctx["groupings"] = groupings
    summaries = [
        f"{r.tool}: {r.summary[:160]}"
        for r in result.tool_records
        if r.status == "ok" and r.summary
    ][:6]
    if summaries:
        ctx["prior_tool_summaries"] = summaries
    ctx["evidence_count"] = len(store.all())
    return ctx


def _classify_reason_and_expected(
    sentence: str,
    ground_check: ValidationCheck,
    ctx_issues: Sequence[str],
    stat_issue: str | None,
    store: EvidenceStore,
) -> tuple[str, str | None]:
    """Return specific diagnostic reason code and optional expected Evidence value."""
    if ground_check.status != "ok":
        msg = ground_check.message
        if "malformed evidence reference" in msg.lower():
            return "malformed_evidence_reference", None
        return "unknown_evidence_reference", None
    if stat_issue is not None:
        statuses = [
            f"{ref.label}: {ref.display}"
            for ref in store.all()
            if ref.id.startswith("ev_ab_") and ref.id.endswith("_status")
        ]
        return "invalid_statistical_conclusion", (
            "; ".join(statuses[:3]) if statuses else None
        )
    for issue in ctx_issues:
        low = issue.lower()
        if "group mismatch" in low or "direction mismatch" in low:
            expected_match = re.search(r"binds it to '([^']+)'", issue)
            return "context_mismatch", (
                f"group={expected_match.group(1)}" if expected_match else None
            )
        if "unverified numeric claim" in low:
            return "unsupported_number", None
    if ctx_issues:
        return "unsupported_claim", None
    return "unsupported_claim", None


def _check_statistical_conclusion(
    sentence: str, store: EvidenceStore
) -> str | None:
    """Flag claims of statistical significance contradicted by Evidence."""
    match = _STAT_SIGNIFICANT_RE.search(sentence)
    if not match:
        return None
    prefix = sentence[max(0, match.start() - 28) : match.start()]
    if _STAT_NEGATION_RE.search(prefix):
        return None
    status_refs = [
        ref
        for ref in store.all()
        if ref.id.startswith("ev_ab_") and ref.id.endswith("_status")
    ]
    if not status_refs:
        return None
    if any(str(ref.display).lower() == "significant" for ref in status_refs):
        return None
    return "Sentence claims statistical significance, but evidence does not confirm it."


def _fallback_note(
    reason: str,
    *,
    ru: bool,
    partial_preserved: bool = False,
) -> str:
    labels_ru = {
        "timeout": (
            "Генерация прервана по таймауту — выше сохранена проверенная часть "
            "ответа, ниже приведена подтверждённая сводка по данным."
            if partial_preserved
            else "Генерация ответа не уложилась в лимит времени (таймаут); "
            "ниже приведена проверенная аналитическая сводка."
        ),
        "budget_exhausted": (
            "Общий бюджет времени исчерпан до завершения генерации; "
            "ниже приведена проверенная аналитическая сводка."
        ),
        "provider_error": (
            "Во время генерации произошла ошибка локальной модели — выше "
            "сохранена проверенная часть ответа."
            if partial_preserved
            else "Ошибка локальной модели при генерации ответа; ниже приведена "
            "проверенная аналитическая сводка."
        ),
        "empty_response": (
            "Модель вернула пустой ответ; ниже приведена проверенная "
            "аналитическая сводка."
        ),
    }
    labels_en = {
        "timeout": (
            "Generation timed out — verified statements above were kept, "
            "followed by the verified data summary."
            if partial_preserved
            else "Response generation timed out; showing the verified analytical "
            "summary below."
        ),
        "budget_exhausted": (
            "Global execution budget was exhausted before synthesis finished; "
            "showing the verified analytical summary below."
        ),
        "provider_error": (
            "A local model error interrupted generation — verified statements "
            "above were preserved."
            if partial_preserved
            else "Local model error during synthesis; showing the verified "
            "analytical summary below."
        ),
        "empty_response": (
            "Model returned an empty response; showing the verified "
            "analytical summary below."
        ),
    }
    table = labels_ru if ru else labels_en
    if reason in table:
        return table[reason]
    if reason in {
        "malformed_evidence_reference",
        "unknown_evidence_reference",
        "unsupported_number",
        "context_mismatch",
        "unsupported_claim",
        "invalid_statistical_conclusion",
        "unverified_claim",
    }:
        if partial_preserved:
            return (
                "Неподтверждённые фактические утверждения были удалены. "
                "Выше сохранены проверенные факты, гипотезы и рекомендации "
                "(подробности в Response details)."
                if ru
                else "Unsupported factual claim(s) were removed. Verified facts, "
                "hypotheses, and recommendations above were kept (see Response "
                "details)."
            )
        return (
            "Черновик ответа не прошёл проверку точности; ниже приведена "
            "проверенная аналитическая сводка (подробности в Response details)."
            if ru
            else "Draft answer failed verification; showing the verified analytical "
            "summary below (see Response details)."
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


def _verify_and_partition_sentences(
    raw_text: str,
    store: EvidenceStore,
    *,
    partial: bool = False,
) -> tuple[str, list[dict[str, Any]], int, int, bool, bool]:
    """Validate sentences by category, preserving verified facts and hypotheses.

    Returns (kept_text, diagnostics, kept_count, dropped_count,
             has_hypotheses, has_recommendations).
    """
    text = raw_text.strip()
    if not text:
        return "", [], 0, 0, False, False
    raw_lines = [line.strip() for line in text.splitlines() if line.strip()]
    sentences: list[str] = []
    for line in raw_lines:
        sentences.extend(_split_sentences(line))
    if not sentences:
        return "", [], 0, 0, False, False
    if partial and not _TERMINAL_PUNCT_RE.search(sentences[-1]):
        sentences = sentences[:-1]
    if not sentences:
        return "", [], 0, 0, False, False

    kept: list[str] = []
    diagnostics: list[dict[str, Any]] = []
    dropped = 0
    has_hyp = False
    has_rec = False

    for sentence in sentences:
        if _is_discardable_fragment(sentence):
            dropped += 1
            continue
        category = classify_sentence(sentence)
        resolved, ground_check = validate_synthesized_text(sentence, store)
        ctx_issues, ctx_check = verify_claims_with_context(resolved, store)
        stat_issue = (
            _check_statistical_conclusion(resolved, store)
            if category == "factual_claim"
            else None
        )
        ok = (
            ground_check.status == "ok"
            and ctx_check.status == "ok"
            and stat_issue is None
        )
        if ok and resolved.strip() and not _is_discardable_fragment(resolved):
            kept.append(resolved.strip())
            if category == "hypothesis":
                has_hyp = True
            elif category == "recommendation":
                has_rec = True
        else:
            dropped += 1
            reason, expected = _classify_reason_and_expected(
                sentence, ground_check, ctx_issues, stat_issue, store
            )
            diagnostics.append(
                {
                    "claim": sentence[:240],
                    "reason": reason,
                    "expected": expected,
                    "category": category,
                }
            )
    return " ".join(kept).strip(), diagnostics, len(kept), dropped, has_hyp, has_rec


def _compose_partial_fallback(
    *,
    verified_part: str,
    summary_text: str,
    reason: str,
    ru: bool,
) -> tuple[str, bool]:
    has_partial = bool(verified_part.strip())
    note = _fallback_note(reason, ru=ru, partial_preserved=has_partial)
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
    analytical_context = build_compact_analytical_context(payload, result, store)
    llm_payload: dict[str, Any] = {
        "question": question[:600],
        "history": list(history or [])[-4:],
        "analytical_context": analytical_context,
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
            verified_part, diags, _, _, has_hyp, has_rec = (
                _verify_and_partition_sentences(raw_partial, store, partial=True)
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
                diagnostics=diags,
                has_hypotheses=has_hyp,
                has_recommendations=has_rec,
            )
        reason = "timeout" if _is_timeout_error(exc) else "provider_error"
        verified_part, diags, kept, _, has_hyp, has_rec = (
            _verify_and_partition_sentences(raw_partial, store, partial=True)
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
            diagnostics=diags,
            has_hypotheses=has_hyp,
            has_recommendations=has_rec,
            checks=[
                ValidationCheck(name="synthesis_error", status="warn", message=msg)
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
    kept_check, diags, kept_cnt, dropped_cnt, has_hyp, has_rec = (
        _verify_and_partition_sentences(draft, store, partial=False)
    )
    if ok and not diags:
        return SynthesisResult(
            text=resolved,
            mode="llm_synthesis",
            verified=True,
            checks=checks,
            streamed_preliminary=streamed,
            raw_streamed=raw_streamed,
            has_hypotheses=has_hyp,
            has_recommendations=has_rec,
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
        kept_check, diags, kept_cnt, dropped_cnt, has_hyp, has_rec = (
            _verify_and_partition_sentences(candidate, store, partial=False)
        )
        if ok and not diags:
            return SynthesisResult(
                text=repaired_text,
                mode="llm_synthesis_repaired",
                verified=True,
                checks=checks,
                used_repair=True,
                streamed_preliminary=streamed,
                raw_streamed=raw_streamed,
                has_hypotheses=has_hyp,
                has_recommendations=has_rec,
            )

    primary_reason = diags[0]["reason"] if diags else "unsupported_claim"
    composed, partial_ok = _compose_partial_fallback(
        verified_part=kept_check,
        summary_text=fallback_text,
        reason=primary_reason,
        ru=ru,
    )
    return SynthesisResult(
        text=composed,
        mode="deterministic_fallback",
        verified=False,
        checks=checks,
        issues=issues,
        diagnostics=diags,
        used_repair=used_repair,
        used_fallback=True,
        streamed_preliminary=streamed,
        fallback_reason=primary_reason,
        partial_preserved=partial_ok,
        raw_streamed=raw_streamed,
        has_hypotheses=has_hyp,
        has_recommendations=has_rec,
    )
