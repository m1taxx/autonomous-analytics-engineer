# Proposal

## Why

AAE currently profiles CSV and XLSX files deterministically, renders JSON/Markdown reports, and summarizes aggregate metadata through a privacy-gated LLM Gateway. Before implementing reusable product metrics and A/B testing (`analytics-metrics`), AAE needs a safe, read-only **SQL Engine** layer so analytical queries can run reproducibly against local SQLite databases and PostgreSQL without risking DDL/DML mutations, unbounded result sets, or raw driver-object leakage.

## What Changes

- Add a new `src/aae/sql/` module with:
  - Frozen `@dataclass` result contract (`QueryResult`: `columns`, `rows`, `row_count`, `truncated`, `execution_ms`, `dialect`).
  - Explicit `SQLValidationError` for rejected queries.
  - Strict read-only SQL validator (`validate_read_only_sql`) allowing only single-statement `SELECT` / `WITH ... SELECT` queries and blocking mutating or administrative keywords (`INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, `ATTACH`, `DETACH`, `CREATE`, `REPLACE`, `PRAGMA`, `VACUUM`, `COPY`, `GRANT`, `REVOKE`, `TRUNCATE`, `MERGE`, `EXEC`, `EXECUTE`) outside string literals, plus multi-statement injection.
  - `SQLiteReadOnlyEngine` (stdlib `sqlite3`, works in-memory and read-only URI mode on disk, enforces `max_rows` truncation and timeout).
  - `PostgresReadOnlyConfig` / `create_engine_from_url` contract reading `DATABASE_URL` with explicit read-only transaction and statement-timeout settings (optional PostgreSQL driver loaded lazily so base install stays zero-C-build on Python 3.15.2).
- Add thorough unit tests on SQLite in-memory covering allowed `SELECT`/`WITH`, blocked mutations/multi-statements/comments, keywords inside string literals, empty results, `max_rows` truncation, syntax/connection errors, and `DATABASE_URL` validation.

**Out of scope for this change:** write/DDL execution, `sqlglot` AST dependency (kept optional for a future enhancement if needed), ORM models, connection pooling, dbt Core, FastAPI endpoints, CLI `aae query` command, and live PostgreSQL integration tests.

## Capabilities

### New Capabilities
- `sql-engine`: Safe, read-only SQL validation and execution returning immutable `QueryResult` metadata with enforced row limits and timeout handling for SQLite and PostgreSQL contracts.

### Modified Capabilities
None.

## Impact

- New package `src/aae/sql/` (`models.py`, `validator.py`, `engine.py`, `__init__.py`).
- New unit tests under `tests/unit/test_sql_engine.py`.
- No changes to `src/aae/data/`, `src/aae/reporting/`, `src/aae/llm/`, or `src/aae/cli.py`.
- Zero new mandatory third-party dependencies (stdlib `sqlite3`).
