"""Unit, security, SSE, versioning, and synthetic evaluation tests for AI-Native.

Note: All LLM-driven tests in this module use a deterministic in-memory
MockLLMProvider. Real external/local LLM evaluation runs must be recorded
separately in EVALUATION.md.
"""

from __future__ import annotations

import json
from typing import Any

from aae.agent.artifacts import (
    ChartSpec,
    build_artifacts_from_turn,
    extract_chart_spec_from_text,
    summarize_active_artifacts,
    validate_and_build_plotly_figure,
)
from aae.agent.live_research import run_live_research_turn, stream_live_research
from aae.analytics import AnalyticsTable
from aae.llm import LLMRequest, LLMResponse


class _SequenceMockProvider:
    provider_name = "mock"
    model = "mock-ai-native-v1"
    is_external = False

    def __init__(self, responses: list[str]) -> None:
        self._responses = list(responses)
        self.calls: list[LLMRequest] = []

    def generate(self, req: LLMRequest) -> LLMResponse:
        self.calls.append(req)
        text = self._responses.pop(0) if self._responses else '{"action": "finish"}'
        return LLMResponse(
            text=text,
            input_tokens=10,
            output_tokens=10,
        )


def _synthetic_supply_chain_table() -> AnalyticsTable:
    """Unknown-schema synthetic dataset with hidden regional delay spike."""
    columns = ("shipment_id", "hub_region", "delay_hours", "on_time", "cost_usd")
    rows = [
        ("S1", "north", 2.0, 1, 120.0),
        ("S2", "north", 3.0, 1, 130.0),
        ("S3", "north", 1.5, 1, 115.0),
        ("S4", "south", 14.0, 0, 260.0),
        ("S5", "south", 16.5, 0, 290.0),
        ("S6", "south", 12.0, 0, 240.0),
        ("S7", "west", 4.0, 1, 150.0),
        ("S8", "west", 4.5, 1, 155.0),
        ("S9", "west", 3.5, 1, 145.0),
    ]
    return AnalyticsTable(columns=columns, rows=rows, source_name="logistics_synth.csv")


def test_chart_spec_rejects_xss_and_invalid_type() -> None:
    spec, err = ChartSpec.from_dict(
        {
            "chart_type": "bar",
            "data_ref": "text_to_sql",
            "title": "<script>alert(1)</script>",
            "x_field": "region",
            "y_fields": ["delay"],
        }
    )
    assert spec is None
    assert err is not None

    bad_type, type_err = ChartSpec.from_dict(
        {
            "chart_type": "eval_custom_js",
            "data_ref": "text_to_sql",
            "title": "Bad",
        }
    )
    assert bad_type is None
    assert type_err is not None


def test_chart_spec_validates_all_core_types_against_verified_rows() -> None:
    ctx: dict[str, Any] = {
        "workspace_results": {
            "text_to_sql": {
                "sql": "SELECT hub_region, AVG(delay_hours) AS avg_delay, "
                "AVG(cost_usd) AS avg_cost FROM dataset GROUP BY hub_region",
                "engine": "sqlite",
                "result": {
                    "columns": ["hub_region", "avg_delay", "avg_cost"],
                    "rows": [
                        ["north", 2.17, 121.67],
                        ["south", 14.17, 263.33],
                        ["west", 4.0, 150.0],
                    ],
                    "row_count": 3,
                    "truncated": False,
                },
            }
        }
    }
    for chart_type in ("bar", "line", "scatter", "histogram", "box", "funnel"):
        spec, err = ChartSpec.from_dict(
            {
                "chart_type": chart_type,
                "data_ref": "text_to_sql",
                "title": f"Delay {chart_type}",
                "x_field": "hub_region",
                "y_fields": ["avg_delay"],
            }
        )
        assert err is None and spec is not None
        fig, fig_err = validate_and_build_plotly_figure(spec, ctx)
        assert fig_err is None and fig is not None
        assert len(fig["data"]) >= 1


def test_extract_chart_spec_from_synthesis_text() -> None:
    raw = (
        "Summary text with [[ev_rows]].\n\n"
        "```chart-spec\n"
        '{"chart_type": "bar", "data_ref": "text_to_sql", '
        '"title": "Avg Delay", "x_field": "hub_region", "y_fields": ["avg_delay"]}\n'
        "```"
    )
    cleaned, spec = extract_chart_spec_from_text(raw)
    assert "chart-spec" not in cleaned
    assert "Summary text with [[ev_rows]]." in cleaned
    assert isinstance(spec, dict)
    assert spec["chart_type"] == "bar"


def test_artifact_versioning_preserves_prior_versions() -> None:
    ctx: dict[str, Any] = {
        "workspace_results": {
            "text_to_sql": {
                "sql": "SELECT hub_region, AVG(delay_hours) AS avg_delay "
                "FROM dataset GROUP BY hub_region",
                "engine": "sqlite",
                "result": {
                    "columns": ["hub_region", "avg_delay"],
                    "rows": [["north", 2.2], ["south", 14.2]],
                    "row_count": 2,
                    "truncated": False,
                },
            }
        }
    }
    spec_v1, err1 = ChartSpec.from_dict(
        {
            "chart_type": "bar",
            "data_ref": "text_to_sql",
            "title": "Delay by hub",
            "x_field": "hub_region",
            "y_fields": ["avg_delay"],
        }
    )
    assert err1 is None and spec_v1 is not None
    arts_v1, warnings_v1 = build_artifacts_from_turn(
        ctx=ctx,
        chart_specs=[spec_v1],
        reply_text="Initial summary.",
        change_note="Initial chart",
    )
    assert not warnings_v1
    chart_v1 = next(a for a in arts_v1 if a["kind"] == "chart")
    assert chart_v1["current_version"] == 1
    assert len(chart_v1["versions"]) == 1

    compact = summarize_active_artifacts(arts_v1)
    assert compact[0]["id"] == chart_v1["id"]

    spec_v2, err2 = ChartSpec.from_dict(
        {
            "chart_type": "line",
            "data_ref": "text_to_sql",
            "title": "Delay by hub (line)",
            "x_field": "hub_region",
            "y_fields": ["avg_delay"],
            "target_artifact_id": chart_v1["id"],
        }
    )
    assert err2 is None and spec_v2 is not None
    arts_v2, _ = build_artifacts_from_turn(
        ctx=ctx,
        chart_specs=[spec_v2],
        reply_text="Switched to line chart.",
        active_artifacts=arts_v1,
        change_note="Switch chart type to line",
    )
    chart_v2 = next(a for a in arts_v2 if a["id"] == chart_v1["id"])
    assert chart_v2["current_version"] == 2
    assert len(chart_v2["versions"]) == 2
    assert chart_v2["versions"][0]["spec"]["chart_type"] == "bar"
    assert chart_v2["versions"][1]["spec"]["chart_type"] == "line"


def test_deterministic_mode_uses_zero_llm_calls() -> None:
    table = _synthetic_supply_chain_table()
    provider = _SequenceMockProvider(['{"action": "finish"}'])
    res = run_live_research_turn(
        table,
        "Profile this dataset",
        research_mode="deterministic",
        use_llm=True,
        llm_provider_factory=lambda: provider,
    )
    assert res["research_mode"] == "deterministic"
    assert len(provider.calls) == 0


def test_eval_synthetic_deep_vs_deterministic_timeline_and_artifacts() -> None:
    """Mock evaluation comparing explicit deterministic vs AI Research Mode."""
    table = _synthetic_supply_chain_table()
    det = run_live_research_turn(
        table,
        "Find which region drives delays and propose next checks.",
        research_mode="deterministic",
        use_llm=False,
    )
    assert det["research_mode"] == "deterministic"
    assert det["timeline"] == []

    provider = _SequenceMockProvider(
        [
            json.dumps(
                {
                    "action": "call_tool",
                    "tool": "profile",
                    "params": {},
                    "goal": "Inspect dataset schema and missingness",
                    "hypothesis": "Delay spikes may concentrate in one hub_region",
                    "rationale": "Establish baseline before grouped SQL",
                }
            ),
            json.dumps(
                {
                    "action": "call_tool",
                    "tool": "correlations",
                    "params": {},
                    "goal": "Check numeric relationship between delay and cost",
                    "plan_revision": "Added correlation check after profiling",
                }
            ),
            json.dumps(
                {
                    "action": "finish",
                    "evidence_check": "Sufficient verified signals collected",
                }
            ),
            "Verified findings: Dataset has [[ev_rows]] rows and "
            "[[ev_columns]] columns.\n"
            "Hypothesis: South region delays may reflect carrier congestion.\n"
            "Recommendations: Segment delay_hours by hub_region in SQL.",
        ]
    )
    ai = run_live_research_turn(
        table,
        "Find which region drives delays and propose next checks.",
        research_mode="deep",
        use_llm=True,
        llm_provider_factory=lambda: provider,
    )
    assert ai["research_mode"] == "deep"
    assert len(ai["timeline"]) >= 3
    step_ids = [s["step_id"] for s in ai["timeline"]]
    assert len(step_ids) == len(set(step_ids))
    assert all(
        isinstance(s["duration_ms"], int) and s["duration_ms"] >= 0
        for s in ai["timeline"]
    )
    assert ai["timeline"][0]["goal"] == "Inspect dataset schema and missingness"
    assert (
        ai["timeline"][1]["plan_revision"]
        == "Added correlation check after profiling"
    )
    assert any(a["kind"] == "report" for a in ai["artifacts"])


def test_stream_live_research_emits_timeline_and_artifact_sse_events() -> None:
    table = _synthetic_supply_chain_table()
    provider = _SequenceMockProvider(
        [
            json.dumps(
                {
                    "action": "call_tool",
                    "tool": "profile",
                    "params": {},
                    "goal": "Inspect schema",
                }
            ),
            json.dumps({"action": "finish"}),
            "Verified findings: Dataset contains [[ev_rows]] rows.",
        ]
    )
    chunks = list(
        stream_live_research(
            table,
            "Summarize this dataset",
            research_mode="deep",
            use_llm=True,
            llm_provider_factory=lambda: provider,
            heartbeat_interval_s=0.2,
        )
    )
    joined = "".join(chunks)
    assert "event: timeline_step\n" in joined
    assert "event: artifact\n" in joined
    assert "event: done\n" in joined


def test_chart_spec_snapshot_pinning_and_cross_dataset_isolation() -> None:
    ctx: dict[str, Any] = {
        "source_name": "orders.csv",
        "result_snapshots": {
            "step_ok": {
                "step_id": "step_ok",
                "tool": "text_to_sql",
                "dataset": "orders.csv",
                "params": {"limit": 10},
                "filters": None,
                "sql": "SELECT region, AVG(delay) AS avg_delay FROM dataset",
                "columns": ["region", "avg_delay"],
                "rows": [
                    {"region": "north", "avg_delay": 2.2},
                    {"region": "south", "avg_delay": 14.2},
                ],
            },
            "step_other_ds": {
                "step_id": "step_other_ds",
                "tool": "text_to_sql",
                "dataset": "legacy_users.csv",
                "params": {},
                "filters": None,
                "sql": "SELECT region, AVG(delay) AS avg_delay FROM dataset",
                "columns": ["region", "avg_delay"],
                "rows": [{"region": "eu", "avg_delay": 99.0}],
            },
        },
    }
    pinned, err = ChartSpec.from_dict(
        {
            "chart_type": "bar",
            "data_ref": "text_to_sql",
            "source_step_id": "step_ok",
            "title": "Delay by region",
            "x_field": "region",
            "y_fields": ["avg_delay"],
        }
    )
    assert err is None and pinned is not None
    fig, fig_err = validate_and_build_plotly_figure(pinned, ctx)
    assert fig_err is None and fig is not None

    wrong_ds, err2 = ChartSpec.from_dict(
        {
            "chart_type": "bar",
            "data_ref": "text_to_sql",
            "source_step_id": "step_other_ds",
            "title": "Wrong dataset",
            "x_field": "region",
            "y_fields": ["avg_delay"],
        }
    )
    assert err2 is None and wrong_ds is not None
    fig_bad, bad_err = validate_and_build_plotly_figure(wrong_ds, ctx)
    assert fig_bad is None
    assert bad_err is not None and "legacy_users.csv" in bad_err

    missing_snap, err3 = ChartSpec.from_dict(
        {
            "chart_type": "bar",
            "data_ref": "text_to_sql",
            "source_step_id": "step_missing",
            "title": "Missing snap",
            "x_field": "region",
            "y_fields": ["avg_delay"],
        }
    )
    assert err3 is None and missing_snap is not None
    fig_miss, miss_err = validate_and_build_plotly_figure(missing_snap, ctx)
    assert fig_miss is None
    assert miss_err is not None and "not found" in miss_err


def test_validate_chart_text_claims_flags_unverified_numbers() -> None:
    from aae.agent.artifacts import validate_chart_text_claims

    rows = [
        {"region": "north", "avg_delay": 2.2},
        {"region": "south", "avg_delay": 14.2},
    ]
    spec_ok, _ = ChartSpec.from_dict(
        {
            "chart_type": "bar",
            "data_ref": "text_to_sql",
            "title": "South hub delay reaches 14.2 h",
            "x_field": "region",
            "y_fields": ["avg_delay"],
            "statistical_highlights": ["North baseline is 2.2"],
        }
    )
    assert spec_ok is not None
    ok, issues, _claims = validate_chart_text_claims(spec_ok, rows)
    assert ok is True
    assert issues == []

    spec_bad, _ = ChartSpec.from_dict(
        {
            "chart_type": "bar",
            "data_ref": "text_to_sql",
            "title": "Delay jumped 88.5% overnight",
            "x_field": "region",
            "y_fields": ["avg_delay"],
            "annotations": [{"text": "Spike 999"}],
        }
    )
    assert spec_bad is not None
    ok_bad, bad_issues, _bad_claims = validate_chart_text_claims(spec_bad, rows)
    assert ok_bad is False
    assert len(bad_issues) >= 2


def test_summarize_active_artifacts_strips_raw_data_and_isolates_dataset() -> None:
    arts = [
        {
            "id": "art_orders",
            "kind": "chart",
            "title": "Orders Delay",
            "dataset": "orders.csv",
            "current_version": 2,
            "versions": [
                {
                    "version": 1,
                    "figure": {"data": [{"y": [1, 2, 3]}]},
                    "table_data": {"rows": [["secret_row"]]},
                }
            ],
        },
        {
            "id": "art_other",
            "kind": "chart",
            "title": "Other Dataset",
            "dataset": "users.csv",
            "current_version": 1,
            "versions": [],
        },
    ]
    summary = summarize_active_artifacts(arts, current_dataset="orders.csv")
    assert len(summary) == 1
    item = summary[0]
    assert item["id"] == "art_orders"
    assert "figure" not in item
    assert "versions" not in item
    assert "table_data" not in item


def test_fast_mode_uses_llm_research_loop_not_hardcoded_router() -> None:
    table = _synthetic_supply_chain_table()
    provider = _SequenceMockProvider(
        [
            json.dumps(
                {
                    "action": "call_tool",
                    "tool": "profile",
                    "params": {},
                    "goal": "LLM-chosen first step",
                }
            ),
            json.dumps({"action": "finish"}),
            "Verified summary: [[ev_rows]] rows.",
        ]
    )
    res = run_live_research_turn(
        table,
        "Quick overview",
        research_mode="fast",
        use_llm=True,
        llm_provider_factory=lambda: provider,
    )
    assert res["research_mode"] == "fast"
    assert res["plan_mode"] == "llm_research"
    assert len(provider.calls) >= 2
    assert any(s.get("goal") == "LLM-chosen first step" for s in res["timeline"])


def test_timeline_emits_lifecycle_and_separate_plan_exec_durations() -> None:
    table = _synthetic_supply_chain_table()
    provider = _SequenceMockProvider(
        [
            json.dumps(
                {
                    "action": "call_tool",
                    "tool": "profile",
                    "params": {},
                    "goal": "Inspect schema",
                }
            ),
            json.dumps({"action": "finish"}),
            "Verified findings: [[ev_rows]] rows.",
        ]
    )
    chunks = list(
        stream_live_research(
            table,
            "Inspect dataset",
            research_mode="deep",
            use_llm=True,
            llm_provider_factory=lambda: provider,
            heartbeat_interval_s=0.2,
        )
    )
    joined = "".join(chunks)
    assert '"status": "running"' in joined
    assert '"action": "validating"' in joined
    assert '"action": "generating"' in joined
    assert '"plan_duration_ms":' in joined
    assert '"exec_duration_ms":' in joined


def test_e2e_mock_planted_pattern_discovery_and_verified_chart() -> None:
    """Mock E2E scenario: unknown schema → hypothesis → verification → pinned chart."""
    table = _synthetic_supply_chain_table()
    sql = (
        "SELECT hub_region, AVG(delay_hours) AS avg_delay "
        "FROM dataset GROUP BY hub_region ORDER BY avg_delay DESC"
    )
    provider = _SequenceMockProvider(
        [
            json.dumps(
                {
                    "action": "call_tool",
                    "tool": "profile",
                    "params": {},
                    "goal": "Inspect unfamiliar schema",
                    "hypothesis": "Delay hours may vary sharply across hub_region",
                }
            ),
            json.dumps(
                {
                    "action": "call_tool",
                    "tool": "text_to_sql",
                    "params": {"question": "Average delay_hours by hub_region"},
                    "goal": "Verify regional delay spike",
                    "hypothesis": "south hub has the highest mean delay",
                }
            ),
            sql,
            json.dumps(
                {
                    "action": "finish",
                    "evidence_check": "Confirmed south hub delay spike via SQL",
                }
            ),
            "Verified findings: Dataset has [[ev_rows]] rows.\n"
            "```chart-spec\n"
            '{"chart_type": "bar", "data_ref": "text_to_sql", '
            '"title": "Average Delay by Hub Region", '
            '"x_field": "hub_region", "y_fields": ["avg_delay"]}\n'
            "```",
        ]
    )
    res = run_live_research_turn(
        table,
        "Discover why shipments are delayed and visualize it",
        research_mode="deep",
        use_llm=True,
        llm_provider_factory=lambda: provider,
    )
    assert res["research_mode"] == "deep"
    assert len(res["timeline"]) >= 3
    charts = [a for a in res["artifacts"] if a["kind"] == "chart"]
    assert charts
    latest = charts[0]["versions"][-1]
    assert latest.get("verified") is True
    assert latest.get("dataset") == "logistics_synth.csv"
    assert latest.get("source_step_id")


def test_two_calls_same_tool_different_filters_require_explicit_step_id() -> None:
    """Never silently substitute the latest snapshot when two snapshots match."""
    ctx: dict[str, Any] = {
        "source_name": "orders.csv",
        "dataset_fingerprint": "fp_orders_v1",
        "execution_id": "exec_abc",
        "research_scope": "scope_1",
        "result_snapshots": {
            "step_1_1_sql": {
                "step_id": "step_1_1_sql",
                "execution_id": "exec_abc",
                "tool": "text_to_sql",
                "dataset": "orders.csv",
                "dataset_fingerprint": "fp_orders_v1",
                "research_scope": "scope_1",
                "params": {"question": "North orders"},
                "filters": {"region": "north"},
                "sql": "SELECT region, AVG(delay) AS avg_delay WHERE region='north'",
                "columns": ("region", "avg_delay"),
                "row_count": 1,
                "rows": ({"region": "north", "avg_delay": 2.1},),
            },
            "step_2_2_sql": {
                "step_id": "step_2_2_sql",
                "execution_id": "exec_abc",
                "tool": "text_to_sql",
                "dataset": "orders.csv",
                "dataset_fingerprint": "fp_orders_v1",
                "research_scope": "scope_1",
                "params": {"question": "South orders"},
                "filters": {"region": "south"},
                "sql": "SELECT region, AVG(delay) AS avg_delay WHERE region='south'",
                "columns": ("region", "avg_delay"),
                "row_count": 1,
                "rows": ({"region": "south", "avg_delay": 14.8},),
            },
        },
    }
    ambiguous_spec, _ = ChartSpec.from_dict(
        {
            "chart_type": "bar",
            "data_ref": "text_to_sql",
            "title": "Delay by region",
            "x_field": "region",
            "y_fields": ["avg_delay"],
        }
    )
    assert ambiguous_spec is not None
    arts_amb, warn_amb = build_artifacts_from_turn(
        ctx=ctx, chart_specs=[ambiguous_spec], reply_text="test"
    )
    assert not any(a["kind"] == "chart" for a in arts_amb)
    assert any("Ambiguous source" in w for w in warn_amb)

    pinned_spec, _ = ChartSpec.from_dict(
        {
            "chart_type": "bar",
            "data_ref": "text_to_sql",
            "source_step_id": "step_1_1_sql",
            "title": "North delay is 2.1",
            "x_field": "region",
            "y_fields": ["avg_delay"],
        }
    )
    assert pinned_spec is not None
    arts_pin, warn_pin = build_artifacts_from_turn(
        ctx=ctx, chart_specs=[pinned_spec], reply_text="test"
    )
    assert not warn_pin
    chart = next(a for a in arts_pin if a["kind"] == "chart")
    latest = chart["versions"][-1]
    assert latest["source_step_id"] == "step_1_1_sql"
    assert latest["filters"] == {"region": "north"}
    assert latest["figure"]["data"][0]["y"] == [2.1]
    assert latest["verified"] is True


def test_context_aware_claim_validation_strict_pvalue_and_evidence_refs() -> None:
    from aae.agent.artifacts import (
        build_deterministic_highlights,
        validate_chart_text_claims,
    )
    from aae.agent.evidence import EvidenceStore

    store = EvidenceStore()
    store.add(
        "ev_p_val",
        "A/B p-value",
        0.012,
        "ab",
        display="0.012",
        unit="p_value",
    )
    rows = [{"group": "A", "rate": 0.12}, {"group": "B", "rate": 0.15}]

    # Wide universal tolerance (0.05) must NOT allow p = 0.04 when truth is 0.012
    bad_p, _ = ChartSpec.from_dict(
        {
            "chart_type": "bar",
            "data_ref": "ab",
            "title": "Conversion lift (p = 0.04)",
            "x_field": "group",
            "y_fields": ["rate"],
        }
    )
    assert bad_p is not None
    ok_p, issues_p, _ = validate_chart_text_claims(bad_p, rows, evidence_store=store)
    assert ok_p is False
    assert any("tight statistical tolerance" in i for i in issues_p)

    # Unverified CI and significance wording must be rejected when absent
    bad_sig, _ = ChartSpec.from_dict(
        {
            "chart_type": "bar",
            "data_ref": "ab",
            "title": "Statistically significant lift with 95% CI",
            "x_field": "group",
            "y_fields": ["rate"],
        }
    )
    assert bad_sig is not None
    ok_sig, issues_sig, _ = validate_chart_text_claims(bad_sig, rows)
    assert ok_sig is False
    assert any("significance" in i.lower() for i in issues_sig)
    assert any("confidence interval" in i.lower() for i in issues_sig)

    highlights, structured = build_deterministic_highlights(["ev_p_val"], store)
    assert highlights == ["A/B p-value: 0.012 [ab]"]
    assert structured[0]["id"] == "ev_p_val"


def test_same_filename_different_content_isolated_by_fingerprint() -> None:
    from aae.agent.artifacts import compute_dataset_fingerprint

    tbl_a = AnalyticsTable(
        columns=("id", "val"),
        rows=((1, 10.0), (2, 20.0)),
        source_name="orders.csv",
    )
    tbl_b = AnalyticsTable(
        columns=("id", "val"),
        rows=((1, 999.0), (2, 888.0)),
        source_name="orders.csv",
    )
    fp_a = compute_dataset_fingerprint(tbl_a)
    fp_b = compute_dataset_fingerprint(tbl_b)
    fp_sheet = compute_dataset_fingerprint(tbl_a, sheet="Q2")
    assert fp_a != fp_b
    assert fp_a != fp_sheet

    # Cross-dataset snapshot reuse with identical filename must fail
    ctx_b: dict[str, Any] = {
        "source_name": "orders.csv",
        "dataset_fingerprint": fp_b,
        "result_snapshots": {
            "step_a": {
                "step_id": "step_a",
                "tool": "text_to_sql",
                "dataset": "orders.csv",
                "dataset_fingerprint": fp_a,
                "rows": ({"id": 1, "val": 10.0},),
            }
        },
    }
    spec, _ = ChartSpec.from_dict(
        {
            "chart_type": "bar",
            "data_ref": "text_to_sql",
            "source_step_id": "step_a",
            "title": "Orders",
            "x_field": "id",
            "y_fields": ["val"],
        }
    )
    assert spec is not None
    fig, err = validate_and_build_plotly_figure(spec, ctx_b)
    assert fig is None
    assert err is not None and "fingerprint" in err

    # Client-supplied artifact from fp_a is excluded for fp_b and never verified
    client_arts = [
        {
            "id": "art_a",
            "kind": "chart",
            "title": "Old Orders",
            "dataset": "orders.csv",
            "dataset_fingerprint": fp_a,
            "current_version": 1,
            "versions": [{"version": 1, "verified": True, "dataset": "orders.csv"}],
        },
        {
            "id": "art_b",
            "kind": "chart",
            "title": "Current Orders",
            "dataset": "orders.csv",
            "dataset_fingerprint": fp_b,
            "current_version": 1,
            "versions": [
                {
                    "version": 1,
                    "verified": True,
                    "dataset": "orders.csv",
                    "dataset_fingerprint": fp_b,
                }
            ],
        },
    ]
    summary = summarize_active_artifacts(
        client_arts, current_dataset="orders.csv", current_fingerprint=fp_b
    )
    assert len(summary) == 1
    assert summary[0]["id"] == "art_b"
    assert summary[0]["client_supplied"] is True
    assert "verified" not in summary[0]


def test_claim_validation_catches_swapped_groups_and_opposite_conclusions() -> None:
    from aae.agent.artifacts import validate_chart_text_claims
    from aae.agent.evidence import EvidenceStore

    rows = [
        {"hub_region": "north", "avg_delay": 2.2},
        {"hub_region": "south", "avg_delay": 14.2},
    ]
    swapped, _ = ChartSpec.from_dict(
        {
            "chart_type": "bar",
            "data_ref": "text_to_sql",
            "title": "North hub delay reaches 14.2",
            "x_field": "hub_region",
            "y_fields": ["avg_delay"],
        }
    )
    assert swapped is not None
    ok_sw, issues_sw, _ = validate_chart_text_claims(swapped, rows)
    assert ok_sw is False
    assert any("Group-value mismatch" in i and "north" in i for i in issues_sw)

    # Opposite significance conclusion: p=0.25 must reject "statistically significant"
    store_ns = EvidenceStore()
    store_ns.add("ev_p_val", "A/B p-value", 0.25, "ab", display="0.25", unit="p_value")
    store_ns.add("ev_ci_lo", "95% CI low", 0.01, "ab", display="0.01", unit="number")
    store_ns.add("ev_ci_hi", "95% CI high", 0.05, "ab", display="0.05", unit="number")
    opp_pos, _ = ChartSpec.from_dict(
        {
            "chart_type": "bar",
            "data_ref": "ab",
            "title": "Statistically significant lift",
            "x_field": "hub_region",
            "y_fields": ["avg_delay"],
            "evidence_refs": ["ev_missing_ref"],
        }
    )
    assert opp_pos is not None
    ok_pos, issues_pos, _ = validate_chart_text_claims(
        opp_pos, rows, evidence_store=store_ns
    )
    assert ok_pos is False
    assert any("Contradictory statistical significance" in i for i in issues_pos)
    assert any("Unknown evidence reference" in i for i in issues_pos)

    # Opposite significance conclusion: p=0.001 must reject "not significant"
    store_sig = EvidenceStore()
    store_sig.add(
        "ev_p_val", "A/B p-value", 0.001, "ab", display="0.001", unit="p_value"
    )
    opp_neg, _ = ChartSpec.from_dict(
        {
            "chart_type": "bar",
            "data_ref": "ab",
            "title": "Result is not significant",
            "x_field": "hub_region",
            "y_fields": ["avg_delay"],
        }
    )
    assert opp_neg is not None
    ok_neg, issues_neg, _ = validate_chart_text_claims(
        opp_neg, rows, evidence_store=store_sig
    )
    assert ok_neg is False
    assert any("Contradictory statistical significance" in i for i in issues_neg)

    # CI claim with bounds that do NOT match EvidenceStore CI bounds must fail
    bad_ci, _ = ChartSpec.from_dict(
        {
            "chart_type": "bar",
            "data_ref": "ab",
            "title": "95% CI [0.10, 0.20]",
            "x_field": "hub_region",
            "y_fields": ["avg_delay"],
        }
    )
    assert bad_ci is not None
    ok_ci, issues_ci, _ = validate_chart_text_claims(
        bad_ci, rows, evidence_store=store_ns
    )
    assert ok_ci is False
    assert any("CI bounds" in i for i in issues_ci)


def test_dataset_fingerprint_hashes_middle_row_beyond_5000_rows() -> None:
    from aae.agent.artifacts import compute_dataset_fingerprint

    rows_base = [(i, float(i)) for i in range(6000)]
    rows_mid = list(rows_base)
    rows_mid[3000] = (3000, -999999.0)

    tbl_a = AnalyticsTable(
        columns=("id", "val"), rows=tuple(rows_base), source_name="big.csv"
    )
    tbl_b = AnalyticsTable(
        columns=("id", "val"), rows=tuple(rows_mid), source_name="big.csv"
    )
    assert compute_dataset_fingerprint(tbl_a) != compute_dataset_fingerprint(tbl_b)


def test_build_research_payload_propagates_dataset_fingerprint() -> None:
    from aae.agent.artifacts import compute_dataset_fingerprint
    from aae.agent.live_research import _build_research_payload
    from aae.agent.research_runner import ResearchLoopResult

    table = _synthetic_supply_chain_table()
    fp = compute_dataset_fingerprint(table)
    res = ResearchLoopResult(
        plan_mode="llm_research",
        iterations=1,
        ctx={
            "source_name": table.source_name,
            "dataset_fingerprint": fp,
            "execution_id": "exec_123",
            "research_scope": "scope_xyz",
        },
    )
    payload = _build_research_payload(table, res)
    assert payload["dataset_fingerprint"] == fp
    assert payload["execution_id"] == "exec_123"
    assert payload["research_scope"] == "scope_xyz"


def test_planner_uses_512_token_budget_and_handles_finish_reason_length() -> None:
    from aae.agent.research import decide_next_research_step

    usage_events: list[Any] = []

    class _TruncatingProvider:
        provider_name = "ollama"
        model = "qwen2.5:7b"
        is_external = False

        def __init__(self) -> None:
            self.requests: list[LLMRequest] = []

        def generate(self, req: LLMRequest) -> LLMResponse:
            self.requests.append(req)
            return LLMResponse(
                text='{"action": "call_tool", "tool": "profile", "goal": "cut',
                input_tokens=100,
                output_tokens=512,
                finish_reason="length",
            )

    provider = _TruncatingProvider()
    decision, err = decide_next_research_step(
        provider,
        message="Analyze dataset",
        schema={"source_name": "logistics.csv", "columns": []},
        observations=[],
        history=[],
        usage_sink=usage_events.append,
    )
    assert decision is None
    assert err is not None and err.startswith("truncated_json:")
    assert provider.requests[0].num_predict == 512
    assert provider.requests[0].max_tokens == 512
    assert usage_events and usage_events[0].verified is False
    assert "truncated_json" in (usage_events[0].fallback_reason or "")


def test_planner_does_not_mark_malformed_json_as_verified() -> None:
    from aae.agent.research import decide_next_research_step

    usage_events: list[Any] = []

    class _BadJsonProvider:
        provider_name = "ollama"
        model = "qwen2.5:7b"
        is_external = False

        def generate(self, req: LLMRequest) -> LLMResponse:
            return LLMResponse(text="not json at all", input_tokens=50, output_tokens=5)

    decision, err = decide_next_research_step(
        _BadJsonProvider(),
        message="Analyze dataset",
        schema={"source_name": "logistics.csv", "columns": []},
        observations=[],
        history=[],
        usage_sink=usage_events.append,
    )
    assert decision is None
    assert err is not None and err.startswith("malformed_json:")
    assert usage_events and usage_events[0].verified is False


def test_stream_live_research_preserves_actual_fallback_reason() -> None:
    table = _synthetic_supply_chain_table()

    class _TimeoutProvider:
        provider_name = "ollama"
        model = "qwen2.5:7b"
        is_external = False

        def generate(self, req: LLMRequest) -> LLMResponse:
            raise TimeoutError("Ollama timed out after 60s")

    chunks = list(
        stream_live_research(
            table,
            "Investigate delays",
            research_mode="fast",
            use_llm=True,
            llm_provider_factory=lambda: _TimeoutProvider(),
        )
    )
    joined = "".join(chunks)
    assert "timeout:" in joined
    assert "Deterministic tool-grounded agent response." not in joined


def test_research_mode_limits_respect_user_llm_timeout_up_to_global_budget() -> None:
    from aae.agent.models import AgentLimits, research_mode_limits

    base_fast = AgentLimits(timeout_s=90.0, llm_timeout_s=75.0)
    fast = research_mode_limits("fast", base=base_fast)
    assert fast.llm_timeout_s == 75.0
    assert fast.timeout_s == 90.0

    base_deep = AgentLimits(timeout_s=120.0, llm_timeout_s=80.0)
    deep = research_mode_limits("deep", base=base_deep)
    assert deep.llm_timeout_s == 80.0
    assert deep.timeout_s == 120.0

    # Must still cap at global timeout_s when llm_timeout_s exceeds it
    over_budget = AgentLimits(timeout_s=60.0, llm_timeout_s=150.0)
    capped = research_mode_limits("fast", base=over_budget)
    assert capped.llm_timeout_s == 60.0


def test_artifact_matching_prefers_fingerprint_over_temp_filename() -> None:
    from aae.agent.artifacts import summarize_active_artifacts

    arts = [
        {
            "id": "sql_1",
            "kind": "sql",
            "title": "Players retention SQL",
            "dataset": "upload.csv",
            "dataset_fingerprint": "fp_stable_abc123",
            "current_version": 1,
            "versions": [
                {
                    "version": 1,
                    "dataset": "upload.csv",
                    "dataset_fingerprint": "fp_stable_abc123",
                    "sql": "SELECT COUNT(*) FROM dataset",
                }
            ],
        },
        {
            "id": "sql_other",
            "kind": "sql",
            "title": "Different dataset SQL",
            "dataset": "players.csv",
            "dataset_fingerprint": "fp_other_999",
            "current_version": 1,
            "versions": [
                {
                    "version": 1,
                    "dataset": "players.csv",
                    "dataset_fingerprint": "fp_other_999",
                    "sql": "SELECT 1",
                }
            ],
        },
    ]
    kept = summarize_active_artifacts(
        arts,
        current_dataset="players.csv",
        current_fingerprint="fp_stable_abc123",
    )
    assert [a["id"] for a in kept] == ["sql_1"]


def test_build_artifacts_preserves_all_validated_sql_queries_with_provenance() -> None:
    from aae.agent.artifacts import build_artifacts_from_turn

    ctx = {
        "source_name": "players.csv",
        "dataset_fingerprint": "fp_players_01",
        "execution_id": "exec_sql_01",
        "research_scope": "scope_players",
        "workspace_results": {
            "sql_history": [
                {
                    "ok": True,
                    "step_id": "step_1_sql",
                    "engine": "sqlite",
                    "sql": "SELECT COUNT(*) AS n FROM dataset",
                    "result": {"columns": ["n"], "rows": [[100]], "row_count": 1},
                },
                {
                    "ok": False,
                    "step_id": "step_2_sql_bad",
                    "engine": "sqlite",
                    "sql": "SELECT bad_col FROM dataset",
                    "errors": ["no such column"],
                },
                {
                    "ok": True,
                    "step_id": "step_3_sql",
                    "engine": "sqlite",
                    "sql": (
                        "SELECT version, COUNT(*) AS n FROM dataset GROUP BY version"
                    ),
                    "result": {
                        "columns": ["version", "n"],
                        "rows": [["A", 50], ["B", 50]],
                        "row_count": 2,
                    },
                },
            ]
        },
    }
    artifacts, _warnings = build_artifacts_from_turn(
        ctx=ctx, chart_specs=[], reply_text=""
    )
    sql_arts = [a for a in artifacts if a["kind"] == "sql"]
    table_arts = [a for a in artifacts if a["kind"] == "table"]
    assert len(sql_arts) == 2
    assert len(table_arts) == 2
    for art in [*sql_arts, *table_arts]:
        assert art["dataset_fingerprint"] == "fp_players_01"
        assert art["versions"][0]["dataset_fingerprint"] == "fp_players_01"
        assert art["versions"][0]["execution_id"] == "exec_sql_01"
        assert art["versions"][0]["research_scope"] == "scope_players"
        assert art["versions"][0]["source_step_id"] in {"step_1_sql", "step_3_sql"}


def test_budget_exhausted_marks_unverified_and_preserves_sql_artifacts() -> None:
    from aae.agent.evidence import EvidenceStore
    from aae.agent.models import ExecutionBudget
    from aae.agent.research_runner import ResearchLoopResult
    from aae.agent.synthesis import synthesize_research_answer

    class _ExhaustedBudget(ExecutionBudget):
        def is_exhausted(self) -> bool:
            return True

    res = ResearchLoopResult(
        plan_mode="llm_research",
        iterations=2,
        executed_tools=["text_to_sql"],
        ctx={
            "source_name": "players.csv",
            "dataset_fingerprint": "fp_123",
            "workspace_results": {
                "text_to_sql": {
                    "ok": True,
                    "step_id": "step_sql_1",
                    "engine": "sqlite",
                    "sql": (
                        "SELECT version, COUNT(*) AS n FROM dataset GROUP BY version"
                    ),
                    "result": {
                        "columns": ["version", "n"],
                        "rows": [["A", 10], ["B", 12]],
                        "row_count": 2,
                    },
                }
            },
        },
    )

    class _NoCallProvider:
        provider_name = "ollama"
        model = "qwen2.5:7b"
        is_external = False

        def generate(self, req: LLMRequest) -> LLMResponse:
            raise AssertionError("Should not call LLM when budget is exhausted")

    synth = synthesize_research_answer(
        _NoCallProvider(),
        question="Сравни группы A и B",
        result=res,
        store=EvidenceStore(),
        payload={"rows": 22, "columns": 2},
        budget=_ExhaustedBudget(timeout_s=1.0),
    )
    assert synth.mode == "budget_exhausted"
    assert synth.verified is False
    assert synth.used_fallback is True
    assert any(c.status == "warn" for c in synth.checks)


def test_planner_passes_russian_response_language_for_timeline_fields() -> None:
    from aae.agent.research import decide_next_research_step

    captured: list[LLMRequest] = []

    class _CapturingProvider:
        provider_name = "ollama"
        model = "qwen2.5:7b"
        is_external = False

        def generate(self, req: LLMRequest) -> LLMResponse:
            captured.append(req)
            return LLMResponse(
                text='{"action": "call_tool", "tool": "profile", '
                '"goal": "Изучить структуру данных", '
                '"hypothesis": "Есть пропуски в данных", '
                '"rationale": "Сначала профилируем таблицу"}',
                input_tokens=40,
                output_tokens=30,
            )

    decision, err = decide_next_research_step(
        _CapturingProvider(),
        message="Найди аномалии и сравни группы игроков",
        schema={"source_name": "players.csv", "columns": []},
        observations=[],
        history=[],
    )
    assert err is None and decision is not None
    assert captured[0].payload.get("response_language") == "Russian"
    assert "response_language" in captured[0].prompt



def test_segment_snapshot_table_and_unambiguous_execution_chart_reference() -> None:
    rows = [
        {"segment": "A", "count": 2, "mean": 15.0},
        {"segment": "B", "count": 1, "mean": 30.0},
    ]
    ctx = {
        "source_name": "synthetic.csv",
        "dataset_fingerprint": "fp_test",
        "execution_id": "exec_test",
        "result_snapshots": {
            "step_compare": {
                "tool": "segment_compare",
                "dataset": "synthetic.csv",
                "dataset_fingerprint": "fp_test",
                "execution_id": "exec_test",
                "columns": ["segment", "count", "mean"],
                "rows": rows,
                "row_count": 2,
            }
        },
    }
    spec = ChartSpec(
        chart_type="bar",
        data_ref="exec_test",
        title="Mean by segment",
        x_field="segment",
        y_fields=("mean",),
    )
    figure, error = validate_and_build_plotly_figure(spec, ctx)
    assert error is None and figure is not None
    artifacts, warnings = build_artifacts_from_turn(
        ctx=ctx, chart_specs=[spec], reply_text=""
    )
    assert not warnings
    chart = next(a for a in artifacts if a["kind"] == "chart")["versions"][0]
    assert chart["source_step_id"] == "step_compare"
    assert chart["spec"]["data_ref"] == "segment_compare"
    table = next(a for a in artifacts if a["kind"] == "table")["versions"][0]
    assert table["table_data"]["rows"] == [["A", 2, 15.0], ["B", 1, 30.0]]
    assert table["source_step_id"] == "step_compare"

    ctx["result_snapshots"]["step_other"] = dict(
        ctx["result_snapshots"]["step_compare"]
    )
    figure, error = validate_and_build_plotly_figure(spec, ctx)
    assert figure is None and error is not None


def test_chart_source_explicit_step_alias_and_mismatched_tool_rejection() -> None:
    from aae.agent.artifacts import canonical_chart_source

    snapshot = {
        "tool": "group_agg",
        "dataset": "orders.csv",
        "dataset_fingerprint": "fp",
        "execution_id": "exec_current",
        "rows": [{"group": "a", "mean": 20.0}],
    }
    ctx = {
        "source_name": "orders.csv",
        "dataset_fingerprint": "fp",
        "execution_id": "exec_current",
        "result_snapshots": {"step_a": snapshot, "step_b": dict(snapshot)},
    }
    for ref, step_id in (("step_a", None), ("exec_current", "step_a")):
        spec = ChartSpec(
            chart_type="bar", data_ref=ref, source_step_id=step_id,
            title="Mean", x_field="group", y_fields=("mean",),
        )
        pinned = canonical_chart_source(spec, ctx)
        assert pinned.data_ref == "group_agg" and pinned.source_step_id == "step_a"
        figure, error = validate_and_build_plotly_figure(spec, ctx)
        assert figure is not None and error is None

    mismatch = ChartSpec(
        chart_type="bar", data_ref="segment_compare", source_step_id="step_a",
        title="Mean", x_field="group", y_fields=("mean",),
    )
    figure, error = validate_and_build_plotly_figure(mismatch, ctx)
    assert figure is None and error and "does not match tool" in error

    snapshot["execution_id"] = "exec_old"
    stale = ChartSpec(
        chart_type="bar", data_ref="group_agg", source_step_id="step_a",
        title="Mean", x_field="group", y_fields=("mean",),
    )
    figure, error = validate_and_build_plotly_figure(stale, ctx)
    assert figure is None and error and "different execution" in error
