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


def test_scoped_evidence_preserves_filtered_sql_results() -> None:
    from aae.agent.evidence import (
        merge_research_evidence,
        populate_evidence_from_payload,
        scope_step_evidence,
    )

    def make_store(flag: int, value: float) -> EvidenceStore:
        store = EvidenceStore()
        populate_evidence_from_payload(
            store,
            {
                "rows": 4,
                "columns": 3,
                "workspace_results": {
                    "sql_query": {
                        "sql": f"SELECT region, AVG(sales) AS mean FROM dataset "
                        f"WHERE flagged = {flag} GROUP BY region",
                        "columns": ["region", "mean"],
                        "rows": [["North", value]],
                        "row_count": 1,
                    },
                },
            },
            ["sql_query"],
        )
        return store

    first, second = make_store(0, 125.0), make_store(1, 75.0)
    snapshots = {
        "a": scope_step_evidence(
            first, tool="sql_query", step_id="a", execution_id="exec",
            dataset_fingerprint="fp",
        ),
        "b": scope_step_evidence(
            second, tool="sql_query", step_id="b", execution_id="exec",
            dataset_fingerprint="fp",
        ),
        "foreign": scope_step_evidence(
            first, tool="sql_query", step_id="foreign", execution_id="exec",
            dataset_fingerprint="other",
        ),
    }
    merged = merge_research_evidence(
        second, snapshots, execution_id="exec", dataset_fingerprint="fp"
    )
    assert merged.get("ev_sql_query_r0_mean") is None
    refs = [r for r in merged.all() if r.metric == "mean"]
    assert len(refs) == 2
    a, b = refs
    assert a.id != b.id
    assert a.value == 125.0 and b.value == 75.0
    assert a.conditions != b.conditions
    assert all(r.dataset_fingerprint == "fp" for r in refs)
    good = StructuredClaim(
        claim_type="fact", text=f"North mean: [[{a.id}]].",
        metric="mean", group="North", unit="number",
        conditions=a.conditions, evidence_id=a.id,
    )
    wrong_filter = StructuredClaim(
        claim_type="fact", text=f"North mean: [[{a.id}]].",
        metric="mean", group="North", unit="number",
        conditions=b.conditions, evidence_id=a.id,
    )
    wrong_value = StructuredClaim(
        claim_type="fact", text="North mean: 75.0.",
        metric="mean", group="North", unit="number",
        conditions=a.conditions, evidence_id=a.id,
    )
    verified, rejected, _ = validate_structured_claims(
        [good, wrong_filter, wrong_value], merged
    )
    assert len(verified) == 1
    assert {r["reason"] for r in rejected} == {
        "conditions_mismatch", "unsupported_number",
    }


def test_claim_cannot_borrow_significance_from_other_metric() -> None:
    store = EvidenceStore()
    store.add(
        "ev_ab_prop_0_p", "D1 p-value", 0.2, "ab", metric="D1"
    )
    store.add(
        "ev_ab_prop_0_status", "D1 status", "not_significant", "ab"
    )
    store.add(
        "ev_ab_prop_1_status", "D7 status", "significant", "ab"
    )
    positive = StructuredClaim(
        claim_type="fact", text="D1 difference is statistically significant.",
        metric="D1", evidence_id="ev_ab_prop_0_p", unit="number",
    )
    negative = StructuredClaim(
        claim_type="fact", text="D1 difference is not statistically significant.",
        metric="D1", evidence_id="ev_ab_prop_0_p", unit="number",
    )
    verified, rejected, _ = validate_structured_claims(
        [positive, negative], store
    )
    assert len(verified) == 1
    assert rejected[0]["reason"] == "invalid_statistical_conclusion"


def test_claim_cannot_borrow_small_integer_from_other_metric() -> None:
    store = EvidenceStore()
    store.add("ev_a", "North count", 2, "group_agg", group="North", metric="count")
    store.add("ev_b", "South count", 3, "group_agg", group="South", metric="count")
    claim = StructuredClaim(
        claim_type="fact", text="North count is 3.", metric="count",
        group="North", evidence_id="ev_a", unit="number",
    )
    verified, rejected, _ = validate_structured_claims([claim], store)
    assert not verified
    assert rejected[0]["reason"] == "unsupported_number"


def test_loop_preserves_evidence_from_two_sql_steps() -> None:
    from aae.agent.evidence import merge_research_evidence

    sqls = [
        "SELECT region, SUM(sales) AS total FROM dataset GROUP BY region",
        "SELECT region, SUM(sales) AS total FROM dataset WHERE orders > 2 "
        "GROUP BY region",
    ]
    provider = _SequenceProvider([
        json.dumps({
            "action": "call_tool", "tool": "sql_query",
            "params": {"sql": sql}, "goal": "Calculate regional sales",
        })
        for sql in sqls
    ] + ['{"action":"finish"}'])
    result = run_research_loop(
        _sample_table(), "Compare unfiltered and filtered sales totals",
        provider=provider,
        limits=AgentLimits(max_iterations=5, max_tool_calls=5, max_plan_retries=3),
    )
    assert result.executed_tools.count("sql_query") == 2
    snapshots = result.ctx["step_evidence"]
    assert len(snapshots) == 2
    merged = merge_research_evidence(
        EvidenceStore(), snapshots,
        execution_id=result.ctx["execution_id"],
        dataset_fingerprint=result.ctx["dataset_fingerprint"],
    )
    north = [r for r in merged.all() if r.metric == "total" and r.group == "North"]
    assert {r.value for r in north} == {250.0, 150.0}
    assert len({r.id for r in north}) == 2


def test_adaptive_research_continues_when_planner_reports_missing_work() -> None:
    provider = _SequenceProvider([
        '{"action":"call_tool","tool":"profile","params":{}}',
        '{"action":"finish","remaining_parts":["Sales totals"],'
        '"evidence_sufficient":false,"needs_more_checks":true}',
        '{"action":"call_tool","tool":"sql_query","params":'
        '{"sql":"SELECT region, SUM(sales) AS total FROM dataset GROUP BY region"},'
        '"finish_after":true}',
    ])
    result = run_research_loop(
        _sample_table(), "Profile and compare regional sales",
        provider=provider, research_mode="deep",
        limits=AgentLimits(max_iterations=5, max_tool_calls=5),
    )
    assert result.executed_tools == ["profile", "sql_query"]
    assert result.plan_mode == "llm_research"
    assert result.completion_assessment is not None
    assert result.completion_assessment["evidence_sufficient"] is True
    assert any(s["action"] == "finish" and s["status"] == "warn"
               for s in result.timeline_steps)
    assert "unresolved requirements" in str(provider.requests[2].payload)


def test_adaptive_research_stops_repeated_calls_as_incomplete() -> None:
    provider = _SequenceProvider([
        '{"action":"call_tool","tool":"profile","params":{}}',
        '{"action":"call_tool","tool":"profile","params":{}}',
        '{"action":"call_tool","tool":"profile","params":{}}',
    ])
    result = run_research_loop(
        _sample_table(), "Explore the dataset",
        provider=provider, research_mode="deep",
        limits=AgentLimits(max_iterations=5, max_tool_calls=5),
    )
    assert result.executed_tools == ["profile"]
    assert result.duplicates_blocked == 2
    assert result.plan_mode == "research_incomplete"
    assert result.completion_assessment is not None
    assert result.completion_assessment["evidence_sufficient"] is False


def test_fast_chart_policy_is_explicit_and_enforced() -> None:
    from aae.agent.research import _research_response_schema
    from aae.agent.research_runner import requested_chart

    assert not requested_chart("Compare regional sales")
    assert requested_chart("Построй график")
    assert requested_chart("Visualize regional sales")
    assert not requested_chart("Compare sales without charts")
    no_chart = _research_response_schema(allow_charts=False)
    assert all(
        b["properties"]["action"]["enum"] != ["design_chart"]
        for b in no_chart["anyOf"]
    )
    provider = _SequenceProvider([
        '{"action":"call_tool","tool":"profile","params":{}}',
        '{"action":"design_chart","chart_spec":{},"finish_after":true}',
    ])
    result = run_research_loop(
        _sample_table(), "Profile sales", provider=provider, research_mode="fast",
        limits=AgentLimits(max_iterations=2, max_tool_calls=2),
    )
    assert not result.chart_specs
    assert result.executed_tools == ["profile"]
    assert result.plan_mode == "research_incomplete"
    assert provider.requests[0].payload["execution_policy"]["allow_charts"] is False


def test_completion_assessment_resets_after_successful_check() -> None:
    state = ResearchState("Compare regions", "fp", "exec", "scope")
    state.set_completion_assessment({"needs_more_checks": True})
    assert state.is_incomplete
    state.set_completion_assessment({"evidence_sufficient": True})
    assert not state.is_incomplete
    assert not state.open_questions


def test_statistical_repair_receives_actual_diagnostic() -> None:
    from aae.agent.research_runner import ResearchLoopResult

    store = EvidenceStore()
    store.add("ev_north", "North average", 40.0, "group_agg", group="North")
    provider = _SequenceProvider([
        "North is statistically significant at [[ev_north]].",
        "North has an observed average of [[ev_north]].",
    ])
    result = synthesize_research_answer(
        provider, question="Summarize North", store=store,
        result=ResearchLoopResult(
            plan_mode="llm_research", iterations=1, executed_tools=["group_agg"]
        ),
    )
    assert result.verified
    assert result.used_repair
    assert "invalid_statistical_conclusion" in str(
        provider.requests[1].payload["issues_to_fix"]
    )
    assert "statistically significant" not in result.text


def test_requested_chart_missing_is_not_a_completed_turn() -> None:
    from aae.agent.live_research import _record_missing_chart
    from aae.agent.research_runner import ResearchLoopResult

    result = ResearchLoopResult(plan_mode="llm_research", iterations=1)
    assert _record_missing_chart(result, [], "Plot sales")
    assert result.plan_mode == "research_incomplete"
    assert result.completion_assessment is not None
    assert not result.completion_assessment["evidence_sufficient"]
