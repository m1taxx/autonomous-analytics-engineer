## Context

`aae.sql` already provides `execute_readonly_url(database_url, sql, max_rows=..., timeout_s=...)` returning frozen `QueryResult` and raising `SQLValidationError` on forbidden statements. `aae.analytics` already provides `table_from_query_result(result, source_name=...)`.

## Goals / Non-Goals

**Goals:**
- Reuse `execute_readonly_url` and `table_from_query_result` with zero SQL or statistical logic duplicated in `cli.py`.
- Keep CSV/XLSX `path` mode backward-compatible for `aae ab` and `aae retention`.
- Accept both `sqlite:///` / `postgresql://` URLs and plain local SQLite file paths (normalized via `sqlite:///` URI only when no URL scheme is present — wait: check `execute_readonly_url` supports `sqlite://` or file path!).

**Non-Goals:**
- Do not modify `src/aae/sql/`, `src/aae/analytics/`, or `src/aae/llm/`.
- Do not add interactive SQL REPL or write-mode flags.

## Decisions

### 1. Shared `_load_analytics_input(args)` helper in `src/aae/cli.py`
Centralizes the mutually exclusive check:
- Either `args.path` is provided (and neither `--db` nor `--sql`), calling `load_analytics_table`.
- Or both `--db` and `--sql` are provided (and no `args.path`), calling `execute_readonly_url` then `table_from_query_result`.
- Any other combination raises `ValueError`, printed as `Error: ...` on stderr with exit code `1`.

### 2. Separate renderer module (`src/aae/reporting/sql_renderer.py`)
Follows the same pattern as `renderer.py` and `analytics_renderer.py`, keeping each renderer small and single-purpose.
