"""Deterministic JSON and Markdown renderers for DatasetProfile results."""

import json
from typing import Any

from aae.data.models import ColumnProfile, DatasetProfile, NumericStats


def _numeric_stats_to_dict(
    stats: NumericStats | None,
) -> dict[str, float | None] | None:
    if stats is None:
        return None
    return {
        "min": stats.min,
        "max": stats.max,
        "mean": stats.mean,
        "median": stats.median,
        "std": stats.std,
    }


def _column_to_dict(column: ColumnProfile) -> dict[str, Any]:
    return {
        "name": column.name,
        "dtype": column.dtype,
        "missing_count": column.missing_count,
        "missing_ratio": column.missing_ratio,
        "unique_count": column.unique_count,
        "numeric_stats": _numeric_stats_to_dict(column.numeric_stats),
    }


def profile_to_dict(profile: DatasetProfile) -> dict[str, Any]:
    """Convert a DatasetProfile into a plain JSON-serializable dictionary."""
    return {
        "info": {
            "rows": profile.info.rows,
            "columns": profile.info.columns,
            "source_name": profile.info.source_name,
        },
        "columns": [_column_to_dict(col) for col in profile.columns],
        "duplicate_rows": profile.duplicate_rows,
        "issues": [
            {
                "code": issue.code,
                "severity": issue.severity,
                "message": issue.message,
                "column": issue.column,
            }
            for issue in profile.issues
        ],
    }


def render_json(profile: DatasetProfile) -> str:
    """Render a DatasetProfile as deterministic UTF-8 JSON."""
    return json.dumps(profile_to_dict(profile), indent=2, ensure_ascii=False) + "\n"


def _escape_md_cell(value: str) -> str:
    return value.replace("|", r"\|").replace("\n", " ")


def _format_float(value: float | None) -> str:
    if value is None:
        return "—"
    return f"{value:.4g}"


def _format_numeric_stats(stats: NumericStats | None) -> str:
    if stats is None:
        return "—"
    return (
        f"min={_format_float(stats.min)}, "
        f"med={_format_float(stats.median)}, "
        f"mean={_format_float(stats.mean)}, "
        f"max={_format_float(stats.max)}, "
        f"std={_format_float(stats.std)}"
    )


def render_markdown(profile: DatasetProfile) -> str:
    """Render a DatasetProfile as a deterministic UTF-8 Markdown report."""
    lines = [
        f"# Data Profile: {profile.info.source_name}",
        "",
        "## Summary",
        "",
        f"- **Rows:** {profile.info.rows}",
        f"- **Columns:** {profile.info.columns}",
        f"- **Duplicate rows:** {profile.duplicate_rows}",
        "",
        "## Columns",
        "",
    ]

    if not profile.columns:
        lines.append("No columns found.")
    else:
        lines.extend(
            [
                "| Column | Type | Missing | Unique | Numeric Stats |",
                "| --- | --- | --- | --- | --- |",
            ]
        )
        for col in profile.columns:
            missing = f"{col.missing_count} ({col.missing_ratio:.1%})"
            name = _escape_md_cell(col.name)
            dtype = _escape_md_cell(col.dtype)
            stats = _format_numeric_stats(col.numeric_stats)
            lines.append(
                f"| `{name}` | `{dtype}` | {missing} | {col.unique_count} | {stats} |"
            )

    lines.extend(["", "## Quality Issues", ""])
    if not profile.issues:
        lines.append("No quality issues detected.")
    else:
        for issue in profile.issues:
            target = f" [`{issue.column}`]" if issue.column else ""
            lines.append(
                f"- **[{issue.severity}]** `{issue.code}`{target}: {issue.message}"
            )

    lines.append("")
    return "\n".join(lines)
