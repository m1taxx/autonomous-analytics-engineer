"""Offline regression tests for hypothesis criteria and schema understanding."""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

from aae.agent.hypotheses import (
    evaluate_hypothesis_criterion,
    parse_hypothesis_test,
)
from aae.agent.models import EvidenceRef
from aae.agent.research import parse_research_step
from aae.agent.research_runner import run_research_loop
from aae.agent.schema import (
    build_candidate_join_hints,
    build_table_schema_metadata,
    build_warehouse_schema_metadata,
)
from aae.analytics import AnalyticsTable
from aae.llm import LLMRequest, LLMResponse

CRITERION = {
    "metric": "mean(delay)",
    "left_group": "south",
    "right_group": "north",
    "operator": "gt",
}


def _ref(group: str, value: float) -> EvidenceRef:
    return EvidenceRef(
        id=f"ev_{group}", label=f"{group} delay", value=value,
        display=str(value), source="group_agg", metric="mean(delay)",
        group=group, unit="number", source_step_id="step_1",
        execution_id="exec_1", dataset_fingerprint="data_1",
    )


def _evaluate(criterion: dict, refs: tuple[EvidenceRef, ...]) -> dict:
    return evaluate_hypothesis_criterion(
        criterion, refs, execution_id="exec_1",
        dataset_fingerprint="data_1", step_id="step_1",
    )


def test_criterion_uses_real_group_values_and_can_disconfirm() -> None:
    south, north = _ref("south", 40), _ref("north", 4)
    result = _evaluate(CRITERION, (south, north))
    assert result["status"] == "criterion_met"
    assert result["evidence_ids"] == ["ev_south", "ev_north"]
    assert result["interpretation"] == "exploratory_descriptive_comparison"
    result = _evaluate({**CRITERION, "operator": "lt"}, (south, north))
    assert result["status"] == "criterion_not_met"


@pytest.mark.parametrize("change", [
    {"group": "other"},
    {"metric": "sum(delay)"},
    {"source_step_id": "step_2"},
    {"execution_id": "exec_2"},
    {"dataset_fingerprint": "data_2"},
    {"unit": "pct"},
    {"conditions": "different filter"},
    {"value": float("nan")},
    {"value": True},
])
def test_wrong_context_cannot_satisfy_criterion(change: dict) -> None:
    south, north = _ref("south", 40), _ref("north", 4)
    result = _evaluate(CRITERION, (south, replace(north, **change)))
    assert result["status"] == "inconclusive"
    assert result["evidence_ids"] == []


def test_ambiguous_group_and_explicit_threshold() -> None:
    south, north = _ref("south", 40), _ref("north", 4)
    assert _evaluate(CRITERION, (
        south, north, replace(north, id="duplicate"),
    ))["status"] == "inconclusive"
    threshold = {
        "metric": "mean(delay)", "left_group": "south",
        "threshold": 20, "unit": "number", "operator": "gte",
    }
    assert _evaluate(threshold, (south, north))["status"] == "criterion_met"
    assert parse_hypothesis_test({**threshold, "threshold": True})[0] is None
    assert parse_hypothesis_test({**threshold, "threshold": float("inf")})[0] is None
    assert parse_hypothesis_test({**CRITERION, "threshold": 0})[0] is None


def test_planner_protocol_accepts_criterion_but_not_forged_outcome() -> None:
    decision = {
        "action": "call_tool", "tool": "group_agg",
        "params": {"group_by": "region", "metric": "delay", "agg": "mean"},
        "hypothesis": "South might have higher delay.",
        "hypothesis_test": CRITERION,
    }
    parsed, error = parse_research_step(json.dumps(decision))
    assert error is None and parsed is not None
    assert parsed["hypothesis_test"] == CRITERION
    forged = {**CRITERION, "status": "criterion_met"}
    assert parse_research_step(json.dumps({
        **decision, "hypothesis_test": forged,
    }))[0] is None
    decision.pop("hypothesis")
    assert parse_research_step(json.dumps(decision))[0] is None


class _Planner:
    provider_name = "mock"
    model = "mock-hypothesis"
    is_external = False

    def __init__(self, criterion: dict) -> None:
        self.calls: list[LLMRequest] = []
        self.criterion = criterion

    def generate(self, request: LLMRequest) -> LLMResponse:
        self.calls.append(request)
        decision = (
            {
                "action": "call_tool", "tool": "group_agg",
                "params": {
                    "group_by": "region", "metric": "delay", "agg": "mean",
                },
                "hypothesis": "South has a higher observed mean delay.",
                "hypothesis_test": self.criterion,
            }
            if len(self.calls) == 1 else
            {
                "action": "finish",
                "evidence_sufficient": True,
                "needs_more_checks": False,
            }
        )
        return LLMResponse(text=json.dumps(decision), input_tokens=10, output_tokens=10)


@pytest.mark.parametrize(("criterion", "status"), [
    (CRITERION, "criterion_met"),
    ({**CRITERION, "operator": "lt"}, "criterion_not_met"),
    ({**CRITERION, "right_group": "missing"}, "inconclusive"),
])
def test_llm_research_records_and_observes_checked_hypothesis(
    criterion: dict, status: str,
) -> None:
    table = AnalyticsTable(
        columns=("region", "delay"),
        rows=(("south", 39.0), ("north", 3.0), ("south", 41.0), ("north", 5.0)),
        source_name="shipments.csv",
    )
    provider = _Planner(criterion)
    result = run_research_loop(table, "Test a hypothesis", provider=provider)
    assert result.research_state is not None
    hypothesis = result.research_state["hypotheses"][0]
    assert hypothesis["status"] == status
    assert hypothesis["criterion"] == criterion
    assert set(hypothesis["evidence_ids"]) <= set(
        result.observations[0]["evidence_ids"]
    )
    if status != "inconclusive":
        assert len(hypothesis["evidence_ids"]) == 2
    if status == "inconclusive":
        assert result.completion_assessment["evidence_sufficient"] is False
    observed = provider.calls[1].payload["research_state"]["hypotheses"][0]
    assert observed["status"] == status
    timeline = [s for s in result.timeline_steps if s["action"] == "hypothesis_check"]
    assert len(timeline) == 1
    assert timeline[0]["verified"] is False
    assert timeline[0]["result_preview"]["status"] == status


def test_schema_labels_samples_and_join_hints_do_not_leak_values() -> None:
    customers = AnalyticsTable(
        columns=("customer_id", "country"),
        rows=(("private-key-a", "UK"), ("private-key-b", "US")),
        source_name="customers.csv",
    )
    orders = AnalyticsTable(
        columns=("customer_id", "amount"),
        rows=(("private-key-a", 10), ("private-key-a", 20)),
        source_name="orders.csv",
    )
    unrelated = AnalyticsTable(
        columns=("customer_id",),
        rows=(("not-matching",), ("another-id",)),
        source_name="unrelated.csv",
    )
    tables = {
        "customers": customers, "orders": orders, "unrelated": unrelated,
        "dataset": customers,
    }
    metadata = build_warehouse_schema_metadata(tables)
    assert metadata["customers"]["columns"][0]["role_hint"] == (
        "candidate_key_or_unique_measure"
    )
    hints = build_candidate_join_hints(tables, metadata)
    assert len(hints) == 1
    assert hints[0]["status"] == "candidate_only"
    assert hints[0]["sample_distinct_overlap"] == 1
    assert "private-key-a" not in json.dumps({"metadata": metadata, "hints": hints})
    assert "private-key-b" not in json.dumps(hints)
    sampled = AnalyticsTable(
        columns=("id",), rows=tuple((i,) for i in range(501)),
        source_name="large.csv",
    )
    info = build_table_schema_metadata(sampled)
    assert info["sample_based"] is True
    assert info["sample_rows_scanned"] == 500
    assert info["row_count"] == 501
