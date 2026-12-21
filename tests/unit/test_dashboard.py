"""Offline tests for server-bound dashboard composition and the live planner."""

from __future__ import annotations

import copy
import json
from dataclasses import replace

import pytest

from aae.agent.artifacts import build_artifacts_from_turn
from aae.agent.dashboard import (
    build_dashboard,
    build_dashboard_artifact,
    dashboard_context,
    parse_dashboard_spec,
)
from aae.agent.live_research import run_live_research_turn, stream_live_research
from aae.agent.models import EvidenceRef
from aae.agent.research import _research_response_schema, parse_research_step
from aae.agent.tools import validate_column_references, validate_tool_call
from aae.analytics import AnalyticsTable
from aae.llm import LLMRequest, LLMResponse


def context() -> dict:
    fact = EvidenceRef(
        id="ev_checked", label="North mean revenue", value=15.0, display="15.00",
        metric="mean(revenue)", group="north", unit="number", source="group_agg",
        execution_id="exec_1", dataset_fingerprint="fp_1", source_step_id="step_1",
    )
    return {
        "source_name": "sales.csv", "execution_id": "exec_1",
        "dataset_fingerprint": "fp_1", "research_scope": "scope_1",
        "step_evidence": {"step_1": (fact,)},
        "result_snapshots": {
            "step_1": {
                "dataset": "sales.csv", "dataset_fingerprint": "fp_1",
                "execution_id": "exec_1", "research_scope": "scope_1",
                "tool": "group_agg", "columns": ["group", "value"],
                "rows": [{"group": "north", "value": 15.0},
                         {"group": "south", "value": 30.0}],
            },
        },
    }


def recipe() -> dict:
    return {
        "title": "Regional revenue",
        "tiles": [
            {"kind": "metric", "evidence_id": "ev_checked", "span": 1},
            {"kind": "chart", "span": 2, "chart_spec": {
                "chart_type": "bar", "title": "Revenue by region",
                "data_ref": "group_agg", "source_step_id": "step_1",
                "x_field": "group", "y_fields": ["value"],
            }},
            {"kind": "table", "span": 2, "data_ref": "group_agg",
             "source_step_id": "step_1", "columns": ["group", "value"]},
        ],
    }


def test_dashboard_uses_actual_verified_values_and_version() -> None:
    ctx = context()
    dashboard, error = build_dashboard(recipe(), ctx)
    assert error is None and dashboard is not None
    metric, chart, table = dashboard["tiles"]
    assert metric["value"] == 15.0 and metric["display"] == "15.00"
    assert chart["figure"]["data"][0]["y"] == [15.0, 30.0]
    assert table["table_data"]["rows"] == [["north", 15.0], ["south", 30.0]]
    assert {tile["source_step_id"] for tile in dashboard["tiles"]} == {"step_1"}
    ctx["dashboard_specs"] = [recipe()]
    artifacts, warnings = build_artifacts_from_turn(
        ctx=ctx, chart_specs=[], reply_text=""
    )
    assert not warnings
    artifact = artifacts[-1]
    assert artifact["kind"] == "dashboard"
    assert artifact["versions"][0]["verified"] is True
    forged = copy.deepcopy(artifact)
    forged["versions"][0]["dashboard"]["tiles"][0]["value"] = 999
    updated, error = build_dashboard_artifact(
        {**recipe(), "target_artifact_id": artifact["id"]}, ctx, [forged], "Refine"
    )
    assert error is None and updated is not None
    assert updated["id"] == artifact["id"] and updated["current_version"] == 2
    assert len(updated["versions"]) == 1
    assert updated["versions"][0]["dashboard"]["tiles"][0]["value"] == 15.0
    forged["dataset_fingerprint"] = "another"
    assert build_dashboard_artifact(
        {**recipe(), "target_artifact_id": artifact["id"]}, ctx, [forged], "Refine"
    )[0] is None


@pytest.mark.parametrize("field", [
    "dataset_fingerprint", "execution_id", "research_scope", "dataset", "tool",
])
def test_invalid_source_rejects_whole_dashboard(field: str) -> None:
    ctx = context()
    ctx["result_snapshots"]["step_1"][field] = "wrong"
    dashboard, error = build_dashboard(recipe(), ctx)
    assert dashboard is None and error


def test_fabricated_metric_unvalidated_snapshot_and_columns_rejected() -> None:
    ctx = context()
    bad = recipe()
    bad["tiles"][0]["value"] = 999
    assert parse_dashboard_spec(bad)[0] is None
    bad = recipe()
    bad["tiles"][0]["evidence_id"] = "ev_fake"
    assert build_dashboard(bad, ctx)[0] is None
    bad = recipe()
    bad["tiles"][2]["columns"] = ["invented"]
    assert build_dashboard(bad, ctx)[0] is None
    bad = recipe()
    bad["tiles"][1]["chart_spec"]["title"] = "Revenue: 99999"
    assert build_dashboard(bad, ctx)[0] is None
    assert build_dashboard(recipe(), {**ctx, "step_evidence": {}})[0] is None
    bad = recipe()
    bad["tiles"][1]["chart_spec"]["figure"] = {"data": []}
    assert parse_dashboard_spec(bad)[0] is None


def test_dashboard_readiness_requires_current_numeric_snapshot() -> None:
    ctx = context()
    assert dashboard_context(ctx, external=False)["ready"] is True
    ctx["result_snapshots"]["step_1"]["rows"] = [{"group": "north", "value": None}]
    assert dashboard_context(ctx, external=False)["ready"] is False
    ctx["result_snapshots"].clear()
    # KPI evidence alone does not make a chart available.
    available = dashboard_context(ctx, external=False)
    assert available["metrics"] and not available["ready"]


def test_dashboard_planning_context_has_no_sql_cell_data_for_remote_models() -> None:
    ctx = context()
    ref = ctx["step_evidence"]["step_1"][0]
    ctx["step_evidence"]["step_1"] = (
        replace(ref, source="sql_query", label="private-key", group="private-key"),
    )
    ctx["result_snapshots"]["step_1"]["tool"] = "sql_query"
    local = dashboard_context(ctx, external=False)
    cloud = dashboard_context(ctx, external=True)
    assert local["metrics"] and cloud["metrics"] == []
    assert "private-key" not in json.dumps(cloud)
    assert cloud["sources"][0]["data_ref"] == "sql_query"
    assert "rows" not in cloud["sources"][0]


def test_column_contract_uses_exact_names_not_aggregation_expressions() -> None:
    schema = _research_response_schema(primary_columns=["region", "revenue"])
    branch = next(
        branch for branch in schema["anyOf"]
        if branch["properties"].get("tool", {}).get("enum") == ["group_agg"]
    )
    props = branch["properties"]["params"]["properties"]
    assert props["metric"]["enum"] == ["region", "revenue"]
    assert props["group_by"]["enum"] == ["region", "revenue"]
    call, error = validate_tool_call(
        "group_agg", {"group_by": "region", "metric": "mean(revenue)"}
    )
    assert error is None and call is not None
    error = validate_column_references(call, ("region", "revenue"))
    assert error and "group_agg.metric" in error and "region, revenue" in error
    call, error = validate_tool_call(
        "group_agg", {"group_by": "region", "metric": "revenue", "agg": "mean"}
    )
    assert error is None and call is not None
    assert validate_column_references(call, ("region", "revenue")) is None


class _DashboardProvider:
    provider_name = "mock"
    model = "mock-dashboard"
    is_external = False

    def __init__(
        self, *, early_attempt: bool = False, invalid_metric: bool = False,
    ) -> None:
        self.plans = 0
        self.early_attempt = early_attempt
        self.invalid_metric = invalid_metric

    def generate(self, request: LLMRequest) -> LLMResponse:
        if request.task_type != "agent_research_step":
            return LLMResponse(
                text="The dashboard compares regional revenue.",
                input_tokens=10, output_tokens=10,
            )
        self.plans += 1
        available = request.payload["dashboard_context"]
        policy = request.payload["execution_policy"]
        actions = [
            branch["properties"]["action"]["enum"][0]
            for branch in (request.response_schema or {}).get("anyOf", [])
        ]
        assert ("design_dashboard" in actions) == available["ready"]
        assert policy["allow_dashboard"] == available["ready"]
        if self.plans == 1:
            assert not available["ready"]
            decision = {"action": "call_tool", "tool": "profile", "params": {}}
        elif self.plans == 2 and self.early_attempt:
            assert not available["ready"]
            # A provider may ignore its structured-output schema. The runtime
            # must reject the premature design and permit further research.
            decision = {"action": "design_dashboard", "dashboard_spec": recipe()}
        elif self.plans == 2 and self.invalid_metric:
            assert "profile" not in request.payload["available_tools"]
            decision = {
                "action": "call_tool", "tool": "group_agg",
                "params": {"group_by": "region", "metric": "mean(revenue)"},
            }
        elif not available["ready"]:
            if self.invalid_metric:
                assert "group_agg.metric" in request.payload["errors_to_fix"][-1]
            decision = {
                "action": "call_tool", "tool": "group_agg",
                "params": {"group_by": "region", "metric": "revenue", "agg": "mean"},
            }
        else:
            metric = next(
                item for item in available["metrics"]
                if item["metric"] == "mean(revenue)"
            )
            source = available["sources"][0]
            dashboard = recipe()
            dashboard["tiles"][0]["evidence_id"] = metric["evidence_id"]
            dashboard["tiles"][1]["chart_spec"]["source_step_id"] = (
                source["source_step_id"]
            )
            dashboard["tiles"][2]["source_step_id"] = source["source_step_id"]
            decision = {
                "action": "design_dashboard", "dashboard_spec": dashboard,
                "finish_after": True,
            }
        return LLMResponse(
            text=json.dumps(decision), input_tokens=10, output_tokens=10
        )


def test_dashboard_action_and_runtime_sync_sse() -> None:
    parsed, error = parse_research_step(json.dumps({
        "action": "design_dashboard", "dashboard_spec": recipe(),
    }))
    assert error is None and parsed is not None
    assert parsed["action"] == "design_dashboard"
    table = AnalyticsTable(
        columns=("region", "revenue"),
        rows=(("north", 10), ("north", 20), ("south", 30)),
        source_name="sales.csv",
    )
    provider = _DashboardProvider(early_attempt=True)
    result = run_live_research_turn(
        table, "Create a dashboard", research_mode="deep",
        llm_provider_factory=lambda: provider,
    )
    dashboard = next(a for a in result["artifacts"] if a["kind"] == "dashboard")
    assert dashboard["versions"][-1]["verified"] is True
    assert any(
        step["action"] == "design_dashboard" and step["status"] == "warn"
        for step in result["timeline"]
    )
    assert any(
        step["action"] == "design_dashboard" and step["status"] == "ok"
        for step in result["timeline"]
    )
    streaming_provider = _DashboardProvider(invalid_metric=True)
    chunks = list(stream_live_research(
        table, "Create a dashboard", research_mode="deep",
        llm_provider_factory=lambda: streaming_provider, heartbeat_interval_s=0.2,
    ))
    artifact_events = [
        json.loads(chunk.split("data: ", 1)[1])
        for chunk in chunks if chunk.startswith("event: artifact\n")
    ]
    assert any(a["kind"] == "dashboard" for a in artifact_events)
