"""Unit and integration tests for autonomous EDA, orchestrator, and API."""

from pathlib import Path

from fastapi.testclient import TestClient

from aae.analytics import (
    compute_numeric_correlations,
    detect_anomalies,
    run_autonomous_eda,
    table_from_mappings,
)
from aae.api.app import create_app
from aae.llm import DisabledProvider
from aae.orchestrator import run_autonomous_workflow
from aae.reporting import autonomous_report_to_dict, render_autonomous_markdown


def _sample_ab_rows() -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for i in range(40):
        rows.append(
            {
                "group": "control",
                "converted": 1 if i % 4 == 0 else 0,
                "revenue": 10.0 + (i % 5),
                "sessions": 2 + (i % 5) * 2,
                "d1": 1 if i % 2 == 0 else 0,
                "d7": 1 if i % 4 == 0 else 0,
                "cohort": "2026-12-01" if i < 20 else "2026-12-02",
            }
        )
    for i in range(40):
        revenue = 12.0 + (i % 5)
        if i == 0:
            revenue = 500.0  # injected extreme outlier
        rows.append(
            {
                "group": "treatment",
                "converted": 1 if i % 2 == 0 else 0,
                "revenue": revenue,
                "sessions": 4 + (i % 5) * 2,
                "d1": 1 if i % 2 == 0 else 0,
                "d7": 1 if i % 3 == 0 else 0,
                "cohort": "2026-12-01" if i < 20 else "2026-12-02",
            }
        )
    return rows


def test_detect_anomalies_flags_extreme_outlier() -> None:
    table = table_from_mappings(_sample_ab_rows(), source_name="ab.csv")
    anomalies = detect_anomalies(table)
    assert anomalies
    top = anomalies[0]
    assert top.column == "revenue"
    assert top.iqr_outlier_count >= 1
    assert top.zscore_outlier_count >= 1
    assert 500.0 in top.sample_values


def test_compute_numeric_correlations_finds_strong_pair() -> None:
    rows = [
        {"x": float(i), "y": float(i * 3 + 1), "z": float(i % 3)} for i in range(1, 21)
    ]
    table = table_from_mappings(rows, source_name="corr.csv")
    corrs = compute_numeric_correlations(table)
    assert corrs
    top = corrs[0]
    assert {top.column_a, top.column_b} == {"x", "y"}
    assert top.pearson_r > 0.99
    assert top.strength == "strong"


def test_run_autonomous_eda_selects_and_executes_ab_and_retention() -> None:
    table = table_from_mappings(_sample_ab_rows(), source_name="growth.csv")
    report = run_autonomous_eda(
        table,
        question="Выросла ли конверсия в A/B тесте и есть ли аномалии по выручке?",
    )
    assert report.rows == 80
    assert report.columns == 7
    assert report.ab_report is not None
    assert report.retention_report is not None
    test_ids = {t.test_id: t for t in report.selected_tests}
    assert test_ids["srm_check"].status == "executed"
    assert test_ids["two_proportion_z_test"].status == "executed"
    assert test_ids["cohort_retention"].status == "executed"
    assert test_ids["iqr_anomaly_scan"].status == "executed"
    assert test_ids["srm_check"].priority >= 95

    payload = autonomous_report_to_dict(report)
    assert payload["ab_report"] is not None
    assert payload["retention_report"] is not None
    md = render_autonomous_markdown(report)
    assert "# Autonomous Analysis: growth.csv" in md
    assert "## Analysis Plan" in md
    assert "## Numeric Anomalies" in md


def test_orchestrator_autonomous_workflow_with_fallback_summary(tmp_path: Path) -> None:
    csv_path = tmp_path / "sample.csv"
    csv_path.write_text(
        "group,converted,revenue,d1,d7\n"
        + "\n".join(
            f"{row['group']},{row['converted']},{row['revenue']},{row['d1']},{row['d7']}"
            for row in _sample_ab_rows()
        ),
        encoding="utf-8",
    )
    state = run_autonomous_workflow(
        csv_path,
        question="Check A/B experiment uplift and anomalies",
        summarize=True,
        llm_provider_factory=DisabledProvider,
    )
    assert state["errors"] == []
    assert state["executed_steps"] == ["profile", "autonomous", "summarize"]
    assert state["autonomous_report"] is not None
    assert state["summary"] is not None
    assert state["summary"]["used_fallback"] is True


def test_api_autonomous_endpoint_returns_report_and_fallback_summary() -> None:
    app = create_app(llm_provider_factory=DisabledProvider)
    client = TestClient(app)
    csv_body = "group,converted,revenue,d1,d7\n" + "\n".join(
        f"{row['group']},{row['converted']},{row['revenue']},{row['d1']},{row['d7']}"
        for row in _sample_ab_rows()
    )
    response = client.post(
        "/api/v1/autonomous",
        files={"file": ("growth.csv", csv_body.encode("utf-8"), "text/csv")},
        data={"question": "Evaluate A/B conversion lift", "summarize": "true"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["rows"] == 80
    assert body["anomalies"]
    assert body["ab_report"] is not None
    assert body["retention_report"] is not None
    assert body["summary"]["used_fallback"] is True
