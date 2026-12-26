"""Domain-general tests for PR #38: Multi-step Agentic Research Loop."""

from __future__ import annotations

import json
from typing import Any

import pytest

from aae.agent.models import AgentLimits, EvidenceRef
from aae.agent.research import parse_research_step
from aae.agent.research_runner import run_research_loop
from aae.agent.schema import (
    build_table_schema_metadata,
    build_warehouse_schema_metadata,
)
from aae.analytics import AnalyticsTable
from aae.llm.models import LLMRequest, LLMResponse


class _SequenceLLMProvider:
    """Deterministic fake local LLM returning scripted JSON research decisions."""

    is_external = False

    def __init__(self, responses: list[str]) -> None:
        self._responses = list(responses)
        self.seen_payloads: list[dict[str, Any]] = []

    def generate(self, request: LLMRequest) -> LLMResponse:
        self.seen_payloads.append(dict(request.payload or {}))
        text = self._responses.pop(0) if self._responses else '{"action":"finish"}'
        return LLMResponse(
            text=text,
            input_tokens=10,
            output_tokens=10,
        )


def _domain_datasets() -> dict[str, AnalyticsTable]:
    ecommerce = AnalyticsTable(
        columns=("order_id", "order_date", "category", "revenue", "refunded"),
        rows=(
            (1, "2026-12-01", "electronics", 250.0, 0),
            (2, "2026-12-02", "apparel", 80.0, 1),
            (3, "2026-12-03", "electronics", 310.0, 0),
            (4, "2026-12-04", "home", 120.0, 0),
        ),
        source_name="ecommerce_orders.csv",
    )
    product = AnalyticsTable(
        columns=("user_id", "plan", "sessions", "retention_1", "retention_7"),
        rows=(
            (10, "free", 3, 1, 0),
            (11, "pro", 12, 1, 1),
            (12, "free", 2, 0, 0),
            (13, "pro", 9, 1, 1),
        ),
        source_name="product_usage.csv",
    )
    marketing = AnalyticsTable(
        columns=("campaign", "channel", "impressions", "clicks", "spend"),
        rows=(
            ("c1", "search", 1000, 50, 120.0),
            ("c2", "social", 2000, 40, 90.0),
            ("c3", "search", 1500, 75, 160.0),
        ),
        source_name="marketing_campaigns.csv",
    )
    sales = AnalyticsTable(
        columns=("deal_id", "rep", "region", "deal_size", "cycle_days"),
        rows=(
            ("d1", "Alice", "EMEA", 15000.0, 30),
            ("d2", "Bob", "NA", 22000.0, 45),
            ("d3", "Alice", "EMEA", 18000.0, 28),
        ),
        source_name="sales_pipeline.csv",
    )
    return {
        "ecommerce": ecommerce,
        "product": product,
        "marketing": marketing,
        "sales": sales,
    }


@pytest.mark.parametrize("domain", ["ecommerce", "product", "marketing", "sales"])
def test_schema_metadata_adapts_across_domains_without_raw_rows(domain: str) -> None:
    table = _domain_datasets()[domain]
    meta = build_table_schema_metadata(table)
    assert meta["row_count"] == len(table.rows)
    assert meta["column_count"] == len(table.columns)
    assert "rows" not in meta
    col_types = {c["name"]: c["type"] for c in meta["columns"]}
    assert len(col_types) == len(table.columns)
    serialized = json.dumps(meta)
    assert "Alice" not in serialized
    assert "electronics" not in serialized


def test_warehouse_schema_metadata_covers_multiple_tables() -> None:
    datasets = _domain_datasets()
    meta = build_warehouse_schema_metadata(datasets)
    assert set(meta.keys()) == {"ecommerce", "product", "marketing", "sales"}


def test_parse_research_step_validates_actions() -> None:
    call, err = parse_research_step(
        '```json\n{"action":"call_tool","tool":"profile","params":{}}\n```'
    )
    assert err is None and call is not None and call["tool"] == "profile"

    clarify, c_err = parse_research_step(
        '{"action":"clarify","question":"Which outlier threshold should I use?"}'
    )
    assert c_err is None and clarify is not None and clarify["action"] == "clarify"

    bad, b_err = parse_research_step('{"action":"delete_all"}')
    assert bad is None and b_err is not None


def test_multistep_llm_research_loop_across_tools_and_unverified_stream() -> None:
    ecommerce = _domain_datasets()["ecommerce"]
    provider = _SequenceLLMProvider(
        [
            '{"action":"call_tool","tool":"profile","params":{}}',
            '{"action":"call_tool","tool":"distribution","params":{"column":"revenue","bins":2}}',
            '{"action":"call_tool","tool":"group_agg","params":{"group_by":"category","metric":"revenue","agg":"sum"}}',
            '{"action":"finish","reason":"Sufficient evidence gathered."}',
        ]
    )
    streamed: list[dict[str, Any]] = []
    result = run_research_loop(
        ecommerce,
        "Which category drives revenue and what does the distribution look like?",
        provider=provider,
        limits=AgentLimits(max_iterations=6, max_tool_calls=6),
        on_tool_event=streamed.append,
    )

    assert result.plan_mode == "llm_research"
    assert not result.used_fallback
    assert result.executed_tools == ["profile", "distribution", "group_agg"]
    assert len(streamed) == 3
    # Never mark intermediate streamed tool results as Verified before validator runs.
    assert all(event["verified"] is False for event in streamed)
    # Step 2 must observe Step 1's output.
    assert len(provider.seen_payloads[1]["observations"]) == 1
    assert provider.seen_payloads[1]["observations"][0]["tool"] == "profile"


def test_research_loop_blocks_duplicate_tool_calls() -> None:
    sales = _domain_datasets()["sales"]
    provider = _SequenceLLMProvider(
        [
            '{"action":"call_tool","tool":"profile","params":{}}',
            '{"action":"call_tool","tool":"profile","params":{}}',
            '{"action":"finish","reason":"done"}',
        ]
    )
    result = run_research_loop(
        sales,
        "Inspect sales pipeline",
        provider=provider,
        limits=AgentLimits(max_iterations=5, max_tool_calls=5, max_plan_retries=2),
    )
    assert result.duplicates_blocked == 1
    assert result.executed_tools == ["profile"]


def test_research_loop_handles_clarify_without_fabricating_metrics() -> None:
    marketing = _domain_datasets()["marketing"]
    provider = _SequenceLLMProvider(
        [
            '{"action":"clarify","question":"Exclude campaigns with spend under 100?"}'
        ]
    )
    result = run_research_loop(
        marketing,
        "Compare campaigns without outliers",
        provider=provider,
    )
    assert result.plan_mode == "llm_research_clarify"
    assert result.clarifying_question == "Exclude campaigns with spend under 100?"
    assert result.executed_tools == []
    assert not result.used_fallback


def test_research_loop_falls_back_cleanly_on_repeated_invalid_llm_output() -> None:
    product = _domain_datasets()["product"]
    provider = _SequenceLLMProvider(["not json", "still bad", "nope"])
    result = run_research_loop(
        product,
        "Check retention",
        provider=provider,
        limits=AgentLimits(max_iterations=5, max_plan_retries=1),
    )
    assert result.used_fallback is True
    assert result.plan_mode == "deterministic_fallback"
    assert result.fallback_reason is not None


def test_evidence_ref_preserves_context_fields() -> None:
    ref = EvidenceRef(
        id="ev_1",
        label="Revenue by category",
        value=560.0,
        display="$560.00",
        source="group_agg",
        metric="revenue",
        group="electronics",
        unit="USD",
        conditions="refunded=0",
    )
    data = ref.to_dict()
    assert data["metric"] == "revenue"
    assert data["group"] == "electronics"
    assert data["unit"] == "USD"
    assert data["conditions"] == "refunded=0"


@pytest.mark.parametrize("tool", ["segment_compare", "group_agg"])
def test_registered_tool_name_as_action_is_normalized(tool: str) -> None:
    params = (
        {"segment_column": "category", "metric_column": "revenue"}
        if tool == "segment_compare"
        else {"group_by": "category", "metric": "revenue"}
    )
    decision, err = parse_research_step(
        json.dumps({"action": tool, "params": params})
    )
    assert err is None and decision is not None
    assert decision["action"] == "call_tool"
    assert decision["tool"] == tool
    assert decision["params"] == params
    assert decision["normalized_action"] == tool


@pytest.mark.parametrize(
    "raw",
    [
        '{"action":"segment_compare","params":{}}',
        '{"action":"segment_compare","tool":"profile","params":{}}',
        '{"action":"call_tool","tool":"unknown_tool","params":{}}',
        '{"action":"call_tool","tool":"profile","params":{"include_quality":"yes"}}',
        '{"action":"group_agg","params":{"group_by":"category"}}',
    ],
)
def test_invalid_shorthand_or_tool_params_never_execute(raw: str) -> None:
    decision, err = parse_research_step(raw)
    assert decision is None and err is not None


def test_research_retries_invalid_params_preserving_prior_observations() -> None:
    provider = _SequenceLLMProvider(
        [
            '{"action":"call_tool","tool":"profile"}',
            '{"action":"segment_compare","params":{}}',
            '{"action":"segment_compare","params":'
            '{"segment_column":"category","metric_column":"revenue"}}',
            '{"action":"finish"}',
        ]
    )
    result = run_research_loop(
        _domain_datasets()["ecommerce"],
        "Compare revenue across categories",
        provider=provider,
        limits=AgentLimits(max_iterations=5, max_plan_retries=1),
    )
    assert result.executed_tools == ["profile", "segment_compare"]
    assert result.plan_mode == "llm_research"
    assert result.retries == 1
    assert "Expected params schema" in provider.seen_payloads[2]["errors_to_fix"][0]
    assert provider.seen_payloads[2]["observations"][0]["tool"] == "profile"
    assert any(s["status"] == "warn" for s in result.timeline_steps)
    assert any("Normalized" in s["summary"] for s in result.timeline_steps)


def test_failed_repair_with_existing_results_marks_research_incomplete() -> None:
    provider = _SequenceLLMProvider(
        ['{"action":"call_tool","tool":"profile"}', '{"action":"unknown"}']
    )
    result = run_research_loop(
        _domain_datasets()["ecommerce"],
        "Compare revenue across categories",
        provider=provider,
        limits=AgentLimits(max_iterations=3, max_plan_retries=0),
    )
    assert result.plan_mode == "research_incomplete"
    assert result.executed_tools == ["profile"]
    assert result.fallback_reason is not None
    assert not result.used_fallback


def test_finish_after_success_avoids_extra_planner_call() -> None:
    provider = _SequenceLLMProvider([
        '{"action":"call_tool","tool":"profile","params":{},"finish_after":true}'
    ])
    result = run_research_loop(
        _domain_datasets()["ecommerce"], "Profile orders", provider=provider,
    )
    assert result.plan_mode == "llm_research"
    assert result.executed_tools == ["profile"]
    assert len(provider.seen_payloads) == 1


def test_finish_after_requires_boolean() -> None:
    decision, error = parse_research_step(
        '{"action":"call_tool","tool":"profile","finish_after":"yes"}'
    )
    assert decision is None
    assert error is not None and "boolean" in error


def test_research_window_preserves_global_deadline_and_cancellation() -> None:
    from aae.agent.models import ExecutionBudget

    parent = ExecutionBudget(360)
    child = parent.research_window(120)
    assert child.started_at == parent.started_at
    assert parent.deadline - child.deadline == pytest.approx(120)
    child.cancel()
    assert parent.is_cancelled()


def test_structured_planner_schema_matches_registered_tool_contracts() -> None:
    from aae.agent.research import _compact_tool_catalog, _research_response_schema
    from aae.agent.tools import TOOL_SCHEMAS

    branches = _research_response_schema()["anyOf"]
    tool_branches = {
        branch["properties"]["tool"]["enum"][0]: branch
        for branch in branches
        if "tool" in branch["properties"]
    }
    assert set(tool_branches) == set(TOOL_SCHEMAS)
    chart_branch = next(
        branch for branch in branches if "chart_spec" in branch["properties"]
    )
    chart_spec = chart_branch["properties"]["chart_spec"]
    assert "source_step_id" in chart_spec["required"]
    assert chart_spec["additionalProperties"] is False
    for name, branch in tool_branches.items():
        assert branch["required"] == ["action", "tool", "params"]
        params = branch["properties"]["params"]
        original = TOOL_SCHEMAS[name]["parameters"]
        assert params.get("required", []) == original.get("required", [])
        assert params["additionalProperties"] is False
        assert set(params["properties"]) == set(original["properties"])
    segment = tool_branches["segment_compare"]["properties"]["params"]
    assert segment["required"] == ["segment_column", "metric_column"]
    agg = tool_branches["group_agg"]["properties"]["params"]["properties"]["agg"]
    assert agg["enum"] == ["count", "sum", "mean", "median", "min", "max"]
    catalog = _compact_tool_catalog()
    assert "segment_column:string" in catalog["segment_compare"]
    assert "agg?:count|sum|mean|median|min|max" in catalog["group_agg"]
    assert parse_research_step(
        '{"action":"call_tool","tool":"segment_compare","params":{"group_by":"a"}}'
    )[0] is None
