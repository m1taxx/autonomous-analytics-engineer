# data-profiling Specification

## Purpose

Provide deterministic, reproducible profiling of CSV datasets so users and downstream components receive verified structural summaries, column metrics, basic numeric statistics, and quality flags without relying on LLM calculations.

## Requirements

### Requirement: Load and validate CSV input
The system SHALL accept a path to a UTF-8 encoded CSV file and report clear, explicit errors when the file cannot be read.

#### Scenario: Missing file path
- **WHEN** profiling is requested for a file path that does not exist
- **THEN** the system raises a clear `FileNotFoundError` referencing the path

#### Scenario: Invalid encoding
- **WHEN** profiling is requested for a file that is not valid UTF-8
- **THEN** the system raises a clear error indicating an encoding failure rather than silently corrupting characters

### Requirement: Report dataset-level summary and duplicate rows
The system SHALL report the dataset's total row count, total column count, source file name, and count of exact duplicate rows.

#### Scenario: Standard CSV with duplicates
- **WHEN** a CSV contains 5 rows where 1 row is an exact duplicate of another
- **THEN** the profile reports `rows = 5`, the exact column count, the file name, and `duplicate_rows = 1`

#### Scenario: Empty CSV file
- **WHEN** a CSV has headers with 0 data rows or is completely empty (0 bytes)
- **THEN** the system returns a valid profile with `rows = 0` without raising division-by-zero errors and flags an `empty_dataset` quality issue

### Requirement: Report per-column profiling metrics
For every column in the dataset, the system SHALL report column name, inferred data type label, missing value count, missing value ratio (`0.0` to `1.0`), and distinct non-null value count.

#### Scenario: Column with missing values
- **WHEN** a column has 4 rows with 1 missing value and 3 distinct non-null values
- **THEN** its profile reports `missing_count = 1`, `missing_ratio = 0.25`, and `unique_count = 3`

#### Scenario: Empty dataset column ratio
- **WHEN** the dataset has 0 rows
- **THEN** `missing_ratio` is `0.0` for all columns

### Requirement: Calculate numeric statistics only for non-boolean numeric columns
For numeric columns excluding boolean columns, the system SHALL compute `min`, `max`, `mean`, `median`, and `std` ignoring missing values. For non-numeric columns, boolean columns, or all-null numeric columns, numeric statistics SHALL be omitted (`None`).

#### Scenario: Numeric column with values and nulls
- **WHEN** a column contains numeric values alongside missing values
- **THEN** `numeric_stats` contains computed `min`, `max`, `mean`, `median`, and `std` values over the non-null entries (with `std = None` if fewer than 2 non-null values exist)

#### Scenario: Boolean or text column
- **WHEN** a column holds boolean or text values
- **THEN** `numeric_stats` is `None`

#### Scenario: All-null numeric column
- **WHEN** a column contains only missing values
- **THEN** `numeric_stats` is `None`

### Requirement: Flag deterministic data quality issues
The system SHALL emit structured quality issues containing a machine-readable `code`, `severity` (`info`, `warning`, or `error`), human-readable `message`, and optional `column` name for:
- `empty_dataset` (`warning`) when `rows == 0`
- `duplicate_rows` (`warning`) when `duplicate_rows > 0`
- `missing_values` (`info`) when a column has missing values with `0 < missing_ratio <= 0.2`
- `high_missing_rate` (`warning`) when a column has `missing_ratio > 0.2`
- `constant_column` (`info`) when a non-empty column has exactly `1` distinct non-null value

#### Scenario: Column with high missing rate
- **WHEN** a column has 3 missing values out of 10 rows (`missing_ratio = 0.3`)
- **THEN** the issues list includes a `high_missing_rate` warning referencing that column (and does not duplicate it as `missing_values`)

#### Scenario: Constant column
- **WHEN** a column in a non-empty dataset has the same non-null value in all non-null rows
- **THEN** the issues list includes a `constant_column` info issue referencing that column

### Requirement: Engine-agnostic structured output
The system SHALL return plain Python structured objects from its public profiling entry point and SHALL NOT expose internal DataFrame objects to callers.

#### Scenario: Caller inspects profile result
- **WHEN** a caller runs CSV profiling
- **THEN** the returned object and all nested fields consist exclusively of standard Python types and project `@dataclass` models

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

### Requirement: Profile XLSX workbook sheets into DatasetProfile
The system SHALL support profiling a single sheet from a `.xlsx` workbook and returning the standard `DatasetProfile` structure with all existing column metrics, numeric statistics, and quality-issue rules.

#### Scenario: Profile default first sheet
- **WHEN** `profile_excel` is called on a valid `.xlsx` workbook without specifying `sheet_name`
- **THEN** it profiles the first sheet (index `0`) and returns a valid `DatasetProfile` with `source_name` identifying the workbook file name and sheet

#### Scenario: Profile explicitly named sheet
- **WHEN** `profile_excel` is called with `sheet_name="Sales"` on a workbook containing `"Overview"` and `"Sales"`
- **THEN** it profiles only the `"Sales"` sheet

### Requirement: Handle missing files and invalid sheet names explicitly
The system SHALL raise clear errors when the `.xlsx` file does not exist or when the requested `sheet_name` is absent.

#### Scenario: Missing XLSX file
- **WHEN** `profile_excel` is called with a path that does not exist
- **THEN** it raises `FileNotFoundError` referencing the path

#### Scenario: Requested sheet name does not exist
- **WHEN** `profile_excel` is called with `sheet_name="Unknown"` on a workbook whose sheets are `["Overview", "Sales"]`
- **THEN** it raises `ValueError` referencing `"Unknown"` and listing the available sheet names

### Requirement: Handle empty sheets and cached formula values
The system SHALL treat empty sheets (no data rows or completely blank) as valid empty datasets with an `empty_dataset` warning, and SHALL read formula cells as their cached values without executing formulas.

#### Scenario: Completely empty worksheet
- **WHEN** `profile_excel` is called on a blank worksheet with 0 rows and 0 columns
- **THEN** it returns a `DatasetProfile` with `rows = 0`, `columns = 0`, and an `empty_dataset` warning

#### Scenario: Worksheet containing cached formula values
- **WHEN** a cell contains a formula with a cached numeric value
- **THEN** profiling reads the cached value (or missing/`None` if no cached value was saved) without raising formula errors

### Requirement: Support XLSX files and --sheet in CLI
The `aae profile` CLI command SHALL automatically route `.xlsx` files to Excel profiling and accept an optional `--sheet` argument.

#### Scenario: CLI profiles named XLSX sheet to JSON
- **WHEN** a user runs `aae profile workbook.xlsx --sheet Sales --format json`
- **THEN** the CLI exits with code `0` and outputs valid deterministic JSON for the `"Sales"` sheet
