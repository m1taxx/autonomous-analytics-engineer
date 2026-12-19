## Why

With `schema-validation` implemented in `src/aae/validation/`, AAE can validate `AnalyticsTable` objects deterministically in Python, but users cannot yet run contract checks from the CLI using declarative JSON schema files. Adding `load_table_schema`, JSON/Markdown renderers for `SchemaValidationReport`, and the `aae validate` subcommand closes the loop for CI/pre-analytics data contract checks on CSV, XLSX, and read-only SQL inputs with zero new dependencies.

## What Changes

- Add `src/aae/validation/loader.py` with `load_table_schema(path)` (and `schema_from_dict(payload)`) to load declarative JSON schema contracts into frozen `TableSchema` / `ColumnRule` instances with strict validation of field names and logical types.
- Add `src/aae/reporting/validation_renderer.py` with `validation_report_to_dict`, `render_validation_json`, and `render_validation_markdown` (re-exported from `src/aae/reporting/__init__.py`).
- Extend `src/aae/cli.py` with `aae validate [path] [--db ... --sql ...] --schema <schema.json> [--sheet ...] [--format md|json] [--out ...]`, reusing `_load_analytics_input`, `_add_sql_source_args`, `_add_output_args`, and `write_output`.
  - Exits `0` when `report.is_valid` is `True`.
  - Exits `1` when violations are found (still writing the full JSON/Markdown report!) or when an input/schema error occurs (`Error: ...` on stderr).
- Add unit tests in `tests/unit/test_validation_cli.py`.

## Capabilities

### Modified Capabilities
- `cli-reporting`: Add declarative JSON schema loading, deterministic `SchemaValidationReport` JSON/Markdown renderers, and the `aae validate` CLI subcommand.

## Impact

- New files: `src/aae/validation/loader.py`, `src/aae/reporting/validation_renderer.py`, `tests/unit/test_validation_cli.py`
- Updated files: `src/aae/validation/__init__.py`, `src/aae/reporting/__init__.py`, `src/aae/cli.py`
- Zero new dependencies; no changes to existing `profile`, `ab`, `retention`, or `sql` commands.
