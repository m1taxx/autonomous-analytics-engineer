## 1. Data Contracts & Input Adapters
- [x] 1.1 Create `src/aae/analytics/models.py` with frozen `@dataclass` models (`AnalyticsTable`, `RetentionWindow`, `CohortRetention`, `RetentionReport`, `GroupCount`, `SRMResult`, `ProportionTestResult`, `MannWhitneyResult`, `ABExperimentReport`)
- [x] 1.2 Create `src/aae/analytics/inputs.py` with `table_from_query_result`, `table_from_mappings`, and `load_analytics_table` (CSV/XLSX with optional `sheet_name`) without leaking `pd.DataFrame`

## 2. Retention & Cohort Calculations
- [x] 2.1 Implement `src/aae/analytics/retention.py` with `compute_retention_from_flags` (binary columns + optional cohort grouping) and `compute_cohort_retention` (event/offset rows with explicit windows)
- [x] 2.2 Handle empty cohorts gracefully (`rate=None`, `is_empty=True`, no `ZeroDivisionError`) and validate missing columns with `ValueError`

## 3. A/B Evaluation & Multiple Testing
- [x] 3.1 Implement `src/aae/analytics/ab.py` with pure-stdlib chi-square survival, `check_srm`, `two_proportion_z_test`, `mann_whitney_u_test` (with tie correction and IQR outlier flagging), and `adjust_p_values` (`holm` / `bonferroni`)
- [x] 3.2 Implement `evaluate_ab_experiment` returning `ABExperimentReport` with family-wise correction and explicit flags (`srm_borderline`, `srm_mismatch`, `outliers_detected`, `borderline_result`)
- [x] 3.3 Export public models and functions in `src/aae/analytics/__init__.py`

## 4. Verification
- [x] 4.1 Add `tests/unit/test_analytics_metrics.py` covering `QueryResult` and CSV/XLSX inputs, retention/empty cohorts, SRM (`ok` / `borderline` / `mismatch`), Mann-Whitney U with ties/outliers, Holm/Bonferroni corrections, and an optional test on Cookie Cats `players.csv` (skipped if missing)
- [x] 4.2 Run `ruff check .` and `pytest` and verify all checks pass
