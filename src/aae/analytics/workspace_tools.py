"""Deterministic Data Analyst workspace tools (no heavy ML / AutoML)."""

from __future__ import annotations

import math
import statistics
from collections.abc import Iterator, Mapping
from typing import Any

from aae.analytics import AnalyticsTable


def _iter_rows(table: AnalyticsTable) -> Iterator[tuple[Any, ...]]:
    """Normalize legacy mapping rows without copying tuple-backed tables."""
    for row in table.rows:
        if isinstance(row, Mapping):
            yield tuple(row.get(column) for column in table.columns)
        else:
            yield row


def _to_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def filter_rows(
    table: AnalyticsTable,
    *,
    column: str,
    op: str,
    value: Any,
    limit: int = 50,
) -> dict[str, Any]:
    """Filter rows deterministically using an explicit comparison operator."""
    if column not in table.columns:
        raise ValueError(f"Column '{column}' not found in dataset.")

    if op not in {"eq", "ne", "contains", "gt", "gte", "lt", "lte"}:
        raise ValueError(f"Unsupported filter operator '{op}'.")
    index = table.columns.index(column)
    safe_limit = max(1, min(int(limit), 500))
    total_matched = 0
    matched: list[dict[str, Any]] = []
    num_target = _to_float(value)

    for row in _iter_rows(table):
        cell = row[index]
        keep = False
        if op == "eq":
            keep = str(cell) == str(value) or (
                num_target is not None and _to_float(cell) == num_target
            )
        elif op == "ne":
            keep = not (
                str(cell) == str(value)
                or (num_target is not None and _to_float(cell) == num_target)
            )
        elif op == "contains":
            keep = cell is not None and str(value).lower() in str(cell).lower()
        elif op in {"gt", "gte", "lt", "lte"}:
            cell_num = _to_float(cell)
            if cell_num is not None and num_target is not None:
                if op == "gt":
                    keep = cell_num > num_target
                elif op == "gte":
                    keep = cell_num >= num_target
                elif op == "lt":
                    keep = cell_num < num_target
                elif op == "lte":
                    keep = cell_num <= num_target
        else:
            raise ValueError(f"Unsupported filter operator '{op}'.")
        if keep:
            total_matched += 1
            if len(matched) < safe_limit:
                matched.append(dict(zip(table.columns, row, strict=True)))

    return {
        "column": column,
        "op": op,
        "value": value,
        "total_matched": total_matched,
        "rows": matched,
        "truncated": total_matched > safe_limit,
    }


def group_aggregate(
    table: AnalyticsTable,
    *,
    group_by: str,
    metric: str,
    agg: str = "mean",
    limit: int = 25,
) -> dict[str, Any]:
    """Group rows by a categorical column and aggregate a metric column."""
    if group_by not in table.columns:
        raise ValueError(f"Group column '{group_by}' not found.")
    if metric not in table.columns:
        raise ValueError(f"Metric column '{metric}' not found.")

    if agg not in {"count", "sum", "mean", "median", "min", "max"}:
        raise ValueError(f"Unsupported aggregation '{agg}'.")
    group_index = table.columns.index(group_by)
    metric_index = table.columns.index(metric)
    buckets: dict[str, list[float]] = {}
    counts: dict[str, int] = {}
    for row in _iter_rows(table):
        raw_key = row[group_index]
        key = "(null)" if raw_key is None else str(raw_key)
        counts[key] = counts.get(key, 0) + 1
        num = _to_float(row[metric_index])
        if num is not None:
            buckets.setdefault(key, []).append(num)

    results: list[dict[str, Any]] = []
    for key, total_count in counts.items():
        vals = buckets.get(key, [])
        if agg == "count":
            val: float | None = float(total_count)
        elif not vals:
            val = None
        elif agg == "sum":
            val = sum(vals)
        elif agg == "mean":
            val = statistics.fmean(vals)
        elif agg == "median":
            val = statistics.median(vals)
        elif agg == "min":
            val = min(vals)
        elif agg == "max":
            val = max(vals)
        else:
            raise ValueError(f"Unsupported aggregation '{agg}'.")
        results.append(
            {
                "group": key,
                "count": total_count,
                "value": round(val, 6) if val is not None else None,
            }
        )

    results.sort(
        key=lambda item: (item["value"] is None, -(item["value"] or 0.0)),
    )
    safe_limit = max(1, min(int(limit), 200))
    return {
        "group_by": group_by,
        "metric": metric,
        "agg": agg,
        "groups": results[:safe_limit],
        "total_groups": len(results),
    }


def compute_distribution(
    table: AnalyticsTable,
    *,
    column: str,
    bins: int = 8,
) -> dict[str, Any]:
    """Build a deterministic histogram and summary statistics for a numeric column."""
    if column not in table.columns:
        raise ValueError(f"Column '{column}' not found.")

    index = table.columns.index(column)
    values = [v for r in _iter_rows(table) if (v := _to_float(r[index])) is not None]
    if not values:
        raise ValueError(f"Column '{column}' has no numeric values.")

    low = min(values)
    high = max(values)
    safe_bins = max(2, min(int(bins), 30))

    if low == high:
        histogram = [{"start": low, "end": high, "count": len(values)}]
    else:
        width = (high - low) / safe_bins
        counts = [0] * safe_bins
        for v in values:
            idx = min(safe_bins - 1, int((v - low) / width))
            counts[idx] += 1
        histogram = [
            {
                "start": round(low + i * width, 4),
                "end": round(low + (i + 1) * width, 4),
                "count": counts[i],
            }
            for i in range(safe_bins)
        ]

    return {
        "column": column,
        "count": len(values),
        "min": round(low, 6),
        "max": round(high, 6),
        "mean": round(statistics.fmean(values), 6),
        "median": round(statistics.median(values), 6),
        "std": round(statistics.stdev(values), 6) if len(values) > 1 else 0.0,
        "bins": histogram,
    }


def _pearson_r(xs: list[float], ys: list[float]) -> float | None:
    if len(xs) < 2 or len(xs) != len(ys):
        return None
    mx = statistics.fmean(xs)
    my = statistics.fmean(ys)
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True))
    dx = sum((x - mx) ** 2 for x in xs)
    dy = sum((y - my) ** 2 for y in ys)
    denom = math.sqrt(dx * dy)
    if denom == 0:
        return None
    return num / denom


def compute_correlation_matrix(
    table: AnalyticsTable,
    *,
    numeric_columns: tuple[str, ...] | list[str] | None = None,
) -> dict[str, Any]:
    """Compute a symmetric pairwise Pearson correlation matrix."""
    indexes = {column: i for i, column in enumerate(table.columns)}
    cols = (
        [c for c in numeric_columns if c in indexes]
        if numeric_columns
        else [
            c
            for c in table.columns
            if sum(
                1 for r in _iter_rows(table) if _to_float(r[indexes[c]]) is not None
            ) >= 2
        ]
    )
    matrix: dict[str, dict[str, float | None]] = {}
    for col_a in cols:
        matrix[col_a] = {}
        for col_b in cols:
            if col_a == col_b:
                matrix[col_a][col_b] = 1.0
                continue
            xs: list[float] = []
            ys: list[float] = []
            for row in _iter_rows(table):
                vx = _to_float(row[indexes[col_a]])
                vy = _to_float(row[indexes[col_b]])
                if vx is not None and vy is not None:
                    xs.append(vx)
                    ys.append(vy)
            r = _pearson_r(xs, ys)
            matrix[col_a][col_b] = round(r, 4) if r is not None else None
    return {"columns": cols, "matrix": matrix}


def compare_segments(
    table: AnalyticsTable,
    *,
    segment_column: str,
    metric_column: str,
) -> dict[str, Any]:
    """Compare numeric summary metrics across segments with lift vs. overall mean."""
    if segment_column not in table.columns or metric_column not in table.columns:
        raise ValueError("Segment or metric column not found in dataset.")

    segment_index = table.columns.index(segment_column)
    metric_index = table.columns.index(metric_column)
    all_vals: list[float] = []
    buckets: dict[str, list[float]] = {}
    for row in _iter_rows(table):
        raw_seg = row[segment_index]
        seg = "(null)" if raw_seg is None else str(raw_seg)
        val = _to_float(row[metric_index])
        if val is not None:
            all_vals.append(val)
            buckets.setdefault(seg, []).append(val)

    if not all_vals:
        raise ValueError(f"Metric column '{metric_column}' has no numeric values.")

    overall_mean = statistics.fmean(all_vals)
    segments = []
    for seg, vals in sorted(buckets.items()):
        seg_mean = statistics.fmean(vals)
        lift_pct = (
            ((seg_mean - overall_mean) / abs(overall_mean)) * 100.0
            if overall_mean != 0
            else 0.0
        )
        segments.append(
            {
                "segment": seg,
                "count": len(vals),
                "mean": round(seg_mean, 6),
                "median": round(statistics.median(vals), 6),
                "std": round(statistics.stdev(vals), 6) if len(vals) > 1 else 0.0,
                "min": round(min(vals), 6),
                "max": round(max(vals), 6),
                "lift_vs_overall_pct": round(lift_pct, 2),
            }
        )

    return {
        "segment_column": segment_column,
        "metric_column": metric_column,
        "overall_mean": round(overall_mean, 6),
        "segments": segments,
    }


def simple_linear_regression(
    table: AnalyticsTable,
    *,
    x_column: str,
    y_column: str,
) -> dict[str, Any]:
    """Fit an OLS simple linear regression y = slope * x + intercept."""
    if x_column not in table.columns or y_column not in table.columns:
        raise ValueError("x_column or y_column not found in dataset.")

    x_index = table.columns.index(x_column)
    y_index = table.columns.index(y_column)
    xs: list[float] = []
    ys: list[float] = []
    for row in _iter_rows(table):
        vx = _to_float(row[x_index])
        vy = _to_float(row[y_index])
        if vx is not None and vy is not None:
            xs.append(vx)
            ys.append(vy)

    if len(xs) < 2:
        raise ValueError("At least 2 paired numeric observations are required.")

    mx = statistics.fmean(xs)
    my = statistics.fmean(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx == 0:
        raise ValueError(f"Column '{x_column}' has zero variance.")

    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True))
    slope = sxy / sxx
    intercept = my - slope * mx
    r = _pearson_r(xs, ys) or 0.0
    preds = [slope * x + intercept for x in xs]
    mse = sum((y - p) ** 2 for y, p in zip(ys, preds, strict=True)) / len(xs)
    rmse = math.sqrt(mse)

    return {
        "x_column": x_column,
        "y_column": y_column,
        "sample_size": len(xs),
        "slope": round(slope, 6),
        "intercept": round(intercept, 6),
        "r_squared": round(r**2, 6),
        "pearson_r": round(r, 6),
        "rmse": round(rmse, 6),
    }


def analyze_time_series(
    table: AnalyticsTable,
    *,
    time_column: str,
    metric_column: str,
    limit: int = 100,
) -> dict[str, Any]:
    """Aggregate a metric ordered by a time column with trend and moving average."""
    if time_column not in table.columns or metric_column not in table.columns:
        raise ValueError("time_column or metric_column not found in dataset.")

    time_index = table.columns.index(time_column)
    metric_index = table.columns.index(metric_column)
    buckets: dict[str, list[float]] = {}
    for row in _iter_rows(table):
        t = row[time_index]
        val = _to_float(row[metric_index])
        if t is not None and val is not None:
            buckets.setdefault(str(t), []).append(val)

    if not buckets:
        raise ValueError("No valid (time, metric) pairs found.")

    keys = sorted(buckets.keys())
    points: list[dict[str, Any]] = []
    values: list[float] = []
    for i, key in enumerate(keys):
        avg_val = statistics.fmean(buckets[key])
        values.append(avg_val)
        window = values[max(0, i - 2) : i + 1]
        points.append(
            {
                "period": key,
                "count": len(buckets[key]),
                "mean": round(avg_val, 6),
                "moving_avg_3": round(statistics.fmean(window), 6),
            }
        )

    first_val = values[0]
    last_val = values[-1]
    delta = last_val - first_val
    pct_change = (delta / abs(first_val) * 100.0) if first_val != 0 else 0.0
    trend = "up" if delta > 0 else ("down" if delta < 0 else "flat")
    safe_limit = max(1, min(int(limit), 500))

    return {
        "time_column": time_column,
        "metric_column": metric_column,
        "periods": len(points),
        "first_value": round(first_val, 6),
        "last_value": round(last_val, 6),
        "delta": round(delta, 6),
        "pct_change": round(pct_change, 2),
        "trend": trend,
        "series": points[:safe_limit],
    }
