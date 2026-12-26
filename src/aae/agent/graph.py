"""Bounded LangGraph Agentic AI Engine with real LLM planning and live SSE."""

import json
import logging
import re
import time
from collections.abc import Callable, Iterator, Sequence
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from aae.agent.evidence import (
    EvidenceStore,
    populate_evidence_from_payload,
)
from aae.agent.handlers import TOOL_HANDLERS
from aae.agent.memory import MemoryScope
from aae.agent.models import (
    AgentLimits,
    PlannedToolCall,
    ToolExecutionRecord,
    ValidationCheck,
)
from aae.agent.planner import plan_with_llm
from aae.agent.reasoning import matching_retention_tests, recommendation, test_status
from aae.agent.tools import validate_tool_call
from aae.agent.validator import (
    validate_agent_results,
    validate_synthesized_text,
    verify_numeric_claims,
)
from aae.analytics import AnalyticsTable
from aae.chat.service import (
    _is_cyrillic,
    normalize_history,
    select_chat_tools,
)
from aae.llm import DisabledProvider, LLMGateway, LLMProvider
from aae.llm.sanitizer import _safe_text

logger = logging.getLogger(__name__)


class AgentState(TypedDict, total=False):
    memory: MemoryScope | None
    cache_pending: list[tuple[str, dict[str, Any]]]
    cached_tools: list[str]
    response_mode: str
    full_reply: str
    message: str
    history: list[dict[str, str]]
    table: AnalyticsTable
    warehouse_tables: dict[str, AnalyticsTable]
    limits: AgentLimits
    started_at: float
    iteration: int
    retries: int
    tool_calls_used: int
    planned_raw: list[dict[str, Any]]
    validated_calls: list[PlannedToolCall]
    param_errors: list[str]
    plan_mode: str
    plan_error: str | None
    llm_unavailable: bool
    payload: dict[str, Any]
    executed_tools: list[str]
    tool_records: list[ToolExecutionRecord]
    charts: list[dict[str, Any]]
    evidence_store: EvidenceStore
    validation_checks: list[ValidationCheck]
    validation_ok: bool
    reply: str
    used_fallback: bool
    fallback_reason: str | None
    provider: str
    model: str
    use_llm: bool
    llm_provider_factory: Callable[[], LLMProvider] | None


def _choice_followup(question: str) -> bool:
    return bool(re.search(
        r"\b(?:choose|recommend|pick|which (?:one|is better))\b"
        r"|посовет|рекоменд|выбрат|выбер|какой лучше|какая лучше",
        question.lower(),
    ))


def _significance_followup(question: str) -> bool:
    return bool(re.search(
        r"\bsignifican|p[- ]?value|значим|статистическ",
        question.lower(),
    ))


_DAY = r"\b(?:d|day\s*|retention_?)(\d+)\b"


def _followup_kind(question: str) -> str | None:
    lower = question.lower().strip()
    if len(lower) > 180 or re.search(
        r"full|complete|подроб|полный|полную|correlat|коррел|\bsql\b|regress|регресс",
        lower,
    ):
        return None
    if re.search(r"\bsrm\b|рандомизац|allocation", lower):
        return "srm"
    if re.fullmatch(r"(?:а\s+)?(?:почему|why|why so|объясни)[?!.\s]*", lower):
        return "why"
    if re.search(_DAY, lower) and re.search(
        r"only|what about|how about|если|только|а\s+по|^d\d+[?\s]*$", lower
    ):
        return "day"
    if _choice_followup(question):
        return "choice"
    if _significance_followup(question):
        return "significance"
    return None


def _prior_group_topic(history: Sequence[Any]) -> str | None:
    for previous in reversed(history):
        if previous.role != "user":
            continue
        if _retention_group_question(previous.content):
            return previous.content
        if not _followup_kind(previous.content):
            break
    return None


def _retention_group_question(question: str, history: Sequence[Any] = ()) -> bool:
    lower = question.lower()
    retention = re.search(
        r"retention|retained|churn|удержан|ретенш|отток|\bd(?:1|7|30)\b",
        lower,
    )
    group = re.search(
        r"\b(?:groups?|variants?|versions?|cohorts?|segments?|gates?|gate_\d+)\b"
        r"|групп|вариант|верси|когорт|сегмент",
        lower,
    )
    if group and retention:
        return True
    if not (group or _followup_kind(question)):
        return False
    if re.search(
        r"a/b|experiment|эксперимент|correlat|коррел|\bsql\b|regress|регресс",
        lower,
    ):
        return False
    return _prior_group_topic(history) is not None


def _compact_reply(
    question: str, payload: dict[str, Any], *, valid: bool,
) -> str:
    ru = _is_cyrillic(question)
    kind = _followup_kind(question)
    ab = payload.get("ab_report") or {}
    matched = matching_retention_tests(payload)
    if not valid or not matched:
        return ("Недостаточно проверенных сопоставимых данных для вывода."
                if ru else "Not enough comparable verified evidence.")
    if kind == "srm":
        return (
            "SRM: **[[ev_ab_srm_status]]** (p = [[ev_ab_srm_p]]). "
            "Проверьте распределение и рандомизацию перед внедрением."
            if ru else "SRM: **[[ev_ab_srm_status]]** (p = [[ev_ab_srm_p]]). "
            "Verify allocation and randomization before rollout."
        )
    target = payload.get("retention_target", question)
    requested = re.search(_DAY, target, re.I)
    labels = [f"D{requested.group(1)}"] if requested else list(matched)
    lines = []
    for label in labels:
        if label not in matched:
            continue
        i = matched[label]
        test = ab["proportion_tests"][i]
        status = test_status(test, ab.get("alpha"), proportion=True)
        status_text = {
            "significant": "значимо" if ru else "significant",
            "not_significant": "не значимо" if ru else "not significant",
            "insufficient": "недостаточно данных" if ru else "insufficient data",
        }[status]
        lines.append(
            f"**{label}:** [[ev_ab_control_name]] (control) "
            f"[[ev_ab_prop_{i}_control]] vs [[ev_ab_treatment_name]] "
            f"(treatment) [[ev_ab_prop_{i}_treatment]]; "
            f"[[ev_ab_prop_{i}_diff]], adj. p = [[ev_ab_prop_{i}_p]]; {status_text}."
        )
    if kind != "significance" or not lines:
        lines.append(recommendation(payload, target, ru=ru, valid=valid))
    if (ab.get("srm") or {}).get("status") != "ok":
        lines.append(
            "SRM: [[ev_ab_srm_status]]; проверьте рандомизацию."
            if ru else "SRM: [[ev_ab_srm_status]]; verify randomization."
        )
    return "\n\n".join(lines)


def _build_evidence_reply(
    question: str,
    executed_tools: list[str],
    payload: dict[str, Any],
    *,
    valid: bool = True,
) -> str:
    ru = _is_cyrillic(question)
    parts: list[str] = []

    if ru:
        parts.append(
            "Датасет содержит **[[ev_rows]]** строк и **[[ev_cols]]** колонок "
            "(дубликаты: **[[ev_duplicates]]**)."
        )
    else:
        parts.append(
            "Dataset has **[[ev_rows]]** rows and **[[ev_cols]]** columns "
            "(duplicates: **[[ev_duplicates]]**)."
        )

    ab = payload.get("ab_report")
    if ab and "ab" in executed_tools:
        if ru:
            parts.append(
                "**A/B тест**: статус SRM — **[[ev_ab_srm_status]]** "
                "(p = [[ev_ab_srm_p]])."
            )
        else:
            parts.append(
                "**A/B test**: SRM status is **[[ev_ab_srm_status]]** "
                "(p = [[ev_ab_srm_p]])."
            )
        parts.append(
            "Группы: [[ev_ab_control_name]] (control) и "
            "[[ev_ab_treatment_name]] (treatment). Поправка Holm; "
            "α = [[ev_ab_alpha]]. SRM предполагает равное распределение."
            if ru else "Groups: [[ev_ab_control_name]] (control) and "
            "[[ev_ab_treatment_name]] (treatment). Holm correction; "
            "alpha = [[ev_ab_alpha]]. SRM assumes equal allocation."
        )
        if (ab.get("srm") or {}).get("status") != "ok":
            parts.append(
                "Проверьте распределение и рандомизацию перед выводами."
                if ru else "Verify allocation and randomization before conclusions."
            )
        status_text = {
            "significant": "значимо" if ru else "significant",
            "not_significant": "не значимо" if ru else "not significant",
            "insufficient": "недостаточно данных" if ru else "insufficient data",
        }
        for idx, prop in enumerate(ab.get("proportion_tests") or []):
            status = status_text[
                test_status(prop, ab.get("alpha"), proportion=True)
                if valid else "insufficient"
            ]
            metric = prop.get("metric")
            if ru:
                parts.append(
                    f"Метрика **{metric}**: control **[[ev_ab_prop_{idx}_control]]** "
                    f"vs treatment **[[ev_ab_prop_{idx}_treatment]]** "
                    f"(разница **[[ev_ab_prop_{idx}_diff]]**, "
                    f"adj. p = [[ev_ab_prop_{idx}_p]]; {status})."
                )
            else:
                parts.append(
                    f"Metric **{metric}**: control **[[ev_ab_prop_{idx}_control]]** "
                    f"vs treatment **[[ev_ab_prop_{idx}_treatment]]** "
                    f"(diff **[[ev_ab_prop_{idx}_diff]]**, "
                    f"adj. p = [[ev_ab_prop_{idx}_p]]; {status})."
                )

        for idx, test in enumerate(ab.get("continuous_tests") or []):
            status = status_text[
                test_status(test, ab.get("alpha"), proportion=False)
                if valid else "insufficient"
            ]
            parts.append(
                f"**{test['metric']}** (Mann–Whitney U): "
                f"median [[ev_ab_cont_{idx}_control]] vs "
                f"[[ev_ab_cont_{idx}_treatment]]; "
                f"adj. p = [[ev_ab_cont_{idx}_p]]; {status}."
            )
        if payload.get("ab_excluded_columns"):
            parts.append(
                "Автовыбор исключил идентификаторы, технические или "
                "нецелевые метрики; набор проверок влияет на поправку Holm."
                if ru else "Automatic selection excluded ID, technical or "
                "out-of-scope metrics; the test family affects Holm correction."
            )

    elif "ab" in executed_tools:
        parts.append(
            "A/B-тест не выполнен: нет подходящих групп или метрик."
            if ru else "A/B test unavailable: suitable groups or metrics are missing."
        )

    ret = payload.get("retention_report")
    if ret and "retention" in executed_tools:
        wins = ret.get("overall_windows") or []
        win_bits = ", ".join(
            f"**{w.get('label')}**: [[ev_ret_win_{idx}_rate]]"
            for idx, w in enumerate(wins)
        )
        if ru:
            parts.append(
                f"**Retention** ([[ev_ret_users]] пользователей): {win_bits}."
            )
        else:
            parts.append(f"**Retention** ([[ev_ret_users]] users): {win_bits}.")
        if payload.get("compare_retention_groups"):
            cohorts = ret.get("cohorts") or []
            eligible = [
                (i, cohort) for i, cohort in enumerate(cohorts)
                if not cohort.get("is_empty")
                and cohort.get("cohort_key") != "<missing>"
            ]
            if len(eligible) < 2:
                parts.append(
                    "Недостаточно групп для сравнения retention." if ru else
                    "Not enough distinct groups to compare retention."
                )
            else:
                parts.append(
                    "**Retention по группам:**" if ru else "**Retention by group:**"
                )
                for i, cohort in eligible:
                    bits = ", ".join(
                        f"{w.get('label')}: [[ev_ret_cohort_{i}_win_{j}_rate]]"
                        for j, w in enumerate(cohort.get("windows") or [])
                    )
                    parts.append(
                        f"**[[ev_ret_cohort_{i}_name]]** "
                        f"(n = [[ev_ret_cohort_{i}_size]]): {bits}."
                    )
                for j, win in enumerate(wins):
                    ranked = [
                        (i, cohort["windows"][j]["rate"])
                        for i, cohort in eligible
                        if len(cohort.get("windows") or []) > j
                        and cohort["windows"][j].get("rate") is not None
                    ]
                    if len(ranked) < 2:
                        continue
                    best_rate = max(rate for _, rate in ranked)
                    best = [i for i, rate in ranked if rate == best_rate]
                    names = ", ".join(
                        f"[[ev_ret_cohort_{i}_name]]" for i in best
                    )
                    label = win.get("label")
                    if len(best) > 1:
                        parts.append(
                            f"{label}: равный retention — {names}." if ru else
                            f"{label}: tied retention — {names}."
                        )
                    else:
                        parts.append(
                            f"{label}: лучший retention — {names}." if ru else
                            f"{label}: highest retention — {names}."
                        )
                matched = (
                    matching_retention_tests(payload) if "ab" in executed_tools else {}
                )
                if matched:
                    parts.append(
                        "Значимость для сопоставимых окон проверена выше "
                        "(с поправкой Holm); остальные окна остаются описательными."
                        if ru else "Matching windows were tested above with Holm "
                        "correction; other windows remain descriptive."
                    )
                else:
                    parts.append(
                        "Сравнение описательное; значимость требует отдельного теста."
                        if ru else
                        "Descriptive comparison; statistical significance needs a test."
                    )
                if _choice_followup(question):
                    parts.append(recommendation(
                        payload, payload.get("retention_target", question), ru=ru,
                        valid=valid and "ab" in executed_tools,
                    ))

    elif payload.get("compare_retention_groups"):
        parts.append(
            "Нет подходящих retention-колонок для сравнения." if ru else
            "No suitable retention flag columns to compare groups."
        )

    if "anomalies" in executed_tools:
        anomalies = payload.get("anomalies") or []
        if anomalies:
            top_col = anomalies[0].get("column")
            if ru:
                parts.append(
                    f"**Аномалии**: обнаружены в **[[ev_anomaly_cols]]** колонках "
                    f"(больше всего в `{top_col}` — [[ev_anomaly_top_count]] IQR)."
                )
            else:
                parts.append(
                    f"**Anomalies**: detected in **[[ev_anomaly_cols]]** columns "
                    f"(top: `{top_col}` with [[ev_anomaly_top_count]] IQR outliers)."
                )
        elif ru:
            parts.append("**Аномалии**: выраженных выбросов не обнаружено.")
        else:
            parts.append("**Anomalies**: no notable outliers detected.")

    if "correlations" in executed_tools:
        corrs = payload.get("correlations") or []
        if corrs:
            top = corrs[0]
            pair = f"`{top.get('column_a')}` × `{top.get('column_b')}`"
            if ru:
                parts.append(
                    f"**Корреляции**: найдено **[[ev_corr_count]]** связей "
                    f"(сильнейшая: {pair}, r = [[ev_corr_top_r]])."
                )
            else:
                parts.append(
                    f"**Correlations**: **[[ev_corr_count]]** pairs found "
                    f"(strongest: {pair}, r = [[ev_corr_top_r]])."
                )

    if "group_agg" in executed_tools:
        result = (payload.get("workspace_results") or {}).get("group_agg") or {}
        if result:
            title = "Агрегация по группам" if ru else "Group aggregation"
            parts.append(
                f"**{title}**: {result['agg']}({result['metric']}) "
                f"by {result['group_by']}."
            )
            for i, _ in enumerate(result.get("groups", [])[:20]):
                parts.append(
                    f"**[[ev_group_{i}_name]]**: [[ev_group_{i}_value]] "
                    f"(n = [[ev_group_{i}_count]])."
                )

    if "segment_compare" in executed_tools:
        segments = (payload.get("workspace_results") or {}).get("segment_compare")
        if isinstance(segments, dict) and segments.get("segments"):
            title = "Сравнение групп" if ru else "Segment comparison"
            parts.append(
                f"**{title}**: {segments['metric_column']} "
                f"by {segments['segment_column']}."
            )
            label = "среднее" if ru else "mean"
            for i, _ in enumerate(segments["segments"][:20]):
                parts.append(
                    f"**[[ev_segment_{i}_name]]**: "
                    f"{label} [[ev_segment_{i}_mean]] "
                    f"(n = [[ev_segment_{i}_count]])."
                )

    if "sql_query" in executed_tools:
        sql_res = (payload.get("workspace_results") or {}).get("sql_query") or {}
        if sql_res:
            engine = str(sql_res.get("engine", "sql")).upper()
            row_count = sql_res.get("row_count", 0)
            if ru:
                parts.append(
                    f"**SQL ({engine})**: запрос выполнен, получено "
                    f"**{row_count}** строк."
                )
            else:
                parts.append(
                    f"**SQL ({engine})**: query returned **{row_count}** row(s)."
                )

    return "\n\n".join(parts)


_JOIN_HINTS: tuple[str, ...] = (
    "join",
    "объедини",
    "соедини",
    "свяжи",
    "merge",
    "across tables",
    "между таблиц",
)


def _auto_join_sql(
    warehouse_tables: dict[str, AnalyticsTable] | None,
) -> str | None:
    if not warehouse_tables or len(warehouse_tables) < 2:
        return None
    items = list(warehouse_tables.items())
    t1_name, t1 = items[0]
    t2_name, t2 = items[1]
    shared = [c for c in t1.columns if c in set(t2.columns)]
    if not shared:
        return None
    id_keys = [c for c in shared if c.lower() == "id" or c.lower().endswith("_id")]
    key = id_keys[0] if id_keys else shared[0]
    return (
        f'SELECT * FROM "{t1_name}" t1 '
        f'JOIN "{t2_name}" t2 ON t1."{key}" = t2."{key}" LIMIT 50'
    )


def _deterministic_plan(
    message: str,
    history_msgs: list[Any],
    warehouse_tables: dict[str, AnalyticsTable] | None = None,
) -> list[dict[str, Any]]:
    tool_names = select_chat_tools(message, history_msgs)
    calls: list[dict[str, Any]] = [{"tool": name, "params": {}} for name in tool_names]
    lower = message.lower()
    if any(hint in lower for hint in _JOIN_HINTS):
        join_sql = _auto_join_sql(warehouse_tables)
        if join_sql is not None:
            calls.append({"tool": "sql_query", "params": {"sql": join_sql}})
    return calls


def _planner_node(state: AgentState) -> dict[str, Any]:
    iteration = state.get("iteration", 0) + 1
    limits = state["limits"]
    history_msgs = normalize_history(state.get("history"))
    history_dicts = [{"role": m.role, "content": m.content} for m in history_msgs]
    warehouse_tables = state.get("warehouse_tables") or {}

    kind = _followup_kind(state["message"])
    if kind and _retention_group_question(state["message"], history_msgs) and (
        _prior_group_topic(history_msgs) is not None
    ):
        return {
            "iteration": iteration,
            "planned_raw": [
                {"tool": name, "params": {}} for name in ("retention", "ab")
            ],
            "plan_mode": "deterministic",
            "plan_error": None,
            "response_mode": "compact",
        }
    if kind in {"why", "choice"} and not history_msgs and not re.search(
        r"retention|group|variant|групп|вариант|удержан", state["message"], re.I
    ):
        return {
            "iteration": iteration,
            "planned_raw": [{"tool": "profile", "params": {}}],
            "plan_mode": "deterministic",
            "plan_error": None,
            "response_mode": "clarification",
        }

    elapsed = time.monotonic() - state.get("started_at", time.monotonic())
    if elapsed >= limits.timeout_s or iteration > limits.max_iterations:
        return {
            "iteration": iteration,
            "planned_raw": _deterministic_plan(
                state["message"], history_msgs, warehouse_tables
            ),
            "plan_mode": "deterministic_fallback",
            "plan_error": "Autonomy limit reached; used deterministic fallback plan.",
        }

    # A clear retention-by-group request needs no expensive LLM tool selection.
    # Preserve the planner for mixed or ambiguous analytical requests.
    group_context = _retention_group_question(state["message"], history_msgs)
    selected = set(select_chat_tools(state["message"], history_msgs))
    significance = _significance_followup(state["message"])
    if group_context and (
        selected <= {"profile", "retention"}
        or (significance and selected <= {"profile", "retention", "ab"})
        or (_choice_followup(state["message"])
            and selected <= {"profile", "retention", "ab"})
    ):
        planned = [{"tool": "retention", "params": {}}]
        if significance or _choice_followup(state["message"]):
            planned.append({"tool": "ab", "params": {}})
        return {
            "iteration": iteration,
            "planned_raw": planned,
            "plan_mode": "deterministic",
            "plan_error": None,
        }
    factory = state.get("llm_provider_factory")
    if state.get("use_llm") and factory is not None:
        provider = factory()
        if not isinstance(provider, DisabledProvider):
            planned, err = plan_with_llm(
                provider,
                message=state["message"],
                columns=list(state["table"].columns),
                history=history_dicts,
                tables={
                    name: list(tbl.columns) for name, tbl in warehouse_tables.items()
                }
                or None,
                prior_errors=state.get("param_errors") or None,
                timeout_s=min(limits.llm_timeout_s, limits.timeout_s - elapsed),
            )
            if planned is not None:
                return {
                    "iteration": iteration,
                    "planned_raw": planned,
                    "plan_mode": "llm_planner",
                    "plan_error": None,
                }
            # Provider/transport failures are not fixable by prompting again.
            if err and err.startswith("LLM planner error ("):
                return {
                    "iteration": iteration,
                    "planned_raw": _deterministic_plan(
                        state["message"], history_msgs, warehouse_tables
                    ),
                    "plan_mode": "deterministic_fallback",
                    "plan_error": _safe_text(err),
                    "llm_unavailable": True,
                }
            if state.get("retries", 0) < limits.max_plan_retries:
                return {
                    "iteration": iteration,
                    "planned_raw": [],
                    "plan_mode": "llm_planner_error",
                    "plan_error": err,
                    "param_errors": [err or "LLM planner returned invalid plan."],
                }
            return {
                "iteration": iteration,
                "planned_raw": _deterministic_plan(
                    state["message"], history_msgs, warehouse_tables
                ),
                "plan_mode": "deterministic_fallback",
                "plan_error": err,
            }

    return {
        "iteration": iteration,
        "planned_raw": _deterministic_plan(
            state["message"], history_msgs, warehouse_tables
        ),
        "plan_mode": (
            "deterministic_fallback"
            if state.get("plan_error")
            else "deterministic"
        ),
        "plan_error": state.get("plan_error"),
    }


def _param_validator_node(state: AgentState) -> dict[str, Any]:
    limits = state["limits"]
    raw_calls = state.get("planned_raw") or []
    validated: list[PlannedToolCall] = []
    errors: list[str] = list(state.get("param_errors") or []) if not raw_calls else []

    for item in raw_calls:
        if len(validated) >= limits.max_tool_calls:
            break
        if not isinstance(item, dict) or not isinstance(item.get("tool"), str):
            errors.append("Tool call entry must include string 'tool'.")
            continue
        call, err = validate_tool_call(item["tool"], item.get("params"))
        if err is not None:
            errors.append(err)
        elif call is not None:
            validated.append(call)

    if not raw_calls and not errors:
        errors.append("Planner produced no valid tool calls.")

    return {
        "validated_calls": validated,
        "param_errors": errors,
    }


def _after_param_validation(state: AgentState) -> str:
    limits = state["limits"]
    errors = state.get("param_errors") or []
    if (
        errors
        and not state.get("llm_unavailable")
        and state.get("retries", 0) < limits.max_plan_retries
        and state.get("iteration", 0) < limits.max_iterations
        and time.monotonic() - state["started_at"] < limits.timeout_s
    ):
        return "retry"
    return "execute"


def _retry_node(state: AgentState) -> dict[str, Any]:
    return {"retries": state.get("retries", 0) + 1}


def _tool_executor_node(state: AgentState) -> dict[str, Any]:
    limits = state["limits"]
    calls = state.get("validated_calls") or []
    plan_mode = state.get("plan_mode", "deterministic")
    if not calls:
        history_msgs = normalize_history(state.get("history"))
        fallback_names = select_chat_tools(state["message"], history_msgs)
        calls = [PlannedToolCall(tool=name, params={}) for name in fallback_names]
        plan_mode = "deterministic_fallback"
    if not any(c.tool == "profile" for c in calls):
        calls = [PlannedToolCall(tool="profile", params={}), *calls]

    history_msgs = normalize_history(state.get("history"))
    compare_retention = _retention_group_question(state["message"], history_msgs)
    retention_target = state["message"]
    if compare_retention and _followup_kind(retention_target):
        day_pattern = r"\b(?:d|day\s*|retention_?)(\d+)\b"
        if not re.search(day_pattern, retention_target, re.I):
            for previous in reversed(history_msgs):
                if (
                    previous.role == "user"
                    and (_retention_group_question(previous.content)
                         or _followup_kind(previous.content))
                ):
                    match = re.search(day_pattern, previous.content, re.I)
                    if match:
                        retention_target = f"D{match.group(1)}"
                        break
    if compare_retention and not any(c.tool == "retention" for c in calls):
        calls = [calls[0], PlannedToolCall(tool="retention", params={}), *calls[1:]]
    bounded = calls[: limits.max_tool_calls]
    table = state["table"]
    warehouse_tables = state.get("warehouse_tables") or {}
    ctx: dict[str, Any] = {
        "source_name": table.source_name,
        "question": state["message"],
        "warehouse_tables": warehouse_tables,
        "compare_retention_groups": compare_retention,
        "prefer_retention_cohort": bool(
            re.search(
                r"\bcohorts?\b|когорт",
                (state["message"] + " " +
                 (_prior_group_topic(history_msgs) or "")).lower()
                if compare_retention else state["message"].lower(),
            )
        ),
    }
    memory = state.get("memory")
    pending: list[tuple[str, dict[str, Any]]] = []
    cached_tools: list[str] = []
    cache_fields = {
        "profile": ("rows", "columns", "duplicate_rows", "numeric_columns",
                    "categorical_columns", "binary_columns", "quality_findings"),
        "retention": ("retention_report", "retention_group_column",
                      "retention_flag_columns"),
        "ab": ("ab_report", "ab_excluded_columns"),
    }
    records: list[ToolExecutionRecord] = []
    executed_names: list[str] = []

    started_at = state.get("started_at", time.monotonic())
    for call in bounded:
        if time.monotonic() - started_at >= limits.timeout_s:
            records.append(
                ToolExecutionRecord(
                    tool=call.tool,
                    status="timeout",
                    summary=(
                        f"Skipped '{call.tool}': exceeded timeout_s="
                        f"{limits.timeout_s:.1f}s."
                    ),
                )
            )
            continue
        handler = TOOL_HANDLERS.get(call.tool)
        if handler is None:
            continue
        try:
            key = None
            if memory and call.tool in cache_fields and (
                call.tool != "ab" or compare_retention
            ):
                context = [] if call.tool == "profile" else [
                    compare_retention, ctx["prefer_retention_cohort"],
                ]
                key = memory.key(call.tool, call.params, context)
            cached = memory.cache.get(key) if memory and key else None
            if cached is not None:
                ctx.update(cached["fields"])
                summary = cached["summary"]
                cached_tools.append(call.tool)
            else:
                summary = handler(table, call.params, ctx)
                if key and (call.tool == "profile" or ctx.get(f"{call.tool}_report")):
                    pending.append((key, {
                        "fields": {
                            k: ctx[k] for k in cache_fields[call.tool] if k in ctx
                        },
                        "summary": summary,
                    }))
        except Exception:
            # A tool failure must not terminate an otherwise useful SSE response.
            # Log the traceback server-side; do not expose local paths or raw data.
            logger.exception("Agent tool failed: %s", call.tool)
            records.append(ToolExecutionRecord(
                tool=call.tool,
                status="error",
                summary="Tool execution failed; see server logs.",
            ))
            continue
        executed_names.append(call.tool)
        records.append(
            ToolExecutionRecord(tool=call.tool, status="ok", summary=summary)
        )

    payload: dict[str, Any] = {
        "source_name": table.source_name,
        "rows": ctx.get("rows", len(table.rows)),
        "columns": ctx.get("columns", len(table.columns)),
        "duplicate_rows": ctx.get("duplicate_rows"),
        "numeric_columns": list(ctx.get("numeric_columns", ())),
        "categorical_columns": list(ctx.get("categorical_columns", ())),
        "binary_columns": list(ctx.get("binary_columns", ())),
        "quality_findings": ctx.get("quality_findings", []),
        "anomalies": ctx.get("anomalies", []),
        "correlations": ctx.get("correlations", []),
        "selected_tests": [],
        "ab_report": ctx.get("ab_report"),
        "retention_report": ctx.get("retention_report"),
        "compare_retention_groups": compare_retention,
        "retention_group_column": ctx.get("retention_group_column"),
        "retention_flag_columns": ctx.get("retention_flag_columns", {}),
        "retention_target": retention_target,
        "ab_excluded_columns": ctx.get("ab_excluded_columns", []),
        "workspace_results": ctx.get("workspace_results", {}),
        "execution_notes": [r.summary for r in records],
    }

    store = EvidenceStore()
    populate_evidence_from_payload(store, payload, executed_names)
    charts: list[dict[str, Any]] = ctx.get("charts") or []

    return {
        "payload": payload,
        "cache_pending": pending,
        "cached_tools": cached_tools,
        "plan_mode": plan_mode,
        "executed_tools": executed_names,
        "tool_records": records,
        "charts": charts,
        "evidence_store": store,
        "tool_calls_used": state.get("tool_calls_used", 0) + len(records),
    }


def _result_validator_node(state: AgentState) -> dict[str, Any]:
    store = state.get("evidence_store") or EvidenceStore()
    checks, is_valid = validate_agent_results(
        state.get("payload") or {},
        state.get("executed_tools") or [],
        store,
    )
    for record in state.get("tool_records") or []:
        if record.status != "ok":
            checks.append(ValidationCheck(
                name="tool_execution",
                status="error",
                message=f"{record.tool}: {record.summary}",
            ))
            is_valid = False
    memory = state.get("memory")
    if is_valid and memory:
        for key, value in state.get("cache_pending", []):
            memory.cache.put(key, value, owner=memory.conversation_id)
    return {
        "validation_checks": checks,
        "validation_ok": is_valid,
    }


def _synthesizer_node(state: AgentState) -> dict[str, Any]:
    store = state.get("evidence_store") or EvidenceStore()
    payload = state.get("payload") or {}
    executed_tools = state.get("executed_tools") or []

    template_text = _build_evidence_reply(
        state["message"], executed_tools, payload,
        valid=bool(state.get("validation_ok")),
    )
    failed_tools = [
        record.tool for record in state.get("tool_records") or []
        if record.status != "ok"
    ]
    if failed_tools:
        failed = ", ".join(failed_tools)
        warning = (
            f"Не все расчёты завершены: {failed}. Результат неполный."
            if _is_cyrillic(state["message"]) else
            f"Some tools failed: {failed}. Results are incomplete."
        )
        template_text = f"{warning}\n\n{template_text}"
    resolved_text, grounding_check = validate_synthesized_text(template_text, store)

    used_fallback = True
    fallback_reason: str | None = state.get("plan_error") or (
        "Deterministic tool-grounded agent response."
    )
    provider_name = "deterministic"
    model_name = "aae-agent-v1"
    final_text = resolved_text

    factory = state.get("llm_provider_factory")
    limits = state["limits"]
    remaining = limits.timeout_s - (time.monotonic() - state["started_at"])
    # A cohort winner is a deterministic comparison, not an LLM task.
    # Numeric membership alone cannot verify the direction of a comparison.
    group_comparison = bool(payload.get("compare_retention_groups"))
    grounded_experiment = "ab" in executed_tools
    if grounded_experiment and not group_comparison and not state.get("plan_error"):
        fallback_reason = "Experiment interpretation calculated from tool evidence."
    if group_comparison and not state.get("plan_error"):
        fallback_reason = "Group comparison calculated directly from tool evidence."
    if (
        state.get("use_llm") and remaining <= 0 and not group_comparison
        and not state.get("plan_error")
    ):
        fallback_reason = "Agent time budget exhausted before interpretation."
    if (
        state.get("use_llm")
        and factory is not None
        and not state.get("llm_unavailable")
        and remaining > 0
        and not group_comparison
        and not grounded_experiment
        and state.get("response_mode") != "clarification"
        and state.get("validation_ok")
        and not failed_tools
    ):
        provider = factory()
        if not isinstance(provider, DisabledProvider):
            gateway = LLMGateway(provider)
            call_timeout = min(limits.llm_timeout_s, remaining)
            summary_result = gateway.generate_autonomous_summary(
                {**payload, "question": state["message"]},
                timeout_s=call_timeout,
            )
            if not summary_result.used_fallback:
                ai_text, ai_ref_check = validate_synthesized_text(
                    summary_result.summary, store
                )
                ai_bad_nums, ai_num_check = verify_numeric_claims(ai_text, store)
                language_mismatch = (
                    _is_cyrillic(state["message"])
                    and not _is_cyrillic(ai_text)
                )
                if (
                    ai_ref_check.status == "ok"
                    and not ai_bad_nums
                    and not language_mismatch
                ):
                    final_text = f"{resolved_text}\n\n**AI Interpretation:**\n{ai_text}"
                    used_fallback = False
                    fallback_reason = None
                else:
                    reasons: list[str] = []
                    if ai_bad_nums:
                        reasons.append(f"unverified numbers: {', '.join(ai_bad_nums)}")
                    if ai_ref_check.status != "ok":
                        reasons.append(ai_ref_check.message)
                    if language_mismatch:
                        reasons.append("response language mismatch")
                    fallback_reason = (
                        "Replaced AI interpretation with verified deterministic "
                        f"fallback ({'; '.join(reasons)})."
                    )
                    # Keep ai_num_check warning visible for transparency while
                    # ensuring final_text contains only verified numbers.
                    checks = [
                        *(state.get("validation_checks") or []),
                        grounding_check,
                        ai_num_check,
                    ]
                    return {
                        "reply": resolved_text,
                        "validation_checks": checks,
                        "used_fallback": True,
                        "fallback_reason": fallback_reason,
                        "provider": summary_result.usage.provider,
                        "model": summary_result.usage.model,
                    }
            else:
                fallback_reason = _safe_text(
                    summary_result.fallback_reason or "Provider failed."
                )
            provider_name = summary_result.usage.provider
            model_name = summary_result.usage.model

    full_reply = final_text
    mode = state.get("response_mode", "full")
    if mode == "compact":
        short = _compact_reply(
            state["message"], payload, valid=bool(state.get("validation_ok")),
        )
        final_text, grounding_check = validate_synthesized_text(short, store)
    elif mode == "clarification":
        final_text = (
            "Уточните, какие группы и какую метрику нужно сравнить."
            if _is_cyrillic(state["message"]) else
            "Which groups and metric would you like to compare?"
        )

    # Verify numeric claims across the final response.
    _, numeric_check = verify_numeric_claims(final_text, store)
    checks = [*(state.get("validation_checks") or []), grounding_check, numeric_check]

    return {
        "reply": final_text,
        "full_reply": full_reply if mode == "compact" else "",
        "response_mode": mode,
        "validation_checks": checks,
        "used_fallback": used_fallback,
        "fallback_reason": fallback_reason,
        "provider": provider_name,
        "model": model_name,
    }


def build_agent_graph() -> Any:
    """Compile the bounded LangGraph agent workflow."""
    builder = StateGraph(AgentState)
    builder.add_node("planner", _planner_node)
    builder.add_node("param_validator", _param_validator_node)
    builder.add_node("retry", _retry_node)
    builder.add_node("tool_executor", _tool_executor_node)
    builder.add_node("result_validator", _result_validator_node)
    builder.add_node("synthesizer", _synthesizer_node)

    builder.add_edge(START, "planner")
    builder.add_edge("planner", "param_validator")
    builder.add_conditional_edges(
        "param_validator",
        _after_param_validation,
        {"retry": "retry", "execute": "tool_executor"},
    )
    builder.add_edge("retry", "planner")
    builder.add_edge("tool_executor", "result_validator")
    builder.add_edge("result_validator", "synthesizer")
    builder.add_edge("synthesizer", END)
    return builder.compile()


_AGENT_GRAPH = build_agent_graph()


def _build_initial_state(
    table: AnalyticsTable,
    message: str,
    *,
    history: Sequence[dict[str, str]] | None = None,
    limits: AgentLimits | None = None,
    use_llm: bool = False,
    llm_provider_factory: Callable[[], LLMProvider] | None = None,
    extra_tables: dict[str, AnalyticsTable] | None = None,
    memory: MemoryScope | None = None,
) -> AgentState:
    cfg = limits or AgentLimits()
    clean_message = _safe_text(message.strip()[:1000])
    if not clean_message:
        raise ValueError("message must be non-empty.")

    trimmed_history = list(history or [])[-cfg.max_history :] if cfg.max_history else []
    warehouse_tables: dict[str, AnalyticsTable] = {}
    if extra_tables:
        warehouse_tables.update(extra_tables)
    else:
        warehouse_tables["dataset"] = table
    return {
        "message": clean_message,
        "memory": memory,
        "history": trimmed_history,
        "table": table,
        "warehouse_tables": warehouse_tables,
        "limits": cfg,
        "started_at": time.monotonic(),
        "iteration": 0,
        "retries": 0,
        "tool_calls_used": 0,
        "param_errors": [],
        "use_llm": use_llm,
        "llm_provider_factory": llm_provider_factory,
    }


def run_agent_turn(
    table: AnalyticsTable,
    message: str,
    *,
    history: Sequence[dict[str, str]] | None = None,
    limits: AgentLimits | None = None,
    use_llm: bool = False,
    llm_provider_factory: Callable[[], LLMProvider] | None = None,
    extra_tables: dict[str, AnalyticsTable] | None = None,
    memory: MemoryScope | None = None,
) -> dict[str, Any]:
    """Execute one bounded agentic turn with Evidence References and validation."""
    initial = _build_initial_state(
        table,
        message,
        history=history,
        limits=limits,
        use_llm=use_llm,
        llm_provider_factory=llm_provider_factory,
        extra_tables=extra_tables,
        memory=memory,
    )
    final = _AGENT_GRAPH.invoke(initial)
    store: EvidenceStore = final.get("evidence_store") or EvidenceStore()
    payload: dict[str, Any] = final.get("payload") or {}
    records: list[ToolExecutionRecord] = final.get("tool_records") or []
    checks: list[ValidationCheck] = final.get("validation_checks") or []

    return {
        "reply": final.get("reply", ""),
        "full_reply": final.get("full_reply", ""),
        "response_mode": final.get("response_mode", "full"),
        "cached_tools": final.get("cached_tools", []),
        "source_name": table.source_name,
        "rows": payload.get("rows", 0),
        "columns": payload.get("columns", 0),
        "plan_mode": final.get("plan_mode", "deterministic"),
        "elapsed_ms": round((time.monotonic() - initial["started_at"]) * 1000),
        "iterations": final.get("iteration", 1),
        "retries": final.get("retries", 0),
        "tool_calls_used": final.get("tool_calls_used", len(records)),
        "tools": [r.to_dict() for r in records],
        "validation": [c.to_dict() for c in checks],
        "validation_ok": bool(final.get("validation_ok", True)),
        "evidence": store.to_list(),
        "charts": final.get("charts") or [],
        "workspace_results": payload.get("workspace_results") or {},
        "used_fallback": bool(final.get("used_fallback", True)),
        "fallback_reason": final.get("fallback_reason"),
        "provider": final.get("provider", "deterministic"),
        "model": final.get("model", "aae-agent-v1"),
    }


def _sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _stream_agent_live(
    table: AnalyticsTable,
    message: str,
    *,
    history: Sequence[dict[str, str]] | None = None,
    limits: AgentLimits | None = None,
    use_llm: bool = False,
    llm_provider_factory: Callable[[], LLMProvider] | None = None,
    extra_tables: dict[str, AnalyticsTable] | None = None,
    memory: MemoryScope | None = None,
    fallback_reason: str | None = None,
) -> Iterator[str]:
    """Stream SSE events directly as each LangGraph node finishes."""
    initial = _build_initial_state(
        table,
        message,
        history=history,
        limits=limits,
        use_llm=use_llm,
        llm_provider_factory=llm_provider_factory,
        extra_tables=extra_tables,
        memory=memory,
    )
    if fallback_reason:
        initial["plan_error"] = fallback_reason
    rows = len(table.rows)
    cols = len(table.columns)
    validation_ok = True
    retries = 0
    tool_calls_used = 0
    used_fallback = True
    fallback_reason: str | None = None
    provider = "deterministic"
    model = "aae-agent-v1"
    emitted_checks = 0
    started_at = initial["started_at"]
    phase_started = started_at

    def phase(name: str) -> str:
        nonlocal phase_started
        now = time.monotonic()
        event = _sse("phase", {
            "stage": name,
            "elapsed_ms": round((now - started_at) * 1000),
            "previous_stage_ms": round((now - phase_started) * 1000),
        })
        phase_started = now
        return event

    p: dict[str, Any] = {}
    syn: dict[str, Any] = {}
    cached_tools: list[str] = []
    yield phase("planning")
    for update in _AGENT_GRAPH.stream(initial, stream_mode="updates"):
        if "planner" in update:
            p = update["planner"]
            yield _sse(
                "plan",
                {
                    "mode": p.get("plan_mode"),
                    "iterations": p.get("iteration", 1),
                    "retries": retries,
                    "tool_calls_used": tool_calls_used,
                },
            )
        if "param_validator" in update:
            if not update["param_validator"].get("param_errors") or (
                retries >= initial["limits"].max_plan_retries
                or p.get("llm_unavailable")
                or p.get("iteration", 0) >= initial["limits"].max_iterations
                or time.monotonic() - started_at >= initial["limits"].timeout_s
            ):
                yield phase("executing_tools")
        if "retry" in update:
            retries = update["retry"].get("retries", retries)
            yield phase("planning")
        if "tool_executor" in update:
            ex = update["tool_executor"]
            cached_tools = ex.get("cached_tools", [])
            payload = ex.get("payload") or {}
            rows = payload.get("rows", rows)
            cols = payload.get("columns", cols)
            tool_calls_used = ex.get("tool_calls_used", tool_calls_used)
            for rec in ex.get("tool_records") or []:
                yield _sse("tool", rec.to_dict())
            for chart in ex.get("charts") or []:
                yield _sse("chart", chart)
            store: EvidenceStore | None = ex.get("evidence_store")
            if store is not None and store.all():
                yield _sse("evidence", {"items": store.to_list()})
            yield phase("validating")
        if "result_validator" in update:
            rv = update["result_validator"]
            validation_ok = bool(rv.get("validation_ok", True))
            checks = rv.get("validation_checks") or []
            for check in checks:
                yield _sse("validation", check.to_dict())
            emitted_checks = len(checks)
            yield phase("interpreting")
        if "synthesizer" in update:
            syn = update["synthesizer"]
            used_fallback = bool(syn.get("used_fallback", True))
            fallback_reason = syn.get("fallback_reason")
            provider = syn.get("provider", provider)
            model = syn.get("model", model)
            all_checks = syn.get("validation_checks") or []
            for check in all_checks[emitted_checks:]:
                yield _sse("validation", check.to_dict())
            yield phase("responding")
            text = str(syn.get("reply", ""))
            words = text.split(" ")
            chunk_size = 6
            for i in range(0, len(words), chunk_size):
                piece = " ".join(words[i : i + chunk_size])
                if i + chunk_size < len(words):
                    piece += " "
                yield _sse("token", {"text": piece})

    yield _sse(
        "done",
        {
            "source_name": table.source_name,
            "response_mode": syn.get("response_mode", "full"),
            "full_reply": syn.get("full_reply", ""),
            "cached_tools": cached_tools,
            "rows": rows,
            "columns": cols,
            "validation_ok": validation_ok,
            **({"verified": False} if initial.get("plan_error") else {}),
            "used_fallback": used_fallback,
            "fallback_reason": fallback_reason,
            "provider": provider,
            "model": model,
            "elapsed_ms": round((time.monotonic() - started_at) * 1000),
        },
    )


def stream_agent_live(
    table: AnalyticsTable,
    message: str,
    *,
    history: Sequence[dict[str, str]] | None = None,
    limits: AgentLimits | None = None,
    use_llm: bool = False,
    llm_provider_factory: Callable[[], LLMProvider] | None = None,
    extra_tables: dict[str, AnalyticsTable] | None = None,
    memory: MemoryScope | None = None,
    fallback_reason: str | None = None,
) -> Iterator[str]:
    """Report unexpected stream failures without leaking exception details."""
    try:
        yield from _stream_agent_live(
            table, message, history=history, limits=limits, use_llm=use_llm,
            llm_provider_factory=llm_provider_factory, extra_tables=extra_tables,
            memory=memory, fallback_reason=fallback_reason,
        )
    except Exception:
        logger.exception("Agent stream failed")
        yield _sse("error", {
            "code": "agent_stream_failed",
            "message": "Agent analysis failed. Retry or check server logs.",
        })


def stream_agent_events(result: dict[str, Any]) -> Iterator[str]:
    """Stream structured SSE events from an already-completed agent result."""
    yield _sse(
        "plan",
        {
            "mode": result.get("plan_mode"),
            "iterations": result.get("iterations"),
            "retries": result.get("retries"),
            "tool_calls_used": result.get("tool_calls_used"),
        },
    )
    for tool in result.get("tools") or []:
        yield _sse("tool", tool)
    for check in result.get("validation") or []:
        yield _sse("validation", check)
    for chart in result.get("charts") or []:
        yield _sse("chart", chart)
    if result.get("evidence"):
        yield _sse("evidence", {"items": result["evidence"]})

    text = str(result.get("reply", ""))
    words = text.split(" ")
    chunk_size = 6
    for i in range(0, len(words), chunk_size):
        piece = " ".join(words[i : i + chunk_size])
        if i + chunk_size < len(words):
            piece += " "
        yield _sse("token", {"text": piece})

    yield _sse(
        "done",
        {
            "source_name": result.get("source_name"),
            "response_mode": result.get("response_mode", "full"),
            "full_reply": result.get("full_reply", ""),
            "cached_tools": result.get("cached_tools", []),
            "rows": result.get("rows"),
            "columns": result.get("columns"),
            "validation_ok": result.get("validation_ok"),
            "used_fallback": result.get("used_fallback"),
            "fallback_reason": result.get("fallback_reason"),
            "provider": result.get("provider"),
            "model": result.get("model"),
        },
    )
