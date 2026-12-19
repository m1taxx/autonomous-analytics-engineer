"""Plain frozen Python data models for AAE product analytics metrics."""

from dataclasses import dataclass
from typing import Any, Literal

SRMStatus = Literal["ok", "borderline", "mismatch", "insufficient_data"]
MultipleTestingMethod = Literal["holm", "bonferroni"]


@dataclass(frozen=True)
class AnalyticsTable:
    """Immutable tabular input normalized from SQL, files, or row mappings."""

    columns: tuple[str, ...]
    rows: tuple[tuple[Any, ...], ...]
    source_name: str = "in-memory"


@dataclass(frozen=True)
class RetentionWindow:
    """Retention calculation result for a single window (for example D1 or D7)."""

    label: str
    cohort_size: int
    retained_count: int
    rate: float | None


@dataclass(frozen=True)
class CohortRetention:
    """Per-cohort retention breakdown across requested windows."""

    cohort_key: str
    cohort_size: int
    windows: tuple[RetentionWindow, ...]
    is_empty: bool


@dataclass(frozen=True)
class RetentionReport:
    """Complete retention and cohort summary for a dataset."""

    source_name: str
    total_users: int
    overall_windows: tuple[RetentionWindow, ...]
    cohorts: tuple[CohortRetention, ...]


@dataclass(frozen=True)
class GroupCount:
    """Observed sample count and share for a single experiment variant."""

    group: str
    count: int
    share: float


@dataclass(frozen=True)
class SRMResult:
    """Sample Ratio Mismatch (SRM) chi-square goodness-of-fit result."""

    groups: tuple[GroupCount, ...]
    expected_ratio: tuple[float, ...]
    chi_square: float | None
    p_value: float | None
    srm_alpha: float
    borderline_alpha: float
    is_borderline: bool
    is_mismatch: bool
    status: SRMStatus


@dataclass(frozen=True)
class ProportionTestResult:
    """Two-sided pooled two-proportion z-test result for a binary metric."""

    metric: str
    control_group: str
    treatment_group: str
    control_size: int
    treatment_size: int
    control_rate: float | None
    treatment_rate: float | None
    absolute_diff: float | None
    relative_diff: float | None
    z_stat: float | None
    p_value: float | None
    adjusted_p_value: float | None = None
    significant: bool = False
    flags: tuple[str, ...] = ()


@dataclass(frozen=True)
class MannWhitneyResult:
    """Two-sided Mann-Whitney U test result with tie correction and IQR outliers."""

    metric: str
    control_group: str
    treatment_group: str
    control_size: int
    treatment_size: int
    control_median: float | None
    treatment_median: float | None
    control_mean: float | None
    treatment_mean: float | None
    u_stat: float | None
    z_stat: float | None
    p_value: float | None
    adjusted_p_value: float | None = None
    significant: bool = False
    outlier_count: int = 0
    outlier_max: float | None = None
    flags: tuple[str, ...] = ()


@dataclass(frozen=True)
class ABExperimentReport:
    """End-to-end A/B evaluation result combining SRM and hypothesis tests."""

    source_name: str
    group_column: str
    control_group: str
    treatment_group: str
    alpha: float
    correction_method: MultipleTestingMethod
    srm: SRMResult
    proportion_tests: tuple[ProportionTestResult, ...]
    continuous_tests: tuple[MannWhitneyResult, ...]
    flags: tuple[str, ...]
