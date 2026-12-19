"""Deterministic CSV data profiling powered internally by Pandas."""

from pathlib import Path

import pandas as pd

from aae.data.models import (
    ColumnProfile,
    DatasetInfo,
    DatasetProfile,
    NumericStats,
    QualityIssue,
)

HIGH_MISSING_RATE_THRESHOLD = 0.2


def _load_csv(path: Path) -> pd.DataFrame:
    """Load a UTF-8 CSV file into a DataFrame with explicit error handling."""
    if not path.exists():
        raise FileNotFoundError(f"CSV file not found: {path}")

    try:
        return pd.read_csv(path, encoding="utf-8")
    except pd.errors.EmptyDataError:
        return pd.DataFrame()
    except UnicodeDecodeError as exc:
        raise UnicodeDecodeError(
            exc.encoding,
            exc.object,
            exc.start,
            exc.end,
            f"Failed to decode CSV file as UTF-8 ({path}): {exc.reason}",
        ) from exc


def _profile_column(series: pd.Series) -> ColumnProfile:
    """Compute profiling metrics for a single column."""
    row_count = len(series)
    missing_count = int(series.isna().sum())
    missing_ratio = 0.0 if row_count == 0 else missing_count / row_count
    unique_count = int(series.nunique(dropna=True))

    numeric_stats: NumericStats | None = None
    is_numeric = pd.api.types.is_numeric_dtype(
        series
    ) and not pd.api.types.is_bool_dtype(series)
    if is_numeric:
        non_null = series.dropna()
        if len(non_null) > 0:
            std_val = None if len(non_null) < 2 else float(non_null.std(ddof=1))
            numeric_stats = NumericStats(
                min=float(non_null.min()),
                max=float(non_null.max()),
                mean=float(non_null.mean()),
                median=float(non_null.median()),
                std=std_val,
            )

    return ColumnProfile(
        name=str(series.name),
        dtype=str(series.dtype),
        missing_count=missing_count,
        missing_ratio=missing_ratio,
        unique_count=unique_count,
        numeric_stats=numeric_stats,
    )


def _detect_quality_issues(
    info: DatasetInfo,
    columns: list[ColumnProfile],
    duplicate_rows: int,
) -> list[QualityIssue]:
    """Generate deterministic rule-based data quality issues."""
    issues: list[QualityIssue] = []

    if info.rows == 0:
        issues.append(
            QualityIssue(
                code="empty_dataset",
                severity="warning",
                message="Dataset contains no data rows.",
            )
        )

    if duplicate_rows > 0:
        issues.append(
            QualityIssue(
                code="duplicate_rows",
                severity="warning",
                message=f"Found {duplicate_rows} exact duplicate row(s).",
            )
        )

    for col in columns:
        if col.missing_ratio > HIGH_MISSING_RATE_THRESHOLD:
            issues.append(
                QualityIssue(
                    code="high_missing_rate",
                    severity="warning",
                    message=(
                        f"Column '{col.name}' has {col.missing_ratio:.1%} "
                        "missing values."
                    ),
                    column=col.name,
                )
            )
        elif col.missing_count > 0:
            issues.append(
                QualityIssue(
                    code="missing_values",
                    severity="info",
                    message=(
                        f"Column '{col.name}' has {col.missing_count} "
                        "missing value(s)."
                    ),
                    column=col.name,
                )
            )

        if info.rows > 0 and col.unique_count == 1:
            issues.append(
                QualityIssue(
                    code="constant_column",
                    severity="info",
                    message=(
                        f"Column '{col.name}' has only 1 distinct non-null value."
                    ),
                    column=col.name,
                )
            )

    return issues


def profile_csv(path: str | Path) -> DatasetProfile:
    """Profile a UTF-8 CSV file and return plain Python dataclass results."""
    csv_path = Path(path)
    df = _load_csv(csv_path)

    rows, col_count = df.shape
    info = DatasetInfo(
        rows=int(rows),
        columns=int(col_count),
        source_name=csv_path.name,
    )
    column_profiles = [_profile_column(df[col]) for col in df.columns]
    duplicate_rows = 0 if rows == 0 else int(df.duplicated().sum())
    issues = _detect_quality_issues(info, column_profiles, duplicate_rows)

    return DatasetProfile(
        info=info,
        columns=column_profiles,
        duplicate_rows=duplicate_rows,
        issues=issues,
    )
