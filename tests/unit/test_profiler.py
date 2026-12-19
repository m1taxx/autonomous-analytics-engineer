"""Unit tests for deterministic CSV data profiling."""

from dataclasses import asdict
from pathlib import Path

import pytest

from aae.data import (
    ColumnProfile,
    DatasetInfo,
    DatasetProfile,
    NumericStats,
    QualityIssue,
    profile_csv,
)


def _write_csv(tmp_path: Path, name: str, content: str) -> Path:
    file_path = tmp_path / name
    file_path.write_text(content, encoding="utf-8")
    return file_path


def test_profile_normal_csv_with_duplicates(tmp_path: Path) -> None:
    csv_path = _write_csv(
        tmp_path,
        "users.csv",
        "id,name,score,active\n"
        "1,Alice,10.0,True\n"
        "2,Bob,20.0,False\n"
        "3,Charlie,,True\n"
        "4,Dana,30.0,True\n"
        "1,Alice,10.0,True\n",
    )

    profile = profile_csv(csv_path)

    assert isinstance(profile, DatasetProfile)
    assert isinstance(profile.info, DatasetInfo)
    assert profile.info.rows == 5
    assert profile.info.columns == 4
    assert profile.info.source_name == "users.csv"
    assert profile.duplicate_rows == 1

    cols = {col.name: col for col in profile.columns}
    assert set(cols) == {"id", "name", "score", "active"}

    score = cols["score"]
    assert isinstance(score, ColumnProfile)
    assert score.missing_count == 1
    assert score.missing_ratio == pytest.approx(0.2)
    assert score.unique_count == 3
    assert isinstance(score.numeric_stats, NumericStats)
    assert score.numeric_stats.min == pytest.approx(10.0)
    assert score.numeric_stats.max == pytest.approx(30.0)
    assert score.numeric_stats.mean == pytest.approx(17.5)
    assert score.numeric_stats.median == pytest.approx(15.0)
    assert score.numeric_stats.std is not None

    assert cols["active"].numeric_stats is None
    assert cols["name"].numeric_stats is None

    issue_codes = {(issue.code, issue.column) for issue in profile.issues}
    assert ("duplicate_rows", None) in issue_codes
    assert ("missing_values", "score") in issue_codes
    assert ("high_missing_rate", "score") not in issue_codes


def test_missing_file_raises_file_not_found(tmp_path: Path) -> None:
    missing = tmp_path / "does_not_exist.csv"
    with pytest.raises(FileNotFoundError, match="does_not_exist.csv"):
        profile_csv(missing)


def test_invalid_utf8_raises_unicode_decode_error(tmp_path: Path) -> None:
    bad_file = tmp_path / "bad_encoding.csv"
    bad_file.write_bytes(b"col\n\xff\xfe\xfd\n")
    with pytest.raises(UnicodeDecodeError):
        profile_csv(bad_file)


def test_empty_zero_byte_csv(tmp_path: Path) -> None:
    empty_file = tmp_path / "empty.csv"
    empty_file.write_bytes(b"")

    profile = profile_csv(empty_file)

    assert profile.info.rows == 0
    assert profile.info.columns == 0
    assert profile.columns == []
    assert profile.duplicate_rows == 0
    assert any(
        issue.code == "empty_dataset" and issue.severity == "warning"
        for issue in profile.issues
    )


def test_headers_only_csv(tmp_path: Path) -> None:
    csv_path = _write_csv(tmp_path, "headers_only.csv", "a,b\n")

    profile = profile_csv(csv_path)

    assert profile.info.rows == 0
    assert profile.info.columns == 2
    assert profile.duplicate_rows == 0
    assert all(col.missing_ratio == 0.0 for col in profile.columns)
    assert any(issue.code == "empty_dataset" for issue in profile.issues)


def test_all_null_numeric_column_and_single_value_std(tmp_path: Path) -> None:
    csv_path = _write_csv(
        tmp_path,
        "edge_numeric.csv",
        "only_one,all_null\n"
        "42,\n"
        ",\n"
        ",\n",
    )

    profile = profile_csv(csv_path)
    cols = {col.name: col for col in profile.columns}

    assert cols["only_one"].numeric_stats is not None
    assert cols["only_one"].numeric_stats.min == pytest.approx(42.0)
    assert cols["only_one"].numeric_stats.std is None
    assert cols["all_null"].numeric_stats is None


def test_high_missing_rate_and_constant_column_issues(tmp_path: Path) -> None:
    rows = ["x,region"] + [f"{i if i < 7 else ''},EU" for i in range(10)]
    csv_path = _write_csv(tmp_path, "quality.csv", "\n".join(rows) + "\n")

    profile = profile_csv(csv_path)
    issues = [(i.code, i.severity, i.column) for i in profile.issues]

    assert ("high_missing_rate", "warning", "x") in issues
    assert ("missing_values", "info", "x") not in issues
    assert ("constant_column", "info", "region") in issues


def test_output_uses_only_plain_python_types(tmp_path: Path) -> None:
    csv_path = _write_csv(
        tmp_path,
        "types.csv",
        "n,flag,label\n1.5,True,a\n2.5,False,b\n",
    )

    profile = profile_csv(csv_path)
    payload = asdict(profile)

    assert type(payload["info"]["rows"]) is int
    assert type(payload["info"]["columns"]) is int
    assert type(payload["duplicate_rows"]) is int
    assert all(isinstance(i, QualityIssue) for i in profile.issues)

    num_col = next(c for c in payload["columns"] if c["name"] == "n")
    assert type(num_col["missing_count"]) is int
    assert type(num_col["missing_ratio"]) is float
    assert type(num_col["unique_count"]) is int
    for value in num_col["numeric_stats"].values():
        assert value is None or type(value) is float


def test_possible_id_column_detection_rules(tmp_path: Path) -> None:
    csv_path = _write_csv(
        tmp_path,
        "ids.csv",
        "userid,revenue,partial_id,user_code\n"
        "1,10.5,100,u1\n"
        "2,20.5,101,u2\n"
        "3,30.5,,u3\n"
        "4,40.5,103,u4\n"
        "9999,50.5,104,u5\n",
    )

    profile = profile_csv(csv_path)
    issues = {(i.code, i.severity, i.column) for i in profile.issues}

    assert ("possible_id_column", "info", "userid") in issues
    assert ("possible_id_column", "info", "user_code") in issues
    assert ("outliers_detected", "warning", "userid") not in issues
    assert ("possible_id_column", "info", "revenue") not in issues
    assert ("possible_id_column", "info", "partial_id") not in issues


def test_iqr_outlier_detection_and_exclusions(tmp_path: Path) -> None:
    csv_path = _write_csv(
        tmp_path,
        "outliers.csv",
        "metric,binary_flag,small\n"
        "10,0,1\n"
        "12,0,2\n"
        "11,0,100\n"
        "13,0,\n"
        "12,0,\n"
        "500,1,\n",
    )

    profile = profile_csv(csv_path)
    outlier_issues = [i for i in profile.issues if i.code == "outliers_detected"]

    assert len(outlier_issues) == 1
    issue = outlier_issues[0]
    assert issue.column == "metric"
    assert issue.severity == "warning"
    assert "1 IQR outlier(s)" in issue.message
