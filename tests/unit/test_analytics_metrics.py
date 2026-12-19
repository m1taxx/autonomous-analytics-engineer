"""Unit tests for deterministic retention, cohort, and A/B analytics metrics."""

from pathlib import Path

import pytest

from aae.analytics import (
    AnalyticsTable,
    adjust_p_values,
    check_srm,
    compute_cohort_retention,
    compute_retention_from_flags,
    evaluate_ab_experiment,
    load_analytics_table,
    mann_whitney_u_test,
    table_from_mappings,
    table_from_query_result,
    two_proportion_z_test,
)
from aae.sql.models import QueryResult

COOKIE_CATS_PATH = Path(r"C:\my_projects\cookie-cats-ab-test\data\players.csv")


def test_table_from_query_result_is_immutable() -> None:
    qr = QueryResult(
        columns=("userid", "version", "retention_1"),
        rows=((1, "gate_30", 1), (2, "gate_40", 0)),
        row_count=2,
        truncated=False,
        execution_ms=1.2,
        dialect="sqlite",
    )
    table = table_from_query_result(qr)
    assert isinstance(table, AnalyticsTable)
    assert table.columns == ("userid", "version", "retention_1")
    assert table.rows == ((1, "gate_30", 1), (2, "gate_40", 0))
    assert table.source_name == "sql:sqlite"


def test_load_analytics_table_from_csv(tmp_path: Path) -> None:
    csv_path = tmp_path / "sample.csv"
    csv_path.write_text(
        "user_id,cohort,retention_1,retention_7\n"
        "1,2026-01-01,1,0\n"
        "2,2026-01-01,1,1\n"
        "3,2026-01-02,0,0\n",
        encoding="utf-8",
    )
    table = load_analytics_table(csv_path)
    assert table.source_name == "sample.csv"
    assert len(table.rows) == 3
    assert table.columns == ("user_id", "cohort", "retention_1", "retention_7")


def test_missing_required_column_raises_value_error() -> None:
    table = table_from_mappings([{"user_id": 1}])
    with pytest.raises(ValueError, match="retention_1"):
        compute_retention_from_flags(table, ["retention_1"])


def test_compute_retention_from_flags_and_empty_cohort() -> None:
    table = table_from_mappings(
        [
            {"cohort": "A", "retention_1": 1, "retention_7": 1},
            {"cohort": "A", "retention_1": 1, "retention_7": 0},
            {"cohort": "B", "retention_1": 0, "retention_7": 0},
        ],
        source_name="flags",
    )
    report = compute_retention_from_flags(
        table,
        {"D1": "retention_1", "D7": "retention_7"},
        cohort_column="cohort",
        expected_cohorts=("A", "B", "C"),
    )
    assert report.total_users == 3
    assert report.overall_windows[0].label == "D1"
    assert report.overall_windows[0].retained_count == 2
    assert report.overall_windows[0].rate == pytest.approx(2 / 3)

    by_cohort = {c.cohort_key: c for c in report.cohorts}
    assert by_cohort["A"].windows[0].rate == pytest.approx(1.0)
    assert by_cohort["A"].windows[1].rate == pytest.approx(0.5)
    assert by_cohort["B"].windows[0].rate == pytest.approx(0.0)
    assert by_cohort["C"].is_empty is True
    assert by_cohort["C"].windows[0].rate is None


def test_compute_cohort_retention_with_dates_and_empty_cohort() -> None:
    table = table_from_mappings(
        [
            {"user_id": "u1", "cohort_date": "2026-01-01", "event_date": "2026-01-01"},
            {"user_id": "u1", "cohort_date": "2026-01-01", "event_date": "2026-01-02"},
            {"user_id": "u1", "cohort_date": "2026-01-01", "event_date": "2026-01-08"},
            {"user_id": "u2", "cohort_date": "2026-01-01", "event_date": "2026-01-02"},
            # duplicate event for same user/day
            {"user_id": "u2", "cohort_date": "2026-01-01", "event_date": "2026-01-02"},
        ]
    )
    report = compute_cohort_retention(
        table,
        user_column="user_id",
        cohort_column="cohort_date",
        event_column="event_date",
        windows=(1, 7),
        expected_cohorts=("2026-01-01", "2026-01-02"),
    )
    by_cohort = {c.cohort_key: c for c in report.cohorts}
    assert by_cohort["2026-01-01"].cohort_size == 2
    assert by_cohort["2026-01-01"].windows[0].retained_count == 2
    assert by_cohort["2026-01-01"].windows[0].rate == pytest.approx(1.0)
    assert by_cohort["2026-01-01"].windows[1].retained_count == 1
    assert by_cohort["2026-01-01"].windows[1].rate == pytest.approx(0.5)
    assert by_cohort["2026-01-02"].is_empty is True
    assert by_cohort["2026-01-02"].windows[0].rate is None


def test_srm_statuses() -> None:
    ok_res = check_srm({"control": 5000, "treatment": 5020})
    assert ok_res.status == "ok"
    assert not ok_res.is_borderline
    assert not ok_res.is_mismatch

    borderline_res = check_srm({"gate_30": 44700, "gate_40": 45489})
    assert borderline_res.status == "borderline"
    assert borderline_res.is_borderline is True
    assert borderline_res.is_mismatch is False
    assert borderline_res.p_value == pytest.approx(0.0086, abs=0.0005)

    mismatch_res = check_srm({"control": 4500, "treatment": 5500})
    assert mismatch_res.status == "mismatch"
    assert mismatch_res.is_mismatch is True

    empty_res = check_srm({"control": 0, "treatment": 0})
    assert empty_res.status == "insufficient_data"


def test_two_proportion_z_test_and_zero_variance() -> None:
    res = two_proportion_z_test(450, 1000, 500, 1000, metric="conv")
    assert res.control_rate == pytest.approx(0.45)
    assert res.treatment_rate == pytest.approx(0.50)
    assert res.absolute_diff == pytest.approx(0.05)
    assert res.p_value is not None and res.p_value < 0.05
    assert res.significant is True

    zero_var = two_proportion_z_test(0, 100, 0, 100)
    assert zero_var.z_stat == 0.0
    assert zero_var.p_value == 1.0


def test_mann_whitney_u_with_ties_and_outliers() -> None:
    control = [1.0, 2.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0]
    treatment = [2.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 1000.0]
    res = mann_whitney_u_test(control, treatment, metric="rounds")
    assert res.u_stat is not None
    assert res.z_stat is not None
    assert res.p_value is not None
    assert res.outlier_count >= 1
    assert res.outlier_max == 1000.0
    assert "outliers_detected" in res.flags

    identical = mann_whitney_u_test([5.0, 5.0, 5.0], [5.0, 5.0, 5.0])
    assert identical.z_stat == 0.0
    assert identical.p_value == 1.0


def test_multiple_testing_adjustments() -> None:
    raw = [0.0016, 0.0509, 0.0744]
    holm = adjust_p_values(raw, method="holm")
    assert holm == pytest.approx((0.0048, 0.1018, 0.1018), abs=1e-4)

    bonf = adjust_p_values(raw, method="bonferroni")
    assert bonf == pytest.approx((0.0048, 0.1527, 0.2232), abs=1e-4)


@pytest.mark.skipif(
    not COOKIE_CATS_PATH.exists(),
    reason="Cookie Cats dataset not present locally",
)
def test_cookie_cats_real_dataset_metrics() -> None:
    table = load_analytics_table(COOKIE_CATS_PATH)
    report = evaluate_ab_experiment(
        table,
        group_column="version",
        control_group="gate_30",
        treatment_group="gate_40",
        proportion_metrics=("retention_1", "retention_7"),
        continuous_metrics=("sum_gamerounds",),
        correction_method="holm",
    )

    assert report.srm.status == "borderline"
    assert "srm_borderline" in report.flags
    assert "outliers_detected" in report.flags
    assert report.srm.p_value == pytest.approx(0.0086, abs=0.0005)

    prop_by_metric = {r.metric: r for r in report.proportion_tests}
    d1 = prop_by_metric["retention_1"]
    d7 = prop_by_metric["retention_7"]
    assert d1.control_rate == pytest.approx(0.4482, abs=0.0005)
    assert d1.treatment_rate == pytest.approx(0.4423, abs=0.0005)
    assert d1.p_value == pytest.approx(0.0744, abs=0.001)
    assert d1.significant is False

    assert d7.control_rate == pytest.approx(0.1902, abs=0.0005)
    assert d7.treatment_rate == pytest.approx(0.1820, abs=0.0005)
    assert d7.p_value == pytest.approx(0.0016, abs=0.0005)
    assert d7.adjusted_p_value == pytest.approx(0.0047, abs=0.0005)
    assert d7.significant is True

    mw = report.continuous_tests[0]
    assert mw.control_median == pytest.approx(17.0)
    assert mw.treatment_median == pytest.approx(16.0)
    assert mw.p_value == pytest.approx(0.0509, abs=0.001)
    assert mw.outlier_max == 49854.0
    assert "outliers_detected" in mw.flags
    assert "borderline_result" in mw.flags


@pytest.mark.parametrize(
    "counts",
    [
        {"control": -1, "treatment": 2},
        {"control": True, "treatment": 2},
        {"control": 1.5, "treatment": 2},
    ],
)
def test_srm_rejects_invalid_observed_counts(counts: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        check_srm(counts)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "ratio", [(float("nan"), 1.0), (float("inf"), 1.0), (0.0, 1.0)]
)
def test_srm_rejects_invalid_expected_ratios(ratio: tuple[float, float]) -> None:
    with pytest.raises(ValueError):
        check_srm({"control": 10, "treatment": 10}, expected_ratio=ratio)


@pytest.mark.parametrize("alpha", [0.0, 1.0, float("nan"), float("inf")])
def test_ab_tests_reject_invalid_alpha(alpha: float) -> None:
    with pytest.raises(ValueError):
        two_proportion_z_test(1, 10, 2, 10, alpha=alpha)
    with pytest.raises(ValueError):
        mann_whitney_u_test([1.0], [2.0], alpha=alpha)


@pytest.mark.parametrize(
    "args",
    [
        (-1, 10, 2, 10),
        (11, 10, 2, 10),
        (1, 10, -1, 10),
        (1, 10, 11, 10),
        (1, -1, 0, 10),
        (True, 10, 0, 10),
    ],
)
def test_two_proportion_rejects_invalid_counts(args: tuple[object, ...]) -> None:
    with pytest.raises(ValueError):
        two_proportion_z_test(*args)  # type: ignore[arg-type]


@pytest.mark.parametrize("values", [[1.0, float("nan")], [1.0, float("inf")]])
def test_mann_whitney_rejects_non_finite_values(values: list[float]) -> None:
    with pytest.raises(ValueError, match="finite"):
        mann_whitney_u_test(values, [2.0])


def test_adjust_p_values_rejects_invalid_probability() -> None:
    with pytest.raises(ValueError, match="between 0 and 1"):
        adjust_p_values([0.2, float("nan")])


def test_ab_evaluation_skips_non_numeric_and_non_finite_metric_values() -> None:
    table = table_from_mappings([
        {"variant": "control", "conversion": float("nan"), "revenue": "unknown"},
        {"variant": "control", "conversion": 1, "revenue": 10.0},
        {"variant": "treatment", "conversion": 0, "revenue": float("inf")},
        {"variant": "treatment", "conversion": 1, "revenue": 12.0},
    ])
    report = evaluate_ab_experiment(
        table,
        group_column="variant",
        control_group="control",
        treatment_group="treatment",
        proportion_metrics=("conversion",),
        continuous_metrics=("revenue",),
    )
    assert report.proportion_tests[0].control_size == 1
    assert report.proportion_tests[0].treatment_size == 2
    assert report.continuous_tests[0].control_size == 1
    assert report.continuous_tests[0].treatment_size == 1
