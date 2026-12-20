"""Dedicated deterministic handlers for each allowlisted agent tool."""

import re
from collections.abc import Callable
from typing import Any

from aae.analytics import AnalyticsTable, compute_retention_from_flags
from aae.analytics.ab import evaluate_ab_experiment
from aae.analytics.autonomous import (
    _classify_columns,
    _count_duplicates,
    _detect_quality_findings,
    _find_retention_flags,
    _find_two_group_column,
    compute_numeric_correlations,
    detect_anomalies,
)
from aae.reporting import ab_report_to_dict, retention_to_dict

ToolContext = dict[str, Any]
ToolHandler = Callable[[AnalyticsTable, dict[str, Any], ToolContext], str]


def _ensure_column_meta(table: AnalyticsTable, ctx: ToolContext) -> None:
    if "numeric_columns" not in ctx:
        num, cat, binary = _classify_columns(table)
        ctx["numeric_columns"] = num
        ctx["categorical_columns"] = cat
        ctx["binary_columns"] = binary


def handle_profile(
    table: AnalyticsTable, params: dict[str, Any], ctx: ToolContext
) -> str:
    """Compute dimensions, duplicate count, column types, and quality findings."""
    _ensure_column_meta(table, ctx)
    dups = _count_duplicates(table)
    ctx["rows"] = len(table.rows)
    ctx["columns"] = len(table.columns)
    ctx["duplicate_rows"] = dups
    if params.get("include_quality", True):
        findings = _detect_quality_findings(table, duplicate_rows=dups)
        ctx["quality_findings"] = [
            {
                "code": f.code,
                "severity": f.severity,
                "column": f.column,
                "message": f.message,
                "metric_value": f.metric_value,
            }
            for f in findings
        ]
    else:
        ctx.setdefault("quality_findings", [])
    return (
        f"Profiled {ctx['rows']:,} rows x {ctx['columns']} cols "
        f"(duplicates: {dups})."
    )


def handle_ab(
    table: AnalyticsTable, params: dict[str, Any], ctx: ToolContext
) -> str:
    """Execute A/B experiment evaluation when a clear 2-group column exists."""
    _ensure_column_meta(table, ctx)
    group_info = _find_two_group_column(table)
    if group_info is None:
        ctx["ab_report"] = None
        return "Skipped A/B test: no clear two-group split column detected."

    group_col, control, treatment = group_info
    binary_cols: tuple[str, ...] = ctx["binary_columns"]
    numeric_cols: tuple[str, ...] = ctx["numeric_columns"]
    question = str(ctx.get("question", "")).lower()
    flags, _ = _find_retention_flags(table)

    def eligible(column: str) -> bool:
        if column == group_col:
            return False
        name = column.lower()
        # Automatic selection is heuristic, not an assertion of business meaning.
        technical = (
            name in {"id", "userid", "rowid", "index"}
            or name.endswith("_id")
            or bool(re.search(
                r"(?:^|_)(?:outlier|outliers|anomaly|missing)(?:_|$)", name
            ))
        )
        explicit = bool(re.search(
            rf"(?<!\w){re.escape(name)}(?!\w)", question
        ))
        return not technical or explicit

    if ctx.get("compare_retention_groups"):
        prop_metrics = tuple(c for c in flags.values() if c in binary_cols)
        cont_metrics = ()
    else:
        prop_metrics = tuple(c for c in binary_cols if eligible(c))
        cont_metrics = tuple(
            c for c in numeric_cols if eligible(c) and c not in prop_metrics
        )
    ctx["ab_excluded_columns"] = [
        c for c in (*binary_cols, *numeric_cols)
        if c != group_col and c not in prop_metrics and c not in cont_metrics
    ]
    ctx["ab_excluded_columns"] = list(dict.fromkeys(ctx["ab_excluded_columns"]))
    if not prop_metrics and not cont_metrics:
        ctx["ab_report"] = None
        return "Skipped A/B test: no numeric or binary metrics available."

    alpha = float(params.get("alpha", 0.05))
    report = evaluate_ab_experiment(
        table,
        group_column=group_col,
        control_group=control,
        treatment_group=treatment,
        proportion_metrics=prop_metrics,
        continuous_metrics=cont_metrics,
        alpha=alpha,
        correction_method="holm",
    )
    ctx["ab_report"] = ab_report_to_dict(report)
    return f"Evaluated A/B on '{group_col}' ({control} vs {treatment}, alpha={alpha})."


def handle_retention(
    table: AnalyticsTable, params: dict[str, Any], ctx: ToolContext
) -> str:
    """Compute retention rates from detected retention flag columns."""
    flags, cohort = _find_retention_flags(table)
    if not flags:
        ctx["retention_report"] = None
        return "Skipped retention: no D1/D7/D30-style flag columns detected."
    # Prefer the experiment split for group-comparison requests and use a
    # detected cohort column otherwise. Avoid high-cardinality/PII groupings.
    split = _find_two_group_column(table)
    if (
        ctx.get("compare_retention_groups") and split
        and not (cohort and ctx.get("prefer_retention_cohort"))
    ):
        cohort = split[0]
    elif cohort is None and split:
        cohort = split[0]
    if not params.get("include_cohorts", True) and not ctx.get(
        "compare_retention_groups"
    ):
        cohort = None
    if cohort is not None:
        index = table.columns.index(cohort)
        groups: set[str] = set()
        for row in table.rows:
            groups.add("<missing>" if row[index] is None else str(row[index]))
            if len(groups) > 20:
                cohort = None
                break
    report = compute_retention_from_flags(table, flags, cohort_column=cohort)
    ctx["retention_flag_columns"] = flags
    ctx["retention_group_column"] = cohort
    ctx["retention_report"] = retention_to_dict(report)
    labels = ", ".join(flags.keys())
    return f"Computed retention windows ({labels}) across {report.total_users:,} users."


def handle_anomalies(
    table: AnalyticsTable, params: dict[str, Any], ctx: ToolContext
) -> str:
    """Run IQR/Z-score outlier detection across numeric columns."""
    _ensure_column_meta(table, ctx)
    method = str(params.get("method", "iqr_zscore"))
    anomalies = detect_anomalies(table, numeric_columns=ctx["numeric_columns"])
    ctx["anomalies"] = [
        {
            "column": a.column,
            "total_numeric": a.total_numeric,
            "iqr_outlier_count": a.iqr_outlier_count if method != "zscore" else 0,
            "iqr_outlier_ratio": a.iqr_outlier_ratio,
            "zscore_outlier_count": a.zscore_outlier_count if method != "iqr" else 0,
            "lower_fence": a.lower_fence,
            "upper_fence": a.upper_fence,
            "mean": a.mean,
            "std": a.std,
            "sample_values": list(a.sample_values),
            "severity": a.severity,
        }
        for a in anomalies
    ]
    return (
        f"Scanned {len(ctx['numeric_columns'])} numeric cols "
        f"({len(anomalies)} flagged)."
    )


def handle_correlations(
    table: AnalyticsTable, params: dict[str, Any], ctx: ToolContext
) -> str:
    """Compute pairwise Pearson correlations using validated min_abs_r threshold."""
    _ensure_column_meta(table, ctx)
    min_abs_r = float(params.get("min_abs_r", 0.3))
    pairs = compute_numeric_correlations(
        table,
        numeric_columns=ctx["numeric_columns"],
        min_abs_r=min_abs_r,
    )
    ctx["correlations"] = [
        {
            "column_a": p.column_a,
            "column_b": p.column_b,
            "pearson_r": p.pearson_r,
            "sample_size": p.sample_size,
            "strength": p.strength,
        }
        for p in pairs
    ]
    return f"Found {len(pairs)} correlation pair(s) with |r| >= {min_abs_r:.2f}."


def handle_charts(
    table: AnalyticsTable, params: dict[str, Any], ctx: ToolContext
) -> str:
    """Build inline Plotly figures for analyses already executed in ctx."""
    max_charts = int(params.get("max_charts", 3))
    try:
        from aae import viz
    except ModuleNotFoundError:
        ctx["charts"] = []
        return "Skipped charts: plotly optional dependency is not installed."

    charts: list[dict[str, Any]] = []
    if ctx.get("ab_report") and len(charts) < max_charts:
        charts.append(
            {
                "id": "ab_proportions",
                "title": "A/B Proportion Comparison",
                "figure": viz.build_ab_proportion_chart(ctx["ab_report"]),
            }
        )
    if ctx.get("retention_report") and len(charts) < max_charts:
        charts.append(
            {
                "id": "retention_curve",
                "title": "Retention Windows",
                "figure": viz.build_retention_chart(ctx["retention_report"]),
            }
        )
    ctx["charts"] = charts
    return f"Built {len(charts)} inline chart(s) (limit: {max_charts})."


def _record_ws(ctx: ToolContext, key: str, payload: dict[str, Any]) -> None:
    results = ctx.setdefault("workspace_results", {})
    results[key] = payload


def handle_filter(
    table: AnalyticsTable, params: dict[str, Any], ctx: ToolContext
) -> str:
    from aae.analytics.workspace_tools import filter_rows

    res = filter_rows(
        table,
        column=str(params["column"]),
        op=str(params["op"]),
        value=params["value"],
        limit=int(params.get("limit", 50)),
    )
    _record_ws(ctx, "filter", res)
    return f"Filtered {res['total_matched']:,} matching row(s) on '{res['column']}'."


def handle_group_agg(
    table: AnalyticsTable, params: dict[str, Any], ctx: ToolContext
) -> str:
    from aae.analytics.workspace_tools import group_aggregate

    res = group_aggregate(
        table,
        group_by=str(params["group_by"]),
        metric=str(params["metric"]),
        agg=str(params.get("agg", "mean")),
        limit=int(params.get("limit", 25)),
    )
    _record_ws(ctx, "group_agg", res)
    return (
        f"Aggregated {res['agg']}({res['metric']}) across "
        f"{res['total_groups']} group(s) by '{res['group_by']}'."
    )


def handle_distribution(
    table: AnalyticsTable, params: dict[str, Any], ctx: ToolContext
) -> str:
    from aae.analytics.workspace_tools import compute_distribution

    res = compute_distribution(
        table,
        column=str(params["column"]),
        bins=int(params.get("bins", 8)),
    )
    _record_ws(ctx, "distribution", res)
    return (
        f"Computed distribution for '{res['column']}' "
        f"(mean={res['mean']:.3f}, bins={len(res['bins'])})."
    )


def handle_correlation_matrix(
    table: AnalyticsTable, params: dict[str, Any], ctx: ToolContext
) -> str:
    from aae.analytics.workspace_tools import compute_correlation_matrix

    res = compute_correlation_matrix(
        table,
        numeric_columns=params.get("columns"),
    )
    _record_ws(ctx, "correlation_matrix", res)
    return f"Built {len(res['columns'])}x{len(res['columns'])} correlation matrix."


def handle_segment_compare(
    table: AnalyticsTable, params: dict[str, Any], ctx: ToolContext
) -> str:
    from aae.analytics.workspace_tools import compare_segments

    res = compare_segments(
        table,
        segment_column=str(params["segment_column"]),
        metric_column=str(params["metric_column"]),
    )
    _record_ws(ctx, "segment_compare", res)
    return (
        f"Compared {len(res['segments'])} segment(s) on '{res['metric_column']}'."
    )


def handle_linear_regression(
    table: AnalyticsTable, params: dict[str, Any], ctx: ToolContext
) -> str:
    from aae.analytics.workspace_tools import simple_linear_regression

    res = simple_linear_regression(
        table,
        x_column=str(params["x_column"]),
        y_column=str(params["y_column"]),
    )
    _record_ws(ctx, "linear_regression", res)
    return (
        f"Linear regression {res['y_column']} ~ {res['x_column']}: "
        f"slope={res['slope']:.4f}, R2={res['r_squared']:.4f}."
    )


def handle_time_series(
    table: AnalyticsTable, params: dict[str, Any], ctx: ToolContext
) -> str:
    from aae.analytics.workspace_tools import analyze_time_series

    res = analyze_time_series(
        table,
        time_column=str(params["time_column"]),
        metric_column=str(params["metric_column"]),
        limit=int(params.get("limit", 100)),
    )
    _record_ws(ctx, "time_series", res)
    return (
        f"Analyzed {res['periods']} period(s) for '{res['metric_column']}' "
        f"(trend: {res['trend']}, {res['pct_change']:+.2f}%)."
    )


def handle_sql_query(
    table: AnalyticsTable, params: dict[str, Any], ctx: ToolContext
) -> str:
    from aae.warehouse import WarehouseSession

    extra_tables = ctx.get("warehouse_tables")
    tables_map = dict(extra_tables) if isinstance(extra_tables, dict) else {}
    tables_map.setdefault("dataset", table)
    session = WarehouseSession(tables_map)
    res = session.query(str(params["sql"]), max_rows=int(params.get("max_rows", 200)))
    _record_ws(ctx, "sql_query", res.to_dict())
    return f"Executed {res.engine.upper()} SQL returning {res.row_count} row(s)."


TOOL_HANDLERS: dict[str, ToolHandler] = {
    "profile": handle_profile,
    "ab": handle_ab,
    "retention": handle_retention,
    "anomalies": handle_anomalies,
    "correlations": handle_correlations,
    "chart": handle_charts,
    "charts": handle_charts,
    "filter": handle_filter,
    "group_agg": handle_group_agg,
    "distribution": handle_distribution,
    "correlation_matrix": handle_correlation_matrix,
    "segment_compare": handle_segment_compare,
    "linear_regression": handle_linear_regression,
    "time_series": handle_time_series,
    "sql_query": handle_sql_query,
}
