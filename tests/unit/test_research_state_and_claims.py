"""Unit & regression tests for ResearchState, result reuse, completion, and claims."""

from __future__ import annotations

import json
from typing import Any

from aae.agent.claims import (
    StructuredClaim,
    extract_structured_claims,
    render_structured_claims_natural,
    validate_structured_claims,
)
from aae.agent.evidence import EvidenceStore
from aae.agent.models import AgentLimits
from aae.agent.research_runner import run_research_loop
from aae.agent.research_state import ResearchState
from aae.agent.synthesis import synthesize_research_answer
from aae.analytics import AnalyticsTable
from aae.llm.models import LLMRequest, LLMResponse


class _SequenceProvider:
    provider_name = "ollama"
    model = "mock-research"
    is_external = False

    def __init__(self, responses: list[str]) -> None:
        self._responses = list(responses)
        self.requests: list[LLMRequest] = []

    def generate(self, req: LLMRequest) -> LLMResponse:
        self.requests.append(req)
        text = self._responses.pop(0) if self._responses else '{"action":"finish"}'
        return LLMResponse(text=text)


def _sample_table(rows: list[list[Any]] | None = None) -> AnalyticsTable:
    data = rows or [
        ["North", 100.0, 2],
        ["North", 150.0, 3],
        ["South", 80.0, 1],
        ["South", 120.0, 4],
    ]
    return AnalyticsTable(
        columns=["region", "sales", "orders"],
        rows=data,
        source_name="sales.csv",
    )


def test_research_state_isolation_between_datasets_scopes_and_filters() -> None:
    s1 = ResearchState(
        user_goal="Compare sales",
        dataset_fingerprint="fp_a",
        execution_id="exec_1",
        research_scope="scope_1",
    )
    s1.record_action(
        step_id="step_1",
        tool="group_agg",
        params={"group_col": "region", "metric": "sales", "filter": "2024"},
        status="ok",
        summary="North=250, South=200",
        data={"North": 250},
    )
    assert (
        s1.lookup_reusable(
            "group_agg", {"group_col": "region", "metric": "sales", "filter": "2024"}
        )
        is not None
    )
    # Different filter must NOT reuse
    assert (
        s1.lookup_reusable(
            "group_agg", {"group_col": "region", "metric": "sales", "filter": "2025"}
        )
        is None
    )
    # Different dataset fingerprint must NOT reuse
    s2 = ResearchState(
        user_goal="Compare sales",
        dataset_fingerprint="fp_b",
        execution_id="exec_2",
        research_scope="scope_1",
    )
    assert (
        s2.lookup_reusable(
            "group_agg", {"group_col": "region", "metric": "sales", "filter": "2024"}
        )
        is None
    )
    # Different research scope must NOT reuse
    s3 = ResearchState(
        user_goal="Compare sales",
        dataset_fingerprint="fp_a",
        execution_id="exec_3",
        research_scope="scope_2",
    )
    assert (
        s3.lookup_reusable(
            "group_agg", {"group_col": "region", "metric": "sales", "filter": "2024"}
        )
        is None
    )


def test_loop_reuses_identical_call_without_reexecuting_and_allows_finish() -> None:
    table = _sample_table()
    provider = _SequenceProvider(
        [
            json.dumps(
                {
                    "action": "call_tool",
                    "tool": "profile",
                    "params": {},
                    "goal": "Inspect dataset schema",
                }
            ),
            json.dumps(
                {
                    "action": "call_tool",
                    "tool": "profile",
                    "params": {},
                    "goal": "Re-check schema",
                }
            ),
            json.dumps(
                {
                    "action": "finish",
                    "completed_parts": ["Profiled dataset"],
                    "remaining_parts": [],
                    "evidence_sufficient": True,
                    "needs_more_checks": False,
                    "limitations": [],
                }
            ),
        ]
    )
    res = run_research_loop(
        table,
        "Summarize this sales table",
        provider=provider,
        limits=AgentLimits(max_iterations=5, max_tool_calls=5, max_plan_retries=3),
    )
    assert res.plan_mode == "llm_research"
    assert res.executed_tools == ["profile"]
    assert res.duplicates_blocked == 1
    assert any(
        s.get("status") == "reused" and s.get("reused")
        for s in res.timeline_steps
    )
    assert res.research_state is not None
    assert res.research_state.get("reused_calls") == 1
    assert res.completion_assessment is not None
    assert res.completion_assessment.get("evidence_sufficient") is True


def test_loop_marks_incomplete_research_when_remaining_parts_exist() -> None:
    table = _sample_table()
    provider = _SequenceProvider(
        [
            json.dumps({"action": "call_tool", "tool": "profile", "params": {}}),
            json.dumps(
                {
                    "action": "finish",
                    "completed_parts": ["Dataset profiled"],
                    "remaining_parts": ["Cohort retention by region"],
                    "evidence_sufficient": False,
                    "needs_more_checks": True,
                    "limitations": ["No date column available"],
                }
            ),
        ]
    )
    res = run_research_loop(
        table,
        "Compare regional sales and retention",
        provider=provider,
        limits=AgentLimits(max_iterations=4, max_tool_calls=4),
    )
    assert res.plan_mode == "incomplete_research"
    finish_step = res.timeline_steps[-1]
    assert finish_step["status"] == "incomplete_research"
    assert finish_step["remaining_parts"] == ["Cohort retention by region"]
    assert finish_step["limitations"] == ["No date column available"]


def test_loop_guard_stops_repeated_reused_calls() -> None:
    table = _sample_table()
    provider = _SequenceProvider(
        [
            json.dumps({"action": "call_tool", "tool": "profile", "params": {}}),
            json.dumps({"action": "call_tool", "tool": "profile", "params": {}}),
            json.dumps({"action": "call_tool", "tool": "profile", "params": {}}),
            json.dumps({"action": "call_tool", "tool": "profile", "params": {}}),
        ]
    )
    res = run_research_loop(
        table,
        "Profile forever",
        provider=provider,
        limits=AgentLimits(max_iterations=6, max_tool_calls=6, max_plan_retries=1),
    )
    assert res.executed_tools == ["profile"]
    assert res.duplicates_blocked == 2
    assert res.retries == 0
    assert res.plan_mode == "llm_research"


def test_non_sticky_filters_and_incremental_evidence_ids() -> None:
    s = ResearchState(
        user_goal="Mixed filtered and unfiltered checks",
        dataset_fingerprint="fp_x",
        execution_id="exec_x",
        research_scope="scope_x",
    )
    s.record_action(
        step_id="step_1",
        tool="group_agg",
        params={"group_col": "region", "metric": "sales", "filter": "2024"},
        status="ok",
        summary="filtered",
    )
    s.record_action(
        step_id="step_2",
        tool="profile",
        params={},
        status="ok",
        summary="unfiltered profile",
    )
    # Unfiltered profile MUST be retrievable without inheriting filter="2024".
    hit = s.lookup_reusable("profile", {})
    assert hit is not None
    assert hit["filters"] == {}

    # Real run_research_loop populates non-empty evidence_ids on profile.
    table = _sample_table()
    provider = _SequenceProvider(
        [
            json.dumps({"action": "call_tool", "tool": "profile", "params": {}}),
            json.dumps({"action": "call_tool", "tool": "profile", "params": {}}),
            json.dumps({"action": "finish"}),
        ]
    )
    res = run_research_loop(
        table,
        "Check profile",
        provider=provider,
        limits=AgentLimits(max_iterations=5, max_tool_calls=5, max_plan_retries=0),
    )
    assert res.plan_mode == "llm_research"
    assert res.retries == 0
    assert res.research_state is not None
    assert len(res.research_state.get("available_evidence_ids") or []) > 0
    reused_obs = [o for o in res.observations if o.get("reused")]
    assert len(reused_obs) == 1
    assert len(reused_obs[0].get("evidence_ids") or []) > 0


def test_strict_conditions_and_unit_rejection_when_missing_in_evidence() -> None:
    store = EvidenceStore()
    store.add(
        "ev_plain",
        "Total sales",
        450.0,
        "group_agg",
        display="450",
        metric="sales",
        group="All",
        unit=None,
        conditions=None,
    )
    claims = [
        StructuredClaim(
            claim_type="fact",
            text="2024 sales were [[ev_plain]].",
            metric="sales",
            group="All",
            conditions="year=2024",
            evidence_id="ev_plain",
        ),
        StructuredClaim(
            claim_type="fact",
            text="Sales share was [[ev_plain]].",
            metric="sales",
            group="All",
            unit="pct",
            evidence_id="ev_plain",
        ),
    ]
    verified, rejected, _ = validate_structured_claims(claims, store)
    assert verified == []
    assert {r["reason"] for r in rejected} == {"conditions_mismatch", "unit_mismatch"}


def _make_evidence_store() -> EvidenceStore:
    store = EvidenceStore()
    store.add(
        "ev_north",
        "North sales sum",
        250.0,
        "group_agg",
        display="250",
        metric="sales",
        group="North",
        unit="number",
        conditions="year=2024",
    )
    store.add(
        "ev_south",
        "South sales sum",
        200.0,
        "group_agg",
        display="200",
        metric="sales",
        group="South",
        unit="number",
        conditions="year=2024",
    )
    return store


def test_structured_claims_reject_swapped_groups_and_unsupported_numbers() -> None:
    store = _make_evidence_store()
    claims = [
        StructuredClaim(
            claim_type="fact",
            text="North sales totaled [[ev_north]].",
            metric="sales",
            group="North",
            conditions="year=2024",
            evidence_id="ev_north",
            unit="number",
        ),
        StructuredClaim(
            claim_type="fact",
            text="South sales totaled [[ev_north]].",
            metric="sales",
            group="South",
            conditions="year=2024",
            evidence_id="ev_north",
            unit="number",
        ),
        StructuredClaim(
            claim_type="fact",
            text="North sales grew by 999.",
            metric="sales",
            group="North",
            conditions="year=2024",
            evidence_id="ev_north",
            unit="number",
        ),
        StructuredClaim(
            claim_type="hypothesis",
            text="Stronger North performance may reflect higher average order value.",
        ),
        StructuredClaim(
            claim_type="hypothesis",
            text="Conversion could jump by 42% after redesign.",
        ),
    ]
    verified, rejected, checks = validate_structured_claims(claims, store)
    assert len(verified) == 2
    assert len(rejected) == 3
    reasons = {r["reason"] for r in rejected}
    assert "group_mismatch" in reasons
    assert "unsupported_number" in reasons
    assert checks[0].status == "warn"
    rendered = render_structured_claims_natural(verified, lang="en")
    assert "250" in rendered
    assert "**Hypothesis:**" in rendered


def test_extract_and_synthesize_structured_claims_end_to_end() -> None:
    store = _make_evidence_store()
    claims_json = json.dumps(
        {
            "claims": [
                {
                    "claim_type": "fact",
                    "text": "North sales reached [[ev_north]].",
                    "metric": "sales",
                    "group": "North",
                    "conditions": "year=2024",
                    "evidence_id": "ev_north",
                    "unit": "number",
                },
                {
                    "claim_type": "recommendation",
                    "text": (
                        "Test targeted promotions in the South region next quarter."
                    ),
                },
            ]
        }
    )
    fenced = f"```claims\n{claims_json}\n```"
    prose, extracted = extract_structured_claims(fenced)
    assert prose == ""
    assert extracted is not None and len(extracted) == 2

    provider = _SequenceProvider([fenced])
    table = _sample_table()
    loop_res = run_research_loop(
        table,
        "Compare sales by region",
        provider=_SequenceProvider(['{"action":"finish"}']),
    )
    synth = synthesize_research_answer(
        provider,
        question="Compare sales by region",
        result=loop_res,
        store=store,
        payload={"source_name": "sales.csv", "rows": 4, "columns": 3},
    )
    assert synth.verified is True
    assert synth.mode == "llm_synthesis"
    assert len(synth.claims_verified) == 2
    assert synth.claims_rejected == []
    assert "250" in synth.text
    assert "Recommendation:" in synth.text
