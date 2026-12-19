## Why

AAE now has a read-only `sql-engine` (`execute_readonly_url`, `QueryResult`), immutable analytics adapters (`table_from_query_result`), deterministic JSON/Markdown renderers, and opt-in LLM summaries — but the CLI can still read only local CSV/XLSX files. Adding `aae sql` and optional `--db`/`--sql` inputs to `aae ab` and `aae retention` connects the SQL layer end-to-end without leaving any module isolated.

## What Changes

- Add deterministic JSON and Markdown renderers for `QueryResult` in `src/aae/reporting/sql_renderer.py` (re-exported from `src/aae/reporting/__init__.py`):
  - `query_result_to_dict`, `render_query_json`, `render_query_markdown`
- Extend `src/aae/cli.py`:
  - Add `aae sql --db <url_or_path> --query <SELECT> [--max-rows N] [--timeout S] [--format md|json] [--out <path>]`.
  - Allow `aae ab` and `aae retention` to read from either a local CSV/XLSX `path` OR `--db` + `--sql` (with optional `--max-rows` / `--timeout`), routing SQL results through `table_from_query_result` into the existing analytics, reporting, and `--summarize` pipeline.
- Surface read-only validation errors (`SQLValidationError`), missing databases/files, timeouts, and conflicting input flags cleanly as `Error: ...` on stderr with exit code `1`.
- Add unit tests covering SQL rendering, `aae sql` (SELECT, mutation blocking, truncation), SQL-backed `aae ab` and `aae retention` against a real temporary SQLite database, and error handling.

## Capabilities

### Modified Capabilities
- `cli-reporting`: Add deterministic `QueryResult` JSON/Markdown renderers, the `aae sql` CLI subcommand, and read-only `--db`/`--sql` input support for `aae ab` and `aae retention`.

## Impact

- New file: `src/aae/reporting/sql_renderer.py`
- Updated files: `src/aae/reporting/__init__.py`, `src/aae/cli.py`
- New tests: `tests/unit/test_sql_cli.py`
- Zero new dependencies; no changes to `src/aae/sql/`, `src/aae/analytics/`, or `src/aae/llm/`.
