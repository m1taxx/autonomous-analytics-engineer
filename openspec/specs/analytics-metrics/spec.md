# analytics-metrics Specification

## Purpose

TBD - created by archiving change analytics-metrics. Update Purpose after archive.

## Requirements

### Requirement: Immutable Analytics Contracts and Input Compatibility
The `aae.analytics` module SHALL accept tabular data from `QueryResult` (`aae.sql.models`), plain row mappings (`Sequence[Mapping[str, Any]]`), and local CSV/XLSX files, normalize inputs into an immutable `AnalyticsTable`, and return only plain Python frozen `@dataclass` results without exposing `pd.DataFrame` or database driver objects in any public function signature or return value.

#### Scenario: Build AnalyticsTable from sql-engine QueryResult
- **WHEN** a caller passes a `QueryResult` produced by `aae.sql` to `table_from_query_result`
- **THEN** the returned `AnalyticsTable` preserves column order, row values, and immutable tuples with no reference to database cursors or connections

#### Scenario: Load AnalyticsTable from local CSV or XLSX file
- **WHEN** a caller loads a `.csv` or `.xlsx` file (with optional `sheet_name`) via `load_analytics_table`
- **THEN** the returned `AnalyticsTable` contains column names and row tuples and does not leak a `pd.DataFrame`

#### Scenario: Missing required column raises ValueError
- **WHEN** a retention or A/B calculation references a column name absent from the input `AnalyticsTable`
- **THEN** the module raises a `ValueError` identifying the missing column name

### Requirement: Retention and Cohort Calculation
The `aae.analytics` module SHALL compute retention metrics for explicit windows (such as `D1`, `D7`) and cohort breakdowns, supporting both binary retention flag columns and event-level activity records, and SHALL handle empty cohorts without raising division-by-zero errors.

#### Scenario: Compute retention from binary flag columns
- **WHEN** a caller provides user-level rows with binary retention columns (`retention_1`, `retention_7`) and an optional cohort column
- **THEN** the returned `RetentionReport` includes overall and per-cohort `RetentionWindow` entries with exact `cohort_size`, `retained_count`, and `rate`

#### Scenario: Compute cohort retention across explicit windows
- **WHEN** a caller provides activity rows with `user_id`, cohort identifier/date, and day/period offset or event date with explicit integer windows (e.g., `(1, 7)`)
- **THEN** the returned `RetentionReport` computes per-cohort retention for each requested window based on distinct retained users

#### Scenario: Handle empty cohorts gracefully
- **WHEN** a cohort has `cohort_size == 0` (including explicitly requested empty cohorts or filtered tables with zero rows)
- **THEN** its `RetentionWindow.rate` is `None`, `CohortRetention.is_empty` is `True`, and no `ZeroDivisionError` is raised

### Requirement: Sample Ratio Mismatch (SRM) Check
The `aae.analytics` module SHALL evaluate group allocation balance using a Pearson chi-square goodness-of-fit test against expected split ratios and classify the result into `ok`, `borderline`, `mismatch`, or `insufficient_data` with explicit flags.

#### Scenario: Balanced experiment split returns ok
- **WHEN** observed control and treatment counts match the expected ratio with a p-value above the borderline threshold
- **THEN** `SRMResult.status` is `"ok"`, `is_borderline` is `False`, and `is_mismatch` is `False`

#### Scenario: Borderline SRM split is flagged
- **WHEN** the SRM chi-square p-value falls between `srm_alpha` (strict mismatch threshold) and `borderline_alpha` (warning threshold)
- **THEN** `SRMResult.status` is `"borderline"`, `is_borderline` is `True`, and `is_mismatch` is `False`

#### Scenario: Severe SRM imbalance returns mismatch
- **WHEN** the SRM chi-square p-value is strictly below `srm_alpha`
- **THEN** `SRMResult.status` is `"mismatch"` and `is_mismatch` is `True`

### Requirement: Non-Parametric Mann-Whitney U Test and Outlier Flagging
The `aae.analytics` module SHALL perform a two-sided Mann-Whitney U test with average ranks for ties and tie-corrected variance for continuous/skewed metrics, and SHALL detect and flag extreme outliers using the IQR rule.

#### Scenario: Skewed metric with ties returns accurate U statistic and p-value
- **WHEN** a caller runs `mann_whitney_u_test` on two numeric groups containing tied values
- **THEN** the returned `MannWhitneyResult` includes group sizes, medians, means, tie-corrected `u_stat`, `z_stat`, and two-sided `p_value`

#### Scenario: Extreme outlier triggers explicit flag
- **WHEN** a continuous metric contains values beyond the IQR fence (e.g., an extreme outlier in `sum_gamerounds`)
- **THEN** `MannWhitneyResult` reports non-zero `outlier_count`, `outlier_max`, and includes `"outliers_detected"` in `flags`

### Requirement: Two-Proportion Z-Test and Multiple-Testing Corrections
The `aae.analytics` module SHALL provide a two-sided pooled two-proportion z-test for binary metrics and deterministic `holm` and `bonferroni` p-value adjustments across test families, returning adjusted p-values clamped to `[0.0, 1.0]`.

#### Scenario: Holm-Bonferroni adjustment preserves order and monotonicity
- **WHEN** a caller applies `adjust_p_values` with `method="holm"` to a sequence of raw p-values
- **THEN** each adjusted p-value is returned at its original index, clamped to `[0.0, 1.0]`, and matches the step-down Holm formula

#### Scenario: Bonferroni adjustment multiplies by family size
- **WHEN** a caller applies `adjust_p_values` with `method="bonferroni"` to `m` p-values
- **THEN** each adjusted p-value equals `min(1.0, p * m)`

#### Scenario: End-to-end A/B evaluation applies correction and flags borderline cases
- **WHEN** a caller runs `evaluate_ab_experiment` with binary and continuous metrics
- **THEN** the returned `ABExperimentReport` runs SRM, computes raw and adjusted p-values for all tests using the chosen method, sets `significant` against `alpha`, and surfaces `"srm_borderline"`, `"srm_mismatch"`, `"outliers_detected"`, or `"borderline_result"` flags when triggered
