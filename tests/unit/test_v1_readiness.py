"""Production readiness audit tests for AAE v1.0.0."""

import math

import pytest

from aae.analytics import (
    check_srm,
    run_autonomous_eda,
    table_from_mappings,
    two_proportion_z_test,
)
from aae.llm.sanitizer import sanitize_autonomous_payload
from aae.reporting import autonomous_report_to_dict
from aae.sql.validator import validate_read_only_sql


def test_autonomous_eda_is_deterministic_on_repeated_runs() -> None:
    rows = [
        {
            "group": "control" if i < 25 else "treatment",
            "converted": 1 if i % 3 == 0 else 0,
            "revenue": 100.0 if i == 49 else 10.0 + (i % 5),
            "d1": 1 if i % 2 == 0 else 0,
        }
        for i in range(50)
    ]
    table = table_from_mappings(rows, source_name="det.csv")
    first = autonomous_report_to_dict(
        run_autonomous_eda(table, question="Check A/B uplift and anomalies")
    )
    second = autonomous_report_to_dict(
        run_autonomous_eda(table, question="Check A/B uplift and anomalies")
    )
    assert first == second


def test_autonomous_eda_handles_empty_dataset_gracefully() -> None:
    table = table_from_mappings([], source_name="empty.csv")
    report = run_autonomous_eda(table, question="Anything weird?")
    assert report.rows == 0
    assert any(f.code == "empty_dataset" for f in report.quality_findings)
    assert report.ab_report is None
    assert report.retention_report is None


def test_two_proportion_z_test_matches_reference_formula() -> None:
    # Control: 20/100 (0.20), Treatment: 35/100 (0.35)
    result = two_proportion_z_test(
        metric="conversion",
        control_group="control",
        treatment_group="treatment",
        control_successes=20,
        control_size=100,
        treatment_successes=35,
        treatment_size=100,
    )
    pooled = 55 / 200
    se = math.sqrt(pooled * (1 - pooled) * (1 / 100 + 1 / 100))
    expected_z = (0.35 - 0.20) / se
    expected_p = math.erfc(abs(expected_z) / math.sqrt(2))

    assert math.isclose(result.control_rate, 0.20, rel_tol=1e-9)
    assert math.isclose(result.treatment_rate, 0.35, rel_tol=1e-9)
    assert math.isclose(result.z_stat, expected_z, rel_tol=1e-9)
    assert math.isclose(result.p_value, expected_p, rel_tol=1e-9)


def test_srm_chi_square_detects_severe_mismatch() -> None:
    result = check_srm({"control": 650, "treatment": 350}, expected_ratio=(0.5, 0.5))
    assert result.status == "mismatch"
    assert result.is_mismatch is True
    assert result.p_value is not None and result.p_value < 0.001


@pytest.mark.parametrize(
    "query",
    [
        "DROP TABLE users",
        "DELETE FROM orders WHERE id = 1",
        "UPDATE metrics SET value = 0",
        "SELECT 1; DROP TABLE users",
        "SELECT load_extension('evil')",
    ],
)
def test_sql_validator_blocks_unsafe_queries(query: str) -> None:
    with pytest.raises(ValueError):
        validate_read_only_sql(query)


def test_autonomous_sanitizer_redacts_obvious_pii_and_paths() -> None:
    payload = {
        "source_name": r"C:\Users\secret\customer_data.csv",
        "question": "Check alice@example.com or +380501234567 in /home/user/data.csv",
        "rows": 10,
        "columns": 2,
        "duplicate_rows": 0,
        "quality_findings": [],
        "anomalies": [],
        "correlations": [],
        "selected_tests": [],
    }
    sanitized = sanitize_autonomous_payload(payload)
    assert sanitized["source_name"] == "customer_data.csv"
    assert "alice@example.com" not in sanitized["question"]
    assert "[redacted-email]" in sanitized["question"]
    assert "+380501234567" not in sanitized["question"]
    assert "[redacted-phone]" in sanitized["question"]
    assert "/home/user/data.csv" not in sanitized["question"]
