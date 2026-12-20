"""Unit tests for the bounded LangGraph agentic engine and API endpoints."""

from fastapi.testclient import TestClient

from aae.agent import (
    AgentLimits,
    EvidenceStore,
    resolve_evidence_refs,
    run_agent_turn,
    validate_tool_call,
)
from aae.analytics import table_from_mappings
from aae.api.app import create_app


def _sample_rows() -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for i in range(40):
        group = "control" if i < 20 else "treatment"
        ret1 = 1 if (i % 2 == 0) else 0
        ret7 = 1 if (i < 10 or (20 <= i < 28)) else 0
        rows.append(
            {
                "userid": i + 1,
                "version": group,
                "sum_gamerounds": 10 + (i % 7),
                "retention_1": ret1,
                "retention_7": ret7,
            }
        )
    return rows


def test_agent_limits_reject_invalid_values() -> None:
    try:
        AgentLimits(max_iterations=0)
        raise AssertionError("Expected ValueError for max_iterations=0")
    except ValueError:
        pass
    limits = AgentLimits()
    assert limits.max_iterations == 5
    assert limits.max_tool_calls == 10
    assert limits.max_plan_retries == 2
    assert limits.timeout_s == 120.0
    assert limits.max_history == 20


def test_validate_tool_call_blocks_unknown_and_extra_params() -> None:
    call, err = validate_tool_call("ab", {"alpha": 0.05})
    assert err is None
    assert call is not None
    assert call.tool == "ab"
    assert call.params == {"alpha": 0.05}

    bad_tool, bad_err = validate_tool_call("exec_python", {"code": "import os"})
    assert bad_tool is None
    assert bad_err is not None
    assert "not allowed" in bad_err

    bad_param, param_err = validate_tool_call("ab", {"alpha": 1.5})
    assert bad_param is None
    assert param_err is not None

    extra_param, extra_err = validate_tool_call("profile", {"shell": "rm -rf /"})
    assert extra_param is None
    assert extra_err is not None


def test_evidence_store_resolves_and_flags_unverified_refs() -> None:
    store = EvidenceStore()
    store.add("ev_rows", "Rows", 90189, "profile", digits=0)
    store.add("ev_ret_rate", "D7 Retention", 0.1902, "retention", percent=True)

    resolved, unresolved = resolve_evidence_refs(
        "Analyzed [[ev_rows]] rows; D7 is [[ev_ret_rate]] (fake: [[ev_missing]]).",
        store,
    )
    assert "90,189" in resolved
    assert "19.02%" in resolved
    assert "[unverified:ev_missing]" in resolved
    assert unresolved == ["ev_missing"]


def test_run_agent_turn_produces_evidence_and_validation() -> None:
    table = table_from_mappings(_sample_rows(), source_name="players.csv")
    result = run_agent_turn(
        table,
        "Compare A/B groups and retention rate, check SRM",
        limits=AgentLimits(max_iterations=5, max_tool_calls=10, max_plan_retries=2),
    )

    assert result["rows"] == 40
    assert result["columns"] == 5
    assert result["validation_ok"] is True
    assert result["iterations"] >= 1
    assert result["tool_calls_used"] >= 1
    assert any(c["name"] == "evidence_grounding" for c in result["validation"])
    assert any(e["id"] == "ev_rows" for e in result["evidence"])
    assert "[[" not in result["reply"]
    assert "40" in result["reply"]


def test_api_agent_and_stream_endpoints() -> None:
    client = TestClient(create_app())
    csv_bytes = (
        "userid,version,sum_gamerounds,retention_1,retention_7\n"
        + "\n".join(
            f"{i + 1},{'control' if i < 10 else 'treatment'},"
            f"{10 + i % 5},{i % 2},{1 if i % 3 == 0 else 0}"
            for i in range(20)
        )
        + "\n"
    ).encode("utf-8")

    res = client.post(
        "/api/v1/agent",
        files={"file": ("players.csv", csv_bytes, "text/csv")},
        data={"message": "Check A/B experiment and retention", "use_llm": "false"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["rows"] == 20
    assert body["validation_ok"] is True
    assert len(body["evidence"]) > 0

    stream_res = client.post(
        "/api/v1/agent/stream",
        files={"file": ("players.csv", csv_bytes, "text/csv")},
        data={"message": "Check A/B experiment", "use_llm": "false"},
    )
    assert stream_res.status_code == 200
    text = stream_res.text
    for event_name in ("plan", "tool", "validation", "evidence", "token", "done"):
        assert f"event: {event_name}" in text
