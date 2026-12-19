# Spec Delta: Data Profiling — Quality Heuristics

## ADDED Requirements

### Requirement: Detect identifier-like columns
For datasets with more than 1 row, the system SHALL emit a `possible_id_column` quality issue (`severity = "info"`) for any integer or string column that has zero missing values and `unique_count == rows`. Floating-point and boolean columns SHALL NOT be flagged as identifier-like.

#### Scenario: Unique integer ID column
- **WHEN** a dataset with 5 rows has an integer column `userid` with 0 missing values and 5 unique values
- **THEN** the issues list includes a `possible_id_column` info issue referencing `userid`

#### Scenario: Unique float measurement column
- **WHEN** a dataset with 5 rows has a floating-point column `revenue` with 5 unique values
- **THEN** `revenue` is NOT flagged with `possible_id_column`

#### Scenario: Unique column with missing values
- **WHEN** a dataset with 5 rows has an integer column with 1 missing value and 4 unique non-null values
- **THEN** it is NOT flagged with `possible_id_column`

### Requirement: Detect numeric outliers using IQR
For any non-boolean numeric column that is not flagged as `possible_id_column` and has at least 4 non-null values with `IQR = Q3 - Q1 > 0`, the system SHALL emit an `outliers_detected` quality issue (`severity = "warning"`) when at least one value falls strictly below `Q1 - 1.5 * IQR` or strictly above `Q3 + 1.5 * IQR`. The message SHALL report the outlier count and fence bounds.

#### Scenario: Numeric column with extreme high outlier
- **WHEN** a numeric column has values `[10, 12, 11, 13, 12, 500]`
- **THEN** the issues list includes an `outliers_detected` warning referencing that column and reporting 1 outlier

#### Scenario: Binary or zero-IQR column
- **WHEN** a numeric column has values `[0, 0, 0, 0, 1]` (`IQR == 0`)
- **THEN** it is NOT flagged with `outliers_detected`

#### Scenario: Small numeric column
- **WHEN** a numeric column has fewer than 4 non-null values
- **THEN** it is NOT flagged with `outliers_detected`

#### Scenario: Identifier-like column excluded from outlier check
- **WHEN** an integer column is flagged as `possible_id_column`
- **THEN** it is NOT flagged with `outliers_detected`
