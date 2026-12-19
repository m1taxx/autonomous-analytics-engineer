## Context

`aae.validation` defines frozen `ColumnRule`, `TableSchema`, `ValidationViolation`, and `SchemaValidationReport`. `aae.cli` already centralizes file/SQL loading in `_load_analytics_input` and output writing in `cli_helpers.py`.

## Goals / Non-Goals

**Goals:**
- Reuse `_load_analytics_input`, `_add_sql_source_args`, `_add_output_args`, and `write_output`.
- Support CI-friendly exit codes: `0` for valid, `1` for invalid schema violations or input errors.
- Keep `allowed_values` converted to `frozenset` for strict immutability.

**Non-Goals:**
- Do not add YAML parsing dependencies (JSON is stdlib).
- Do not add LLM summarization for validation violations in this change.
