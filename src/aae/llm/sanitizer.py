"""Strict allowlist sanitization and deterministic fallback summary builders."""

import math
import re
from collections.abc import Mapping
from pathlib import PurePosixPath, PureWindowsPath
from typing import Any

_INFO_KEYS = ("rows", "columns", "source_name")
_COLUMN_KEYS = ("name", "dtype", "missing_count", "missing_ratio", "unique_count")
_NUMERIC_STATS_KEYS = ("min", "max", "mean", "median", "std")
_ISSUE_KEYS = ("code", "severity", "column")

_AB_TOP_KEYS = (
    "source_name",
    "group_column",
    "control_group",
    "treatment_group",
    "alpha",
    "correction_method",
    "flags",
)
_SRM_KEYS = (
    "status",
    "is_borderline",
    "is_mismatch",
    "srm_alpha",
    "borderline_alpha",
    "chi_square",
    "p_value",
    "expected_ratio",
)
_SRM_GROUP_KEYS = ("group", "count", "share")
_PROP_TEST_KEYS = (
    "metric",
    "control_group",
    "treatment_group",
    "control_size",
    "treatment_size",
    "control_rate",
    "treatment_rate",
    "absolute_diff",
    "relative_diff",
    "z_stat",
    "p_value",
    "adjusted_p_value",
    "significant",
    "flags",
)
_MW_TEST_KEYS = (
    "metric",
    "control_group",
    "treatment_group",
    "control_size",
    "treatment_size",
    "control_median",
    "treatment_median",
    "control_mean",
    "treatment_mean",
    "u_stat",
    "z_stat",
    "p_value",
    "adjusted_p_value",
    "significant",
    "outlier_count",
    "outlier_max",
    "flags",
)
_RETENTION_TOP_KEYS = ("source_name", "total_users")
_RETENTION_WINDOW_KEYS = ("label", "cohort_size", "retained_count", "rate")
_COHORT_KEYS = ("cohort_size", "is_empty")

_MAX_TEXT_LENGTH = 256
_MAX_LIST_ITEMS = 50
_EMAIL_RE = re.compile(r"(?i)\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b")
_PHONE_RE = re.compile(r"(?<!\w)\+?\d[\d(). -]{7,}\d(?!\w)")
_PATH_RE = re.compile(r"(?i)(?:[a-z]:[\\/][^\s]+|/(?:[^\s/]+/)+[^\s]*)")


def _safe_text(value: str, *, source_name: bool = False) -> str:
    """Normalize untrusted text, redact obvious identifiers, and cap its size."""
    text = "".join(
        " " if ord(char) < 32 or ord(char) == 127 else char for char in value
    )
    text = " ".join(text.split())
    if source_name:
        # PureWindowsPath handles Windows paths even when running on POSIX.
        text = PureWindowsPath(text).name or PurePosixPath(text).name
    text = _EMAIL_RE.sub("[redacted-email]", text)
    text = _PHONE_RE.sub("[redacted-phone]", text)
    text = _PATH_RE.sub("[redacted-path]", text)
    return text[:_MAX_TEXT_LENGTH]


def _sanitize_value(value: Any, *, key: str = "") -> Any:
    """Keep only bounded JSON-like scalar values and flat scalar lists."""
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, str):
        return _safe_text(value, source_name=key == "source_name")
    if isinstance(value, (list, tuple)):
        result: list[Any] = []
        for item in value[:_MAX_LIST_ITEMS]:
            if isinstance(item, (Mapping, list, tuple)):
                continue
            cleaned = _sanitize_value(item)
            if cleaned is not None or item is None:
                result.append(cleaned)
        return result
    return None


def _pick_keys(source: Mapping[str, Any], keys: tuple[str, ...]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key in keys:
        if key not in source:
            continue
        value = _sanitize_value(source[key], key=key)
        if value is not None or source[key] is None:
            result[key] = value
    return result


def _pick_mapping_list(raw_items: Any, keys: tuple[str, ...]) -> list[dict[str, Any]]:
    if not isinstance(raw_items, (list, tuple)):
        return []
    return [
        _pick_keys(item, keys)
        for item in raw_items[:_MAX_LIST_ITEMS]
        if isinstance(item, Mapping)
    ]


def sanitize_report_payload(report: Mapping[str, Any]) -> dict[str, Any]:
    """Return a fresh copy containing bounded aggregate report fields only."""
    raw_info = report.get("info")
    info = _pick_keys(raw_info, _INFO_KEYS) if isinstance(raw_info, Mapping) else {}

    columns: list[dict[str, Any]] = []
    raw_columns = report.get("columns")
    if isinstance(raw_columns, (list, tuple)):
        for item in raw_columns[:_MAX_LIST_ITEMS]:
            if not isinstance(item, Mapping):
                continue
            col = _pick_keys(item, _COLUMN_KEYS)
            raw_stats = item.get("numeric_stats")
            if isinstance(raw_stats, Mapping):
                col["numeric_stats"] = _pick_keys(raw_stats, _NUMERIC_STATS_KEYS)
            elif "numeric_stats" in item:
                col["numeric_stats"] = None
            columns.append(col)

    issues = _pick_mapping_list(report.get("issues"), _ISSUE_KEYS)

    return {
        "info": info,
        "columns": columns,
        "duplicate_rows": _sanitize_value(report.get("duplicate_rows", 0)),
        "issues": issues,
    }


def sanitize_ab_payload(report: Mapping[str, Any]) -> dict[str, Any]:
    """Return a fresh copy containing bounded aggregate A/B report fields."""
    sanitized = _pick_keys(report, _AB_TOP_KEYS)
    raw_srm = report.get("srm")
    if isinstance(raw_srm, Mapping):
        srm = _pick_keys(raw_srm, _SRM_KEYS)
        srm["groups"] = _pick_mapping_list(raw_srm.get("groups"), _SRM_GROUP_KEYS)
        sanitized["srm"] = srm
    else:
        sanitized["srm"] = {}

    sanitized["proportion_tests"] = _pick_mapping_list(
        report.get("proportion_tests"), _PROP_TEST_KEYS
    )
    sanitized["continuous_tests"] = _pick_mapping_list(
        report.get("continuous_tests"), _MW_TEST_KEYS
    )
    return sanitized


def sanitize_retention_payload(report: Mapping[str, Any]) -> dict[str, Any]:
    """Return a fresh copy containing bounded aggregate retention fields."""
    sanitized = _pick_keys(report, _RETENTION_TOP_KEYS)
    sanitized["overall_windows"] = _pick_mapping_list(
        report.get("overall_windows"), _RETENTION_WINDOW_KEYS
    )

    cohorts: list[dict[str, Any]] = []
    raw_cohorts = report.get("cohorts")
    if isinstance(raw_cohorts, (list, tuple)):
        for item in raw_cohorts[:_MAX_LIST_ITEMS]:
            if not isinstance(item, Mapping):
                continue
            cohort = _pick_keys(item, _COHORT_KEYS)
            cohort["windows"] = _pick_mapping_list(
                item.get("windows"), _RETENTION_WINDOW_KEYS
            )
            cohorts.append(cohort)
    sanitized["cohorts"] = cohorts
    return sanitized


def build_deterministic_summary(sanitized_report: Mapping[str, Any]) -> str:
    """Build a deterministic summary strictly from sanitized aggregate fields."""
    info = sanitized_report.get("info", {})
    source_name = info.get("source_name", "dataset")
    rows = info.get("rows", 0)
    columns = info.get("columns", 0)
    duplicate_rows = sanitized_report.get("duplicate_rows", 0)
    issues = sanitized_report.get("issues", [])

    lines = [
        (
            f"Dataset '{source_name}' has {rows} rows, {columns} columns, "
            f"and {duplicate_rows} exact duplicate row(s)."
        )
    ]

    if not issues:
        lines.append("No data quality issues detected.")
    else:
        lines.append(f"Detected {len(issues)} quality issue(s):")
        for issue in issues:
            severity = issue.get("severity", "info")
            code = issue.get("code", "issue")
            column = issue.get("column")
            message = issue.get("message", "")
            target = f" [{column}]" if column else ""
            suffix = f": {message}" if message else ""
            lines.append(f"- [{severity}] {code}{target}{suffix}")

    return "\n".join(lines)


def _fmt_pct(value: Any) -> str:
    return "n/a" if value is None else f"{float(value) * 100:.2f}%"


def _fmt_p(value: Any) -> str:
    if value is None:
        return "n/a"
    num = float(value)
    return f"{num:.2e}" if num < 0.0001 else f"{num:.4f}"


def build_deterministic_ab_summary(sanitized_report: Mapping[str, Any]) -> str:
    """Build a deterministic summary strictly from sanitized aggregate fields."""
    source_name = sanitized_report.get("source_name", "experiment")
    control = sanitized_report.get("control_group", "control")
    treatment = sanitized_report.get("treatment_group", "treatment")
    srm = sanitized_report.get("srm", {})
    srm_status = srm.get("status", "unknown")
    srm_p = _fmt_p(srm.get("p_value"))
    flags = sanitized_report.get("flags") or []

    lines = [
        f"A/B experiment '{source_name}' ({control} vs {treatment}): "
        f"SRM status is '{srm_status}' (p={srm_p})."
    ]
    if flags:
        lines.append(f"Experiment flags: {', '.join(str(f) for f in flags)}.")

    for test in sanitized_report.get("proportion_tests", []):
        metric = test.get("metric", "metric")
        c_rate = _fmt_pct(test.get("control_rate"))
        t_rate = _fmt_pct(test.get("treatment_rate"))
        p_adj = _fmt_p(test.get("adjusted_p_value"))
        sig = "significant" if test.get("significant") else "not significant"
        lines.append(f"- {metric}: {c_rate} vs {t_rate}, adj_p={p_adj} ({sig}).")

    for test in sanitized_report.get("continuous_tests", []):
        metric = test.get("metric", "metric")
        p_adj = _fmt_p(test.get("adjusted_p_value"))
        sig = "significant" if test.get("significant") else "not significant"
        outliers = test.get("outlier_count", 0)
        lines.append(
            f"- {metric}: med {test.get('control_median')} vs "
            f"{test.get('treatment_median')}, adj_p={p_adj} ({sig}), "
            f"outliers={outliers}."
        )

    return "\n".join(lines)


def build_deterministic_retention_summary(
    sanitized_report: Mapping[str, Any],
) -> str:
    """Build a deterministic retention summary from sanitized aggregate fields."""
    source_name = sanitized_report.get("source_name", "retention")
    total_users = sanitized_report.get("total_users", 0)
    cohorts = sanitized_report.get("cohorts", [])
    empty_count = sum(1 for c in cohorts if c.get("is_empty"))

    lines = [
        f"Retention report '{source_name}': {total_users} user(s) across "
        f"{len(cohorts)} cohort(s) ({empty_count} empty)."
    ]
    for window in sanitized_report.get("overall_windows", []):
        label = window.get("label", "window")
        rate = _fmt_pct(window.get("rate"))
        retained = window.get("retained_count", 0)
        size = window.get("cohort_size", 0)
        lines.append(f"- {label}: {rate} ({retained}/{size}).")

    return "\n".join(lines)


def sanitize_autonomous_payload(report: Mapping[str, Any]) -> dict[str, Any]:
    """Allowlist-sanitize an autonomous analysis report before LLM summarization."""
    quality_keys = ("code", "severity", "column", "message", "metric_value")
    anomaly_keys = (
        "column",
        "total_numeric",
        "iqr_outlier_count",
        "iqr_outlier_ratio",
        "zscore_outlier_count",
        "severity",
    )
    corr_keys = ("column_a", "column_b", "pearson_r", "sample_size", "strength")
    test_keys = ("test_id", "name", "priority", "status", "rationale")

    sanitized: dict[str, Any] = {
        "source_name": _safe_text(
            str(report.get("source_name", "dataset")), source_name=True
        ),
        "rows": int(report.get("rows", 0) or 0),
        "columns": int(report.get("columns", 0) or 0),
        "duplicate_rows": int(report.get("duplicate_rows", 0) or 0),
        "quality_findings": _pick_mapping_list(
            report.get("quality_findings"), quality_keys
        )[:15],
        "anomalies": _pick_mapping_list(report.get("anomalies"), anomaly_keys)[:10],
        "correlations": _pick_mapping_list(report.get("correlations"), corr_keys)[:10],
        "selected_tests": _pick_mapping_list(report.get("selected_tests"), test_keys)[
            :10
        ],
    }
    raw_question = report.get("question")
    if isinstance(raw_question, str) and raw_question.strip():
        sanitized["question"] = _safe_text(raw_question.strip()[:240])
    if isinstance(report.get("ab_report"), Mapping):
        sanitized["ab_summary"] = build_deterministic_ab_summary(
            sanitize_ab_payload(report["ab_report"])
        )
    if isinstance(report.get("retention_report"), Mapping):
        sanitized["retention_summary"] = build_deterministic_retention_summary(
            sanitize_retention_payload(report["retention_report"])
        )
    return sanitized


def build_deterministic_autonomous_summary(
    sanitized_report: Mapping[str, Any],
) -> str:
    """Build a deterministic autonomous EDA summary from sanitized aggregate facts."""
    source_name = sanitized_report.get("source_name", "dataset")
    rows = sanitized_report.get("rows", 0)
    columns = sanitized_report.get("columns", 0)
    duplicates = sanitized_report.get("duplicate_rows", 0)
    quality = sanitized_report.get("quality_findings", [])
    anomalies = sanitized_report.get("anomalies", [])
    correlations = sanitized_report.get("correlations", [])
    tests = sanitized_report.get("selected_tests", [])

    lines = [
        (
            f"Autonomous analysis of '{source_name}': {rows} row(s), "
            f"{columns} column(s), {duplicates} duplicate row(s)."
        )
    ]
    if sanitized_report.get("question"):
        lines.append(f"Business question: {sanitized_report['question']}")

    executed = [t for t in tests if t.get("status") == "executed"]
    lines.append(
        f"Selected {len(tests)} statistical/diagnostic step(s) "
        f"({len(executed)} executed automatically)."
    )

    if quality:
        high_q = sum(1 for q in quality if q.get("severity") == "high")
        lines.append(
            f"Data quality: {len(quality)} finding(s) ({high_q} high severity)."
        )
    else:
        lines.append("Data quality: no major issues flagged.")

    if anomalies:
        top = anomalies[0]
        lines.append(
            f"Anomalies: {len(anomalies)} numeric column(s) flagged "
            f"(top: {top.get('column')} with "
            f"{top.get('iqr_outlier_count')} IQR outlier(s))."
        )
    else:
        lines.append("Anomalies: no significant numeric outliers detected.")

    if correlations:
        top_corr = correlations[0]
        r_val = top_corr.get("pearson_r")
        r_str = f"{float(r_val):.3f}" if r_val is not None else "n/a"
        lines.append(
            f"Strongest correlation: {top_corr.get('column_a')} vs "
            f"{top_corr.get('column_b')} (r={r_str}, {top_corr.get('strength')})."
        )

    if sanitized_report.get("ab_summary"):
        lines.append(sanitized_report["ab_summary"])
    if sanitized_report.get("retention_summary"):
        lines.append(sanitized_report["retention_summary"])

    return "\n".join(lines)


def sanitize_agent_evidence_payload(report: Mapping[str, Any]) -> dict[str, Any]:
    """Send bounded, verified evidence references, not raw rows or cohort names."""
    result: dict[str, Any] = {
        "question": _safe_text(str(report.get("question", ""))),
        "evidence": [],
    }
    raw = report.get("evidence")
    if not isinstance(raw, (list, tuple)):
        return result
    # Include the compact registry rather than duplicating entire report summaries.
    for item in raw[:60]:
        if not isinstance(item, Mapping):
            continue
        ref_id = item.get("id")
        if not isinstance(ref_id, str) or not re.fullmatch(
            r"ev_[A-Za-z0-9_]{1,100}", ref_id
        ):
            continue
        label, display = item.get("label"), item.get("display")
        if not isinstance(label, str) or not isinstance(display, str):
            continue
        if re.fullmatch(r"ev_ret_(?:cohort_\d+_name|win_\d+_best_names)", ref_id):
            # Names might contain personal identifiers. Resolve only after inference.
            display = "cohort name (redacted; use the reference)"
        result["evidence"].append(
            {
                "id": ref_id,
                "label": _safe_text(label),
                "display": _safe_text(display),
            }
        )
    return result
