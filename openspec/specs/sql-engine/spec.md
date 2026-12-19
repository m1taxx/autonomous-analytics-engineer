# sql-engine Specification

## Purpose

Provide a deterministic, strictly read-only SQL validation and query execution layer for SQLite and PostgreSQL that blocks mutations, enforces row limits and timeouts, and returns immutable Python results without exposing raw database driver objects.

## Requirements

### Requirement: Enforce strict read-only single-statement SQL validation
Before executing any query, the system SHALL validate that the SQL contains exactly one statement starting with `SELECT` or `WITH` (after stripping SQL comments) and SHALL reject empty queries, multiple statements, and forbidden mutating or administrative keywords outside single-quoted string literals.

#### Scenario: Allowed SELECT and WITH CTE queries
- **WHEN** a user submits a valid `SELECT` or `WITH ... SELECT` query
- **THEN** validation succeeds and returns the normalized query string

#### Scenario: Mutating or DDL statement is blocked
- **WHEN** a user submits `INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, `ATTACH`, `DETACH`, `CREATE`, `REPLACE`, `PRAGMA`, `VACUUM`, `COPY`, `GRANT`, `REVOKE`, or `TRUNCATE`
- **THEN** validation raises `SQLValidationError` without executing the statement

#### Scenario: Multi-statement injection is blocked
- **WHEN** a user submits `SELECT 1; DROP TABLE users`
- **THEN** validation raises `SQLValidationError` without executing either statement

#### Scenario: Forbidden word inside string literal is allowed
- **WHEN** a user submits `SELECT 'DELETE me' AS label`
- **THEN** validation succeeds because `DELETE` appears strictly inside a string literal

### Requirement: Return immutable QueryResult with enforced row limit
Executing a valid query SHALL fetch at most `max_rows + 1` rows, truncate the returned `rows` tuple to `max_rows`, set `truncated = True` when more rows existed, and return a frozen `QueryResult` containing only `columns`, `rows`, `row_count`, `truncated`, `execution_ms`, and `dialect`.

#### Scenario: Result exceeds max_rows
- **WHEN** a table has 5 rows and a query runs with `max_rows = 3`
- **THEN** `QueryResult.row_count == 3`, `len(QueryResult.rows) == 3`, and `QueryResult.truncated is True`

#### Scenario: Empty result set
- **WHEN** a valid `SELECT` returns 0 rows
- **THEN** `QueryResult.columns` still lists the column names, `rows == ()`, `row_count == 0`, and `truncated is False`

### Requirement: Isolate raw database connections and handle errors explicitly
The engine SHALL NOT expose raw DB-API connections or cursors to callers, SHALL enforce read-only execution for file-backed SQLite databases, and SHALL raise clear exceptions on syntax, missing file, or unsupported `DATABASE_URL` errors.

#### Scenario: SQLite file opened read-only
- **WHEN** an engine is created from a valid SQLite file path and a mutation bypasses validation or SQLite blocks writes
- **THEN** database modifications are prevented

#### Scenario: Missing SQLite file path
- **WHEN** a file-backed SQLite engine is initialized with a path that does not exist
- **THEN** it raises `FileNotFoundError` referencing the path

#### Scenario: PostgreSQL DATABASE_URL without optional driver installed
- **WHEN** `execute_sql_from_url` is called with a `postgresql://` URL and no PostgreSQL driver is installed
- **THEN** it raises a clear `RuntimeError` explaining that an optional PostgreSQL driver is required
