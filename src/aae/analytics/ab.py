"""Deterministic A/B experiment evaluation using pure Python stdlib math."""

import math
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import Any

from aae.analytics.inputs import require_columns
from aae.analytics.models import (
    ABExperimentReport,
    AnalyticsTable,
    GroupCount,
    MannWhitneyResult,
    MultipleTestingMethod,
    ProportionTestResult,
    SRMResult,
    SRMStatus,
)


def _normal_two_sided_p(z_stat: float) -> float:
    return math.erfc(abs(z_stat) / math.sqrt(2.0))


def _validate_alpha(alpha: float, name: str = "alpha") -> None:
    if (
        isinstance(alpha, bool)
        or not isinstance(alpha, (int, float))
        or not math.isfinite(alpha)
        or not 0.0 < alpha < 1.0
    ):
        raise ValueError(f"{name} must be a finite number between 0 and 1.")


def _gamma_p_series(a: float, x: float) -> float:
    """Regularized lower incomplete gamma P(a, x) via power series."""
    eps = 1e-12
    max_iter = 200
    gln = math.lgamma(a)
    ap = a
    term = 1.0 / a
    total = term
    for _ in range(max_iter):
        ap += 1.0
        term *= x / ap
        total += term
        if abs(term) < abs(total) * eps:
            break
    return total * math.exp(-x + a * math.log(x) - gln)


def _gamma_q_cf(a: float, x: float) -> float:
    """Regularized upper incomplete gamma Q(a, x) via modified Lentz method."""
    eps = 1e-12
    fpmin = 1e-300
    max_iter = 200
    gln = math.lgamma(a)
    b = x + 1.0 - a
    c = 1.0 / fpmin
    d = 1.0 / b
    h = d
    for i in range(1, max_iter + 1):
        an = -i * (i - a)
        b += 2.0
        d = an * d + b
        if abs(d) < fpmin:
            d = fpmin
        c = b + an / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < eps:
            break
    return math.exp(-x + a * math.log(x) - gln) * h


def _chi2_survival(chi2_stat: float, df: int) -> float:
    """Upper-tail p-value P(X >= chi2_stat) for chi-square(df)."""
    if df <= 0:
        raise ValueError("Degrees of freedom must be positive.")
    if chi2_stat <= 0.0:
        return 1.0
    if df == 1:
        return math.erfc(math.sqrt(chi2_stat / 2.0))
    a = df / 2.0
    x = chi2_stat / 2.0
    if x < a + 1.0:
        return max(0.0, min(1.0, 1.0 - _gamma_p_series(a, x)))
    return max(0.0, min(1.0, _gamma_q_cf(a, x)))


def _percentile(sorted_values: Sequence[float], pct: float) -> float:
    """Compute linear-interpolated percentile (matching NumPy/Pandas default)."""
    if not sorted_values:
        raise ValueError("Cannot compute percentile of empty sequence.")
    if len(sorted_values) == 1:
        return sorted_values[0]
    pos = (pct / 100.0) * (len(sorted_values) - 1)
    lo = math.floor(pos)
    hi = math.ceil(pos)
    if lo == hi:
        return sorted_values[lo]
    return sorted_values[lo] + (pos - lo) * (sorted_values[hi] - sorted_values[lo])


def _detect_iqr_outliers(values: Sequence[float]) -> tuple[int, float | None]:
    """Count values outside [Q1 - 1.5*IQR, Q3 + 1.5*IQR] and return the max value."""
    if len(values) < 4:
        return 0, None
    sorted_vals = sorted(values)
    q1 = _percentile(sorted_vals, 25.0)
    q3 = _percentile(sorted_vals, 75.0)
    iqr = q3 - q1
    lower = q1 - 1.5 * iqr
    upper = q3 + 1.5 * iqr
    outliers = [v for v in sorted_vals if v < lower or v > upper]
    if not outliers:
        return 0, None
    return len(outliers), max(outliers)


def _to_binary_flag(value: Any) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return 1 if value else 0
    if isinstance(value, int):
        return 1 if value != 0 else 0
    if isinstance(value, float):
        if not math.isfinite(value):
            return None
        return 1 if value != 0.0 else 0
    if isinstance(value, str):
        norm = value.strip().lower()
        if norm in {"1", "true", "yes", "y", "retained"}:
            return 1
        if norm in {"0", "false", "no", "n"}:
            return 0
    return None


def _to_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        val = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return val if math.isfinite(val) else None


def check_srm(
    observed_counts: Mapping[str, int],
    *,
    expected_ratio: Sequence[float] | None = None,
    srm_alpha: float = 0.001,
    borderline_alpha: float = 0.01,
) -> SRMResult:
    """Run a Pearson chi-square Sample Ratio Mismatch check."""
    _validate_alpha(srm_alpha, "srm_alpha")
    _validate_alpha(borderline_alpha, "borderline_alpha")
    if srm_alpha >= borderline_alpha:
        raise ValueError("srm_alpha must be smaller than borderline_alpha.")
    for group, count in observed_counts.items():
        if (
            isinstance(count, bool)
            or not isinstance(count, int)
            or count < 0
        ):
            raise ValueError(
                f"Observed count for group {group!r} must be a non-negative integer."
            )

    if not observed_counts:
        return SRMResult(
            groups=(),
            expected_ratio=(),
            chi_square=None,
            p_value=None,
            srm_alpha=srm_alpha,
            borderline_alpha=borderline_alpha,
            is_borderline=False,
            is_mismatch=False,
            status="insufficient_data",
        )

    items = tuple(observed_counts.items())
    k = len(items)
    if expected_ratio is None:
        ratios = tuple(1.0 / k for _ in range(k))
    else:
        if len(expected_ratio) != k:
            raise ValueError(
                "expected_ratio length must match number of observed groups."
            )
        if any(
            isinstance(r, bool)
            or not isinstance(r, (int, float))
            or not math.isfinite(r)
            or r <= 0.0
            for r in expected_ratio
        ):
            raise ValueError(
                "expected_ratio values must be finite positive numbers."
            )
        ratio_sum = sum(expected_ratio)
        if not math.isfinite(ratio_sum):
            raise ValueError("expected_ratio sum must be finite.")
        ratios = tuple(r / ratio_sum for r in expected_ratio)

    total = sum(count for _, count in items)
    groups = tuple(
        GroupCount(
            group=name,
            count=count,
            share=(0.0 if total == 0 else count / total),
        )
        for name, count in items
    )

    if k < 2 or total == 0:
        return SRMResult(
            groups=groups,
            expected_ratio=ratios,
            chi_square=None,
            p_value=None,
            srm_alpha=srm_alpha,
            borderline_alpha=borderline_alpha,
            is_borderline=False,
            is_mismatch=False,
            status="insufficient_data",
        )

    chi2 = sum(
        ((count - total * ratio) ** 2) / (total * ratio)
        for (_, count), ratio in zip(items, ratios, strict=True)
    )
    p_value = _chi2_survival(chi2, k - 1)

    is_mismatch = p_value < srm_alpha
    is_borderline = (not is_mismatch) and (p_value < borderline_alpha)
    status: SRMStatus
    if is_mismatch:
        status = "mismatch"
    elif is_borderline:
        status = "borderline"
    else:
        status = "ok"

    return SRMResult(
        groups=groups,
        expected_ratio=ratios,
        chi_square=chi2,
        p_value=p_value,
        srm_alpha=srm_alpha,
        borderline_alpha=borderline_alpha,
        is_borderline=is_borderline,
        is_mismatch=is_mismatch,
        status=status,
    )


def two_proportion_z_test(
    control_successes: int,
    control_size: int,
    treatment_successes: int,
    treatment_size: int,
    *,
    metric: str = "proportion",
    control_group: str = "control",
    treatment_group: str = "treatment",
    alpha: float = 0.05,
) -> ProportionTestResult:
    """Compute a two-sided pooled two-proportion z-test."""
    _validate_alpha(alpha)
    for name, value in (
        ("control_size", control_size),
        ("treatment_size", treatment_size),
        ("control_successes", control_successes),
        ("treatment_successes", treatment_successes),
    ):
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError(f"{name} must be an integer.")
    if control_size < 0 or treatment_size < 0:
        raise ValueError("Group sizes must be non-negative.")
    if not 0 <= control_successes <= control_size:
        raise ValueError("control_successes must be between 0 and control_size.")
    if not 0 <= treatment_successes <= treatment_size:
        raise ValueError("treatment_successes must be between 0 and treatment_size.")

    if control_size == 0 or treatment_size == 0:
        return ProportionTestResult(
            metric=metric,
            control_group=control_group,
            treatment_group=treatment_group,
            control_size=control_size,
            treatment_size=treatment_size,
            control_rate=(
                None if control_size == 0 else control_successes / control_size
            ),
            treatment_rate=(
                None if treatment_size == 0 else treatment_successes / treatment_size
            ),
            absolute_diff=None,
            relative_diff=None,
            z_stat=None,
            p_value=None,
            flags=("insufficient_data",),
        )

    p1 = control_successes / control_size
    p2 = treatment_successes / treatment_size
    abs_diff = p2 - p1
    rel_diff = None if p1 == 0.0 else abs_diff / p1

    pooled = (control_successes + treatment_successes) / (control_size + treatment_size)
    variance = pooled * (1.0 - pooled) * (1.0 / control_size + 1.0 / treatment_size)

    if variance <= 0.0:
        z_stat = 0.0
        p_value = 1.0
    else:
        z_stat = abs_diff / math.sqrt(variance)
        p_value = _normal_two_sided_p(z_stat)

    flags: list[str] = []
    if alpha <= p_value < min(1.0, alpha * 2.0):
        flags.append("borderline_result")

    return ProportionTestResult(
        metric=metric,
        control_group=control_group,
        treatment_group=treatment_group,
        control_size=control_size,
        treatment_size=treatment_size,
        control_rate=p1,
        treatment_rate=p2,
        absolute_diff=abs_diff,
        relative_diff=rel_diff,
        z_stat=z_stat,
        p_value=p_value,
        significant=(p_value < alpha),
        flags=tuple(flags),
    )


def mann_whitney_u_test(
    control_values: Sequence[float],
    treatment_values: Sequence[float],
    *,
    metric: str = "continuous",
    control_group: str = "control",
    treatment_group: str = "treatment",
    alpha: float = 0.05,
) -> MannWhitneyResult:
    """Compute a two-sided Mann-Whitney U test with average ranks and tie correction."""
    _validate_alpha(alpha)
    if any(
        isinstance(value, bool)
        for value in (*control_values, *treatment_values)
    ):
        raise ValueError("Mann-Whitney inputs must not contain boolean values.")
    try:
        control_values = tuple(float(value) for value in control_values)
        treatment_values = tuple(float(value) for value in treatment_values)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("Mann-Whitney inputs must contain numeric values.") from exc
    if any(not math.isfinite(value) for value in (*control_values, *treatment_values)):
        raise ValueError("Mann-Whitney inputs must contain only finite values.")

    n1 = len(control_values)
    n2 = len(treatment_values)
    combined = [*control_values, *treatment_values]
    outlier_count, outlier_max = _detect_iqr_outliers(combined)

    flags: list[str] = []
    if outlier_count > 0:
        flags.append("outliers_detected")

    if n1 == 0 or n2 == 0:
        flags.append("insufficient_data")
        return MannWhitneyResult(
            metric=metric,
            control_group=control_group,
            treatment_group=treatment_group,
            control_size=n1,
            treatment_size=n2,
            control_median=(
                None if n1 == 0 else _percentile(sorted(control_values), 50.0)
            ),
            treatment_median=(
                None if n2 == 0 else _percentile(sorted(treatment_values), 50.0)
            ),
            control_mean=(None if n1 == 0 else sum(control_values) / n1),
            treatment_mean=(None if n2 == 0 else sum(treatment_values) / n2),
            u_stat=None,
            z_stat=None,
            p_value=None,
            outlier_count=outlier_count,
            outlier_max=outlier_max,
            flags=tuple(flags),
        )

    c_sorted = sorted(control_values)
    t_sorted = sorted(treatment_values)
    c_median = _percentile(c_sorted, 50.0)
    t_median = _percentile(t_sorted, 50.0)
    c_mean = sum(control_values) / n1
    t_mean = sum(treatment_values) / n2

    tagged: list[tuple[float, int]] = [(v, 0) for v in control_values]
    tagged.extend((v, 1) for v in treatment_values)
    tagged.sort(key=lambda item: item[0])

    n = n1 + n2
    rank_sum_control = 0.0
    tie_counts: list[int] = []
    i = 0
    while i < n:
        j = i + 1
        while j < n and tagged[j][0] == tagged[i][0]:
            j += 1
        # 1-indexed average rank for tied slice [i, j)
        avg_rank = (i + 1 + j) / 2.0
        count = j - i
        if count > 1:
            tie_counts.append(count)
        for k in range(i, j):
            if tagged[k][1] == 0:
                rank_sum_control += avg_rank
        i = j

    u1 = rank_sum_control - n1 * (n1 + 1) / 2.0
    u2 = n1 * n2 - u1
    u_stat = min(u1, u2)

    tie_sum = sum(t**3 - t for t in tie_counts)
    mean_u = (n1 * n2) / 2.0
    var_u = (n1 * n2 / 12.0) * ((n + 1.0) - tie_sum / (n * (n - 1.0)))

    if var_u <= 0.0:
        z_stat = 0.0
        p_value = 1.0
    else:
        z_stat = (u1 - mean_u) / math.sqrt(var_u)
        p_value = _normal_two_sided_p(z_stat)

    if alpha <= p_value < min(1.0, alpha * 2.0):
        flags.append("borderline_result")

    return MannWhitneyResult(
        metric=metric,
        control_group=control_group,
        treatment_group=treatment_group,
        control_size=n1,
        treatment_size=n2,
        control_median=c_median,
        treatment_median=t_median,
        control_mean=c_mean,
        treatment_mean=t_mean,
        u_stat=u_stat,
        z_stat=z_stat,
        p_value=p_value,
        significant=(p_value < alpha),
        outlier_count=outlier_count,
        outlier_max=outlier_max,
        flags=tuple(flags),
    )


def adjust_p_values(
    p_values: Sequence[float | None],
    *,
    method: MultipleTestingMethod = "holm",
) -> tuple[float | None, ...]:
    """Adjust p-values for multiple testing using Holm-Bonferroni or Bonferroni."""
    if method not in {"holm", "bonferroni"}:
        raise ValueError(
            f"Unsupported correction method '{method}'. "
            "Expected 'holm' or 'bonferroni'."
        )

    for p in p_values:
        if p is not None and (
            isinstance(p, bool)
            or not isinstance(p, (int, float))
            or not math.isfinite(p)
            or not 0.0 <= p <= 1.0
        ):
            raise ValueError("p-values must be finite numbers between 0 and 1.")
    valid = [(idx, p) for idx, p in enumerate(p_values) if p is not None]
    m = len(valid)
    adjusted: list[float | None] = [None] * len(p_values)
    if m == 0:
        return tuple(adjusted)

    if method == "bonferroni":
        for idx, p in valid:
            adjusted[idx] = max(0.0, min(1.0, p * m))
        return tuple(adjusted)

    # Holm-Bonferroni step-down procedure
    valid_sorted = sorted(valid, key=lambda item: item[1])
    running_max = 0.0
    for rank, (idx, p) in enumerate(valid_sorted):
        candidate = (m - rank) * p
        running_max = max(running_max, candidate)
        adjusted[idx] = max(0.0, min(1.0, running_max))
    return tuple(adjusted)


def evaluate_ab_experiment(
    table: AnalyticsTable,
    *,
    group_column: str,
    control_group: str,
    treatment_group: str,
    proportion_metrics: Sequence[str] = (),
    continuous_metrics: Sequence[str] = (),
    expected_ratio: Sequence[float] | None = None,
    alpha: float = 0.05,
    srm_alpha: float = 0.001,
    borderline_alpha: float = 0.01,
    correction_method: MultipleTestingMethod = "holm",
) -> ABExperimentReport:
    """Run SRM, z-tests, Mann-Whitney U tests, and multiple-testing correction."""
    required = [group_column, *proportion_metrics, *continuous_metrics]
    idx_map = require_columns(table, required)
    group_idx = idx_map[group_column]

    group_counts: Counter[str] = Counter()
    prop_success: dict[str, dict[str, int]] = {
        m: {control_group: 0, treatment_group: 0} for m in proportion_metrics
    }
    prop_total: dict[str, dict[str, int]] = {
        m: {control_group: 0, treatment_group: 0} for m in proportion_metrics
    }
    cont_values: dict[str, dict[str, list[float]]] = {
        m: {control_group: [], treatment_group: []} for m in continuous_metrics
    }

    for row in table.rows:
        raw_group = row[group_idx]
        if raw_group is None:
            continue
        group_name = str(raw_group)
        if group_name not in {control_group, treatment_group}:
            continue
        group_counts[group_name] += 1

        for metric in proportion_metrics:
            flag = _to_binary_flag(row[idx_map[metric]])
            if flag is not None:
                prop_total[metric][group_name] += 1
                prop_success[metric][group_name] += flag

        for metric in continuous_metrics:
            val = _to_float(row[idx_map[metric]])
            if val is not None:
                cont_values[metric][group_name].append(val)

    srm = check_srm(
        {
            control_group: group_counts.get(control_group, 0),
            treatment_group: group_counts.get(treatment_group, 0),
        },
        expected_ratio=expected_ratio,
        srm_alpha=srm_alpha,
        borderline_alpha=borderline_alpha,
    )

    raw_prop_results = [
        two_proportion_z_test(
            prop_success[m][control_group],
            prop_total[m][control_group],
            prop_success[m][treatment_group],
            prop_total[m][treatment_group],
            metric=m,
            control_group=control_group,
            treatment_group=treatment_group,
            alpha=alpha,
        )
        for m in proportion_metrics
    ]
    raw_cont_results = [
        mann_whitney_u_test(
            cont_values[m][control_group],
            cont_values[m][treatment_group],
            metric=m,
            control_group=control_group,
            treatment_group=treatment_group,
            alpha=alpha,
        )
        for m in continuous_metrics
    ]

    all_p_values: list[float | None] = [r.p_value for r in raw_prop_results] + [
        r.p_value for r in raw_cont_results
    ]
    adjusted_all = adjust_p_values(all_p_values, method=correction_method)

    prop_count = len(raw_prop_results)
    final_prop_results = tuple(
        replace(
            res,
            adjusted_p_value=adjusted_all[i],
            significant=(adjusted_all[i] is not None and adjusted_all[i] < alpha),
        )
        for i, res in enumerate(raw_prop_results)
    )
    final_cont_results = tuple(
        replace(
            res,
            adjusted_p_value=adjusted_all[prop_count + i],
            significant=(
                adjusted_all[prop_count + i] is not None
                and adjusted_all[prop_count + i] < alpha
            ),
        )
        for i, res in enumerate(raw_cont_results)
    )

    experiment_flags: list[str] = []
    if srm.is_mismatch:
        experiment_flags.append("srm_mismatch")
    elif srm.is_borderline:
        experiment_flags.append("srm_borderline")

    if any("outliers_detected" in r.flags for r in final_cont_results):
        experiment_flags.append("outliers_detected")
    if any("borderline_result" in r.flags for r in final_prop_results) or any(
        "borderline_result" in r.flags for r in final_cont_results
    ):
        experiment_flags.append("borderline_result")

    return ABExperimentReport(
        source_name=table.source_name,
        group_column=group_column,
        control_group=control_group,
        treatment_group=treatment_group,
        alpha=alpha,
        correction_method=correction_method,
        srm=srm,
        proportion_tests=final_prop_results,
        continuous_tests=final_cont_results,
        flags=tuple(experiment_flags),
    )
