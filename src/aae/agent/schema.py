"""Domain-general schema metadata extraction for LLM-first research loops.

Never exposes raw table rows; emits only column names, inferred types, null
ratios, cardinality, and numeric bounds so the LLM can plan safely across
arbitrary domains (e-commerce, product, marketing, sales, etc.).
"""

from __future__ import annotations

import math
from collections import Counter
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
            "sample_unique_ratio": (
                round(unique_count / len(non_null), 3) if non_null else 0.0
            ),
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

        role = col_info["type"]
        if role not in {"temporal", "binary", "empty"} and (
            len(non_null) >= 2
            and null_count == 0
            and unique_count == len(raw_vals)
        ):
            col_info["role_hint"] = "candidate_key_or_unique_measure"
        elif role == "numeric":
            col_info["role_hint"] = "candidate_measure"
        elif role == "categorical":
            col_info["role_hint"] = "candidate_dimension"
        elif role == "temporal":
            col_info["role_hint"] = "candidate_time"
        elif role == "binary":
            col_info["role_hint"] = "candidate_flag"

        columns_meta.append(col_info)

    return {
        "source_name": table.source_name,
        "row_count": total_rows,
        "sample_rows_scanned": len(scan_rows),
        "sample_based": len(scan_rows) < total_rows,
        "column_count": len(table.columns),
        "columns": columns_meta,
    }


def build_warehouse_schema_metadata(
    tables: dict[str, AnalyticsTable],
    *,
    max_tables: int = 12,
) -> dict[str, dict[str, Any]]:
    """Build schema metadata for all registered tables in a multi-table workspace."""
    return {
        alias: build_table_schema_metadata(tbl)
        for alias, tbl in list(tables.items())[:max_tables]
    }


def build_candidate_join_hints(
    tables: dict[str, AnalyticsTable],
    metadata: dict[str, dict[str, Any]],
    *,
    max_candidates: int = 12,
) -> list[dict[str, Any]]:
    """Suggest same-named compatible keys with sampled overlap, never raw values.

    Sample uniqueness and overlap cannot establish key constraints or join
    cardinality. The LLM must verify these with full-table read-only SQL.
    """
    if max_candidates <= 0:
        return []
    aliases: list[str] = []
    seen_tables: set[int] = set()
    for alias in list(metadata)[:12]:
        if alias in tables and id(tables[alias]) not in seen_tables:
            aliases.append(alias)
            seen_tables.add(id(tables[alias]))
    if len(aliases) < 2:
        return []
    cache: dict[tuple[str, str], set[str]] = {}

    def values(alias: str, col: str) -> set[str]:
        key = (alias, col)
        if key not in cache:
            table = tables[alias]
            idx = list(table.columns).index(col)
            cache[key] = {
                str(v)
                for row in table.rows[:_SAMPLE_SCAN_LIMIT]
                if (v := _row_value(row, col, idx)) is not None and v != ""
            }
        return cache[key]

    hints: list[dict[str, Any]] = []
    for index, left in enumerate(aliases):
        left_cols = metadata[left].get("columns", [])
        for right in aliases[index + 1:]:
            # The primary table often has both its filename alias and "dataset".
            if tables[left] is tables[right]:
                continue
            right_columns = {
                col["name"].casefold(): col
                for col in metadata[right].get("columns", [])
            }
            for left_col in left_cols:
                right_col = right_columns.get(left_col["name"].casefold())
                if (
                    right_col is None
                    or left_col["type"] != right_col["type"]
                    or left_col["type"] not in {"numeric", "categorical"}
                    or not (
                        left_col["name"].casefold().endswith(("_id", "_key"))
                        or any(
                            col.get("role_hint") == "candidate_key_or_unique_measure"
                            for col in (left_col, right_col)
                        )
                    )
                ):
                    continue
                a = values(left, left_col["name"])
                b = values(right, right_col["name"])
                overlap = len(a & b)
                if not overlap:
                    continue
                hints.append({
                    "left_table": left,
                    "left_column": left_col["name"],
                    "right_table": right,
                    "right_column": right_col["name"],
                    "sample_distinct_overlap": overlap,
                    "left_sample_distinct": len(a),
                    "right_sample_distinct": len(b),
                    "status": "candidate_only",
                })
                if len(hints) >= max_candidates:
                    return hints
    return hints


def profile_join_candidates(
    tables: dict[str, AnalyticsTable],
    hints: list[dict[str, Any]],
    *,
    scan_budget: int = 500_000,
    budget: Any = None,
) -> list[dict[str, Any]]:
    """Measure candidate equality joins without materializing rows or sending keys.

    Counts use exact string representations, excluding null and empty keys.
    SQL casts, collation, filters and business definitions may change results.
    Never extrapolate an incomplete scan into a cardinality assertion.
    """
    output = []

    def expired() -> bool:
        return budget is not None and (budget.is_cancelled() or budget.is_exhausted())

    for hint in hints:
        item = dict(hint)
        output.append(item)
        left, right = (tables[hint[f"{side}_table"]] for side in ("left", "right"))
        size = len(left.rows) + len(right.rows)
        if size > scan_budget or expired():
            item["scan"] = "sample_only"
            continue
        scan_budget -= size
        counts: list[Counter[str]] = []
        for side, table in (("left", left), ("right", right)):
            column = hint[f"{side}_column"]
            idx = table.columns.index(column)
            counter: Counter[str] = Counter()
            for pos, row in enumerate(table.rows):
                if pos % 2048 == 0 and expired():
                    break
                value = _row_value(row, column, idx)
                if value is not None and value != "":
                    counter[str(value)] += 1
            else:
                counts.append(counter)
                continue
            break
        if len(counts) != 2 or expired():
            item["scan"] = "sample_only"
            continue
        a, b = counts
        left_many = any(n > 1 for n in a.values())
        right_many = any(n > 1 for n in b.values())
        matches = sum(n * b[k] for k, n in a.items())
        matched_left = sum(n for k, n in a.items() if k in b)
        matched_right = sum(n for k, n in b.items() if k in a)
        item.update(
            scan="full_nonempty_text_keys",
            cardinality=("many" if left_many else "one") + "_to_"
            + ("many" if right_many else "one"),
            inner_join_rows=matches,
            left_unmatched_rows=len(left.rows) - matched_left,
            right_unmatched_rows=len(right.rows) - matched_right,
            left_missing_keys=len(left.rows) - sum(a.values()),
            right_missing_keys=len(right.rows) - sum(b.values()),
            repeats_left_rows=matches > matched_left,
            repeats_right_rows=matches > matched_right,
        )
    return output
