"""JSON-safe and Markdown renderers for autonomous analysis reports."""

import json
import math
from typing import Any

from aae.analytics.autonomous import AutonomousAnalysisReport
from aae.reporting.analytics_renderer import ab_report_to_dict, retention_to_dict


def _safe_float(value: float | None) -> float | None:
    if value is None or not math.isfinite(value):
        return None
    return value


def _md_escape(value: object) -> str:
    return (
        str(value)
        .replace("\\", "\\\\")
        .replace("|", "\\|")
        .replace("\r\n", " ")
        .replace("\n", " ")
        .replace("\r", " ")
    )


def autonomous_report_to_dict(report: AutonomousAnalysisReport) -> dict[str, Any]:
    """Serialize an AutonomousAnalysisReport into JSON-safe plain Python objects."""
    return {
        "source_name": report.source_name,
        "question": report.question,
        "rows": report.rows,
        "columns": report.columns,
        "duplicate_rows": report.duplicate_rows,
        "numeric_columns": list(report.numeric_columns),
        "categorical_columns": list(report.categorical_columns),
        "binary_columns": list(report.binary_columns),
        "quality_findings": [
            {
                "code": item.code,
                "severity": item.severity,
                "column": item.column,
                "message": item.message,
                "metric_value": _safe_float(item.metric_value),
            }
            for item in report.quality_findings
        ],
        "anomalies": [
            {
                "column": item.column,
                "total_numeric": item.total_numeric,
                "iqr_outlier_count": item.iqr_outlier_count,
                "iqr_outlier_ratio": _safe_float(item.iqr_outlier_ratio),
                "zscore_outlier_count": item.zscore_outlier_count,
                "lower_fence": _safe_float(item.lower_fence),
                "upper_fence": _safe_float(item.upper_fence),
                "mean": _safe_float(item.mean),
                "std": _safe_float(item.std),
                "sample_values": [v for v in item.sample_values if math.isfinite(v)],
                "severity": item.severity,
            }
            for item in report.anomalies
        ],
        "correlations": [
            {
                "column_a": item.column_a,
                "column_b": item.column_b,
                "pearson_r": _safe_float(item.pearson_r),
                "sample_size": item.sample_size,
                "strength": item.strength,
            }
            for item in report.correlations
        ],
        "selected_tests": [
            {
                "test_id": item.test_id,
                "name": item.name,
                "priority": item.priority,
                "status": item.status,
                "rationale": item.rationale,
                "columns": list(item.columns),
            }
            for item in report.selected_tests
        ],
        "ab_report": (
            ab_report_to_dict(report.ab_report)
            if report.ab_report is not None
            else None
        ),
        "retention_report": (
            retention_to_dict(report.retention_report)
            if report.retention_report is not None
            else None
        ),
        "execution_notes": list(report.execution_notes),
    }


def render_autonomous_json(report: AutonomousAnalysisReport) -> str:
    """Render an AutonomousAnalysisReport as pretty strict JSON."""
    return json.dumps(autonomous_report_to_dict(report), indent=2, allow_nan=False)


def render_autonomous_markdown(report: AutonomousAnalysisReport) -> str:
    """Render an AutonomousAnalysisReport as a readable Markdown report."""
    lines = [
        f"# Autonomous Analysis: {_md_escape(report.source_name)}",
        "",
    ]
    if report.question:
        lines.append(f"- Question: {_md_escape(report.question)}")
    lines.extend(
        [
            f"- Rows: {report.rows}",
            f"- Columns: {report.columns}",
            f"- Duplicate rows: {report.duplicate_rows}",
            f"- Quality findings: {len(report.quality_findings)}",
            f"- Columns with anomalies: {len(report.anomalies)}",
            "",
        ]
    )

    if report.selected_tests:
        lines.extend(
            [
                "## Analysis Plan",
                "",
                "| Test | Status | Priority | Rationale |",
                "| --- | --- | ---: | --- |",
            ]
        )
        for test in report.selected_tests:
            lines.append(
                f"| {_md_escape(test.name)} | {test.status} | {test.priority} | "
                f"{_md_escape(test.rationale)} |"
            )
        lines.append("")

    if report.quality_findings:
        lines.extend(["## Data Quality Findings", ""])
        for item in report.quality_findings:
            target = item.column or "table"
            lines.append(
                f"- **[{item.severity}] {_md_escape(item.code)}** "
                f"({_md_escape(target)}): {_md_escape(item.message)}"
            )
        lines.append("")

    if report.anomalies:
        lines.extend(
            [
                "## Numeric Anomalies",
                "",
                "| Column | IQR Outliers | % | Z-Score Extremes | Severity |",
                "| --- | ---: | ---: | ---: | --- |",
            ]
        )
        for item in report.anomalies:
            lines.append(
                f"| {_md_escape(item.column)} | {item.iqr_outlier_count} | "
                f"{item.iqr_outlier_ratio * 100:.2f}% | "
                f"{item.zscore_outlier_count} | {item.severity} |"
            )
        lines.append("")

    if report.correlations:
        lines.extend(
            [
                "## Top Numeric Correlations",
                "",
                "| Column A | Column B | Pearson r | Strength | n |",
                "| --- | --- | ---: | --- | ---: |",
            ]
        )
        for item in report.correlations:
            lines.append(
                f"| {_md_escape(item.column_a)} | {_md_escape(item.column_b)} | "
                f"{item.pearson_r:.3f} | {item.strength} | {item.sample_size} |"
            )
        lines.append("")

    if report.execution_notes:
        lines.extend(["## Execution Notes", ""])
        for note in report.execution_notes:
            lines.append(f"- {_md_escape(note)}")
        lines.append("")

    return "\n".join(lines)
