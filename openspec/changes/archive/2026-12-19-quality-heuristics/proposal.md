# Proposal

## Why

Running the CSV Data Profiling MVP on the real Cookie Cats `players.csv` dataset (90,189 rows) exposed two practical quality blind spots: the extreme outlier `49,854` in `sum_gamerounds` was not flagged in `issues`, and `userid` was treated identically to a continuous metric without any identifier warning. Adding deterministic, low-noise heuristics closes both gaps without expanding dependencies or breaking the existing dataclass contract.

## What Changes

- Add deterministic **identifier-like column detection** (`possible_id_column`, severity `info`) when a non-empty integer or string column has no missing values and all unique values (`unique_count == rows`, `rows > 1`).
- Add deterministic **numeric outlier detection** (`outliers_detected`, severity `warning`) using the Tukey IQR rule (`Q1 - 1.5 * IQR` / `Q3 + 1.5 * IQR`) for non-boolean, non-ID numeric columns with at least 4 non-null values and `IQR > 0`.
- Avoid noisy false positives on binary `0/1` columns (such as `retention_1`, `retention_7`, and `is_extreme_outlier`) and identifier columns (`userid`).
- Add unit tests covering both heuristics and edge cases.

**Out of scope for this change:** automatic outlier removal or imputation, Z-score / ML anomaly detection, changing existing dataclass field shapes, or suppressing `numeric_stats` on ID columns.

## Capabilities

### New Capabilities
None.

### Modified Capabilities
- `data-profiling`: Add deterministic quality-issue requirements for identifier-like column detection (`possible_id_column`) and IQR-based numeric outlier detection (`outliers_detected`).

## Impact

- Modified file: `src/aae/data/profiler.py` (no changes required to `src/aae/data/models.py` or public signatures).
- Modified file: `tests/unit/test_profiler.py`.
- No new dependencies.
- Backward-compatible with existing `DatasetProfile` JSON serialization.
