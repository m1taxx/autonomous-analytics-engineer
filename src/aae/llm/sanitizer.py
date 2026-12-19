"""Allowlist sanitization and deterministic fallback summary builders."""

from collections.abc import Mapping
from typing import Any

_INFO_KEYS = ("rows", "columns", "source_name")
_COLUMN_KEYS = ("name", "dtype", "missing_count", "missing_ratio", "unique_count")
_NUMERIC_STATS_KEYS = ("min", "max", "mean", "median", "std")
_ISSUE_KEYS = ("code", "severity", "message", "column")


def _pick_keys(source: Mapping[str, Any], keys: tuple[str, ...]) -> dict[str, Any]:
    return {key: source[key] for key in keys if key in source}


def sanitize_report_payload(report: Mapping[str, Any]) -> dict[str, Any]:
    """Return a fresh copy keeping only allowlisted aggregate report fields."""
    raw_info = report.get("info")
    info = _pick_keys(raw_info, _INFO_KEYS) if isinstance(raw_info, Mapping) else {}

    columns: list[dict[str, Any]] = []
    raw_columns = report.get("columns")
    if isinstance(raw_columns, list):
        for item in raw_columns:
            if not isinstance(item, Mapping):
                continue
            col = _pick_keys(item, _COLUMN_KEYS)
            raw_stats = item.get("numeric_stats")
            if isinstance(raw_stats, Mapping):
                col["numeric_stats"] = _pick_keys(raw_stats, _NUMERIC_STATS_KEYS)
            elif "numeric_stats" in item:
                col["numeric_stats"] = None
            columns.append(col)

    issues: list[dict[str, Any]] = []
    raw_issues = report.get("issues")
    if isinstance(raw_issues, list):
        for item in raw_issues:
            if not isinstance(item, Mapping):
                continue
            issues.append(_pick_keys(item, _ISSUE_KEYS))

    return {
        "info": info,
        "columns": columns,
        "duplicate_rows": report.get("duplicate_rows", 0),
        "issues": issues,
    }


def build_deterministic_summary(sanitized_report: Mapping[str, Any]) -> str:
    """Build a deterministic summary strictly from sanitized aggregate fields."""
    info = sanitized_report.get("info", {})
    source_name = info.get("source_name", "dataset")
    rows = info.get("rows", 0)
    columns = info.get("columns", 0)
    duplicate_rows = sanitized_report.get("duplicate_rows", 0)
    issues = sanitized_report.get("issues", [])

    lines = [
        (
            f"Dataset '{source_name}' has {rows} rows, {columns} columns, "
            f"and {duplicate_rows} exact duplicate row(s)."
        )
    ]

    if not issues:
        lines.append("No data quality issues detected.")
    else:
        lines.append(f"Detected {len(issues)} quality issue(s):")
        for issue in issues:
            severity = issue.get("severity", "info")
            code = issue.get("code", "issue")
            column = issue.get("column")
            message = issue.get("message", "")
            target = f" [{column}]" if column else ""
            lines.append(f"- [{severity}] {code}{target}: {message}")

    return "\n".join(lines)
