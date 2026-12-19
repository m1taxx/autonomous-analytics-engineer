# Design

## Architectural Approach

Add a minimal, stdlib-first package under `src/aae/sql/`:

- `src/aae/sql/models.py`:
  - `SQLValidationError(ValueError)` — raised on unsafe or invalid SQL.
  - `@dataclass(frozen=True) class QueryResult`:
    - `columns: tuple[str, ...]`
    - `rows: tuple[tuple[Any, ...], ...]`
    - `row_count: int`
    - `truncated: bool`
    - `execution_ms: float`
    - `dialect: str`
- `src/aae/sql/validator.py`:
  - `FORBIDDEN_KEYWORDS` frozenset (`INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, `ATTACH`, `DETACH`, `CREATE`, `REPLACE`, `PRAGMA`, `VACUUM`, `COPY`, `GRANT`, `REVOKE`, `TRUNCATE`, `MERGE`, `EXEC`, `EXECUTE`).
  - `_strip_comments_and_strings(sql: str) -> str` — single-pass scanner that preserves whitespace, replaces single-quoted string literals `'...'` (handling escaped `''`) with spaces, and strips `-- ...` line comments and `/* ... */` block comments.
  - `validate_read_only_sql(sql: str) -> str` — strips trailing single `;`, rejects empty strings, rejects remaining `;` (multi-statement), checks first word is `SELECT` or `WITH`, and rejects any whole-word match from `FORBIDDEN_KEYWORDS` in the scrubbed SQL.
- `src/aae/sql/engine.py`:
  - `DEFAULT_MAX_ROWS = 1000`
  - `DEFAULT_TIMEOUT_S = 10.0`
  - `SQLiteReadOnlyEngine`:
    - Can wrap an existing in-memory `sqlite3.Connection` (for tests/demos) or open a file path using SQLite URI `mode=ro` (`Path.exists()` validated first, raising `FileNotFoundError`).
    - `execute(sql: str, *, max_rows: int = DEFAULT_MAX_ROWS, timeout_s: float = DEFAULT_TIMEOUT_S) -> QueryResult`:
      - Validates `max_rows > 0` and runs `validate_read_only_sql(sql)`.
      - Uses `conn.set_progress_handler(...)` to enforce `timeout_s` cleanly inside SQLite.
      - Executes query, reads `cursor.description` for `columns`, calls `cursor.fetchmany(max_rows + 1)` to determine `truncated`, closes cursor, and resets progress handler in `finally`.
  - `execute_readonly_url(database_url: str, sql: str, *, max_rows: int = DEFAULT_MAX_ROWS, timeout_s: float = DEFAULT_TIMEOUT_S) -> QueryResult`:
    - Supports `sqlite:///:memory:` and `sqlite:///<path>`.
    - Supports `postgresql://` / `postgres://`: validates SQL first, then lazily imports `psycopg` and executes inside a read-only transaction with `SET LOCAL statement_timeout`; raises a clear `RuntimeError` if `psycopg` is not installed.
- `src/aae/sql/__init__.py`: re-export public symbols.

## Key Decisions

1. **Stdlib `sqlite3` first, zero mandatory new dependencies:** Python 3.15.2 stays fast and clean with real SQL execution tests immediately.
2. **Comment/string-aware validator:** naive regex checks fail on `'DELETE'` in string literals or `-- DROP` comments; a tiny 30-line scanner handles both cleanly without adding `sqlglot` prematurely.
3. **`fetchmany(max_rows + 1)`:** enforces hard memory bounds and accurately reports `truncated: bool` without rewriting arbitrary user SQL/CTEs.
4. **SQLite `set_progress_handler` timeout:** works reliably even for expensive cross-joins in SQLite.

## Non-Goals

- Write/DDL queries or schema migrations.
- Mandatory `psycopg` or `sqlalchemy` dependency in base install.
- CLI integration (can follow once `analytics-metrics` lands).
