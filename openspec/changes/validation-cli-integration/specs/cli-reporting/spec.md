## ADDED Requirements

### Requirement: Declarative JSON Schema Loading
The `aae.validation` module SHALL provide `schema_from_dict` and `load_table_schema` to parse UTF-8 JSON schema definitions into immutable `TableSchema` and `ColumnRule` contracts, raising `ValueError` for invalid structures or unsupported logical types.

#### Scenario: Load valid JSON schema contract
- **WHEN** a caller loads a JSON schema specifying `name`, optional `strict_columns`, and `columns` rules (`name`, `dtype`, `required`, `nullable`, `min_value`, `max_value`, `allowed_values`, `unique`)
- **THEN** `load_table_schema` returns a frozen `TableSchema` matching all declared rules

#### Scenario: Invalid logical dtype raises ValueError
- **WHEN** a JSON schema contains an unsupported `dtype` value or missing required `name`/`columns` fields
- **THEN** `load_table_schema` raises `ValueError` describing the invalid field

### Requirement: Deterministic Validation Report Serialization
The `aae.reporting` module SHALL provide `validation_report_to_dict`, `render_validation_json`, and `render_validation_markdown` for `SchemaValidationReport`, preserving `is_valid`, violation counts, codes, columns, and sample examples.

#### Scenario: Render invalid SchemaValidationReport to JSON and Markdown
- **WHEN** a `SchemaValidationReport` with violations is rendered to JSON and Markdown
- **THEN** JSON emits `"is_valid": false` with full violation objects and Markdown renders a summary and violations table with code, column, count, and examples

### Requirement: Schema Validation CLI Subcommand
The `aae` CLI SHALL expose `aae validate` accepting either a local CSV/XLSX `path` or read-only `--db` + `--sql`, plus required `--schema <schema.json>`, `--format md|json`, and optional `--out`.

#### Scenario: Valid dataset returns exit code 0
- **WHEN** `aae validate` validates a dataset that satisfies all rules in `--schema`
- **THEN** the CLI writes the JSON or Markdown report and exits with code `0`

#### Scenario: Dataset with violations outputs report and returns exit code 1
- **WHEN** `aae validate` validates a dataset violating one or more schema rules
- **THEN** the CLI still writes the full JSON or Markdown report describing violations and exits with code `1`
