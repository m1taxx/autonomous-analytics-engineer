"""Semantic proposals are useful planning context, never analytical evidence."""
from __future__ import annotations

import json
from typing import Any

from aae.agent.models import AgentLimits
from aae.agent.research_runner import run_research_loop
from aae.agent.semantics import update_semantic_catalog
from aae.analytics import AnalyticsTable
from aae.llm.models import LLMRequest, LLMResponse


SCHEMA = {
    "dataset": {
        "columns": [
            {"name": "order_id", "type": "numeric"},
            {"name": "rate", "type": "numeric"},
            {"name": "amount", "type": "numeric"},
        ],
    },
    "details": {"columns": [{"name": "order_id", "type": "numeric"}]},
}


def test_proposals_are_bound_to_schema_and_warn_about_grain() -> None:
    catalog, warnings = update_semantic_catalog({}, {
        "fields": [
            {
                "table": "dataset", "column": "order_id",
                "role": "identifier", "meaning": "Order key",
            },
            {
                "table": "dataset", "column": "rate",
                "role": "rate", "meaning": "Proposed conversion rate",
            },
            {
                "table": "dataset", "column": "invented",
                "role": "measure", "meaning": "Fabricated",
            },
        ],
        "metrics": [
            {
                "table": "dataset", "column": "order_id", "name": "ID total",
                "aggregation": "sum", "grain": "order",
            },
            {
                "table": "dataset", "column": "rate", "name": "Rate total",
                "aggregation": "sum", "grain": "order",
            },
            {
                "table": "dataset", "column": "amount", "name": "Ratio",
                "aggregation": "ratio_of_sums", "grain": "order",
                "denominator": "missing",
            },
        ],
        "joins": [
            {
                "left_table": "dataset", "left_column": "order_id",
                "right_table": "details", "right_column": "order_id",
                "cardinality": "many_to_many",
            },
        ],
    }, SCHEMA)
    assert len(catalog["fields"]) == 2
    assert len(catalog["metrics"]) == 2
    assert len(catalog["joins"]) == 1
    assert all(
        entry["status"] == "proposed_unverified"
        for entries in catalog.values() for entry in entries
    )
    assert not any("evidence_id" in entry for entries in catalog.values()
                   for entry in entries)
    messages = " ".join(warnings).lower()
    assert all(word in messages for word in (
        "identifier", "non-additive", "denominator", "fan-out", "unknown column",
    ))


def test_catalog_is_bounded_and_replaces_same_field() -> None:
    catalog: dict[str, Any] = {}
    for i in range(12):
        catalog, _ = update_semantic_catalog(catalog, {
            "metrics": [{
                "table": "dataset", "column": "amount", "name": str(i),
                "aggregation": "sum", "grain": "order",
            }],
        }, SCHEMA)
    assert len(catalog["metrics"]) == 8
    assert catalog["metrics"][0]["name"] == "4"
    updated, warnings = update_semantic_catalog(
        catalog, {"fields": [None] * 5}, SCHEMA
    )
    assert updated == catalog
    assert warnings


class _Provider:
    is_external = False

    def __init__(self) -> None:
        self.payloads: list[dict[str, Any]] = []

    def generate(self, request: LLMRequest) -> LLMResponse:
        self.payloads.append(dict(request.payload or {}))
        if len(self.payloads) == 1:
            decision = {
                "action": "call_tool", "tool": "group_agg",
                "params": {"group_by": "region", "metric": "amount", "agg": "sum"},
                "semantic_updates": {
                    "fields": [{
                        "table": "dataset", "column": "amount",
                        "role": "measure", "meaning": "Tentative sales amount",
                    }],
                    "metrics": [{
                        "table": "dataset", "column": "amount",
                        "name": "Total sales", "aggregation": "sum", "grain": "row",
                    }],
                },
            }
        else:
            decision = {"action": "finish"}
        return LLMResponse(text=json.dumps(decision), input_tokens=10, output_tokens=10)


def test_semantic_context_reaches_next_llm_decision_without_extra_call() -> None:
    table = AnalyticsTable(
        columns=("region", "amount"), rows=(("north", 10), ("south", 20)),
        source_name="orders.csv",
    )
    provider = _Provider()
    result = run_research_loop(
        table, "Compare total amount by region.",
        provider=provider, limits=AgentLimits(max_iterations=4, max_tool_calls=4),
    )
    assert result.executed_tools == ["group_agg"]
    assert len(provider.payloads) == 2
    glossary = provider.payloads[1]["research_state"]["semantic_catalog"]
    assert glossary["metrics"][0]["status"] == "proposed_unverified"
    step = next(s for s in result.timeline_steps if s["action"] == "semantic_context")
    assert step["verified"] is False
    assert step["result_preview"]["fields"][0]["column"] == "amount"
