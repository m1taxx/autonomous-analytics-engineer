"""Domain-general schema metadata extraction for LLM-first research loops.

Never exposes raw table rows; emits only column names, inferred types, null
ratios, cardinality, and numeric bounds so the LLM can plan safely across
arbitrary domains (e-commerce, product, marketing, sales, etc.).
"""

from __future__ import annotations

import math
from typing import Any

from aae.analytics import AnalyticsTable

_MAX_SCHEMA_COLUMNS = 60
_SAMPLE_SCAN_LIMIT = 500


def _row_value(row: Any, col: str, idx: int) -> Any:
    if isinstance(row, dict):
        return row.get(col)
    if idx < len(row):
        return row[idx]
    return None


def _to_finite_float(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        parsed = float(val)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def _looks_temporal(values: list[Any]) -> bool:
    sample = [str(v).strip() for v in values[:20] if v is not None]
    if not sample:
        return False
    hits = sum(
        1
        for s in sample
        if (len(s) >= 8 and ("-" in s or "/" in s) and any(c.isdigit() for c in s))
    )
    return hits / len(sample) >= 0.8


def build_table_schema_metadata(
    table: AnalyticsTable,
    *,
    max_columns: int = _MAX_SCHEMA_COLUMNS,
) -> dict[str, Any]:
    """Build compact, row-free schema metadata for an arbitrary AnalyticsTable."""
    total_rows = len(table.rows)
    scan_rows = table.rows[:_SAMPLE_SCAN_LIMIT]
    columns_meta: list[dict[str, Any]] = []

    for idx, col in enumerate(table.columns[:max_columns]):
        raw_vals = [_row_value(r, col, idx) for r in scan_rows]
        non_null = [v for v in raw_vals if v is not None and v != ""]
        null_count = len(raw_vals) - len(non_null)
        null_ratio = round(null_count / len(raw_vals), 3) if raw_vals else 0.0
        unique_count = len({str(v) for v in non_null})

        col_info: dict[str, Any] = {
            "name": col,
            "null_ratio": null_ratio,
            "unique_count": unique_count,
        }

        if not non_null:
            col_info["type"] = "empty"
        else:
            nums = [
                n for v in non_null if (n := _to_finite_float(v)) is not None
            ]
            bool_or_bin = all(
                isinstance(v, bool)
                or str(v).strip().lower() in {"0", "1", "true", "false"}
                for v in non_null
            )
            if bool_or_bin and unique_count <= 2:
                col_info["type"] = "binary"
            elif len(nums) / len(non_null) >= 0.9:
                col_info["type"] = "numeric"
                col_info["min"] = round(min(nums), 4)
                col_info["max"] = round(max(nums), 4)
            elif _looks_temporal(non_null):
                col_info["type"] = "temporal"
            else:
                col_info["type"] = "categorical"

        columns_meta.append(col_info)

    return {
        "source_name": table.source_name,
        "row_count": total_rows,
        "column_count": len(table.columns),
        "columns": columns_meta,
    }


def build_warehouse_schema_metadata(
    tables: dict[str, AnalyticsTable],
    *,
    max_tables: int = 10,
) -> dict[str, dict[str, Any]]:
    """Build schema metadata for all registered tables in a multi-table workspace."""
    return {
        alias: build_table_schema_metadata(tbl)
        for alias, tbl in list(tables.items())[:max_tables]
    }
