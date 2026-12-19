## 1. JSON Schema Loader & Report Renderers
- [x] 1.1 Create `src/aae/validation/loader.py` with `schema_from_dict` and `load_table_schema` and re-export from `src/aae/validation/__init__.py`
- [x] 1.2 Create `src/aae/reporting/validation_renderer.py` with `validation_report_to_dict`, `render_validation_json`, and `render_validation_markdown`, re-exported from `src/aae/reporting/__init__.py`

## 2. CLI Integration
- [x] 2.1 Add `aae validate` subcommand and `_run_validate` handler in `src/aae/cli.py`

## 3. Verification
- [x] 3.1 Add `tests/unit/test_validation_cli.py` covering JSON schema loader errors/success, JSON/Markdown rendering, valid CSV/SQLite (`exit 0`), and invalid data (`exit 1` with full report)
- [x] 3.2 Run `ruff check .` and `pytest` and verify all checks pass
