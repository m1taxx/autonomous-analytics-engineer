## Why

PyPI checks show that `pandera 0.37.1` supports `pandas >= 3` and `pydantic 2.14+` / `pydantic-core 2.50.5` ships Python 3.15 wheels, though `pandera` classifiers only list Python 3.10–3.14 so far. Before pinning any optional external validator in `pyproject.toml`, AAE needs a clean, zero-dependency deterministic schema validation contract over `AnalyticsTable` (working identically for CSV, XLSX, and read-only SQL inputs).

## What Changes

- Add `src/aae/validation/` with frozen `@dataclass` models (`ColumnRule`, `TableSchema`, `ValidationViolation`, `SchemaValidationReport`) and `validate_table_schema(table, schema)`.
- Support deterministic checks per column:
  - required column presence (and optional `strict_columns=True` to reject unexpected extra columns)
  - `nullable` constraint
  - expected logical type (`"int"`, `"float"`, `"str"`, `"bool"`, `"date"`)
  - numeric bounds (`min_value`, `max_value`)
  - allowed value sets (`allowed_values`)
  - uniqueness (`unique=True`)
- Return structured violations capped cleanly per rule (`max_examples`) without leaking `pd.DataFrame` or DB-API objects.
- Keep zero new runtime dependencies (an optional Pandera adapter can be added later once tested live on Python 3.15.2).

## Capabilities

### New Capabilities
- `schema-validation`: Deterministic, zero-dependency table schema validation over immutable `AnalyticsTable` objects returning frozen dataclass violation reports.

## Impact

- New package: `src/aae/validation/{__init__.py,models.py,validator.py}`
- New tests: `tests/unit/test_schema_validation.py`
- No changes to existing modules or `pyproject.toml` dependencies.
