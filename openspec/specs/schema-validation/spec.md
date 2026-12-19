# schema-validation Specification

## Purpose

TBD - created by archiving change schema-validation. Update Purpose after archive.

## Requirements

### Requirement: Immutable Table Schema and Violation Contracts
The `aae.validation` module SHALL define frozen `@dataclass` contracts (`ColumnRule`, `TableSchema`, `ValidationViolation`, `SchemaValidationReport`) and validate immutable `AnalyticsTable` inputs without exposing `pd.DataFrame` or database objects.

#### Scenario: Valid table passes all rules
- **WHEN** an `AnalyticsTable` satisfies all column presence, nullability, type, range, allowed-value, and uniqueness rules in a `TableSchema`
- **THEN** `validate_table_schema` returns `SchemaValidationReport(is_valid=True, violations=())`

#### Scenario: Missing required column or unexpected extra column is reported
- **WHEN** a required column is missing or `strict_columns=True` and an extra column is present
- **THEN** `validate_table_schema` records explicit `missing_column` or `unexpected_column` violations and sets `is_valid=False`

### Requirement: Deterministic Column Rule Checks
The `aae.validation` module SHALL deterministically check `nullable`, logical `dtype` (`int`, `float`, `str`, `bool`, `date`), `min_value`/`max_value`, `allowed_values`, and `unique` constraints, reporting violation counts and sample offending values.

#### Scenario: Null, type, range, and allowed-value violations are captured
- **WHEN** rows contain nulls in non-nullable columns, invalid types, out-of-range numbers, or disallowed categorical values
- **THEN** `validate_table_schema` returns `ValidationViolation` entries with accurate `code`, `column`, `count`, and bounded `examples`

#### Scenario: Duplicate values violate uniqueness rule
- **WHEN** a column marked `unique=True` contains duplicate non-null values
- **THEN** `validate_table_schema` emits a `duplicate_values` violation reporting the duplicate count and sample values
