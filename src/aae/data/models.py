"""Plain Python data models returned by AAE data profiling."""

from dataclasses import dataclass
from typing import Literal

Severity = Literal["info", "warning", "error"]


@dataclass(frozen=True)
class DatasetInfo:
    """High-level summary metadata for a profiled dataset."""

    rows: int
    columns: int
    source_name: str


@dataclass(frozen=True)
class NumericStats:
    """Basic descriptive statistics for a non-boolean numeric column."""

    min: float | None
    max: float | None
    mean: float | None
    median: float | None
    std: float | None


@dataclass(frozen=True)
class ColumnProfile:
    """Profiling metrics for a single dataset column."""

    name: str
    dtype: str
    missing_count: int
    missing_ratio: float
    unique_count: int
    numeric_stats: NumericStats | None = None


@dataclass(frozen=True)
class QualityIssue:
    """Deterministic data quality finding detected during profiling."""

    code: str
    severity: Severity
    message: str
    column: str | None = None


@dataclass(frozen=True)
class DatasetProfile:
    """Complete structured result of profiling a dataset."""

    info: DatasetInfo
    columns: list[ColumnProfile]
    duplicate_rows: int
    issues: list[QualityIssue]
