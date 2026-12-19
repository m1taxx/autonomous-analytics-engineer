"""Deterministic CSV and XLSX data profiling powered internally by Pandas."""

from pathlib import Path

import openpyxl
import pandas as pd

from aae.data.models import (
    ColumnProfile,
    DatasetInfo,
    DatasetProfile,
    NumericStats,
    QualityIssue,
)

HIGH_MISSING_RATE_THRESHOLD = 0.2
IQR_MULTIPLIER = 1.5
MIN_VALUES_FOR_IQR = 4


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


def _load_excel(path: Path, sheet_name: str | int = 0) -> tuple[pd.DataFrame, str]:
    """Load a single XLSX sheet (cached values, read-only) into a DataFrame."""
    if not path.exists():
        raise FileNotFoundError(f"XLSX file not found: {path}")

    workbook = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        available = list(workbook.sheetnames)
        if not available:
            return pd.DataFrame(), ""

        if isinstance(sheet_name, int) and not isinstance(sheet_name, bool):
            if sheet_name < 0 or sheet_name >= len(available):
                raise ValueError(
                    f"Sheet index {sheet_name} out of range. "
                    f"Available sheets: {available}"
                )
            resolved_sheet = available[sheet_name]
        else:
            if sheet_name not in available:
                raise ValueError(
                    f"Sheet '{sheet_name}' not found. Available sheets: {available}"
                )
            resolved_sheet = str(sheet_name)

        rows = list(workbook[resolved_sheet].iter_rows(values_only=True))
    finally:
        workbook.close()

    if not rows:
        return pd.DataFrame(), resolved_sheet

    raw_header = rows[0]
    data_rows = rows[1:]
    if all(cell is None for cell in raw_header) and not data_rows:
        return pd.DataFrame(), resolved_sheet

    headers = [
        f"column_{idx}" if value is None else str(value)
        for idx, value in enumerate(raw_header)
    ]
    if not data_rows:
        return pd.DataFrame(columns=headers), resolved_sheet

    return pd.DataFrame(data_rows, columns=headers), resolved_sheet


def _is_possible_id_column(
    series: pd.Series,
    row_count: int,
    missing_count: int,
    unique_count: int,
) -> bool:
    """Return True when a column looks like a unique non-null identifier."""
    if row_count <= 1 or missing_count != 0 or unique_count != row_count:
        return False

    is_non_bool_int = pd.api.types.is_integer_dtype(
        series
    ) and not pd.api.types.is_bool_dtype(series)
    is_text = pd.api.types.is_string_dtype(
        series
    ) or pd.api.types.is_object_dtype(series)
    return bool(is_non_bool_int or is_text)


def _count_iqr_outliers(
    series: pd.Series,
) -> tuple[int, float, float] | None:
    """Return (count, lower_fence, upper_fence) using Tukey's IQR rule."""
    is_numeric = pd.api.types.is_numeric_dtype(
        series
    ) and not pd.api.types.is_bool_dtype(series)
    if not is_numeric:
        return None

    non_null = series.dropna()
    if len(non_null) < MIN_VALUES_FOR_IQR:
        return None

    q1 = float(non_null.quantile(0.25))
    q3 = float(non_null.quantile(0.75))
    iqr = q3 - q1
    if iqr <= 0:
        return None

    lower = q1 - IQR_MULTIPLIER * iqr
    upper = q3 + IQR_MULTIPLIER * iqr
    outlier_count = int(((non_null < lower) | (non_null > upper)).sum())
    if outlier_count == 0:
        return None

    return outlier_count, lower, upper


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
    df: pd.DataFrame,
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

        series = df[col.name]
        is_id = _is_possible_id_column(
            series,
            row_count=info.rows,
            missing_count=col.missing_count,
            unique_count=col.unique_count,
        )
        if is_id:
            issues.append(
                QualityIssue(
                    code="possible_id_column",
                    severity="info",
                    message=(
                        f"Column '{col.name}' contains all unique non-null values "
                        "and looks like an identifier."
                    ),
                    column=col.name,
                )
            )
            continue

        outliers = _count_iqr_outliers(series)
        if outliers is not None:
            count, lower, upper = outliers
            issues.append(
                QualityIssue(
                    code="outliers_detected",
                    severity="warning",
                    message=(
                        f"Column '{col.name}' has {count} IQR outlier(s) "
                        f"outside [{lower:.2f}, {upper:.2f}]."
                    ),
                    column=col.name,
                )
            )

    return issues


def _profile_dataframe(df: pd.DataFrame, source_name: str) -> DatasetProfile:
    """Profile an already-loaded DataFrame and return plain dataclasses."""
    rows, col_count = df.shape
    info = DatasetInfo(
        rows=int(rows),
        columns=int(col_count),
        source_name=source_name,
    )
    column_profiles = [_profile_column(df[col]) for col in df.columns]
    duplicate_rows = 0 if rows == 0 else int(df.duplicated().sum())
    issues = _detect_quality_issues(df, info, column_profiles, duplicate_rows)

    return DatasetProfile(
        info=info,
        columns=column_profiles,
        duplicate_rows=duplicate_rows,
        issues=issues,
    )


def profile_csv(path: str | Path) -> DatasetProfile:
    """Profile a UTF-8 CSV file and return plain Python dataclass results."""
    csv_path = Path(path)
    df = _load_csv(csv_path)
    return _profile_dataframe(df, source_name=csv_path.name)


def profile_excel(
    path: str | Path,
    *,
    sheet_name: str | int = 0,
) -> DatasetProfile:
    """Profile a single sheet from an XLSX workbook."""
    excel_path = Path(path)
    df, resolved_sheet = _load_excel(excel_path, sheet_name=sheet_name)
    source_name = (
        f"{excel_path.name}:{resolved_sheet}" if resolved_sheet else excel_path.name
    )
    return _profile_dataframe(df, source_name=source_name)
