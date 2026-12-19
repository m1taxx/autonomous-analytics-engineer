# Spec Delta: Data Profiling — XLSX Ingestion

## ADDED Requirements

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
