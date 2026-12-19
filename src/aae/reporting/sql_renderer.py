"""Deterministic JSON and Markdown renderers for SQL QueryResult objects."""

import json
from typing import Any

from aae.sql.models import QueryResult


def _escape_md_cell(value: str) -> str:
    return value.replace("|", r"\|").replace("\n", " ")


def _format_cell(value: Any) -> str:
    if value is None:
        return "—"
    return _escape_md_cell(str(value))


def query_result_to_dict(result: QueryResult) -> dict[str, Any]:
    """Convert an immutable QueryResult into a JSON-serializable dictionary."""
    return {
        "columns": list(result.columns),
        "rows": [list(row) for row in result.rows],
        "row_count": result.row_count,
        "truncated": result.truncated,
        "execution_ms": result.execution_ms,
        "dialect": result.dialect,
    }


def render_query_json(result: QueryResult) -> str:
    """Render a QueryResult as deterministic UTF-8 JSON."""
    return json.dumps(query_result_to_dict(result), indent=2, ensure_ascii=False) + "\n"


def render_query_markdown(result: QueryResult) -> str:
    """Render a QueryResult as a deterministic UTF-8 Markdown report."""
    lines = [
        "# SQL Query Result",
        "",
        "## Summary",
        "",
        f"- **Dialect:** `{result.dialect}`",
        f"- **Rows returned:** {result.row_count}",
        f"- **Truncated:** {'yes' if result.truncated else 'no'}",
        f"- **Execution time:** {result.execution_ms:.2f} ms",
        "",
    ]

    if result.truncated:
        lines.append("> *Result was truncated at max_rows limit.*")
        lines.append("")

    if not result.columns:
        lines.append("No columns returned.")
    else:
        header = [_escape_md_cell(col) for col in result.columns]
        lines.append("| " + " | ".join(header) + " |")
        lines.append("| " + " | ".join(["---"] * len(header)) + " |")
        for row in result.rows:
            lines.append("| " + " | ".join(_format_cell(v) for v in row) + " |")

    lines.append("")
    return "\n".join(lines)
