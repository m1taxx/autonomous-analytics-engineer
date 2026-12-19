"""Deterministic, strict-JSON Plotly chart builders for AAE reports."""

import html
import math
from collections.abc import Mapping
from typing import Any

import plotly.graph_objects as go
import plotly.io as pio


def _json_safe(value: Any) -> Any:
    """Recursively convert values to strict JSON-safe plain Python types."""
    if value is None or isinstance(value, (bool, str)):
        return value
    if isinstance(value, int):
        return int(value)
    if isinstance(value, float):
        return float(value) if math.isfinite(value) else None
    if isinstance(value, Mapping):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    # Handle NumPy-like scalars/arrays without importing numpy directly.
    if hasattr(value, "tolist"):
        return _json_safe(value.tolist())
    if hasattr(value, "item"):
        return _json_safe(value.item())
    return str(value)


def _to_safe_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        num = float(value)
        return num if math.isfinite(num) else None
    if hasattr(value, "item"):
        return _to_safe_float(value.item())
    return None


def _escape_labels(value: Any) -> Any:
    """Escape HTML-sensitive characters in text fields for safe HTML embedding."""
    if isinstance(value, str):
        return html.escape(value, quote=True)
    if isinstance(value, Mapping):
        return {str(k): _escape_labels(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_escape_labels(item) for item in value]
    return value


def _figure_to_dict(fig: go.Figure) -> dict[str, Any]:
    raw = fig.to_plotly_json()
    return _json_safe(raw)


def build_missingness_chart(profile: Mapping[str, Any]) -> dict[str, Any]:
    """Build a bar chart of missing-value ratio per column from a profile dict."""
    columns = profile.get("columns") or []
    names: list[str] = []
    ratios: list[float | None] = []
    for col in columns:
        if not isinstance(col, Mapping):
            continue
        names.append(str(col.get("name", "")))
        ratios.append(_to_safe_float(col.get("missing_ratio")))

    fig = go.Figure(
        data=[
            go.Bar(
                name="Missing Ratio",
                x=names,
                y=ratios,
                marker_color="#2563eb",
            )
        ],
        layout=go.Layout(
            title="Missing Values Ratio by Column",
            xaxis_title="Column",
            yaxis_title="Missing Ratio",
            yaxis={"range": [0, 1]},
        ),
    )
    return _figure_to_dict(fig)


def build_ab_srm_chart(ab_report: Mapping[str, Any]) -> dict[str, Any]:
    """Build a grouped bar chart comparing observed vs expected group shares."""
    srm = ab_report.get("srm") or {}
    groups = srm.get("groups") or []
    raw_expected = srm.get("expected_ratio")

    names: list[str] = []
    observed: list[float | None] = []
    for group in groups:
        if not isinstance(group, Mapping):
            continue
        names.append(str(group.get("group", "")))
        observed.append(_to_safe_float(group.get("share")))

    expected: list[float | None] = [None] * len(names)
    if isinstance(raw_expected, (list, tuple)) and len(raw_expected) == len(names):
        safe_ratios = [_to_safe_float(r) for r in raw_expected]
        if all(r is not None and r > 0 for r in safe_ratios):
            total = sum(r for r in safe_ratios if r is not None)
            if total > 0 and math.isfinite(total):
                expected = [
                    r / total if r is not None else None for r in safe_ratios
                ]

    status = str(srm.get("status", "unknown"))
    fig = go.Figure(
        data=[
            go.Bar(name="Observed", x=names, y=observed, marker_color="#0f766e"),
            go.Bar(name="Expected", x=names, y=expected, marker_color="#94a3b8"),
        ],
        layout=go.Layout(
            title=f"Sample Ratio Mismatch (status: {status})",
            barmode="group",
            xaxis_title="Group",
            yaxis_title="Share",
            yaxis={"range": [0, 1]},
        ),
    )
    return _figure_to_dict(fig)


def build_ab_proportion_chart(ab_report: Mapping[str, Any]) -> dict[str, Any]:
    """Build a grouped bar chart comparing control vs treatment conversion rates."""
    tests = ab_report.get("proportion_tests") or []
    metrics: list[str] = []
    control_rates: list[float | None] = []
    treatment_rates: list[float | None] = []
    for item in tests:
        if not isinstance(item, Mapping):
            continue
        label = str(item.get("metric", ""))
        if item.get("significant"):
            label = f"{label} *"
        metrics.append(label)
        control_rates.append(_to_safe_float(item.get("control_rate")))
        treatment_rates.append(_to_safe_float(item.get("treatment_rate")))

    control_name = str(ab_report.get("control_group", "Control"))
    treatment_name = str(ab_report.get("treatment_group", "Treatment"))

    fig = go.Figure(
        data=[
            go.Bar(
                name=control_name,
                x=metrics,
                y=control_rates,
                marker_color="#64748b",
            ),
            go.Bar(
                name=treatment_name,
                x=metrics,
                y=treatment_rates,
                marker_color="#2563eb",
            ),
        ],
        layout=go.Layout(
            title="A/B Test Proportion Metrics",
            barmode="group",
            xaxis_title="Metric (* significant)",
            yaxis_title="Rate",
        ),
    )
    return _figure_to_dict(fig)


def build_retention_chart(retention_report: Mapping[str, Any]) -> dict[str, Any]:
    """Build a line chart of overall and per-cohort retention curves."""
    traces: list[go.Scatter] = []

    overall_windows = retention_report.get("overall_windows") or []
    overall_x = [
        str(w.get("label", "")) for w in overall_windows if isinstance(w, Mapping)
    ]
    overall_y = [
        _to_safe_float(w.get("rate"))
        for w in overall_windows
        if isinstance(w, Mapping)
    ]
    if overall_x:
        traces.append(
            go.Scatter(
                name="Overall",
                x=overall_x,
                y=overall_y,
                mode="lines+markers",
                connectgaps=False,
            )
        )

    cohorts = retention_report.get("cohorts") or []
    for cohort in cohorts:
        if not isinstance(cohort, Mapping):
            continue
        cohort_key = str(cohort.get("cohort_key", "cohort"))
        windows = cohort.get("windows") or []
        c_x = [str(w.get("label", "")) for w in windows if isinstance(w, Mapping)]
        c_y = [
            _to_safe_float(w.get("rate")) for w in windows if isinstance(w, Mapping)
        ]
        if c_x:
            traces.append(
                go.Scatter(
                    name=cohort_key,
                    x=c_x,
                    y=c_y,
                    mode="lines+markers",
                    connectgaps=False,
                )
            )

    fig = go.Figure(
        data=traces,
        layout=go.Layout(
            title="Retention Curves",
            xaxis_title="Window",
            yaxis_title="Retention Rate",
            yaxis={"range": [0, 1]},
        ),
    )
    return _figure_to_dict(fig)


def render_figure_html(
    figure_dict: Mapping[str, Any],
    *,
    include_plotlyjs: bool | str = True,
) -> str:
    """Render a sanitized Plotly figure dict to offline-first HTML safely."""
    safe_dict = _escape_labels(_json_safe(figure_dict))
    fig = go.Figure(safe_dict)
    return pio.to_html(
        fig,
        full_html=True,
        include_plotlyjs=include_plotlyjs,
    )
