"""Deterministic JSON and Markdown renderers for SchemaValidationReport."""

import json
from typing import Any

from aae.validation.models import SchemaValidationReport, ValidationViolation


def _escape_md_cell(value: str) -> str:
    return value.replace("|", r"\|").replace("\n", " ")


def _violation_to_dict(violation: ValidationViolation) -> dict[str, Any]:
    return {
        "code": violation.code,
        "column": violation.column,
        "count": violation.count,
        "message": violation.message,
        "examples": list(violation.examples),
    }


def validation_report_to_dict(report: SchemaValidationReport) -> dict[str, Any]:
    """Convert a SchemaValidationReport into a JSON-serializable dictionary."""
    return {
        "schema_name": report.schema_name,
        "source_name": report.source_name,
        "row_count": report.row_count,
        "is_valid": report.is_valid,
        "violation_count": len(report.violations),
        "violations": [_violation_to_dict(v) for v in report.violations],
    }


def render_validation_json(report: SchemaValidationReport) -> str:
    """Render a SchemaValidationReport as deterministic UTF-8 JSON."""
    return (
        json.dumps(validation_report_to_dict(report), indent=2, ensure_ascii=False)
        + "\n"
    )


def render_validation_markdown(report: SchemaValidationReport) -> str:
    """Render a SchemaValidationReport as a deterministic UTF-8 Markdown report."""
    status = "valid" if report.is_valid else "invalid"
    lines = [
        f"# Schema Validation Report: {report.source_name}",
        "",
        "## Summary",
        "",
        f"- **Schema:** `{_escape_md_cell(report.schema_name)}`",
        f"- **Rows checked:** {report.row_count}",
        f"- **Status:** `{status}`",
        f"- **Violations:** {len(report.violations)}",
        "",
        "## Violations",
        "",
    ]

    if not report.violations:
        lines.append("All schema rules passed.")
    else:
        lines.extend(
            [
                "| Code | Column | Count | Examples | Message |",
                "| --- | --- | --- | --- | --- |",
            ]
        )
        for violation in report.violations:
            col = f"`{_escape_md_cell(violation.column)}`" if violation.column else "—"
            examples = (
                _escape_md_cell(", ".join(repr(item) for item in violation.examples))
                if violation.examples
                else "—"
            )
            msg = _escape_md_cell(violation.message)
            lines.append(
                f"| `{violation.code}` | {col} | {violation.count} | "
                f"{examples} | {msg} |"
            )

    lines.append("")
    return "\n".join(lines)
