"""Deterministic JSON and Markdown renderers for AAE analytics reports."""

import json
from typing import Any

from aae.analytics.models import (
    ABExperimentReport,
    CohortRetention,
    MannWhitneyResult,
    ProportionTestResult,
    RetentionReport,
    RetentionWindow,
    SRMResult,
)


def _escape_md_cell(value: str) -> str:
    return value.replace("|", r"\|").replace("\n", " ")


def _format_pct(value: float | None) -> str:
    if value is None:
        return "—"
    return f"{value * 100:.2f}%"


def _format_p_value(value: float | None) -> str:
    if value is None:
        return "—"
    if value < 0.0001:
        return f"{value:.2e}"
    return f"{value:.4f}"


def _format_num(value: float | None) -> str:
    if value is None:
        return "—"
    return f"{value:.4g}"


def _format_flags(flags: tuple[str, ...]) -> str:
    if not flags:
        return "—"
    return ", ".join(f"`{flag}`" for flag in flags)


def _window_to_dict(window: RetentionWindow) -> dict[str, Any]:
    return {
        "label": window.label,
        "cohort_size": window.cohort_size,
        "retained_count": window.retained_count,
        "rate": window.rate,
    }


def _cohort_to_dict(cohort: CohortRetention) -> dict[str, Any]:
    return {
        "cohort_key": cohort.cohort_key,
        "cohort_size": cohort.cohort_size,
        "is_empty": cohort.is_empty,
        "windows": [_window_to_dict(w) for w in cohort.windows],
    }


def retention_to_dict(report: RetentionReport) -> dict[str, Any]:
    """Convert a RetentionReport into a plain JSON-serializable dictionary."""
    return {
        "source_name": report.source_name,
        "total_users": report.total_users,
        "overall_windows": [_window_to_dict(w) for w in report.overall_windows],
        "cohorts": [_cohort_to_dict(c) for c in report.cohorts],
    }


def render_retention_json(report: RetentionReport) -> str:
    """Render a RetentionReport as deterministic UTF-8 JSON."""
    return json.dumps(retention_to_dict(report), indent=2, ensure_ascii=False) + "\n"


def render_retention_markdown(report: RetentionReport) -> str:
    """Render a RetentionReport as a deterministic UTF-8 Markdown report."""
    lines = [
        f"# Retention Report: {report.source_name}",
        "",
        "## Summary",
        "",
        f"- **Total users:** {report.total_users}",
        f"- **Cohorts:** {len(report.cohorts)}",
        "",
        "## Overall Retention",
        "",
    ]

    if not report.overall_windows:
        lines.append("No retention windows computed.")
    else:
        lines.extend(
            [
                "| Window | Cohort Size | Retained | Rate |",
                "| --- | --- | --- | --- |",
            ]
        )
        for window in report.overall_windows:
            lines.append(
                f"| `{_escape_md_cell(window.label)}` | {window.cohort_size} | "
                f"{window.retained_count} | {_format_pct(window.rate)} |"
            )

    if report.cohorts:
        lines.extend(["", "## Cohort Breakdown", ""])
        window_labels = (
            [w.label for w in report.cohorts[0].windows]
            if report.cohorts[0].windows
            else []
        )
        header = ["Cohort", "Size", "Status", *window_labels]
        lines.append("| " + " | ".join(header) + " |")
        lines.append("| " + " | ".join(["---"] * len(header)) + " |")
        for cohort in report.cohorts:
            status = "empty" if cohort.is_empty else "ok"
            values = [
                f"{_format_pct(w.rate)} ({w.retained_count})"
                if not cohort.is_empty
                else "—"
                for w in cohort.windows
            ]
            row = [
                f"`{_escape_md_cell(cohort.cohort_key)}`",
                str(cohort.cohort_size),
                status,
                *values,
            ]
            lines.append("| " + " | ".join(row) + " |")

    lines.append("")
    return "\n".join(lines)


def _srm_to_dict(srm: SRMResult) -> dict[str, Any]:
    return {
        "status": srm.status,
        "is_borderline": srm.is_borderline,
        "is_mismatch": srm.is_mismatch,
        "srm_alpha": srm.srm_alpha,
        "borderline_alpha": srm.borderline_alpha,
        "chi_square": srm.chi_square,
        "p_value": srm.p_value,
        "expected_ratio": list(srm.expected_ratio),
        "groups": [
            {"group": g.group, "count": g.count, "share": g.share} for g in srm.groups
        ],
    }


def _prop_test_to_dict(result: ProportionTestResult) -> dict[str, Any]:
    return {
        "metric": result.metric,
        "control_group": result.control_group,
        "treatment_group": result.treatment_group,
        "control_size": result.control_size,
        "treatment_size": result.treatment_size,
        "control_rate": result.control_rate,
        "treatment_rate": result.treatment_rate,
        "absolute_diff": result.absolute_diff,
        "relative_diff": result.relative_diff,
        "z_stat": result.z_stat,
        "p_value": result.p_value,
        "adjusted_p_value": result.adjusted_p_value,
        "significant": result.significant,
        "flags": list(result.flags),
    }


def _mw_test_to_dict(result: MannWhitneyResult) -> dict[str, Any]:
    return {
        "metric": result.metric,
        "control_group": result.control_group,
        "treatment_group": result.treatment_group,
        "control_size": result.control_size,
        "treatment_size": result.treatment_size,
        "control_median": result.control_median,
        "treatment_median": result.treatment_median,
        "control_mean": result.control_mean,
        "treatment_mean": result.treatment_mean,
        "u_stat": result.u_stat,
        "z_stat": result.z_stat,
        "p_value": result.p_value,
        "adjusted_p_value": result.adjusted_p_value,
        "significant": result.significant,
        "outlier_count": result.outlier_count,
        "outlier_max": result.outlier_max,
        "flags": list(result.flags),
    }


def ab_report_to_dict(report: ABExperimentReport) -> dict[str, Any]:
    """Convert an ABExperimentReport into a plain JSON-serializable dictionary."""
    return {
        "source_name": report.source_name,
        "group_column": report.group_column,
        "control_group": report.control_group,
        "treatment_group": report.treatment_group,
        "alpha": report.alpha,
        "correction_method": report.correction_method,
        "flags": list(report.flags),
        "srm": _srm_to_dict(report.srm),
        "proportion_tests": [_prop_test_to_dict(r) for r in report.proportion_tests],
        "continuous_tests": [_mw_test_to_dict(r) for r in report.continuous_tests],
    }


def render_ab_json(report: ABExperimentReport) -> str:
    """Render an ABExperimentReport as deterministic UTF-8 JSON."""
    return json.dumps(ab_report_to_dict(report), indent=2, ensure_ascii=False) + "\n"


def render_ab_markdown(report: ABExperimentReport) -> str:
    """Render an ABExperimentReport as a deterministic UTF-8 Markdown report."""
    lines = [
        f"# A/B Experiment Report: {report.source_name}",
        "",
        "## Overview",
        "",
        f"- **Group column:** `{report.group_column}`",
        f"- **Control vs Treatment:** `{report.control_group}` vs "
        f"`{report.treatment_group}`",
        f"- **Alpha:** {report.alpha}",
        f"- **Correction method:** `{report.correction_method}`",
        f"- **Flags:** {_format_flags(report.flags)}",
        "",
        "## SRM Check",
        "",
        f"- **Status:** `{report.srm.status}`",
        f"- **Chi-square:** {_format_num(report.srm.chi_square)}",
        f"- **p-value:** {_format_p_value(report.srm.p_value)}",
        "",
    ]

    if report.srm.groups:
        lines.extend(
            [
                "| Group | Count | Share |",
                "| --- | --- | --- |",
            ]
        )
        for group in report.srm.groups:
            lines.append(
                f"| `{_escape_md_cell(group.group)}` | {group.count} | "
                f"{_format_pct(group.share)} |"
            )

    if report.proportion_tests:
        lines.extend(
            [
                "",
                "## Proportion Tests",
                "",
                "| Metric | Control | Treatment | Diff | p-value | Adj. p | "
                "Sig | Flags |",
                "| --- | --- | --- | --- | --- | --- | --- | --- |",
            ]
        )
        for res in report.proportion_tests:
            sig = "yes" if res.significant else "no"
            diff = _format_pct(res.absolute_diff)
            lines.append(
                f"| `{_escape_md_cell(res.metric)}` | "
                f"{_format_pct(res.control_rate)} | "
                f"{_format_pct(res.treatment_rate)} | "
                f"{diff} | {_format_p_value(res.p_value)} | "
                f"{_format_p_value(res.adjusted_p_value)} | {sig} | "
                f"{_format_flags(res.flags)} |"
            )

    if report.continuous_tests:
        lines.extend(
            [
                "",
                "## Continuous Tests (Mann-Whitney U)",
                "",
                "| Metric | Control Med | Treatment Med | p-value | Adj. p | "
                "Outliers | Sig | Flags |",
                "| --- | --- | --- | --- | --- | --- | --- | --- |",
            ]
        )
        for res in report.continuous_tests:
            sig = "yes" if res.significant else "no"
            outlier_info = (
                f"{res.outlier_count} (max={_format_num(res.outlier_max)})"
                if res.outlier_count > 0
                else "0"
            )
            lines.append(
                f"| `{_escape_md_cell(res.metric)}` | "
                f"{_format_num(res.control_median)} | "
                f"{_format_num(res.treatment_median)} | "
                f"{_format_p_value(res.p_value)} | "
                f"{_format_p_value(res.adjusted_p_value)} | "
                f"{outlier_info} | {sig} | {_format_flags(res.flags)} |"
            )

    lines.append("")
    return "\n".join(lines)
