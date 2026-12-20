"""Unit tests for the bounded LangGraph agentic engine and API endpoints."""

import pytest
from fastapi.testclient import TestClient

from aae.agent import (
    AgentLimits,
    EvidenceStore,
    parse_llm_tool_plan,
    resolve_evidence_refs,
    run_agent_turn,
    validate_tool_call,
    verify_numeric_claims,
)
from aae.analytics import table_from_mappings
from aae.api.app import create_app
from aae.llm.models import LLMRequest, LLMResponse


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


class _MockLocalProvider:
    name = "mock-ollama"
    model = "qwen2.5:7b"
    is_external = False

    def __init__(self, responses: dict[str, str]) -> None:
        self._responses = responses
        self.tasks: list[str] = []

    def generate(self, request: LLMRequest) -> LLMResponse:
        self.tasks.append(request.task_type)
        text = self._responses.get(request.task_type, "")
        return LLMResponse(text=text, input_tokens=10, output_tokens=10)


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


def test_evidence_store_and_numeric_claim_verifier() -> None:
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

    bad_nums, check = verify_numeric_claims(
        "Analyzed 90,189 rows; fake uplift was 99.9%.", store
    )
    assert "99.9%" in bad_nums
    assert check.status == "warn"

    # Sign mismatch (-5% vs +5%) and unit mismatch (19.02 plain vs 19.02%) must fail.
    store.add("ev_lift_neg", "Metric lift", -0.05, "ab", percent=True)
    sign_bad, sign_check = verify_numeric_claims("Lift was +5.00%.", store)
    assert "+5.00%" in sign_bad
    assert sign_check.status == "warn"
    sign_ok, sign_ok_check = verify_numeric_claims("Lift was -5.00%.", store)
    assert sign_ok == []
    assert sign_ok_check.status == "ok"


def test_llm_planner_and_individual_tool_handlers() -> None:
    parsed, err = parse_llm_tool_plan(
        '```json\n[{"tool": "correlations", "params": {"min_abs_r": 0.9}}]\n```'
    )
    assert err is None
    assert parsed == [{"tool": "correlations", "params": {"min_abs_r": 0.9}}]

    provider = _MockLocalProvider(
        {
            "agent_planner": (
                '[{"tool": "profile", "params": {}}, '
                '{"tool": "correlations", "params": {"min_abs_r": 0.9}}]'
            ),
            "autonomous_summary": "Dataset has 40 rows and hallucinated 77.7% lift.",
        }
    )
    table = table_from_mappings(_sample_rows(), source_name="players.csv")
    result = run_agent_turn(
        table,
        "Check correlations only",
        use_llm=True,
        llm_provider_factory=lambda: provider,
    )

    assert "agent_planner" in provider.tasks
    assert result["plan_mode"] == "llm_planner"
    executed = [t["tool"] for t in result["tools"]]
    assert executed == ["profile", "correlations"]
    assert "ab" not in executed
    assert "retention" not in executed
    # Unverified AI interpretation MUST be replaced by verified fallback.
    assert "77.7%" not in result["reply"]
    assert result["used_fallback"] is True
    num_check = next(
        c for c in result["validation"] if c["name"] == "numeric_claims_check"
    )
    assert num_check["status"] == "warn"
    assert "77.7%" in num_check["message"]


def test_llm_planner_retries_and_falls_back_on_invalid_tool() -> None:
    provider = _MockLocalProvider(
        {
            "agent_planner": '[{"tool": "run_shell", "params": {"cmd": "ls"}}]',
            "autonomous_summary": "Dataset has 40 rows and 5 columns.",
        }
    )
    table = table_from_mappings(_sample_rows(), source_name="players.csv")
    result = run_agent_turn(
        table,
        "Check overview",
        limits=AgentLimits(max_plan_retries=1),
        use_llm=True,
        llm_provider_factory=lambda: provider,
    )
    assert result["retries"] == 1
    assert result["plan_mode"] == "deterministic_fallback"
    assert result["rows"] == 40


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
    assert any(c["name"] == "numeric_claims_check" for c in result["validation"])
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


def test_provider_timeout_skips_retries_and_synthesis() -> None:
    class TimeoutProvider(_MockLocalProvider):
        def generate(self, request: LLMRequest) -> LLMResponse:
            self.tasks.append(request.task_type)
            assert request.timeout_s == 120.0
            raise TimeoutError("simulated timeout")

    provider = TimeoutProvider({})
    result = run_agent_turn(
        table_from_mappings(_sample_rows(), source_name="players.csv"),
        "Check A/B experiment",
        limits=AgentLimits(timeout_s=300, llm_timeout_s=120),
        use_llm=True,
        llm_provider_factory=lambda: provider,
    )
    assert provider.tasks == ["agent_planner"]
    assert result["retries"] == 0
    assert result["plan_mode"] == "deterministic_fallback"
    assert result["used_fallback"] is True
    assert "TimeoutError" in result["fallback_reason"]
    assert result["rows"] == 40


@pytest.mark.parametrize("value", [float("nan"), float("inf"), 0, -1])
def test_invalid_llm_timeout(value: float) -> None:
    with pytest.raises(ValueError):
        AgentLimits(llm_timeout_s=value)


def test_llm_status_and_phase_events(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AAE_OLLAMA_URL", raising=False)
    client = TestClient(create_app())
    assert client.get("/api/v1/llm/status").json()["status"] == "disabled"
    response = client.post(
        "/api/v1/agent/stream",
        files={"file": ("data.csv", b"a,b\n1,2\n3,4\n", "text/csv")},
        data={"message": "Overview", "use_llm": "false"},
    )
    assert response.status_code == 200
    assert response.text.startswith("event: phase")
    for stage in ("planning", "executing_tools", "validating", "interpreting"):
        assert f'"stage": "{stage}"' in response.text
    assert '"elapsed_ms":' in response.text


@pytest.mark.parametrize("question", [
    "Which group had the best retention?",
    "Какая группа показала лучший retention?",
])
def test_group_retention_question_returns_verified_comparison(question: str) -> None:
    class EvidenceProvider(_MockLocalProvider):
        def generate(self, request: LLMRequest) -> LLMResponse:
            raise AssertionError("Group comparisons must not call the model.")

    provider = EvidenceProvider({})
    result = run_agent_turn(
        table_from_mappings(_sample_rows(), source_name="players.csv"),
        question,
        use_llm=True,
        llm_provider_factory=lambda: provider,
    )
    evidence = {item["id"]: item for item in result["evidence"]}
    assert provider.tasks == []
    assert [t["tool"] for t in result["tools"]] == ["profile", "retention"]
    assert evidence["ev_ret_win_0_count"]["value"] == 20
    assert evidence["ev_ret_win_1_count"]["value"] == 18
    assert evidence["ev_ret_cohort_0_name"]["value"] == "control"
    assert evidence["ev_ret_cohort_0_win_1_count"]["value"] == 10
    assert evidence["ev_ret_cohort_1_win_1_count"]["value"] == 8
    assert evidence["ev_ret_win_1_best_names"]["value"] == "control"
    assert "50.00%" in result["reply"]
    assert "40.00%" in result["reply"]
    assert "control" in result["reply"]
    assert "treatment" in result["reply"]
    assert result["validation_ok"]
    assert result["used_fallback"]
    assert "directly from tool evidence" in result["fallback_reason"]


def test_group_retention_reports_insufficient_groups() -> None:
    rows = [{"retention_1": i % 2} for i in range(12)]
    result = run_agent_turn(
        table_from_mappings(rows, source_name="ungrouped.csv"),
        "Which group had better retention?",
    )
    assert "Not enough distinct groups" in result["reply"]
    assert "ev_ret_win_0_count" in {e["id"] for e in result["evidence"]}


def test_group_retention_followup_preserves_comparison() -> None:
    result = run_agent_turn(
        table_from_mappings(_sample_rows(), source_name="players.csv"),
        "Which group should we choose?",
        history=[{"role": "user", "content": "Compare retention by group."}],
    )
    assert "highest retention" in result["full_reply"]
    assert "Matching windows were tested above" in result["full_reply"]
    assert "Do not declare a winner" in result["reply"]


@pytest.mark.parametrize("raw", [
    "[[ev_id,ev_ret_win_0_rate]]",
    "[[ev_id,ev_ret_win_0_rate],[ev_id,ev_ret_win_1_rate]]",
    "ev_ret_win_0_rate",
])
def test_malformed_evidence_reference_is_rejected(raw: str) -> None:
    store = EvidenceStore()
    store.add("ev_ret_win_0_rate", "D1 rate", 0.5, "retention", percent=True)
    _, unresolved = resolve_evidence_refs(raw, store)
    assert "malformed evidence reference" in unresolved


def test_group_aggregation_llm_plan_returns_evidence() -> None:
    provider = _MockLocalProvider({
        "agent_planner": (
            '[{"tool":"group_agg","params":{"group_by":"version",'
            '"metric":"retention_7","agg":"mean"}}]'
        ),
        "autonomous_summary": "Dataset has 40 rows.",
    })
    result = run_agent_turn(
        table_from_mappings(_sample_rows(), source_name="players.csv"),
        "Aggregate the metric by category",
        use_llm=True,
        llm_provider_factory=lambda: provider,
    )
    assert result["workspace_results"]["group_agg"]["groups"][0]["value"] == 0.5
    assert any(e["id"] == "ev_group_0_value" for e in result["evidence"])
    assert result["validation_ok"]
    assert "0.500000" in result["reply"]


def test_short_russian_followups_keep_group_context() -> None:
    provider = _MockLocalProvider({})
    table = table_from_mappings(_sample_rows(), source_name="players.csv")
    history = [{"role": "user", "content": "Какая группа показала лучший retention?"}]
    for question in ("Что посоветуешь выбрать?", "И что лучше выбрать?"):
        result = run_agent_turn(
            table, question, history=history, use_llm=True,
            llm_provider_factory=lambda: provider,
        )
        assert result["validation_ok"]
        assert [t["tool"] for t in result["tools"]] == ["profile", "retention", "ab"]
        assert "Рекомендация" in result["reply"]
        assert "control" in result["reply"]
        history.extend([
            {"role": "user", "content": question},
            {"role": "assistant", "content": result["reply"]},
        ])
    result = run_agent_turn(
        table, "Статистически значима ли эта разница?", history=history,
        use_llm=True, llm_provider_factory=lambda: provider,
    )
    assert [t["tool"] for t in result["tools"]] == ["profile", "retention", "ab"]
    assert provider.tasks == []


def test_failed_tool_does_not_break_sse(monkeypatch: pytest.MonkeyPatch) -> None:
    from aae.agent import graph

    def broken(*args, **kwargs):
        raise AttributeError("private path must not be exposed")

    monkeypatch.setitem(graph.TOOL_HANDLERS, "retention", broken)
    table = table_from_mappings(_sample_rows(), source_name="players.csv")
    events = "".join(graph.stream_agent_live(
        table, "Which group had the best retention?"
    ))
    assert 'event: done' in events
    assert '"validation_ok": false' in events
    assert '"status": "error"' in events
    assert "private path" not in events


def test_unexpected_stream_failure_has_structured_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from aae.agent import graph

    def broken(*args, **kwargs):
        raise RuntimeError("private internal error")

    monkeypatch.setattr(graph, "_stream_agent_live", broken)
    table = table_from_mappings(_sample_rows(), source_name="players.csv")
    events = "".join(graph.stream_agent_live(table, "Overview"))
    assert "event: error" in events
    assert "agent_stream_failed" in events
    assert "private internal error" not in events
    assert "event: done" not in events


def test_recommendation_uses_adjusted_retention_evidence() -> None:
    rows = [
        {
            "userid": i,
            "version": "gate_30" if i < 200 else "gate_40",
            "retention_1": int(i % 2 == 0),
            "retention_7": int(i % 10 < (6 if i < 200 else 3)),
            "is_extreme_outlier": int(i == 5),
            "sum_gamerounds": i % 100,
        }
        for i in range(400)
    ]
    result = run_agent_turn(
        table_from_mappings(rows),
        "Что посоветуешь выбрать?",
        history=[{"role": "user", "content": "Какая группа лучше по retention?"}],
    )
    assert result["validation_ok"]
    assert "Предварительно **gate_30** по D7" in result["reply"]
    assert "-30.00 pp" in result["reply"]
    assert "значимость требует отдельного теста" not in result["reply"]
    assert "is_extreme_outlier" not in result["reply"]
    evidence = {e["id"]: e for e in result["evidence"]}
    assert evidence["ev_ret_ab_matched"]["value"] == "D1, D7"
    assert evidence["ev_ab_prop_1_status"]["value"] == "significant"
    assert evidence["ev_ab_prop_0_status"]["value"] == "not_significant"


def test_percentage_points_are_not_percent_or_plain_units() -> None:
    store = EvidenceStore()
    store.add("ev_diff", "Difference", -0.0082, "ab", display="-0.82 pp")
    assert verify_numeric_claims("-0.82 pp", store)[0] == []
    assert verify_numeric_claims("-0.82%", store)[0] == ["-0.82%"]
    assert verify_numeric_claims("+0.82 pp", store)[0] == ["+0.82 pp"]


def test_contextual_day_followup_reuses_validated_calculations() -> None:
    from aae.agent.memory import AnalysisCache, MemoryScope

    table = table_from_mappings(_sample_rows(), source_name="players.csv")
    memory = MemoryScope(AnalysisCache(), "session-a")
    history = [{"role": "user", "content": "Compare retention by group."}]
    first = run_agent_turn(table, "Which group should we choose?",
                           history=history, memory=memory)
    second = run_agent_turn(table, "А если только D1?", history=history,
                            memory=memory)
    assert first["validation_ok"]
    assert second["validation_ok"]
    assert second["response_mode"] == "compact"
    assert set(second["cached_tools"]) == {"profile", "retention", "ab"}
    assert "**D1:**" in second["reply"]
    assert "**D7:**" not in second["reply"]
    assert "D7" in second["full_reply"]
    assert len(second["reply"]) < len(second["full_reply"])
    isolated = run_agent_turn(
        table, "А если только D1?", history=history,
        memory=MemoryScope(memory.cache, "session-b"),
    )
    assert isolated["cached_tools"] == []


def test_upload_memory_isolated_by_content_and_sheet(tmp_path) -> None:
    from aae.agent.memory import AnalysisCache, upload_scope

    cache = AnalysisCache()
    path = tmp_path / "data.csv"
    path.write_text("a\n1\n")
    token = "a" * 32
    first = upload_scope(cache, token, path, None)
    assert first is not None
    assert upload_scope(cache, token, path, "other") != first
    path.write_text("a\n2\n")
    assert upload_scope(cache, token, path, None) != first
    assert upload_scope(cache, "b" * 32, path, None) != first
    assert upload_scope(cache, None, path, None) is None
