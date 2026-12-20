"""Privacy-gated, tool-grounded conversational AI Analyst service."""

import json
import math
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from typing import Any

from aae.analytics import AnalyticsTable, run_autonomous_eda
from aae.llm import DisabledProvider, LLMGateway, LLMProvider
from aae.llm.sanitizer import _safe_text
from aae.reporting import autonomous_report_to_dict

MAX_CHAT_HISTORY = 20
MAX_MESSAGE_CHARS = 1000

_AB_HINTS = (
    "a/b",
    "ab ",
    "experiment",
    "variant",
    "conversion",
    "srm",
    "significant",
    "p-value",
    "pvalue",
    "uplift",
    "lift",
    "control",
    "treatment",
    "difference",
    "а/б",
    "эксперимент",
    "вариант",
    "конверс",
    "значим",
    "разниц",
    "аплифт",
    "тест",
)
_RETENTION_HINTS = (
    "retention",
    "cohort",
    "churn",
    "retained",
    "d1",
    "d7",
    "d30",
    "ретенш",
    "удержан",
    "когорт",
    "отток",
    "вернул",
)
_ANOMALY_HINTS = (
    "anomaly",
    "anomalies",
    "outlier",
    "spike",
    "weird",
    "выброс",
    "аномал",
    "скач",
    "ошибк",
)
_CORR_HINTS = (
    "correlation",
    "correlate",
    "relationship",
    "driver",
    "коррел",
    "связ",
    "зависим",
    "фактор",
)
_PROFILE_HINTS = (
    "profile",
    "overview",
    "summary",
    "missing",
    "null",
    "duplicate",
    "column",
    "row",
    "профил",
    "обзор",
    "пропуск",
    "дубликат",
    "колон",
    "строк",
)
_CHART_HINTS = (
    "chart",
    "plot",
    "graph",
    "visual",
    "график",
    "диаграмм",
    "покаж",
    "визуал",
)
_FOLLOWUP_HINTS = (
    "significant",
    "why",
    "this",
    "that",
    "these",
    "difference",
    "значим",
    "почему",
    "эта",
    "это",
    "разниц",
    "подробн",
    "details",
    "more",
)


@dataclass(frozen=True)
class ChatMessage:
    """Sanitized single turn in a conversation."""

    role: str
    content: str


@dataclass(frozen=True)
class ChatToolCall:
    """Metadata describing a deterministic AAE tool executed for a turn."""

    tool: str
    status: str
    summary: str


def _is_cyrillic(text: str) -> bool:
    return any("\u0400" <= ch <= "\u04ff" for ch in text)


def normalize_history(
    raw_history: Sequence[dict[str, Any]] | None,
) -> list[ChatMessage]:
    """Validate, cap, and redact obvious PII/paths from conversation history."""
    if not raw_history:
        return []
    cleaned: list[ChatMessage] = []
    for item in list(raw_history)[-MAX_CHAT_HISTORY:]:
        if not isinstance(item, dict):
            continue
        role = str(item.get("role", "")).strip().lower()
        if role not in {"user", "assistant"}:
            continue
        content = str(item.get("content", "")).strip()[:MAX_MESSAGE_CHARS]
        if not content:
            continue
        cleaned.append(ChatMessage(role=role, content=_safe_text(content)))
    return cleaned


def _detect_intents(text: str) -> set[str]:
    lower = text.lower()
    intents: set[str] = set()
    if any(k in lower for k in _AB_HINTS):
        intents.add("ab")
    if any(k in lower for k in _RETENTION_HINTS):
        intents.add("retention")
    if any(k in lower for k in _ANOMALY_HINTS):
        intents.add("anomalies")
    if any(k in lower for k in _CORR_HINTS):
        intents.add("correlations")
    if any(k in lower for k in _PROFILE_HINTS):
        intents.add("profile")
    if any(k in lower for k in _CHART_HINTS):
        intents.add("chart")
    return intents


def select_chat_tools(
    message: str,
    history: Sequence[ChatMessage],
) -> list[str]:
    """Select deterministic AAE tools using current message and prior context."""
    intents = _detect_intents(message)
    lower = message.lower()
    is_followup = any(k in lower for k in _FOLLOWUP_HINTS)

    if (not intents or is_followup) and history:
        for prev in reversed(history[-4:]):
            prev_intents = _detect_intents(prev.content)
            if prev_intents:
                intents.update(prev_intents - {"chart"})
                break

    if not intents:
        intents.update({"profile", "anomalies"})

    ordered = [
        tool
        for tool in ("profile", "ab", "retention", "anomalies", "correlations", "chart")
        if tool in intents
    ]
    return ordered


def _fmt_pct(value: float | None) -> str:
    if value is None or not math.isfinite(value):
        return "—"
    return f"{value * 100:.2f}%"


def _fmt_p(value: float | None) -> str:
    if value is None or not math.isfinite(value):
        return "—"
    return f"{value:.2e}" if value < 0.0001 else f"{value:.4f}"


def _build_inline_charts(
    tools: Sequence[str],
    payload: dict[str, Any],
) -> list[dict[str, Any]]:
    wants_chart = "chart" in tools or "ab" in tools or "retention" in tools
    if not wants_chart:
        return []
    try:
        from aae import viz
    except ModuleNotFoundError:
        return []

    charts: list[dict[str, Any]] = []
    ab_report = payload.get("ab_report")
    if ab_report and ("ab" in tools or "chart" in tools):
        charts.append(
            {
                "id": "ab_proportions",
                "title": "A/B Proportion Comparison",
                "figure": viz.build_ab_proportion_chart(ab_report),
            }
        )
    retention_report = payload.get("retention_report")
    if retention_report and ("retention" in tools or "chart" in tools):
        charts.append(
            {
                "id": "retention_curve",
                "title": "Retention Windows",
                "figure": viz.build_retention_chart(retention_report),
            }
        )
    return charts


def _build_deterministic_reply(
    message: str,
    tools: Sequence[str],
    payload: dict[str, Any],
) -> str:
    ru = _is_cyrillic(message)
    parts: list[str] = []
    src = payload.get("source_name", "dataset")
    rows = payload.get("rows", 0)
    cols = payload.get("columns", 0)

    if "profile" in tools or not parts:
        dups = payload.get("duplicate_rows", 0)
        q_count = len(payload.get("quality_findings") or [])
        if ru:
            parts.append(
                f"Датасет `{src}`: **{rows:,}** строк, **{cols}** колонок, "
                f"дубликатов: **{dups}**, находок по качеству: **{q_count}**."
            )
        else:
            parts.append(
                f"Dataset `{src}` has **{rows:,}** rows, **{cols}** columns, "
                f"**{dups}** duplicate row(s), and **{q_count}** quality finding(s)."
            )

    ab = payload.get("ab_report")
    if ab and "ab" in tools:
        srm = ab.get("srm", {})
        srm_status = srm.get("status", "unknown")
        srm_p = _fmt_p(srm.get("p_value"))
        if ru:
            parts.append(
                f"**A/B-эксперимент** ({ab.get('control_group')} vs "
                f"{ab.get('treatment_group')}): SRM — **`{srm_status}`** (p = {srm_p})."
            )
        else:
            parts.append(
                f"**A/B Experiment** ({ab.get('control_group')} vs "
                f"{ab.get('treatment_group')}): SRM status **`{srm_status}`** "
                f"(p = {srm_p})."
            )
        for test in ab.get("proportion_tests") or []:
            sig_ru = "значимо" if test.get("significant") else "не значимо"
            sig_en = "significant" if test.get("significant") else "not significant"
            c_r = _fmt_pct(test.get("control_rate"))
            t_r = _fmt_pct(test.get("treatment_rate"))
            diff = _fmt_pct(test.get("absolute_diff"))
            p_adj = _fmt_p(test.get("adjusted_p_value"))
            if ru:
                parts.append(
                    f"- **{test.get('metric')}**: {c_r} vs {t_r} (Δ {diff}), "
                    f"adj. p = {p_adj} — **{sig_ru}**."
                )
            else:
                parts.append(
                    f"- **{test.get('metric')}**: {c_r} vs {t_r} (Δ {diff}), "
                    f"adj. p = {p_adj} (**{sig_en}**)."
                )
    elif "ab" in tools:
        parts.append(
            "В датасете не найдена однозначная бинарная колонка групп для A/B-теста."
            if ru
            else "No unambiguous two-group column was found for automatic A/B testing."
        )

    ret = payload.get("retention_report")
    if ret and "retention" in tools:
        windows = ret.get("overall_windows") or []
        summary_bits = ", ".join(
            f"**{w.get('label')}**: {_fmt_pct(w.get('rate'))}" for w in windows
        )
        if ru:
            parts.append(
                f"**Retention** ({ret.get('total_users')} "
                f"пользователей): {summary_bits}."
            )
        else:
            parts.append(
                f"**Retention** ({ret.get('total_users')} users): {summary_bits}."
            )

    anomalies = payload.get("anomalies") or []
    if "anomalies" in tools:
        if anomalies:
            top = anomalies[0]
            if ru:
                parts.append(
                    f"**Аномалии**: найдены выбросы в **{len(anomalies)}** числовых "
                    f"колонках (топ — `{top.get('column')}`: "
                    f"{top.get('iqr_outlier_count')} IQR-выбросов)."
                )
            else:
                parts.append(
                    f"**Anomalies**: flagged **{len(anomalies)}** numeric column(s) "
                    f"(top: `{top.get('column')}` with "
                    f"{top.get('iqr_outlier_count')} IQR outlier(s))."
                )
        else:
            parts.append(
                "**Аномалии**: значимых числовых выбросов не обнаружено."
                if ru
                else "**Anomalies**: no significant numeric outliers detected."
            )

    corrs = payload.get("correlations") or []
    if "correlations" in tools and corrs:
        top_c = corrs[0]
        r_val = top_c.get("pearson_r")
        r_str = f"{float(r_val):.3f}" if r_val is not None else "—"
        if ru:
            parts.append(
                f"**Корреляции**: сильнейшая пара `{top_c.get('column_a')}` ↔ "
                f"`{top_c.get('column_b')}` (r = {r_str}, {top_c.get('strength')})."
            )
        else:
            parts.append(
                f"**Correlations**: strongest pair `{top_c.get('column_a')}` ↔ "
                f"`{top_c.get('column_b')}` (r = {r_str}, {top_c.get('strength')})."
            )

    return "\n\n".join(parts)


def run_chat_turn(
    table: AnalyticsTable,
    *,
    message: str,
    history: Sequence[dict[str, Any]] | None = None,
    use_llm: bool = True,
    llm_provider_factory: Callable[[], LLMProvider] | None = None,
) -> dict[str, Any]:
    """Execute one conversational AI Analyst turn grounded in deterministic tools."""
    clean_message = _safe_text(message.strip()[:MAX_MESSAGE_CHARS])
    if not clean_message:
        raise ValueError("Chat message cannot be empty.")

    normalized_history = normalize_history(history)
    selected_tools = select_chat_tools(clean_message, normalized_history)
    report = run_autonomous_eda(table, question=clean_message)
    payload = autonomous_report_to_dict(report)
    charts = _build_inline_charts(selected_tools, payload)

    tool_calls = [
        ChatToolCall(
            tool=name,
            status="ok",
            summary=f"Executed deterministic tool '{name}'.",
        )
        for name in selected_tools
    ]

    reply_text = _build_deterministic_reply(clean_message, selected_tools, payload)
    used_fallback = True
    fallback_reason: str | None = "Deterministic tool-grounded response."
    provider_name = "deterministic"
    model_name = "aae-tools"

    if use_llm and llm_provider_factory is not None:
        provider = llm_provider_factory()
        if not isinstance(provider, DisabledProvider):
            gateway = LLMGateway(provider)
            summary_result = gateway.generate_autonomous_summary(payload)
            if not summary_result.used_fallback:
                reply_text = (
                    f"{reply_text}\n\n**AI Interpretation:**\n{summary_result.text}"
                )
                used_fallback = False
                fallback_reason = None
            else:
                fallback_reason = summary_result.fallback_reason
            provider_name = summary_result.usage.provider
            model_name = summary_result.usage.model

    return {
        "reply": reply_text,
        "source_name": table.source_name,
        "rows": payload["rows"],
        "columns": payload["columns"],
        "tools": [
            {"tool": t.tool, "status": t.status, "summary": t.summary}
            for t in tool_calls
        ],
        "charts": charts,
        "used_fallback": used_fallback,
        "fallback_reason": fallback_reason,
        "provider": provider_name,
        "model": model_name,
    }


def stream_chat_events(result: dict[str, Any]) -> Iterator[str]:
    """Yield Server-Sent Events (tool, chart, token, done) from a chat turn."""
    for tool in result.get("tools") or []:
        yield f"event: tool\ndata: {json.dumps(tool, ensure_ascii=False)}\n\n"
    for chart in result.get("charts") or []:
        yield f"event: chart\ndata: {json.dumps(chart, ensure_ascii=False)}\n\n"

    text = str(result.get("reply", ""))
    words = text.split(" ")
    chunk_size = 6
    for i in range(0, len(words), chunk_size):
        piece = " ".join(words[i : i + chunk_size])
        if i + chunk_size < len(words):
            piece += " "
        token_json = json.dumps({"text": piece}, ensure_ascii=False)
        yield f"event: token\ndata: {token_json}\n\n"

    meta = {
        "source_name": result.get("source_name"),
        "rows": result.get("rows"),
        "columns": result.get("columns"),
        "used_fallback": result.get("used_fallback"),
        "fallback_reason": result.get("fallback_reason"),
        "provider": result.get("provider"),
        "model": result.get("model"),
    }
    yield f"event: done\ndata: {json.dumps(meta, ensure_ascii=False)}\n\n"
