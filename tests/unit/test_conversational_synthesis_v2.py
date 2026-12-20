"""Multi-domain regression tests for conversational synthesis v2.0 (PR #42)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from aae.agent.evidence import (
    EvidenceStore,
    normalize_evidence_refs,
    populate_evidence_from_payload,
    resolve_evidence_refs,
)
from aae.agent.models import ToolExecutionRecord
from aae.agent.research_runner import ResearchLoopResult
from aae.agent.synthesis import (
    build_compact_analytical_context,
    classify_sentence,
    detect_language,
    has_language_mismatch,
    resolve_response_language,
    synthesize_research_answer,
)
from aae.llm.models import LLMRequest, LLMResponse


class _RecordingProvider:
    provider_name = "ollama"
    model = "qwen2.5:7b"
    is_external = False

    def __init__(self, text: str) -> None:
        self.text = text
        self.calls = 0
        self.last_request: LLMRequest | None = None

    def generate(self, request: LLMRequest) -> LLMResponse:
        self.calls += 1
        self.last_request = request
        return LLMResponse(text=self.text)

    def generate_stream(
        self,
        request: LLMRequest,
        *,
        on_token: Callable[[str], None] | None = None,
        cancel_event: Any = None,
    ) -> LLMResponse:
        self.calls += 1
        self.last_request = request
        if on_token is not None:
            on_token(self.text)
        return LLMResponse(text=self.text)


def _make_domain_case(
    domain: str,
) -> tuple[ResearchLoopResult, EvidenceStore, dict[str, Any]]:
    if domain == "product":
        payload: dict[str, Any] = {
            "source_name": "product_events.csv",
            "rows": 200,
            "columns": 5,
            "duplicate_rows": 2,
            "numeric_columns": ["sessions"],
            "categorical_columns": ["cohort"],
            "binary_columns": ["retained_d1", "retained_d7"],
            "quality_findings": [
                {
                    "column": "sessions",
                    "code": "missing_values",
                    "severity": "medium",
                    "message": "5% missing values in sessions.",
                    "metric_value": 0.05,
                }
            ],
            "anomalies": [
                {
                    "column": "sessions",
                    "iqr_outlier_count": 3,
                    "zscore_outlier_count": 2,
                    "mean": 12.4,
                    "std": 8.1,
                    "severity": "medium",
                }
            ],
            "correlations": [
                {
                    "column_a": "sessions",
                    "column_b": "retained_d7",
                    "pearson_r": 0.62,
                    "strength": "moderate",
                }
            ],
            "ab_report": {
                "control_group": "control",
                "treatment_group": "treatment",
                "alpha": 0.05,
                "srm": {"status": "ok", "p_value": 0.48},
                "proportion_tests": [
                    {
                        "metric": "retained_d1",
                        "control_rate": 0.40,
                        "treatment_rate": 0.42,
                        "absolute_diff": 0.02,
                        "adjusted_p_value": 0.25,
                        "significant": False,
                    }
                ],
                "continuous_tests": [],
            },
            "retention_report": {
                "total_users": 200,
                "overall_windows": [
                    {
                        "label": "D1",
                        "cohort_size": 200,
                        "retained_count": 82,
                        "rate": 0.41,
                    }
                ],
                "cohorts": [
                    {
                        "cohort_key": "control",
                        "cohort_size": 100,
                        "is_empty": False,
                        "windows": [
                            {
                                "label": "D1",
                                "cohort_size": 100,
                                "retained_count": 40,
                                "rate": 0.40,
                            }
                        ],
                    },
                    {
                        "cohort_key": "treatment",
                        "cohort_size": 100,
                        "is_empty": False,
                        "windows": [
                            {
                                "label": "D1",
                                "cohort_size": 100,
                                "retained_count": 42,
                                "rate": 0.42,
                            }
                        ],
                    },
                ],
            },
            "workspace_results": {},
        }
        tools = ["profile", "anomalies", "correlations", "ab", "retention"]
    elif domain == "ecommerce":
        payload = {
            "source_name": "orders.csv",
            "rows": 500,
            "columns": 4,
            "duplicate_rows": 0,
            "numeric_columns": ["revenue"],
            "categorical_columns": ["category"],
            "binary_columns": [],
            "workspace_results": {
                "group_agg": {
                    "group_by": "category",
                    "metric": "revenue",
                    "agg": "sum",
                    "groups": [
                        {"group": "electronics", "value": 12500.0, "count": 100},
                        {"group": "apparel", "value": 6400.0, "count": 150},
                    ],
                }
            },
        }
        tools = ["profile", "group_agg"]
    elif domain == "sales":
        payload = {
            "source_name": "deals.csv",
            "rows": 120,
            "columns": 4,
            "duplicate_rows": 1,
            "numeric_columns": ["deal_value"],
            "categorical_columns": ["region"],
            "binary_columns": ["closed_won"],
            "workspace_results": {
                "group_agg": {
                    "group_by": "region",
                    "metric": "deal_value",
                    "agg": "mean",
                    "groups": [
                        {"group": "EMEA", "value": 4200.0, "count": 60},
                        {"group": "APAC", "value": 3100.0, "count": 60},
                    ],
                }
            },
        }
        tools = ["profile", "group_agg"]
    else:  # marketing
        payload = {
            "source_name": "campaigns.csv",
            "rows": 300,
            "columns": 4,
            "duplicate_rows": 0,
            "numeric_columns": ["spend", "conversions"],
            "categorical_columns": ["channel"],
            "binary_columns": [],
            "workspace_results": {
                "group_agg": {
                    "group_by": "channel",
                    "metric": "conversions",
                    "agg": "sum",
                    "groups": [
                        {"group": "search", "value": 90.0, "count": 100},
                        {"group": "social", "value": 45.0, "count": 100},
                    ],
                }
            },
        }
        tools = ["profile", "group_agg"]

    store = EvidenceStore()
    populate_evidence_from_payload(store, payload, tools)
    res = ResearchLoopResult(
        plan_mode="fast_deterministic",
        iterations=1,
        executed_tools=tools,
        tool_records=[
            ToolExecutionRecord(tool=t, status="ok", summary=f"{t} completed.")
            for t in tools
        ],
        observations=[],
        ctx=payload,
    )
    return res, store, payload


def test_open_ended_question_receives_compact_universal_context() -> None:
    res, store, payload = _make_domain_case("product")
    ctx = build_compact_analytical_context(payload, res, store)
    assert ctx["row_count"] == 200
    assert ctx["columns"]["numeric"] == ["sessions"]
    assert ctx["missing_and_quality"][0]["column"] == "sessions"
    assert ctx["anomalies"][0]["iqr_outliers"] == 3
    assert ctx["correlations"][0]["pearson_r"] == 0.62
    assert any(g["type"] == "retention_cohorts" for g in ctx["groupings"])

    provider = _RecordingProvider(
        "В датасете [[ev_rows]] строк. "
        "Гипотеза: выбросы по сессиям могут объяснять разброс D7 retention. "
        "Рекомендую сегментировать пользователей по активности перед следующим тестом."
    )
    synth = synthesize_research_answer(
        provider,
        question="Что интересного ты заметил в этом датасете?",
        result=res,
        store=store,
        payload=payload,
        max_repair_attempts=0,
    )
    assert provider.calls == 1
    assert provider.last_request is not None
    assert "analytical_context" in provider.last_request.payload
    assert provider.last_request.payload["response_language"] == "Russian"
    assert synth.verified is True
    assert synth.response_language == "ru"
    assert synth.has_hypotheses is True
    assert synth.has_recommendations is True
    assert "200" in synth.text
    assert "Гипотеза:" in synth.text


def test_hypotheses_and_recommendations_preserved_without_fake_fact_flag() -> None:
    assert classify_sentence("Dataset has 500 rows.") == "factual_claim"
    assert (
        classify_sentence(
            "Гипотеза: более высокий чек в electronics может быть связан с сезонностью."
        )
        == "hypothesis"
    )
    assert (
        classify_sentence("Рекомендую сегментировать заказы по каналу привлечения.")
        == "recommendation"
    )

    res, store, payload = _make_domain_case("ecommerce")
    provider = _RecordingProvider(
        "В датасете [[ev_rows]] заказов. "
        "Гипотеза: разница между категориями может быть связана с сезонностью спроса. "
        "Рекомендую проверить средний чек по месяцам."
    )
    synth = synthesize_research_answer(
        provider,
        question="Какие гипотезы ты бы предложил проверить?",
        result=res,
        store=store,
        payload=payload,
        max_repair_attempts=0,
    )
    assert synth.verified is True
    assert synth.has_hypotheses is True
    assert synth.has_recommendations is True
    assert "500" in synth.text


def test_followup_question_uses_history_across_sales_domain() -> None:
    res, store, payload = _make_domain_case("sales")
    provider = _RecordingProvider(
        "Based on the [[ev_rows]] deals, consider segmenting EMEA vs APAC by quarter."
    )
    history = [
        {"role": "user", "content": "Show average deal value by region."},
        {"role": "assistant", "content": "EMEA leads on average deal value."},
    ]
    synth = synthesize_research_answer(
        provider,
        question="What follow-up analysis should I run next?",
        result=res,
        store=store,
        payload=payload,
        history=history,
        max_repair_attempts=0,
    )
    assert provider.last_request is not None
    assert len(provider.last_request.payload["history"]) == 2
    assert synth.verified is True
    assert synth.has_recommendations is True


def test_safe_evidence_ref_normalization_and_unknown_rejection() -> None:
    _res, store, _payload = _make_domain_case("marketing")
    assert normalize_evidence_refs("Total [ev_rows] rows.", store) == (
        "Total [[ev_rows]] rows."
    )
    assert normalize_evidence_refs("Total [[ ev_rows ]] rows.", store) == (
        "Total [[ev_rows]] rows."
    )
    assert normalize_evidence_refs("Total `ev_rows` rows.", store) == (
        "Total [[ev_rows]] rows."
    )
    # Nonexistent ID MUST stay untouched and be flagged strictly.
    bad = normalize_evidence_refs("Fake [ev_fake_metric] rows.", store)
    assert bad == "Fake [ev_fake_metric] rows."
    resolved, unresolved = resolve_evidence_refs("Fake [[ev_fake_metric]].", store)
    assert "ev_fake_metric" in unresolved
    assert "[unverified:ev_fake_metric]" in resolved


def test_unsupported_number_diagnostic_and_partial_preservation() -> None:
    res, store, payload = _make_domain_case("marketing")
    provider = _RecordingProvider(
        "Dataset has [[ev_rows]] rows. "
        "Conversions surged by 888.8% overnight. "
        "Hypothesis: search traffic could be more intent-driven."
    )
    synth = synthesize_research_answer(
        provider,
        question="Analyze campaigns.",
        result=res,
        store=store,
        payload=payload,
        max_repair_attempts=0,
    )
    assert synth.verified is False
    assert synth.fallback_reason == "unsupported_number"
    assert synth.partial_preserved is True
    assert "300" in synth.text
    assert "Hypothesis:" in synth.text
    assert "888.8%" not in synth.text
    assert synth.diagnostics[0]["reason"] == "unsupported_number"
    assert synth.diagnostics[0]["category"] == "factual_claim"


def test_context_mismatch_swapped_groups_diagnostic() -> None:
    res, store, payload = _make_domain_case("product")
    provider = _RecordingProvider(
        "Cohort control had D1 retention of 42.00%."
    )
    synth = synthesize_research_answer(
        provider,
        question="Compare control and treatment D1 retention.",
        result=res,
        store=store,
        payload=payload,
        max_repair_attempts=0,
    )
    assert synth.verified is False
    assert synth.fallback_reason == "context_mismatch"
    assert synth.diagnostics[0]["reason"] == "context_mismatch"
    assert synth.diagnostics[0]["expected"] == "group=treatment"


def test_unknown_evidence_reference_diagnostic() -> None:
    res, store, payload = _make_domain_case("ecommerce")
    provider = _RecordingProvider(
        "Dataset has [[ev_rows]] rows. Profit margin was [[ev_nonexistent_margin]]."
    )
    synth = synthesize_research_answer(
        provider,
        question="Summarize orders.",
        result=res,
        store=store,
        payload=payload,
        max_repair_attempts=0,
    )
    assert synth.verified is False
    assert synth.fallback_reason == "unknown_evidence_reference"
    assert synth.partial_preserved is True
    assert "500" in synth.text
    assert synth.diagnostics[0]["reason"] == "unknown_evidence_reference"


def test_invalid_statistical_conclusion_diagnostic() -> None:
    res, store, payload = _make_domain_case("product")
    provider = _RecordingProvider(
        "Dataset has [[ev_rows]] rows. "
        "The A/B test showed a statistically significant difference."
    )
    synth = synthesize_research_answer(
        provider,
        question="Is the difference significant?",
        result=res,
        store=store,
        payload=payload,
        max_repair_attempts=0,
    )
    assert synth.verified is False
    assert synth.fallback_reason == "invalid_statistical_conclusion"
    assert synth.partial_preserved is True
    assert "200" in synth.text
    assert synth.diagnostics[0]["reason"] == "invalid_statistical_conclusion"
    assert synth.diagnostics[0]["expected"] is not None


def test_statistical_claim_disguised_as_hypothesis_is_rejected() -> None:
    res, store, payload = _make_domain_case("product")
    provider = _RecordingProvider(
        "Dataset has [[ev_rows]] rows. "
        "Hypothesis: the A/B test showed a statistically significant difference."
    )
    synth = synthesize_research_answer(
        provider,
        question="What hypotheses should we test?",
        result=res,
        store=store,
        payload=payload,
        max_repair_attempts=0,
    )
    assert synth.verified is False
    assert synth.fallback_reason == "invalid_statistical_conclusion"
    assert synth.partial_preserved is True
    assert "200" in synth.text
    assert any(
        d["reason"] == "invalid_statistical_conclusion"
        and d["category"] == "hypothesis"
        for d in synth.diagnostics
    )


def test_language_consistency_guard_ru_uk_en_and_zh() -> None:
    assert detect_language("Какие гипотезы проверить?") == "ru"
    assert detect_language("Які гіпотези варто перевірити?") == "uk"
    assert detect_language("What hypotheses should we test?") == "en"
    assert detect_language("这个数据集有什么有趣的发现？") == "zh"

    # Follow-up without clear letters falls back to last substantive user query
    assert (
        resolve_response_language(
            "123?",
            history=[{"role": "user", "content": "Що цікавого є в цьому датасеті?"}],
        )
        == "uk"
    )

    # Unexpected switches are flagged; Chinese is allowed for Chinese users
    assert has_language_mismatch("分析结果如下：数据共200行。", "ru") is True
    assert has_language_mismatch("分析结果如下：数据共200行。", "uk") is True
    assert has_language_mismatch("分析结果如下：数据共200行。", "en") is True
    assert has_language_mismatch("分析结果如下：数据共200行。", "zh") is False
    assert (
        has_language_mismatch(
            "В датасете есть интересные выбросы и зависимости.", "uk"
        )
        is True
    )
    assert (
        has_language_mismatch(
            "У датасеті є цікаві викиди та залежності.", "ru"
        )
        is True
    )


def test_language_mismatch_triggers_localized_fallback_and_passes_labels() -> None:
    res, store, payload = _make_domain_case("product")

    # Russian user, model unexpectedly switches to Chinese -> language_mismatch
    bad_provider = _RecordingProvider("数据集包含 [[ev_rows]] 行，假设存在异常值。")
    synth_ru = synthesize_research_answer(
        bad_provider,
        question="Что интересного ты заметил в этом датасете?",
        result=res,
        store=store,
        payload=payload,
        max_repair_attempts=0,
    )
    assert bad_provider.last_request is not None
    assert bad_provider.last_request.payload["response_language"] == "Russian"
    assert bad_provider.last_request.payload["section_labels"] == {
        "hypothesis": "Гипотеза:",
        "recommendation": "Рекомендация:",
        "next_step": "Следующий шаг:",
    }
    assert synth_ru.verified is False
    assert synth_ru.used_fallback is True
    assert synth_ru.fallback_reason == "language_mismatch"
    assert synth_ru.response_language == "ru"
    assert "переключилась на другой язык" in synth_ru.text

    # Ukrainian user gets Ukrainian labels and localized response check
    uk_provider = _RecordingProvider(
        "У датасеті [[ev_rows]] рядків. "
        "Гіпотеза: викиди за сесіями можуть впливати на утримання."
    )
    synth_uk = synthesize_research_answer(
        uk_provider,
        question="Що цікавого є в цьому датасеті?",
        result=res,
        store=store,
        payload=payload,
        max_repair_attempts=0,
    )
    assert uk_provider.last_request is not None
    assert uk_provider.last_request.payload["response_language"] == "Ukrainian"
    assert uk_provider.last_request.payload["section_labels"]["hypothesis"] == (
        "Гіпотеза:"
    )
    assert synth_uk.verified is True
    assert synth_uk.response_language == "uk"

    # Chinese user is allowed to receive Chinese output
    zh_provider = _RecordingProvider(
        "数据集共有 [[ev_rows]] 行。假设：会话异常值可能影响留存。"
    )
    synth_zh = synthesize_research_answer(
        zh_provider,
        question="这个数据集有什么有趣的发现？",
        result=res,
        store=store,
        payload=payload,
        max_repair_attempts=0,
    )
    assert zh_provider.last_request is not None
    assert zh_provider.last_request.payload["response_language"] == "Chinese"
    assert synth_zh.verified is True
    assert synth_zh.fallback_reason is None
    assert synth_zh.response_language == "zh"


def test_correlation_interpretation_note_marks_derived_and_unknown() -> None:
    res, store, payload = _make_domain_case("product")
    payload["correlations"] = [
        {
            "column_a": "sessions",
            "column_b": "total_revenue",
            "pearson_r": 0.91,
            "strength": "strong",
        },
        {
            "column_a": "sessions",
            "column_b": "retained_d7",
            "pearson_r": 0.62,
            "strength": "moderate",
        },
    ]
    ctx = build_compact_analytical_context(payload, res, store)
    notes = [c["interpretation_note"] for c in ctx["correlations"]]
    assert notes == ["possible_derived_or_flag", "origin_unknown"]
