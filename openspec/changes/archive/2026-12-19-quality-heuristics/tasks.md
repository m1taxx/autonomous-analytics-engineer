# Tasks

## 1. Profiler Heuristics
- [x] Add `IQR_MULTIPLIER = 1.5` and `MIN_VALUES_FOR_IQR = 4` constants in `src/aae/data/profiler.py`.
- [x] Implement `_is_possible_id_column(...)` and `_count_iqr_outliers(...)` inside `src/aae/data/profiler.py`.
- [x] Emit `possible_id_column` (`info`) and `outliers_detected` (`warning`) issues from `profile_csv()` while excluding ID columns, booleans, `< 4` non-null columns, and `IQR == 0` columns from outlier checks.

## 2. Testing and Verification
- [x] Extend `tests/unit/test_profiler.py` with tests for:
  - Integer ID column flagged as `possible_id_column` and excluded from `outliers_detected`.
  - Float unique column NOT flagged as `possible_id_column`.
  - Unique column with missing values NOT flagged as `possible_id_column`.
  - Numeric column with extreme outlier flagged with `outliers_detected` (`warning`, count + bounds).
  - Zero-IQR binary column NOT flagged with `outliers_detected`.
  - Small numeric column (`< 4` non-null values) NOT flagged with `outliers_detected`.
- [x] Run `.venv\Scripts\ruff.exe check .` and `.venv\Scripts\pytest.exe`.
- [x] Re-run `profile_csv()` on `C:\my_projects\cookie-cats-ab-test\data\players.csv` to verify `userid` gets `possible_id_column` and `sum_gamerounds` gets `outliers_detected` (with no false positives on `retention_1`, `retention_7`, or `is_extreme_outlier`).
