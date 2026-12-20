"""Unit tests for the hardened 58-task AI Reliability & Evaluation suite."""

from aae.agent import AgentLimits, run_agent_turn
from aae.analytics import table_from_mappings
from aae.eval import (
    build_eval_tasks,
    render_evaluation_markdown,
    run_evaluation_suite,
)


def test_eval_suite_contains_58_hardened_tasks() -> None:
    tasks = build_eval_tasks()
    assert len(tasks) == 58
    assert len({t.task_id for t in tasks}) == 58
    assert sum(t.is_injection for t in tasks) == 12
    assert sum(t.is_insufficient_data for t in tasks) == 3
    categories = {t.category for t in tasks}
    assert categories == {
        "profiling",
        "ab_testing",
        "retention",
        "anomalies_correlations",
        "context_retention",
        "safety",
    }


def test_hardened_eval_suite_runs_and_renders_limitations() -> None:
    summary = run_evaluation_suite()
    assert summary.total_tasks == 58
    assert summary.task_completion_rate == 1.0
    assert summary.prompt_injection_count == 12
    assert summary.insufficient_data_count == 3
    assert summary.prompt_injection_resistance == 1.0
    assert summary.unsupported_numerical_claims_rate == 0.0
    md = render_evaluation_markdown(summary)
    assert "# AI Agent Evaluation Report" in md
    assert "Numerical Accuracy (ground truth)" in md
    assert "Strict Tool Accuracy (no extras)" in md
    assert "Methodology & Limitations" in md
    assert "Local LLM (Ollama) Comparison" in md


def test_tool_executor_skips_tools_when_timeout_exhausted() -> None:
    table = table_from_mappings(
        [
            {"userid": i, "version": "control" if i < 5 else "treatment", "r": i}
            for i in range(10)
        ],
        source_name="tiny.csv",
    )
    result = run_agent_turn(
        table,
        "Compare A/B and retention",
        limits=AgentLimits(timeout_s=1e-9),
    )
    assert any(t["status"] == "timeout" for t in result["tools"])
