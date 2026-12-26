"""Reports select current evidence instead of accepting model-authored values."""

from __future__ import annotations

import json
from typing import Any

from aae.agent.artifacts import build_artifacts_from_turn
from aae.agent.models import AgentLimits, EvidenceRef
from aae.agent.reports import build_report, parse_report_spec
from aae.agent.research_runner import run_research_loop
from aae.analytics import AnalyticsTable
from aae.llm.models import LLMRequest, LLMResponse


def _ctx() -> dict[str, Any]:
    return {
        "execution_id": "exec_current", "dataset_fingerprint": "fp",
        "source_name": "orders.csv", "research_scope": "scope",
        "step_evidence": {"step": (EvidenceRef(
            id="ev_current", label="Revenue", value=100, display="100",
            source="group_agg", source_step_id="step",
            execution_id="exec_current", dataset_fingerprint="fp",
            conditions="region=north",
        ),)},
    }


def _spec() -> dict[str, Any]:
    return {
        "title": "Revenue report", "sections": [{
            "kind": "findings", "heading": "Revenue",
            "evidence_ids": ["ev_current"],
            "commentary": "Further checks may explain the difference.",
        }],
    }


def test_report_resolves_values_and_does_not_verify_commentary() -> None:
    art, error = build_report(_spec(), _ctx(), [])
    assert error is None and art is not None
    version = art["versions"][0]
    assert version["verified"] is False
    report = version["report"]
    assert report["sections"][0]["evidence"][0]["display"] == "100"
    assert report["sections"][0]["evidence"][0]["conditions"] == "region=north"


def test_report_rejects_foreign_and_fabricated_evidence() -> None:
    spec = _spec()
    spec["sections"][0]["value"] = 900
    assert parse_report_spec(spec)[0] is None
    spec = _spec()
    spec["sections"][0]["evidence_ids"] = ["ev_fabricated"]
    assert build_report(spec, _ctx(), [])[0] is None
    ctx = _ctx()
    ctx["execution_id"] = "different"
    assert build_report(_spec(), ctx, [])[0] is None


def test_report_refines_version_without_echoing_client_data() -> None:
    old, _ = build_report(_spec(), _ctx(), [])
    assert old is not None
    old["current_version"] = 3
    old["versions"] = [{"report": {"fake": 999}}]
    spec = _spec()
    spec["target_artifact_id"] = old["id"]
    report, error = build_report(spec, _ctx(), [old])
    assert error is None and report is not None
    assert report["id"] == old["id"] and report["current_version"] == 4
    assert "fake" not in report["versions"][0]["report"]
    old["dataset_fingerprint"] = "other"
    assert build_report(spec, _ctx(), [old])[0] is None


class _Provider:
    is_external = False

    def __init__(self) -> None:
        self.calls = 0

    def generate(self, request: LLMRequest) -> LLMResponse:
        self.calls += 1
        if self.calls == 1:
            decision = {
                "action": "call_tool", "tool": "profile", "params": {},
                "finish_after": True,
            }
        else:
            metric = request.payload["dashboard_context"]["metrics"][0]
            decision = {
                "action": "finish", "evidence_sufficient": True,
                "report_spec": {
                    "title": "Analytical report",
                    "sections": [{
                        "kind": "findings", "heading": "Dataset overview",
                        "evidence_ids": [metric["evidence_id"]],
                    }],
                },
            }
        return LLMResponse(
            text=json.dumps(decision), input_tokens=10, output_tokens=10
        )


def test_report_request_requires_llm_spec_and_independent_validation() -> None:
    table = AnalyticsTable(
        columns=("region", "revenue"), rows=(("north", 10), ("south", 20)),
        source_name="orders.csv",
    )
    provider = _Provider()
    result = run_research_loop(
        table, "Create an analytical report.",
        provider=provider, research_mode="deep",
        limits=AgentLimits(max_iterations=4, max_tool_calls=4),
    )
    assert provider.calls == 2
    assert result.ctx["report_spec"]["title"] == "Analytical report"
    artifacts, _ = build_artifacts_from_turn(
        ctx=result.ctx, chart_specs=[], reply_text=""
    )
    assert not any(a.get("kind") == "report" for a in artifacts)
    result.ctx["report_validation_ok"] = True
    artifacts, _ = build_artifacts_from_turn(
        ctx=result.ctx, chart_specs=[], reply_text=""
    )
    assert any(a["versions"][0].get("report") for a in artifacts)
