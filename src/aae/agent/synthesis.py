"""Conversational synthesis with streaming, verification, and diagnostics."""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

from aae.agent.claims import (
    extract_structured_claims,
    render_structured_claims_natural,
    validate_structured_claims,
)
from aae.agent.evidence import (
    EvidenceStore,
    populate_evidence_from_payload,
    resolve_evidence_refs,
)
from aae.agent.graph import _build_evidence_reply
from aae.agent.models import ValidationCheck
from aae.agent.research_runner import ResearchLoopResult
from aae.agent.validator import (
    _split_sentences,
    check_statistical_conclusion,
    validate_synthesized_text,
    verify_claims_with_context,
)
from aae.llm import LLMProvider
from aae.llm.models import LLMRequest

_CYRILLIC_RE = re.compile(r"[а-яА-ЯёЁіїєґІЇЄҐ]")
_UK_ONLY_RE = re.compile(r"[іїєґІЇЄҐ]")
_RU_ONLY_RE = re.compile(r"[ыэъёЫЭЪЁ]")
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_LATIN_WORD_RE = re.compile(r"\b[a-zA-Z]{2,}\b")
_TERMINAL_PUNCT_RE = re.compile(r"[.!?…。！？]\s*$")
_EMPTY_HEADING_RE = re.compile(r"^#{1,6}\s+[^.!?…]*$")
_BARE_LIST_ITEM_RE = re.compile(r"^\s*(?:\d+[.)]|[-*•])\s*$")
_DANGLING_LIST_RE = re.compile(r"^\s*(?:\d+[.)]|[-*•])\s*(?:\*\*[^*]*\*\*)?\s*:?\s*$")

_LANGUAGE_NAMES: dict[str, str] = {
    "ru": "Russian",
    "uk": "Ukrainian",
    "en": "English",
    "zh": "Chinese",
}

_LOCALIZED_LABELS: dict[str, dict[str, str]] = {
    "ru": {
        "hypothesis": "Гипотеза:",
        "recommendation": "Рекомендация:",
        "next_step": "Следующий шаг:",
    },
    "uk": {
        "hypothesis": "Гіпотеза:",
        "recommendation": "Рекомендація:",
        "next_step": "Наступний крок:",
    },
    "en": {
        "hypothesis": "Hypothesis:",
        "recommendation": "Recommendation:",
        "next_step": "Next step:",
    },
    "zh": {
        "hypothesis": "假设:",
        "recommendation": "建议:",
        "next_step": "下一步:",
    },
}

_HYPOTHESIS_RE = re.compile(
    r"("
    r"\bhypothesi[sz]|\bmight\b|\bcould\b|\bmay\s+(?:explain|indicate|reflect|suggest|be)\b|"
    r"\blikely\s+due\b|\bpossibly\b|\bpotentially\b|\bworth\s+testing\b|\bone\s+possibility\b|"
    r"\bit\s+is\s+possible\b|\bcould\s+be\s+driven\b|"
    r"гипотез\w*|гіпотез\w*|возможно|можливо|вероятн\w*|імовірн\w*|ймовірн\w*|"
    r"предполож\w*|припуст\w*|припуска\w*|может\s+быть|може\s+бути|"
    r"потенциальн\w*|потенційн\w*|не\s+исключено|не\s+виключено|"
    r"стоит\s+проверить|варто\s+перевірити|могла?\s+бы|могла?\s+б|"
    r"одна\s+из\s+возможн\w*|одна\s+з\s+можлив\w*|假设|可能|或许"
    r")",
    re.IGNORECASE,
)

_RECOMMENDATION_RE = re.compile(
    r"("
    r"\brecommend\w*|\bnext\s+step\b|\bsuggest\s+(?:running|checking|segmenting|testing)\b|"
    r"\bconsider\s+(?:running|testing|checking|segmenting|investigating)\b|"
    r"\brun\s+an?\s+a/b\b|\bsegment\s+by\b|\binvestigate\s+whether\b|\bcheck\s+whether\b|"
    r"\bfollow\s+up\b|\byou\s+should\b|\bwould\s+propose\b|"
    r"рекоменду\w*|предлага\w*|предложил\w*|пропоную|запропону\w*|"
    r"следующ\w*\s+шаг|наступн\w*\s+крок|"
    r"стоит\s+(?:провести|сегментировать|сравнить|проанализировать|разобрать)|"
    r"варто\s+(?:провести|сегментувати|порівняти|проаналізувати|перевірити)|"
    r"проверьте|перевірте|сегментируйте|сегментуйте|проведите\s+a/b|проведіть\s+a/b|"
    r"целесообразно\s+проверить|建议|下一步"
    r")",
    re.IGNORECASE,
)

_SYNTHESIS_PROMPT = (
    "You are an insightful senior data analyst answering the user's question in a "
    "natural, conversational style. "
    "STRICT LANGUAGE RULE: Write your ENTIRE response strictly in the language "
    "specified by `response_language` (use `section_labels` for labels). "
    "Never switch unexpectedly to another language (for example, do not output "
    "Chinese characters unless `response_language` is Chinese). "
    "Keep the entire answer concise: 150-200 words maximum, no filler intros. "
    "For a straightforward comparison, answer directly in two to four sentences. "
    "Only include hypotheses or recommendations when they help answer the question; "
    "do not treat the categories below as mandatory sections. "
    "Maintain dialogue context, explain what the data actually shows, and suggest "
    "useful next analyses instead of listing tool names. "
    "CORRELATION RULE: When a correlation entry has "
    "`interpretation_note='possible_derived_or_flag'`, do NOT present it as an "
    "independent discovery — note it may reflect a derived metric or technical flag. "
    "When column origin is unknown (`origin_unknown`), state that uncertainty clearly. "
    "Clearly distinguish three types of statements (using `section_labels`):\n"
    "1. Verified facts grounded strictly in the provided evidence and analytical "
    "context. For every number, rate, count, or p-value from evidence, use its "
    "exact [[ev_id]] placeholder (e.g. [[ev_rows]]) — double square brackets only.\n"
    "2. Testable hypotheses grounded in the available columns/schema and framed "
    "explicitly as tentative assumptions using the localized hypothesis label. "
    "The research_state.confirmed_knowledge contains user-confirmed definitions, "
    "not verified results. Distinguish these from model-proposed interpretations; "
    "verify computations, grain and join cardinality independently. "
    "The research_state.semantic_catalog contains proposed business meanings, "
    "metric definitions and joins, not verified facts or numeric evidence. "
    "Explain unresolved definition, grain or denominator ambiguity; never "
    "claim these proposals were validated merely because their fields exist. "
    "For research_state.hypotheses, distinguish criterion_met and "
    "criterion_not_met from proposed or inconclusive. A checked criterion is an "
    "exploratory descriptive comparison, not proof of a causal hypothesis or "
    "statistical significance. Cite only its current evidence IDs for facts. "
    "Do not claim an inconclusive or proposed hypothesis has been tested. "
    "If testing a hypothesis requires columns missing from "
    "`analytical_context.columns`, explicitly mention which data/columns are "
    "missing.\n"
    "3. Recommendations for next analytical steps using the localized recommendation "
    "or next-step label.\n"
    "Never claim statistical significance unless an actual matching inference test "
    "supports it; for descriptive comparisons say higher/lower, not significant. "
    "If completion_assessment has remaining_parts or evidence_sufficient=false, "
    "state what remains unanswered and do not imply a complete investigation. "
    "Never invent numbers, trends, units, or group winners, and never disguise an "
    "unverified factual or statistical claim as a hypothesis.\n"
    "If research_state.available_artifacts includes a dashboard, explain its "
    "findings conversationally; do not duplicate it with an extra chart spec. "
    "Do not claim a dashboard was built unless that state records it. "
    "VISUALIZATION: Only when allow_optional_chart is true, append ONE fenced block "
    "if a chart was explicitly requested or genuinely clarifies verified findings "
    "at the very end using ```chart-spec ... ``` containing strict JSON with "
    "`chart_type` (one of: line, bar, grouped_bar, stacked_bar, scatter, histogram, "
    "box, heatmap, funnel), `data_ref`, `source_step_id` copied from observations, "
    "`title`, `x_field`, `y_fields`, optional "
    "`group_field`, `sort_by`, `sort_order`, `number_format`, `rationale`, and "
    "`target_artifact_id` (only when updating an existing artifact). Do NOT write "
    "HTML, JS, Python, or code.\n"
    "STRUCTURED CLAIMS (preferred when making factual comparisons): You may return a "
    "fenced ```claims ... ``` JSON block `{\"claims\": [{...}]}` where each item has "
    "`claim_type` (`fact`, `comparison`, `hypothesis`, `recommendation`, or "
    "`limitation`), `text` (using exact `[[ev_id]]` for factual values), and for "
    "`fact`/`comparison` also `evidence_id`, `metric`, `group`, `conditions`, and "
    "`unit` matching the provided evidence. Copy conditions exactly, including "
    "any SQL fingerprint; never infer a filter from another step. Use the "
    "step-scoped Evidence IDs from the evidence list."
)

_REPAIR_PROMPT = (
    "Revise the draft analytical answer to fix ONLY the listed verification issues. "
    "Write strictly in `response_language` using localized `section_labels` "
    "(150-200 words maximum). "
    "Use exact [[ev_id]] references (double brackets) for numbers from evidence. "
    "Never claim statistical significance without a matching inference test; "
    "describe observed differences instead. Keep the answer direct. "
    "If structured_claims_required is true, return a corrected claims JSON block "
    "with the same evidence bindings and no unsupported claims. "
    "Keep valid hypotheses and recommendations clearly framed as assumptions or "
    "next steps, and remove any unsupported factual or statistical claim."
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
    response_language: str = "en"
    chart_spec: dict[str, Any] | None = None
    claims_verified: list[dict[str, Any]] = field(default_factory=list)
    claims_rejected: list[dict[str, Any]] = field(default_factory=list)


def detect_language(text: str) -> str | None:
    """Detect language code (zh, uk, ru, en) from user or model text."""
    s = (text or "").strip()
    if not s:
        return None
    if len(_CJK_RE.findall(s)) >= 1:
        return "zh"
    cyr = _CYRILLIC_RE.findall(s)
    lat = _LATIN_WORD_RE.findall(s)
    if cyr:
        uk_hits = len(_UK_ONLY_RE.findall(s))
        ru_hits = len(_RU_ONLY_RE.findall(s))
        if uk_hits > ru_hits:
            return "uk"
        if ru_hits > uk_hits:
            return "ru"
        return "ru"
    if lat:
        return "en"
    return None


def resolve_response_language(
    question: str, history: Sequence[dict[str, str]] | None = None
) -> str:
    """Resolve target language from the last substantive user query."""
    cleaned_q = (question or "").strip()
    if len(re.sub(r"[\s\d\W_]+", "", cleaned_q)) >= 4:
        detected = detect_language(cleaned_q)
        if detected is not None:
            return detected
    if history:
        for msg in reversed(history):
            if str(msg.get("role", "")).lower() != "user":
                continue
            content = str(msg.get("content", "")).strip()
            if len(re.sub(r"[\s\d\W_]+", "", content)) >= 4:
                detected = detect_language(content)
                if detected is not None:
                    return detected
    return detect_language(cleaned_q) or "en"


def has_language_mismatch(text: str, target_lang: str) -> bool:
    """Detect unexpected language switching against the user's target language."""
    s = (text or "").strip()
    if not s or target_lang == "zh":
        # Never forbid Chinese when the user genuinely writes in Chinese.
        return False
    cjk_count = len(_CJK_RE.findall(s))
    if cjk_count >= 2:
        return True
    cyr_count = len(_CYRILLIC_RE.findall(s))
    lat_words = _LATIN_WORD_RE.findall(s)
    if target_lang == "en":
        return cyr_count >= 6
    if target_lang in {"ru", "uk"}:
        if cyr_count == 0 and len(lat_words) >= 6:
            return True
        uk_hits = len(_UK_ONLY_RE.findall(s))
        ru_hits = len(_RU_ONLY_RE.findall(s))
        if target_lang == "uk" and ru_hits >= 2 and uk_hits == 0:
            return True
        if target_lang == "ru" and uk_hits >= 2 and ru_hits == 0:
            return True
    return False


def _is_ru(text: str) -> bool:
    return detect_language(text) in {"ru", "uk"}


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
    derived_re = re.compile(
        r"(?:^|_)(?:is|has|flag|total|sum|avg|mean|rate|pct|ratio|diff|score|count)(?:_|$)",
        re.IGNORECASE,
    )
    correlations = src.get("correlations") or []
    if correlations:
        ctx["correlations"] = [
            {
                "column_a": c.get("column_a"),
                "column_b": c.get("column_b"),
                "pearson_r": c.get("pearson_r"),
                "strength": c.get("strength"),
                "interpretation_note": (
                    "possible_derived_or_flag"
                    if derived_re.search(str(c.get("column_a", "")))
                    or derived_re.search(str(c.get("column_b", "")))
                    else "origin_unknown"
                ),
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
            if (ref.base_id or ref.id).startswith("ev_ab_")
            and (ref.base_id or ref.id).endswith("_status")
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


def _check_statistical_conclusion(sentence: str, store: EvidenceStore) -> str | None:
    return check_statistical_conclusion(sentence, store)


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
        "language_mismatch": (
            "Модель неожиданно переключилась на другой язык; ниже приведена "
            "локализованная проверенная аналитическая сводка."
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
        "language_mismatch": (
            "Model unexpectedly switched languages; showing the localized "
            "verified analytical summary below."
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
            resolved, missing = resolve_evidence_refs(raw_reply, store)
            if missing:
                # Legacy template is about the latest payload only, not older steps.
                latest = EvidenceStore()
                populate_evidence_from_payload(latest, payload, result.executed_tools)
                resolved, _ = resolve_evidence_refs(raw_reply, latest)
            if resolved.strip():
                # SQL result values are already registered from deterministic
                # execution. Keep them even when no LLM tokens were produced.
                sql_lines: list[str] = []
                scoped_sources = {r.source for r in store.all() if r.source_step_id}
                for ref in store.all():
                    if ref.source in scoped_sources and not ref.source_step_id:
                        continue
                    if ref.source not in {"sql_query", "text_to_sql"}:
                        continue
                    if ref.metric == "row_count" or ref.group is None:
                        continue
                    group = str(ref.group).replace("\n", " ").replace("\r", " ")
                    metric = str(ref.metric).replace("\n", " ").replace("\r", " ")
                    scope = f" ({ref.conditions})" if ref.conditions else ""
                    sql_lines.append(f"- {group}: {metric} = {ref.display}{scope}")
                if sql_lines:
                    heading = "Результаты SQL:" if ru else "SQL results:"
                    resolved += "\n\n" + heading + "\n" + "\n".join(sql_lines[:40])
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
        # Never allow statistical claims to bypass validation by being framed
        # as hypotheses or recommendations.
        stat_issue = _check_statistical_conclusion(resolved, store)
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
            "**Проверенная сводка по данным:**" if ru else "**Verified data summary:**"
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
    allow_optional_chart: bool = True,
    budget: Any = None,
    on_token: Callable[[str], None] | None = None,
    active_artifacts: list[dict[str, Any]] | None = None,
    allow_external: bool = False,
    usage_sink: Any = None,
    limit_tracker: Any = None,
    max_output_tokens: int | None = None,
) -> SynthesisResult:
    """Generate a natural, verified answer from research observations."""
    import time

    from aae.agent.artifacts import (
        extract_chart_spec_from_text,
        summarize_active_artifacts,
    )
    from aae.llm.security import (
        build_and_emit_usage,
        is_provider_call_allowed,
        is_provider_external_effective,
        sanitize_external_llm_payload,
    )

    target_lang = resolve_response_language(question, history)
    ru = target_lang in {"ru", "uk"}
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
    allowed, block_reason = is_provider_call_allowed(
        provider, allow_external=allow_external
    )
    if not allowed:
        is_ext_block = is_provider_external_effective(provider)
        return SynthesisResult(
            text=fallback_text,
            mode="deterministic_fallback",
            verified=True,
            used_fallback=True,
            fallback_reason=("consent_required" if is_ext_block else "deterministic"),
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
            verified=False,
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
    # Prefer step-scoped facts over duplicate compatibility aliases.
    scoped_bases = {r.base_id for r in store.all() if r.base_id}
    compact_evidence = [
        r.to_dict() for r in store.all()
        if r.id not in scoped_bases
    ][:32]
    analytical_context = build_compact_analytical_context(payload, result, store)
    llm_payload: dict[str, Any] = {
        "response_language": _LANGUAGE_NAMES.get(target_lang, "English"),
        "section_labels": _LOCALIZED_LABELS.get(target_lang, _LOCALIZED_LABELS["en"]),
        "question": question[:600],
        "history": list(history or [])[-4:],
        "analytical_context": analytical_context,
        "observations": result.observations[-6:],
        "evidence": compact_evidence,
        "allow_optional_chart": allow_optional_chart and not result.chart_specs,
    }
    if result.research_state:
        llm_payload["research_state"] = {
            key: value for key, value in result.research_state.items()
            if (key != "confirmed_knowledge"
                or not is_provider_external_effective(provider))
        }
    if result.completion_assessment:
        llm_payload["completion_assessment"] = result.completion_assessment
    if active_artifacts:
        cur_ds = str((payload or {}).get("source_name") or "") or None
        cur_fp = str((payload or {}).get("dataset_fingerprint") or "") or None
        llm_payload["active_artifacts"] = summarize_active_artifacts(
            active_artifacts,
            current_dataset=cur_ds,
            current_fingerprint=cur_fp,
        )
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

    outbound_payload = (
        sanitize_external_llm_payload(llm_payload)
        if is_provider_external_effective(provider)
        else llm_payload
    )
    effective_max_tokens = max_output_tokens or 512
    if limit_tracker is not None:
        try:
            limit_tracker.check_before_call(
                provider=provider,
                prompt=_SYNTHESIS_PROMPT,
                payload=outbound_payload,
                max_output_tokens=effective_max_tokens,
            )
        except Exception as exc:
            text, _ = _compose_partial_fallback(
                verified_part="",
                summary_text=fallback_text,
                reason="provider_error",
                ru=ru,
            )
            return SynthesisResult(
                text=text,
                mode="deterministic_fallback",
                verified=bool(result.executed_tools),
                used_fallback=True,
                fallback_reason=f"limit_exceeded: {exc}",
                response_language=target_lang,
                checks=[
                    ValidationCheck(
                        name="budget_limit",
                        status="warn",
                        message=str(exc),
                    )
                ],
            )

    req = LLMRequest(
        task_type="conversational_synthesis",
        prompt=_SYNTHESIS_PROMPT,
        payload=outbound_payload,
        timeout_s=step_timeout,
        num_predict=effective_max_tokens,
        max_tokens=effective_max_tokens,
        num_ctx=4096,
        keep_alive="10m",
        cancel_event=cancel_event,
    )

    synth_started_at = time.perf_counter()
    try:
        stream_fn = getattr(provider, "generate_stream", None)
        if on_token is not None and callable(stream_fn):
            streamed = True
            resp = stream_fn(req, on_token=_capture_token, cancel_event=cancel_event)
        else:
            resp = provider.generate(req)
        draft = resp.text.strip()
        build_and_emit_usage(
            provider,
            resp,
            started_at=synth_started_at,
            usage_sink=usage_sink,
            limit_tracker=limit_tracker,
            synthesis_mode="conversational_synthesis",
            verified=True,
        )
    except Exception as exc:
        build_and_emit_usage(
            provider,
            None,
            started_at=synth_started_at,
            usage_sink=usage_sink,
            limit_tracker=limit_tracker,
            synthesis_mode="conversational_synthesis",
            verified=False,
            fallback_reason=str(exc),
        )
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
                response_language=target_lang,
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
            response_language=target_lang,
            checks=[
                ValidationCheck(name="synthesis_error", status="warn", message=msg)
            ],
        )

    raw_streamed = "".join(stream_chunks).strip() or draft
    extracted_chart_spec: dict[str, Any] | None = None
    if draft:
        cleaned_draft, raw_spec = extract_chart_spec_from_text(draft)
        if raw_spec is not None:
            if allow_optional_chart and not result.chart_specs:
                extracted_chart_spec = raw_spec
            draft = cleaned_draft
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
            response_language=target_lang,
            chart_spec=extracted_chart_spec,
            checks=[
                ValidationCheck(
                    name="synthesis_error",
                    status="warn",
                    message="Model returned empty response; used verified summary.",
                )
            ],
        )

    if has_language_mismatch(draft, target_lang):
        lang_msg = (
            f"Draft language did not match target language '{target_lang}'; "
            "returned localized verified summary."
        )
        composed, _ = _compose_partial_fallback(
            verified_part="",
            summary_text=fallback_text,
            reason="language_mismatch",
            ru=ru,
        )
        return SynthesisResult(
            text=composed,
            mode="deterministic_fallback",
            verified=False,
            used_fallback=True,
            streamed_preliminary=streamed,
            fallback_reason="language_mismatch",
            partial_preserved=False,
            raw_streamed=raw_streamed,
            response_language=target_lang,
            chart_spec=extracted_chart_spec,
            diagnostics=[
                {
                    "claim": draft[:240],
                    "reason": "language_mismatch",
                    "expected": _LANGUAGE_NAMES.get(target_lang, target_lang),
                    "category": "factual_claim",
                }
            ],
            checks=[
                ValidationCheck(
                    name="language_consistency",
                    status="warn",
                    message=lang_msg,
                )
            ],
        )

    original_draft = draft
    cleaned_prose, structured_claims = extract_structured_claims(draft)
    claims_verified: list[dict[str, Any]] = []
    claims_rejected: list[dict[str, Any]] = []
    if structured_claims:
        claims_verified, claims_rejected, claim_checks = validate_structured_claims(
            structured_claims, store
        )
        rendered = render_structured_claims_natural(claims_verified, lang=target_lang)
        has_hyp_c = any(c.get("claim_type") == "hypothesis" for c in claims_verified)
        has_rec_c = any(
            c.get("claim_type") == "recommendation" for c in claims_verified
        )
        if claims_verified and not claims_rejected:
            return SynthesisResult(
                text=rendered or cleaned_prose,
                mode="llm_synthesis",
                verified=True,
                checks=claim_checks,
                streamed_preliminary=streamed,
                raw_streamed=raw_streamed,
                has_hypotheses=has_hyp_c,
                has_recommendations=has_rec_c,
                response_language=target_lang,
                chart_spec=extracted_chart_spec,
                claims_verified=claims_verified,
                claims_rejected=[],
            )
        draft = rendered or cleaned_prose
        claim_issues = [
            f"{r.get('reason')}: {r.get('detail')}" for r in claims_rejected
        ]
        claim_diags = [
            {
                "claim": str(r.get("text") or "")[:240],
                "reason": str(r.get("reason") or "unsupported_claim"),
                "expected": r.get("evidence_id"),
                "category": (
                    "hypothesis"
                    if r.get("claim_type") == "hypothesis"
                    else (
                        "recommendation"
                        if r.get("claim_type") == "recommendation"
                        else "factual_claim"
                    )
                ),
            }
            for r in claims_rejected
        ]
    else:
        claim_checks = []
        claim_issues = []
        claim_diags = []

    resolved, checks, issues, ok = _check_draft(draft, store)
    kept_check, diags, kept_cnt, dropped_cnt, has_hyp, has_rec = (
        _verify_and_partition_sentences(draft, store, partial=False)
    )
    if claim_checks:
        checks = [*claim_checks, *checks]
    if claim_issues:
        issues = [*claim_issues, *issues]
    if claim_diags:
        diags = [*claim_diags, *diags]
    if ok and not diags and not claims_rejected:
        return SynthesisResult(
            text=resolved,
            mode="llm_synthesis",
            verified=True,
            checks=checks,
            streamed_preliminary=streamed,
            raw_streamed=raw_streamed,
            has_hypotheses=has_hyp,
            has_recommendations=has_rec,
            response_language=target_lang,
            chart_spec=extracted_chart_spec,
            claims_verified=claims_verified,
            claims_rejected=claims_rejected,
        )

    # Include sentence-level statistical and context diagnostics in repair input.
    if diags:
        issues = [
            *issues,
            *[
                f"{d['reason']}: {d['claim']}; expected: "
                f"{d.get('expected') or 'no supporting evidence'}"
                for d in diags
            ],
        ]
    repaired_text = resolved
    used_repair = False
    for _ in range(max(0, max_repair_attempts)):
        if budget is not None and (budget.is_cancelled() or budget.is_exhausted()):
            break
        repair_timeout = (
            max(0.5, budget.step_timeout(timeout_s))
            if budget is not None
            else timeout_s
        )
        repair_payload: dict[str, Any] = {
            "response_language": _LANGUAGE_NAMES.get(target_lang, "English"),
            "section_labels": _LOCALIZED_LABELS.get(
                target_lang, _LOCALIZED_LABELS["en"]
            ),
            "question": question[:600],
            "draft_answer": original_draft,
            "issues_to_fix": issues[:6],
            "rejected_claims": diags[:6],
            "structured_claims_required": bool(structured_claims),
            "evidence": compact_evidence,
        }
        outbound_repair = (
            sanitize_external_llm_payload(repair_payload)
            if is_provider_external_effective(provider)
            else repair_payload
        )
        if limit_tracker is not None:
            try:
                limit_tracker.check_before_call(
                    provider=provider,
                    prompt=_REPAIR_PROMPT,
                    payload=outbound_repair,
                    max_output_tokens=effective_max_tokens,
                )
            except Exception:
                break
        repair_started_at = time.perf_counter()
        used_repair = True
        try:
            repair_resp = provider.generate(
                LLMRequest(
                    task_type="conversational_synthesis_repair",
                    prompt=_REPAIR_PROMPT,
                    payload=outbound_repair,
                    timeout_s=repair_timeout,
                    num_predict=effective_max_tokens,
                    max_tokens=effective_max_tokens,
                    num_ctx=4096,
                    keep_alive="10m",
                    cancel_event=cancel_event,
                )
            )
            candidate = repair_resp.text.strip()
        except Exception as exc:
            build_and_emit_usage(
                provider,
                None,
                started_at=repair_started_at,
                usage_sink=usage_sink,
                limit_tracker=limit_tracker,
                synthesis_mode="conversational_synthesis_repair",
                verified=False,
                fallback_reason=str(exc),
            )
            break
        candidate_text, candidate_claims = extract_structured_claims(candidate)
        repair_ok = False
        repair_checks: list[ValidationCheck] = []
        repair_verified: list[dict[str, Any]] = []
        repair_rejected: list[dict[str, Any]] = []
        if candidate and not has_language_mismatch(candidate, target_lang):
            if candidate_claims:
                repair_verified, repair_rejected, repair_checks = (
                    validate_structured_claims(candidate_claims, store)
                )
                repair_ok = bool(repair_verified and not repair_rejected)
                repaired_text = render_structured_claims_natural(
                    repair_verified, lang=target_lang
                )
            elif not structured_claims:
                repaired_text, repair_checks, _, repair_ok = _check_draft(
                    candidate_text, store
                )
                _, repair_diags, repair_kept, _, repair_hyp, repair_rec = (
                    _verify_and_partition_sentences(
                        candidate_text, store, partial=False
                    )
                )
                repair_ok = repair_ok and not repair_diags and repair_kept > 0
        build_and_emit_usage(
            provider, repair_resp,
            started_at=repair_started_at,
            usage_sink=usage_sink,
            limit_tracker=limit_tracker,
            synthesis_mode="conversational_synthesis_repair",
            verified=repair_ok,
            fallback_reason=None if repair_ok else "repair_validation_failed",
        )
        if repair_ok:
            if candidate_claims:
                has_hyp = any(
                    c.get("claim_type") == "hypothesis" for c in repair_verified
                )
                has_rec = any(
                    c.get("claim_type") == "recommendation" for c in repair_verified
                )
            else:
                has_hyp, has_rec = repair_hyp, repair_rec
            return SynthesisResult(
                text=repaired_text,
                mode="llm_synthesis_repaired",
                verified=True,
                checks=repair_checks,
                claims_verified=repair_verified,
                claims_rejected=repair_rejected,
                used_repair=True,
                streamed_preliminary=streamed,
                raw_streamed=raw_streamed,
                has_hypotheses=has_hyp,
                has_recommendations=has_rec,
                response_language=target_lang,
                chart_spec=extracted_chart_spec,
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
        response_language=target_lang,
        chart_spec=extracted_chart_spec,
        claims_verified=claims_verified,
        claims_rejected=claims_rejected,
    )
