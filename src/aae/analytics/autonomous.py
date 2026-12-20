"""Deterministic Auto-EDA, anomaly detection, and test selection for AAE."""

import math
import re
from collections import Counter
from dataclasses import dataclass
from typing import Any, Literal

from aae.analytics.ab import evaluate_ab_experiment
from aae.analytics.models import ABExperimentReport, AnalyticsTable, RetentionReport
from aae.analytics.retention import compute_retention_from_flags

Severity = Literal["low", "medium", "high"]
_GROUP_COLUMN_HINTS = (
    "group",
    "variant",
    "arm",
    "bucket",
    "treatment",
    "version",
    "split",
)
_RETENTION_FLAG_PATTERN = re.compile(
    r"^(?:d|day|retention(?:[_\-\s]?d(?:ay)?)?)[_\-\s]?(\d+)(?:_?retained)?$",
    re.IGNORECASE,
)
_COHORT_COLUMN_HINTS = (
    "cohort",
    "signup_date",
    "install_date",
    "reg_date",
    "cohort_date",
)

_AB_KEYWORDS = (
    "a/b",
    "ab test",
    "ab-test",
    "experiment",
    "variant",
    "conversion",
    "treatment",
    "control",
    "uplift",
    "lift",
    "srm",
    "а/б",
    "эксперимент",
    "вариант",
    "конверс",
    "аплифт",
)
_RETENTION_KEYWORDS = (
    "retention",
    "cohort",
    "churn",
    "retained",
    "d1",
    "d7",
    "d30",
    "ретенш",
    "удержан",
    "когорт",
    "отток",
)
_CORRELATION_KEYWORDS = (
    "correlation",
    "correlate",
    "relationship",
    "driver",
    "factor",
    "связ",
    "коррел",
    "зависим",
    "влия",
    "фактор",
)
_ANOMALY_KEYWORDS = (
    "anomaly",
    "anomalies",
    "outlier",
    "spike",
    "weird",
    "quality",
    "аномал",
    "выброс",
    "ошибк",
    "качеств",
)


@dataclass(frozen=True)
class DataQualityFinding:
    """Deterministic data-quality observation about a column or table."""

    code: str
    severity: Severity
    column: str | None
    message: str
    metric_value: float | None = None


@dataclass(frozen=True)
class AnomalyFinding:
    """Numeric outlier summary computed via IQR fences and Z-score extremes."""

    column: str
    total_numeric: int
    iqr_outlier_count: int
    iqr_outlier_ratio: float
    zscore_outlier_count: int
    lower_fence: float
    upper_fence: float
    mean: float
    std: float
    sample_values: tuple[float, ...]
    severity: Severity


@dataclass(frozen=True)
class CorrelationFinding:
    """Pairwise Pearson correlation between two numeric columns."""

    column_a: str
    column_b: str
    pearson_r: float
    sample_size: int
    strength: Literal["moderate", "strong"]


@dataclass(frozen=True)
class RecommendedTest:
    """Deterministic statistical test or diagnostic selected for the dataset."""

    test_id: str
    name: str
    priority: int
    status: Literal["executed", "recommended"]
    rationale: str
    columns: tuple[str, ...]


@dataclass(frozen=True)
class AutonomousAnalysisReport:
    """Immutable report emitted by AAE's autonomous EDA workflow."""

    source_name: str
    question: str | None
    rows: int
    columns: int
    duplicate_rows: int
    numeric_columns: tuple[str, ...]
    categorical_columns: tuple[str, ...]
    binary_columns: tuple[str, ...]
    quality_findings: tuple[DataQualityFinding, ...]
    anomalies: tuple[AnomalyFinding, ...]
    correlations: tuple[CorrelationFinding, ...]
    selected_tests: tuple[RecommendedTest, ...]
    ab_report: ABExperimentReport | None
    retention_report: RetentionReport | None
    execution_notes: tuple[str, ...]


def _is_missing(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, float) and math.isnan(value):
        return True
    if isinstance(value, str) and value.strip() == "":
        return True
    return False


def _to_float(value: Any) -> float | None:
    if _is_missing(value) or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        num = float(value)
        return num if math.isfinite(num) else None
    if isinstance(value, str):
        try:
            num = float(value.strip())
        except ValueError:
            return None
        return num if math.isfinite(num) else None
    return None


def _quantile(sorted_values: list[float], q: float) -> float:
    n = len(sorted_values)
    if n == 0:
        raise ValueError("Cannot compute quantile of empty sequence.")
    if n == 1:
        return sorted_values[0]
    pos = q * (n - 1)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return sorted_values[lo]
    weight = pos - lo
    return sorted_values[lo] * (1.0 - weight) + sorted_values[hi] * weight


def _classify_columns(
    table: AnalyticsTable,
) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    numeric_cols: list[str] = []
    categorical_cols: list[str] = []
    binary_cols: list[str] = []

    for idx, col_name in enumerate(table.columns):
        non_missing = [row[idx] for row in table.rows if not _is_missing(row[idx])]
        if not non_missing:
            categorical_cols.append(col_name)
            continue

        numeric_values = [num for v in non_missing if (num := _to_float(v)) is not None]
        is_numeric = len(numeric_values) == len(non_missing)
        if is_numeric:
            numeric_cols.append(col_name)
            unique_nums = set(numeric_values)
            if len(unique_nums) == 2 and unique_nums.issubset({0.0, 1.0}):
                binary_cols.append(col_name)
        else:
            categorical_cols.append(col_name)
            normalized = {str(v).strip().lower() for v in non_missing}
            if len(normalized) == 2 and normalized.issubset(
                {"0", "1", "true", "false", "yes", "no"}
            ):
                binary_cols.append(col_name)

    return tuple(numeric_cols), tuple(categorical_cols), tuple(binary_cols)


def _count_duplicates(table: AnalyticsTable) -> int:
    seen: set[tuple[Any, ...]] = set()
    duplicates = 0
    for row in table.rows:
        key = tuple(
            None
            if _is_missing(v)
            else (str(v) if not isinstance(v, (int, float, bool)) else v)
            for v in row
        )
        if key in seen:
            duplicates += 1
        else:
            seen.add(key)
    return duplicates


def _detect_quality_findings(
    table: AnalyticsTable,
    *,
    duplicate_rows: int,
) -> tuple[DataQualityFinding, ...]:
    findings: list[DataQualityFinding] = []
    total_rows = len(table.rows)
    if total_rows == 0:
        findings.append(
            DataQualityFinding(
                code="empty_dataset",
                severity="high",
                column=None,
                message="Dataset has zero rows; statistical tests cannot run.",
                metric_value=0.0,
            )
        )
        return tuple(findings)

    if duplicate_rows > 0:
        dup_ratio = duplicate_rows / total_rows
        severity: Severity = (
            "high" if dup_ratio >= 0.1 else "medium" if dup_ratio >= 0.02 else "low"
        )
        findings.append(
            DataQualityFinding(
                code="duplicate_rows",
                severity=severity,
                column=None,
                message=(
                    f"Found {duplicate_rows} duplicate row(s) "
                    f"({dup_ratio * 100:.1f}%)."
                ),
                metric_value=dup_ratio,
            )
        )

    for idx, col_name in enumerate(table.columns):
        missing = 0
        non_missing_vals: list[Any] = []
        for row in table.rows:
            val = row[idx]
            if _is_missing(val):
                missing += 1
            else:
                non_missing_vals.append(val)

        missing_ratio = missing / total_rows
        if missing_ratio >= 0.05:
            severity = (
                "high"
                if missing_ratio >= 0.3
                else "medium"
                if missing_ratio >= 0.1
                else "low"
            )
            findings.append(
                DataQualityFinding(
                    code="high_missingness",
                    severity=severity,
                    column=col_name,
                    message=(
                        f"Column '{col_name}' is {missing_ratio * 100:.1f}% "
                        f"missing ({missing}/{total_rows})."
                    ),
                    metric_value=missing_ratio,
                )
            )

        if non_missing_vals:
            unique_count = len({str(v) for v in non_missing_vals})
            if unique_count == 1:
                findings.append(
                    DataQualityFinding(
                        code="constant_column",
                        severity="low",
                        column=col_name,
                        message=(
                            f"Column '{col_name}' contains a single constant value."
                        ),
                        metric_value=1.0,
                    )
                )
            elif total_rows >= 20 and unique_count / len(non_missing_vals) >= 0.98:
                lower = col_name.lower()
                if not any(
                    token in lower
                    for token in ("id", "uuid", "key", "email", "date", "time")
                ):
                    findings.append(
                        DataQualityFinding(
                            code="high_cardinality",
                            severity="low",
                            column=col_name,
                            message=(
                                f"Column '{col_name}' has very high uniqueness "
                                f"({unique_count}/{len(non_missing_vals)} distinct)."
                            ),
                            metric_value=unique_count / len(non_missing_vals),
                        )
                    )

    return tuple(findings)


def detect_anomalies(
    table: AnalyticsTable,
    *,
    numeric_columns: tuple[str, ...] | None = None,
    z_threshold: float = 3.0,
    max_samples: int = 5,
) -> tuple[AnomalyFinding, ...]:
    """Detect numeric outliers using IQR fences (1.5*IQR) and Z-score threshold."""
    if (
        isinstance(z_threshold, bool)
        or not math.isfinite(z_threshold)
        or z_threshold <= 0
    ):
        raise ValueError("z_threshold must be a positive finite number.")
    if (
        isinstance(max_samples, bool)
        or not isinstance(max_samples, int)
        or max_samples < 1
    ):
        raise ValueError("max_samples must be a positive integer.")

    if numeric_columns is None:
        numeric_columns, _, _ = _classify_columns(table)

    col_index = {name: idx for idx, name in enumerate(table.columns)}
    findings: list[AnomalyFinding] = []

    for col_name in numeric_columns:
        idx = col_index[col_name]
        values = [num for row in table.rows if (num := _to_float(row[idx])) is not None]
        n = len(values)
        if n < 8:
            continue

        sorted_vals = sorted(values)
        q1 = _quantile(sorted_vals, 0.25)
        q3 = _quantile(sorted_vals, 0.75)
        iqr = q3 - q1
        lower = q1 - 1.5 * iqr
        upper = q3 + 1.5 * iqr

        mean = math.fsum(values) / n
        variance = math.fsum((v - mean) ** 2 for v in values) / n
        std = math.sqrt(variance)

        if iqr == 0.0 and std == 0.0:
            continue

        iqr_outliers = (
            [v for v in values if v < lower or v > upper] if iqr > 0.0 else []
        )
        z_outliers = (
            [v for v in values if abs((v - mean) / std) > z_threshold]
            if std > 0.0
            else []
        )

        if not iqr_outliers and not z_outliers:
            continue

        ratio = len(iqr_outliers) / n
        if len(z_outliers) >= max(2, int(0.01 * n)) or ratio >= 0.05:
            severity: Severity = "high"
        elif ratio >= 0.01 or len(z_outliers) > 0:
            severity = "medium"
        else:
            severity = "low"

        ranked = sorted(
            iqr_outliers or z_outliers,
            key=lambda v: abs(v - mean),
            reverse=True,
        )
        findings.append(
            AnomalyFinding(
                column=col_name,
                total_numeric=n,
                iqr_outlier_count=len(iqr_outliers),
                iqr_outlier_ratio=ratio,
                zscore_outlier_count=len(z_outliers),
                lower_fence=lower,
                upper_fence=upper,
                mean=mean,
                std=std,
                sample_values=tuple(round(v, 4) for v in ranked[:max_samples]),
                severity=severity,
            )
        )

    findings.sort(
        key=lambda item: (
            item.severity == "high",
            item.severity == "medium",
            item.iqr_outlier_ratio,
        ),
        reverse=True,
    )
    return tuple(findings)


def compute_numeric_correlations(
    table: AnalyticsTable,
    *,
    numeric_columns: tuple[str, ...] | None = None,
    min_abs_r: float = 0.3,
    max_pairs: int = 10,
) -> tuple[CorrelationFinding, ...]:
    """Compute top pairwise Pearson correlations across numeric columns."""
    if numeric_columns is None:
        numeric_columns, _, _ = _classify_columns(table)
    if len(numeric_columns) < 2:
        return ()

    col_index = {name: idx for idx, name in enumerate(table.columns)}
    parsed: dict[str, list[float | None]] = {
        name: [_to_float(row[col_index[name]]) for row in table.rows]
        for name in numeric_columns
    }

    findings: list[CorrelationFinding] = []
    for i, col_a in enumerate(numeric_columns):
        vals_a = parsed[col_a]
        for col_b in numeric_columns[i + 1 :]:
            vals_b = parsed[col_b]
            pairs = [
                (a, b)
                for a, b in zip(vals_a, vals_b, strict=True)
                if a is not None and b is not None
            ]
            n = len(pairs)
            if n < 5:
                continue
            mean_a = math.fsum(a for a, _ in pairs) / n
            mean_b = math.fsum(b for _, b in pairs) / n
            cov = math.fsum((a - mean_a) * (b - mean_b) for a, b in pairs)
            var_a = math.fsum((a - mean_a) ** 2 for a, _ in pairs)
            var_b = math.fsum((b - mean_b) ** 2 for _, b in pairs)
            denom = math.sqrt(var_a * var_b)
            if denom == 0.0:
                continue
            r = max(-1.0, min(1.0, cov / denom))
            if abs(r) >= min_abs_r:
                findings.append(
                    CorrelationFinding(
                        column_a=col_a,
                        column_b=col_b,
                        pearson_r=r,
                        sample_size=n,
                        strength="strong" if abs(r) >= 0.7 else "moderate",
                    )
                )

    findings.sort(key=lambda item: abs(item.pearson_r), reverse=True)
    return tuple(findings[:max_pairs])


def _find_two_group_column(table: AnalyticsTable) -> tuple[str, str, str] | None:
    """Return (group_col, control_label, treatment_label) for a clear A/B split."""
    for idx, col_name in enumerate(table.columns):
        lower = col_name.lower()
        counts = Counter(
            str(row[idx]).strip() for row in table.rows if not _is_missing(row[idx])
        )
        if len(counts) != 2:
            continue
        labels = sorted(counts.keys())
        hint_match = any(hint in lower for hint in _GROUP_COLUMN_HINTS)
        label_match = {lbl.lower() for lbl in labels} in (
            {"control", "treatment"},
            {"a", "b"},
            {"variant_a", "variant_b"},
            {"gate_30", "gate_40"},
        )
        if hint_match or label_match:
            if "control" in {lbl.lower() for lbl in labels}:
                control = next(lbl for lbl in labels if lbl.lower() == "control")
                treatment = next(lbl for lbl in labels if lbl != control)
            else:
                control, treatment = labels[0], labels[1]
            return col_name, control, treatment
    return None


def _find_retention_flags(table: AnalyticsTable) -> tuple[dict[str, str], str | None]:
    """Return (flag_columns mapping e.g. {'D1': 'ret_d1'}, cohort_column)."""
    flags: list[tuple[int, str, str]] = []
    cohort_col: str | None = None

    for col_name in table.columns:
        lower = col_name.lower()
        if cohort_col is None and any(hint in lower for hint in _COHORT_COLUMN_HINTS):
            cohort_col = col_name
        match = _RETENTION_FLAG_PATTERN.match(col_name.strip())
        if match:
            day = int(match.group(1))
            flags.append((day, f"D{day}", col_name))

    flags.sort(key=lambda item: item[0])
    return {label: col for _, label, col in flags}, cohort_col


def _question_flags(question: str | None) -> dict[str, bool]:
    text = (question or "").strip().lower()
    if not text:
        return {"ab": False, "retention": False, "correlation": False, "anomaly": False}
    return {
        "ab": any(kw in text for kw in _AB_KEYWORDS),
        "retention": any(kw in text for kw in _RETENTION_KEYWORDS),
        "correlation": any(kw in text for kw in _CORRELATION_KEYWORDS),
        "anomaly": any(kw in text for kw in _ANOMALY_KEYWORDS),
    }


def select_statistical_tests(
    table: AnalyticsTable,
    *,
    question: str | None = None,
    numeric_columns: tuple[str, ...] | None = None,
    binary_columns: tuple[str, ...] | None = None,
    anomalies: tuple[AnomalyFinding, ...] = (),
    correlations: tuple[CorrelationFinding, ...] = (),
) -> tuple[RecommendedTest, ...]:
    """Deterministically recommend tests based on schema and business question."""
    if numeric_columns is None or binary_columns is None:
        numeric_columns, _, binary_columns = _classify_columns(table)

    intent = _question_flags(question)
    group_info = _find_two_group_column(table)
    retention_flags, cohort_col = _find_retention_flags(table)

    tests: list[RecommendedTest] = []

    if group_info is not None:
        group_col = group_info[0]
        prop_metrics = tuple(col for col in binary_columns if col != group_col)
        cont_metrics = tuple(
            col
            for col in numeric_columns
            if col != group_col and col not in prop_metrics
        )
        base_prio = 100 if intent["ab"] else 80
        tests.append(
            RecommendedTest(
                test_id="srm_check",
                name="Sample Ratio Mismatch (Chi-Square)",
                priority=base_prio,
                status="recommended",
                rationale=f"Detected two-group split column '{group_col}'.",
                columns=(group_col,),
            )
        )
        if prop_metrics:
            tests.append(
                RecommendedTest(
                    test_id="two_proportion_z_test",
                    name="Two-Proportion Z-Test (Holm correction)",
                    priority=base_prio - 2,
                    status="recommended",
                    rationale=(
                        f"Binary column(s) {', '.join(prop_metrics)} paired with "
                        f"variant column '{group_col}'."
                    ),
                    columns=(group_col, *prop_metrics),
                )
            )
        if cont_metrics:
            tests.append(
                RecommendedTest(
                    test_id="mann_whitney_u_test",
                    name="Mann-Whitney U Test (Non-parametric)",
                    priority=base_prio - 5,
                    status="recommended",
                    rationale=(
                        f"Numeric metric(s) {', '.join(cont_metrics)} compared across "
                        f"'{group_col}' without normality assumptions."
                    ),
                    columns=(group_col, *cont_metrics[:3]),
                )
            )

    if retention_flags:
        ret_cols = tuple(retention_flags.values()) + (
            (cohort_col,) if cohort_col else ()
        )
        tests.append(
            RecommendedTest(
                test_id="cohort_retention",
                name="Retention & Cohort Analysis",
                priority=98 if intent["retention"] else 75,
                status="recommended",
                rationale=(
                    "Detected retention flag column(s): "
                    f"{', '.join(retention_flags.values())}."
                ),
                columns=ret_cols,
            )
        )

    if numeric_columns:
        tests.append(
            RecommendedTest(
                test_id="iqr_anomaly_scan",
                name="IQR & Z-Score Anomaly Scan",
                priority=95 if intent["anomaly"] else (70 if anomalies else 50),
                status="executed",
                rationale=(
                    f"Scanned {len(numeric_columns)} numeric column(s); "
                    f"flagged {len(anomalies)} column(s) with outliers."
                ),
                columns=numeric_columns[:5],
            )
        )

    if len(numeric_columns) >= 2:
        tests.append(
            RecommendedTest(
                test_id="pearson_correlation",
                name="Pairwise Pearson Correlation",
                priority=92 if intent["correlation"] else (65 if correlations else 45),
                status="executed",
                rationale=(
                    f"Evaluated numeric relationships; found {len(correlations)} "
                    "moderate/strong pair(s)."
                ),
                columns=numeric_columns[:5],
            )
        )

    tests.sort(key=lambda item: item.priority, reverse=True)
    return tuple(tests)


def run_autonomous_eda(
    table: AnalyticsTable,
    *,
    question: str | None = None,
    z_threshold: float = 3.0,
) -> AutonomousAnalysisReport:
    """Run deterministic Auto-EDA, anomaly scan, test selection, and safe execution."""
    clean_question = question.strip() if question and question.strip() else None
    numeric_cols, categorical_cols, binary_cols = _classify_columns(table)
    duplicate_rows = _count_duplicates(table)
    quality_findings = _detect_quality_findings(table, duplicate_rows=duplicate_rows)
    anomalies = detect_anomalies(
        table,
        numeric_columns=numeric_cols,
        z_threshold=z_threshold,
    )
    correlations = compute_numeric_correlations(table, numeric_columns=numeric_cols)
    selected_tests = select_statistical_tests(
        table,
        question=clean_question,
        numeric_columns=numeric_cols,
        binary_columns=binary_cols,
        anomalies=anomalies,
        correlations=correlations,
    )

    ab_report: ABExperimentReport | None = None
    retention_report: RetentionReport | None = None
    execution_notes: list[str] = []
    updated_tests: list[RecommendedTest] = []

    group_info = _find_two_group_column(table)
    if group_info is not None and len(table.rows) >= 2:
        group_col, control, treatment = group_info
        prop_metrics = tuple(col for col in binary_cols if col != group_col)
        cont_metrics = tuple(
            col
            for col in numeric_cols
            if col != group_col
            and col not in prop_metrics
            and not col.lower().endswith("id")
        )
        if prop_metrics or cont_metrics:
            try:
                ab_report = evaluate_ab_experiment(
                    table,
                    group_column=group_col,
                    control_group=control,
                    treatment_group=treatment,
                    proportion_metrics=prop_metrics[:5],
                    continuous_metrics=cont_metrics[:3],
                )
                execution_notes.append(
                    f"Auto-executed A/B on '{group_col}' ({control} vs {treatment})."
                )
            except ValueError as exc:
                execution_notes.append(f"Skipped A/B auto-execution: {exc}")

    retention_flags, cohort_col = _find_retention_flags(table)
    if retention_flags and len(table.rows) >= 1:
        try:
            retention_report = compute_retention_from_flags(
                table,
                retention_flags,
                cohort_column=cohort_col,
            )
            execution_notes.append(
                f"Auto-executed retention for {', '.join(retention_flags.keys())}."
            )
        except ValueError as exc:
            execution_notes.append(f"Skipped retention auto-execution: {exc}")

    for test in selected_tests:
        status = test.status
        if ab_report is not None and test.test_id in {
            "srm_check",
            "two_proportion_z_test",
            "mann_whitney_u_test",
        }:
            status = "executed"
        elif retention_report is not None and test.test_id == "cohort_retention":
            status = "executed"
        updated_tests.append(
            RecommendedTest(
                test_id=test.test_id,
                name=test.name,
                priority=test.priority,
                status=status,
                rationale=test.rationale,
                columns=test.columns,
            )
        )

    return AutonomousAnalysisReport(
        source_name=table.source_name,
        question=clean_question,
        rows=len(table.rows),
        columns=len(table.columns),
        duplicate_rows=duplicate_rows,
        numeric_columns=numeric_cols,
        categorical_columns=categorical_cols,
        binary_columns=binary_cols,
        quality_findings=quality_findings,
        anomalies=anomalies,
        correlations=correlations,
        selected_tests=tuple(updated_tests),
        ab_report=ab_report,
        retention_report=retention_report,
        execution_notes=tuple(execution_notes),
    )
