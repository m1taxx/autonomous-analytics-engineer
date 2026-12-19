"""Unit tests for deterministic JSON and Markdown report renderers."""

import json

from aae.data import (
    ColumnProfile,
    DatasetInfo,
    DatasetProfile,
    NumericStats,
    QualityIssue,
)
from aae.reporting import profile_to_dict, render_json, render_markdown


def _sample_profile(with_issues: bool = True) -> DatasetProfile:
    issues = (
        [
            QualityIssue(
                code="possible_id_column",
                severity="info",
                message="Looks like an identifier.",
                column="userid",
            ),
            QualityIssue(
                code="outliers_detected",
                severity="warning",
                message="Found 1 IQR outlier(s).",
                column="rounds",
            ),
        ]
        if with_issues
        else []
    )
    return DatasetProfile(
        info=DatasetInfo(rows=10, columns=3, source_name="sample.csv"),
        columns=[
            ColumnProfile(
                name="userid",
                dtype="int64",
                missing_count=0,
                missing_ratio=0.0,
                unique_count=10,
                numeric_stats=NumericStats(
                    min=1.0, max=10.0, mean=5.5, median=5.5, std=3.02765
                ),
            ),
            ColumnProfile(
                name="rounds",
                dtype="int64",
                missing_count=1,
                missing_ratio=0.1,
                unique_count=9,
                numeric_stats=NumericStats(
                    min=0.0, max=500.0, mean=60.0, median=12.0, std=150.0
                ),
            ),
            ColumnProfile(
                name="flag|raw",
                dtype="bool",
                missing_count=0,
                missing_ratio=0.0,
                unique_count=2,
                numeric_stats=None,
            ),
        ],
        duplicate_rows=0,
        issues=issues,
    )


def test_render_json_is_valid_and_deterministic() -> None:
    profile = _sample_profile()
    first = render_json(profile)
    second = render_json(profile)

    assert first == second
    parsed = json.loads(first)
    assert parsed == profile_to_dict(profile)
    assert parsed["info"]["source_name"] == "sample.csv"
    assert parsed["columns"][2]["numeric_stats"] is None
    assert len(parsed["issues"]) == 2


def test_render_markdown_with_issues_and_determinism() -> None:
    profile = _sample_profile(with_issues=True)
    first = render_markdown(profile)
    second = render_markdown(profile)

    assert first == second
    assert "# Data Profile: sample.csv" in first
    assert "**Rows:** 10" in first
    assert "**Columns:** 3" in first
    assert "`flag\\|raw`" in first
    assert "`possible_id_column` [`userid`]" in first
    assert "`outliers_detected` [`rounds`]" in first
    assert "**[warning]**" in first


def test_render_markdown_without_issues() -> None:
    profile = _sample_profile(with_issues=False)
    rendered = render_markdown(profile)

    assert "No quality issues detected." in rendered
