# Tasks

## 1. Models and Validator
- [ ] Create `src/aae/sql/models.py` with `SQLValidationError` and frozen `QueryResult`.
- [ ] Create `src/aae/sql/validator.py` with single-pass comment/string scrubber and `validate_read_only_sql()`.

## 2. Read-Only Engine
- [ ] Create `src/aae/sql/engine.py` with `SQLiteReadOnlyEngine` (in-memory & `mode=ro` file URI, `max_rows` truncation, `set_progress_handler` timeout) and `execute_readonly_url()` (`sqlite://` and lazy `postgresql://` contract).
- [ ] Create `src/aae/sql/__init__.py` re-exporting public types and helpers.

## 3. Testing and Verification
- [ ] Create `tests/unit/test_sql_engine.py` covering:
  - Allowed `SELECT` and `WITH ... SELECT` queries on in-memory SQLite.
  - Blocked mutating/DDL/admin statements (`INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, `ATTACH`, `CREATE`, `PRAGMA`, `VACUUM`, etc.).
  - Multi-statement injection blocked (`SELECT 1; DROP TABLE users`).
  - Forbidden keyword inside string literal allowed (`SELECT 'DELETE me' AS label`).
  - Comments stripped cleanly (`-- comment` and `/* block */`).
  - Empty result set preserves `columns` and sets `row_count=0`, `truncated=False`.
  - `max_rows` truncation sets `truncated=True` and caps `rows`.
  - Missing SQLite file raises `FileNotFoundError`.
  - SQL syntax error raises `sqlite3.OperationalError`.
  - `postgresql://` URL raises clear `RuntimeError` when optional driver is absent (or mocks validation error before driver import).
- [ ] Run `.venv\Scripts\ruff.exe check .` and `.venv\Scripts\pytest.exe`.
