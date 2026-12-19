# Design

## Architectural Approach

Keep changes strictly localized inside `src/aae/data/profiler.py`. Existing `@dataclass` models in `src/aae/data/models.py` remain untouched so the output contract stays 100% backward-compatible.

## Helper Changes in `src/aae/data/profiler.py`

1. Constants:
   - `IQR_MULTIPLIER = 1.5`
   - `MIN_VALUES_FOR_IQR = 4`
2. Helper `_is_possible_id_column(series: pd.Series, row_count: int, missing_count: int, unique_count: int) -> bool`:
   - Returns `True` when `row_count > 1`, `missing_count == 0`, `unique_count == row_count`, and the dtype is integer (non-boolean) or string/object (`pd.api.types.is_integer_dtype` and not `is_bool_dtype`, or `pd.api.types.is_string_dtype` / `is_object_dtype`).
3. Helper `_count_iqr_outliers(series: pd.Series) -> tuple[int, float, float] | None`:
   - Returns `None` for boolean, non-numeric, `< MIN_VALUES_FOR_IQR` non-null values, or `iqr <= 0`.
   - Computes `q1 = non_null.quantile(0.25)`, `q3 = non_null.quantile(0.75)`, `iqr = q3 - q1`.
   - Computes `lower = float(q1 - IQR_MULTIPLIER * iqr)` and `upper = float(q3 + IQR_MULTIPLIER * iqr)`.
   - Returns `(outlier_count, lower, upper)` when `outlier_count > 0`, otherwise `None`.
4. Extend `_detect_quality_issues(...)` or add a small column-level pass inside `profile_csv()` so `possible_id_column` and `outliers_detected` reuse the exact same `Series` already loaded in memory without re-reading the CSV.

## Non-Goals

- Changing `DatasetProfile` or `ColumnProfile` fields.
- Suppressing `numeric_stats` for `possible_id_column`.
- Detecting outliers on zero-IQR columns (e.g., sparse binary flags).
- Mutating or filtering input data.
