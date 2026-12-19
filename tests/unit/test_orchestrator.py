"""Unit tests for the optional LangGraph orchestrator."""

from pathlib import Path

import pytest

pytest.importorskip("langgraph")

from aae.orchestrator import run_analytics_workflow  # noqa: E402


def _write_ab_csv(tmp_path: Path) -> Path:
    path = tmp_path / "ab.csv"
    path.write_text(
        "version,retention_1,retention_7,sum_gamerounds\n"
        "gate_30,1,1,20\n"
        "gate_30,0,0,5\n"
        "gate_30,1,0,12\n"
        "gate_30,0,0,3\n"
        "gate_40,1,1,15\n"
        "gate_40,1,0,8\n"
        "gate_40,0,0,2\n"
        "gate_40,0,0,1\n",
        encoding="utf-8",
    )
    return path


def test_profile_only_and_disabled_llm_fallback(tmp_path: Path) -> None:
    csv_path = _write_ab_csv(tmp_path)
    state = run_analytics_workflow(csv_path, task="profile", summarize=True)

    assert state["errors"] == []
    assert state["executed_steps"] == ["profile", "summarize"]
    assert state["profile_report"] is not None
    assert state["profile_report"]["info"]["rows"] == 8
    assert state["validation_report"] is None
    assert state["ab_report"] is None
    assert state["summary"] is not None
    assert state["summary"]["used_fallback"] is True


def test_profile_validate_ab_and_summary_happy_path(tmp_path: Path) -> None:
    csv_path = _write_ab_csv(tmp_path)
    schema = {
        "name": "players",
        "columns": [
            {"name": "version", "dtype": "str", "nullable": False},
            {"name": "retention_1", "dtype": "int", "min_value": 0, "max_value": 1},
            {"name": "retention_7", "dtype": "int", "min_value": 0, "max_value": 1},
            {"name": "sum_gamerounds", "dtype": "int", "min_value": 0},
        ],
    }
    state = run_analytics_workflow(
        csv_path,
        task="ab",
        schema=schema,
        ab_params={
            "group_column": "version",
            "control_group": "gate_30",
            "treatment_group": "gate_40",
            "proportion_metrics": ("retention_1", "retention_7"),
            "continuous_metrics": ("sum_gamerounds",),
        },
        summarize=True,
    )

    assert state["errors"] == []
    assert state["executed_steps"] == ["profile", "validate", "ab", "summarize"]
    assert state["validation_report"] is not None
    assert state["validation_report"]["is_valid"] is True
    assert state["ab_report"] is not None
    assert state["ab_report"]["srm"]["status"] == "ok"
    assert state["summary"] is not None
    assert state["summary"]["used_fallback"] is True


def test_schema_violation_stops_downstream_analytics(tmp_path: Path) -> None:
    csv_path = _write_ab_csv(tmp_path)
    bad_schema = {
        "name": "players",
        "columns": [
            {"name": "sum_gamerounds", "dtype": "int", "max_value": 5},
        ],
    }
    state = run_analytics_workflow(
        csv_path,
        task="ab",
        schema=bad_schema,
        ab_params={
            "group_column": "version",
            "control_group": "gate_30",
            "treatment_group": "gate_40",
            "proportion_metrics": ("retention_1",),
        },
        summarize=True,
    )

    assert state["errors"] == []
    assert state["executed_steps"] == ["profile", "validate"]
    assert state["validation_report"] is not None
    assert state["validation_report"]["is_valid"] is False
    assert state["ab_report"] is None
    assert state["summary"] is None


def test_retention_workflow(tmp_path: Path) -> None:
    csv_path = _write_ab_csv(tmp_path)
    state = run_analytics_workflow(
        csv_path,
        task="retention",
        retention_params={
            "flag_columns": {"D1": "retention_1", "D7": "retention_7"},
            "cohort_column": "version",
        },
    )

    assert state["errors"] == []
    assert state["executed_steps"] == ["profile", "retention"]
    assert state["retention_report"] is not None
    assert state["retention_report"]["total_users"] == 8
    assert len(state["retention_report"]["overall_windows"]) == 2


def test_invalid_task_and_missing_file_recorded_in_errors(tmp_path: Path) -> None:
    csv_path = _write_ab_csv(tmp_path)
    bad_task = run_analytics_workflow(csv_path, task="invalid_task", summarize=True)

    assert bad_task["executed_steps"] == ["profile"]
    assert len(bad_task["errors"]) == 1
    assert "Invalid task" in bad_task["errors"][0]
    assert bad_task["summary"] is None

    missing = run_analytics_workflow(tmp_path / "missing.csv", task="profile")
    assert missing["executed_steps"] == ["profile"]
    assert len(missing["errors"]) == 1
    assert "FileNotFoundError" in missing["errors"][0]
