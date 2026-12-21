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
