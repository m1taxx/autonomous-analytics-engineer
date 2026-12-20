"""Regression coverage for tuple-backed workspace tools."""

import pytest

from aae.analytics import AnalyticsTable, table_from_mappings
from aae.analytics.workspace_tools import (
    analyze_time_series,
    compare_segments,
    compute_correlation_matrix,
    compute_distribution,
    filter_rows,
    group_aggregate,
    simple_linear_regression,
)


@pytest.fixture(params=["tuple", "mapping"])
def table(request):
    rows = [
        {"group": "a", "x": 1, "y": 2, "day": "2026-01-01"},
        {"group": "a", "x": 2, "y": 4, "day": "2026-01-02"},
        {"group": "b", "x": 3, "y": 6, "day": "2026-01-03"},
        {"group": "b", "x": 4, "y": 8, "day": "2026-01-04"},
    ]
    if request.param == "mapping":
        return AnalyticsTable(columns=tuple(rows[0]), rows=tuple(rows))
    return table_from_mappings(rows)


def test_group_aggregate_tuple_rows(table):
    result = group_aggregate(table, group_by="group", metric="y")
    assert result["groups"] == [
        {"group": "b", "count": 2, "value": 7.0},
        {"group": "a", "count": 2, "value": 3.0},
    ]


def test_filter_tuple_rows_and_limit(table):
    result = filter_rows(table, column="x", op="gte", value=2, limit=1)
    assert result["total_matched"] == 3
    assert result["rows"] == [
        {"group": "a", "x": 2, "y": 4, "day": "2026-01-02"}
    ]
    assert result["truncated"]


def test_distribution_tuple_rows(table):
    result = compute_distribution(table, column="x", bins=2)
    assert result["mean"] == 2.5
    assert [x["count"] for x in result["bins"]] == [2, 2]


def test_correlation_tuple_rows(table):
    result = compute_correlation_matrix(table)
    assert result["columns"] == ["x", "y"]
    assert result["matrix"]["x"]["y"] == 1.0
    assert result["matrix"]["y"]["x"] == 1.0


def test_segment_comparison_tuple_rows(table):
    result = compare_segments(table, segment_column="group", metric_column="y")
    assert result["overall_mean"] == 5
    assert [x["mean"] for x in result["segments"]] == [3, 7]


def test_linear_regression_tuple_rows(table):
    result = simple_linear_regression(table, x_column="x", y_column="y")
    assert result["slope"] == 2
    assert result["intercept"] == 0
    assert result["r_squared"] == 1


def test_time_series_tuple_rows(table):
    result = analyze_time_series(table, time_column="day", metric_column="y")
    assert result["trend"] == "up"
    assert result["delta"] == 6
    assert result["series"][-1]["moving_avg_3"] == 6
