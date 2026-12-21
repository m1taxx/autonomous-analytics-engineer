"""Unit and integration tests for PR #40: Conversational Synthesis."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from aae.agent.evidence import EvidenceStore, populate_evidence_from_payload
from aae.agent.memory import AnalysisCache, MemoryScope
from aae.agent.research_runner import ResearchLoopResult, run_research_loop
from aae.agent.synthesis import synthesize_research_answer
from aae.agent.validator import verify_claims_with_context
from aae.analytics import AnalyticsTable
from aae.api import create_app
from aae.llm.models import LLMRequest, LLMResponse


class _ScriptedLocalProvider:
    is_external = False
    provider_name = "ollama"
    model = "qwen2.5:7b"

    def __init__(self, responses: list[str]) -> None:
        self._responses = list(responses)
        self.requests: list[LLMRequest] = []

    def generate(self, request: LLMRequest) -> LLMResponse:
        self.requests.append(request)
        text = self._responses.pop(0) if self._responses else '{"action":"finish"}'
        return LLMResponse(text=text, input_tokens=15, output_tokens=15)


def _orders_table() -> AnalyticsTable:
    return AnalyticsTable(
        columns=("order_id", "category", "revenue"),
        rows=(
            (1, "electronics", 250.0),
            (2, "apparel", 80.0),
            (3, "electronics", 310.0),
        ),
        source_name="orders.csv",
    )


def test_sql_evidence_populates_metric_group_and_conditions() -> None:
    payload = {
        "rows": 3,
        "columns": 3,
        "duplicate_rows": 0,
        "workspace_results": {
            "text_to_sql": {
                "ok": True,
                "sql": "SELECT category, SUM(revenue) AS total FROM dataset",
                "attempts": 1,
                "result": {
                    "row_count": 2,
                    "columns": ["category", "total"],
                    "rows": [
                        {"category": "electronics", "total": 560.0},
                        {"category": "apparel", "total": 80.0},
                    ],
                },
            }
        },
    }
    store = EvidenceStore()
    populate_evidence_from_payload(store, payload, ["text_to_sql"])
    el_ref = store.get("ev_text_to_sql_r0_total")
    ap_ref = store.get("ev_text_to_sql_r1_total")
    assert el_ref is not None
    assert el_ref.value == 560.0
    assert el_ref.metric == "total"
    assert el_ref.group == "electronics"
    assert el_ref.conditions is not None and "SELECT category" in el_ref.conditions
    assert ap_ref is not None
    assert ap_ref.group == "apparel"


def test_verify_claims_with_context_catches_swapped_group_values() -> None:
    store = EvidenceStore()
    store.add(
        "ev_el",
        "electronics total",
        560.0,
        "text_to_sql",
        metric="total",
        group="electronics",
    )
    store.add(
        "ev_ap",
        "apparel total",
        80.0,
        "text_to_sql",
        metric="total",
        group="apparel",
    )
    good_issues, good_check = verify_claims_with_context(
        "Electronics generated 560.0 while apparel generated 80.0.", store
    )
    assert good_issues == []
    assert good_check.status == "ok"

    bad_issues, bad_check = verify_claims_with_context(
        "Electronics generated 80.0 in total revenue.", store
    )
    assert bad_check.status == "warn"
    assert any("mismatch" in msg.lower() for msg in bad_issues)


def test_synthesis_self_repairs_unverified_claim() -> None:
    store = EvidenceStore()
    store.add(
        "ev_el", "electronics total", 560.0, "text_to_sql",
        metric="total", group="electronics",
    )
    store.add(
        "ev_ap", "apparel total", 80.0, "text_to_sql",
        metric="total", group="apparel",
    )
    result = ResearchLoopResult(
        plan_mode="llm_research",
        iterations=2,
        executed_tools=["text_to_sql"],
        observations=[{"tool": "text_to_sql", "status": "ok", "verified": False}],
    )
    provider = _ScriptedLocalProvider(
        [
            "Electronics generated 999.0 while apparel brought 80.0.",
            "Electronics generated 560.0 while apparel brought 80.0.",
        ]
    )
    history = [{"role": "user", "content": "Focus on top categories."}]
    syn = synthesize_research_answer(
        provider,
        question="Which category leads revenue?",
        result=result,
        store=store,
        history=history,
    )
    assert syn.mode == "llm_synthesis_repaired"
    assert syn.used_repair is True
    assert syn.verified is True
    assert "560.0" in syn.text
    assert provider.requests[0].payload is not None
    assert provider.requests[0].payload["history"] == history


def test_synthesis_falls_back_when_repair_still_unverified() -> None:
    store = EvidenceStore()
    store.add("ev_rows", "Rows", 3, "profile", digits=0)
    result = ResearchLoopResult(
        plan_mode="llm_research",
        iterations=1,
        executed_tools=["profile"],
    )
    provider = _ScriptedLocalProvider(
        [
            "There were 9999 revenue dollars.",
            "Actually it was 8888 revenue dollars.",
        ]
    )
    syn = synthesize_research_answer(
        provider,
        question="Summarize dataset",
        result=result,
        store=store,
        max_repair_attempts=1,
    )
    assert syn.mode == "deterministic_fallback"
    assert syn.used_fallback is True
    assert syn.verified is False


def test_research_loop_reuses_memory_cache() -> None:
    cache = AnalysisCache()
    scope = MemoryScope(cache=cache, namespace="test-ns")
    table = _orders_table()
    provider_a = _ScriptedLocalProvider(
        [
            '{"action":"call_tool","tool":"profile","params":{}}',
            '{"action":"finish","reason":"done"}',
        ]
    )
    res1 = run_research_loop(table, "Profile", provider=provider_a, memory=scope)
    assert res1.executed_tools == ["profile"]
    assert "(cached)" not in res1.tool_records[0].summary

    provider_b = _ScriptedLocalProvider(
        [
            '{"action":"call_tool","tool":"profile","params":{}}',
            '{"action":"finish","reason":"done"}',
        ]
    )
    res2 = run_research_loop(table, "Profile again", provider=provider_b, memory=scope)
    assert res2.executed_tools == ["profile"]
    assert "(cached)" in res2.tool_records[0].summary


def test_live_api_runs_research_sql_evidence_and_conversational_synthesis() -> None:
    provider = _ScriptedLocalProvider(
        [
            '{"action":"call_tool","tool":"text_to_sql",'
            '"params":{"question":"Revenue by category"}}',
            "SELECT category, SUM(revenue) AS total FROM dataset "
            "GROUP BY category ORDER BY total DESC",
            '{"action":"finish","reason":"enough"}',
            "Electronics leads with 560.0 in revenue, ahead of apparel at 80.0.",
        ]
    )
    client = TestClient(create_app(llm_provider_factory=lambda: provider))
    csv_bytes = (
        b"order_id,category,revenue\n"
        b"1,electronics,250\n"
        b"2,apparel,80\n"
        b"3,electronics,310\n"
    )
    resp = client.post(
        "/api/v1/agent",
        files={"file": ("orders.csv", csv_bytes, "text/csv")},
        data={
            "message": "Which category leads revenue?",
            "use_llm": "true",
            "research_mode": "deep",
            "history": json.dumps(
                [{"role": "user", "content": "Analyze my orders table."}]
            ),
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["synthesis_mode"] == "llm_synthesis"
    assert body["verified"] is True
    assert "560.0" in body["reply"]
    ev_ids = {item["id"] for item in body["evidence"]}
    assert "ev_text_to_sql_r0_total" in ev_ids


def test_segment_compare_survives_failed_sql_in_fallback_summary() -> None:
    from aae.agent.evidence import resolve_evidence_refs
    from aae.agent.graph import _build_evidence_reply
    from aae.analytics.workspace_tools import compare_segments

    segment = compare_segments(
        _orders_table(), segment_column="category", metric_column="revenue"
    )
    payload = {
        "rows": 3,
        "columns": 3,
        "workspace_results": {
            "segment_compare": segment,
            "text_to_sql": {"ok": False, "errors": ["bad SQL"]},
        },
    }
    store = EvidenceStore()
    populate_evidence_from_payload(store, payload, ["segment_compare"])
    assert store.get("ev_segment_0_mean").value == 80.0
    assert store.get("ev_segment_1_mean").value == 280.0
    assert store.get("ev_segment_1_mean").group == "electronics"
    raw = _build_evidence_reply("Compare revenue", ["segment_compare"], payload)
    resolved, _ = resolve_evidence_refs(raw, store)
    assert "apparel" in resolved and "80.000000" in resolved
    assert "electronics" in resolved and "280.000000" in resolved
    assert "[[ev_" not in resolved


def test_sql_matrix_rows_ground_numeric_evidence() -> None:
    store = EvidenceStore()
    populate_evidence_from_payload(
        store,
        {
            "workspace_results": {
                "text_to_sql": {
                    "ok": True,
                    "result": {
                        "columns": ["category", "mean"],
                        "rows": [["apparel", 80.0]],
                        "row_count": 1,
                    },
                },
            },
        },
        ["text_to_sql"],
    )
    item = store.get("ev_text_to_sql_r0_mean")
    assert item is not None
    assert item.value == 80.0 and item.group == "apparel"


def test_sql_fallback_preserves_group_metric_values() -> None:
    from aae.agent.research_runner import ResearchLoopResult
    from aae.agent.synthesis import _deterministic_summary

    payload = {
        "rows": 3,
        "columns": 2,
        "workspace_results": {
            "sql_query": {
                "columns": ["region", "mean_delay"],
                "rows": [["north", 4.0], ["south", 12.0]],
                "row_count": 2,
            }
        },
    }
    store = EvidenceStore()
    populate_evidence_from_payload(store, payload, ["sql_query"])
    result = ResearchLoopResult(
        plan_mode="budget_exhausted", iterations=1, executed_tools=["sql_query"]
    )
    text = _deterministic_summary(
        result, question="Compare regions", payload=payload, store=store
    )
    assert "north: mean_delay = 4.0000" in text
    assert "south: mean_delay = 12.0000" in text
