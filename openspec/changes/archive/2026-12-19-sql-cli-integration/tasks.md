## 1. SQL Report Renderers
- [x] 1.1 Create `src/aae/reporting/sql_renderer.py` with `query_result_to_dict`, `render_query_json`, and `render_query_markdown`
- [x] 1.2 Re-export new SQL renderer functions from `src/aae/reporting/__init__.py`

## 2. CLI Integration
- [x] 2.1 Add shared `_normalize_db_url` (supporting plain SQLite file paths or DB URLs) and `_load_analytics_input` helper in `src/aae/cli.py`
- [x] 2.2 Add `aae sql` subcommand and optional `--db` / `--sql` / `--max-rows` / `--timeout` inputs to `aae ab` and `aae retention`

## 3. Verification
- [x] 3.1 Add `tests/unit/test_sql_cli.py` covering `QueryResult` JSON/Markdown rendering (`None`, `truncated`), `aae sql` (SELECT, mutation block), SQL-backed `aae ab` and `aae retention` on a temporary SQLite DB, and conflicting-flag errors
- [x] 3.2 Run `ruff check .` and `pytest` and verify all checks pass
