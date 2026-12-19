# Bug Fix and Security Hardening Report

**Project:** Autonomous Analytics Engineer (AAE)  
**Branch:** `security/sql-llm-hardening`  
**Base branch:** `fix/input-validation-hardening`  
**Original base:** `main`  
**Scope:** input-validation fixes plus targeted SQL and LLM payload hardening.

## Summary

This branch is based on the separately verified `fix/input-validation-hardening` branch. It preserves the existing modular-monolith architecture and adds no runtime dependencies.

## 1. Inherited input-validation fixes

The branch includes the previously implemented fixes for:

- A/B statistical input validation, including finite alpha values, SRM counts and ratios, proportion-test bounds, Mann–Whitney inputs, and p-value validation.
- Strict JSON schema loading, including boolean types, unknown fields, finite bounds, and min/max consistency.
- SQLite connection-level read-only enforcement with `PRAGMA query_only = ON`.
- Validation of SQL row limits and execution timeouts.

The project owner confirmed the parent branch passed on Windows with Python 3.15.2:

- `.venv\Scripts\ruff.exe check .` — **All checks passed**.
- `.venv\Scripts\python.exe -m pytest` — **132 passed**.

## 2. SQL Validator hardening

File: `src/aae/sql/validator.py`

- Replaced the simple comment/string stripper with a position-preserving lexical scanner.
- Handles PostgreSQL `E'...'` escape strings, dollar-quoted strings (`$$...$$` and tagged forms), doubled quote escapes, and quoted identifiers using double quotes, backticks, and brackets.
- Supports nested block comments.
- Detects dangerous function calls, including quoted function identifiers, schema-qualified names, and the `dblink_*` family.
- The denylist covers SQLite extension/file helpers and selected PostgreSQL file, large-object, configuration, database-link, and sleep functions.
- Kept the existing database-level protections: SQLite query-only mode and PostgreSQL read-only transactions/timeouts.

**Important limitation:** this remains a conservative lexical validator, not a complete dialect-aware SQL parser or a standalone security boundary. The denylist is not exhaustive. Database credentials must still have least-privilege permissions, and PostgreSQL behavior needs integration testing against a real instance.

## 3. LLM payload sanitization hardening

Files: `src/aae/llm/sanitizer.py`, `src/aae/llm/gateway.py`

- Allowlisted values are now restricted to JSON-like scalars and bounded flat lists of scalars; nested arbitrary mappings/lists are discarded.
- Non-finite floats (`NaN`, positive/negative infinity) are not forwarded.
- Strings have control characters normalized, are capped at 256 characters, and obvious email addresses, phone numbers, and absolute paths are redacted.
- Lists and report collections are capped at 50 items.
- `source_name` is reduced to a basename, avoiding disclosure of the full local path.
- Free-form `issues[].message` and `cohorts[].cohort_key` are no longer sent to the LLM provider.
- Every Gateway task now tells the model to treat payload values as untrusted data rather than instructions.

**Important limitation:** pattern-based redaction is not full anonymization. It cannot reliably identify every person's name, identifier, or sensitive value. The prompt instruction is also not a security boundary by itself. Review data before enabling external providers; do not send confidential datasets on the assumption that this sanitizer guarantees anonymity.

## 4. Regression tests added

- `tests/unit/test_sql_engine.py`
  - PostgreSQL escape strings and dollar quoting.
  - Quoted identifiers and nested block comments.
  - Dangerous function calls, including quoted identifiers and function-family variants.
- `tests/unit/test_llm_gateway.py`
  - Windows/POSIX path basename handling.
  - Control-character normalization and text/list limits.
  - Nested-object and non-finite-number rejection.
  - Email redaction, omitted free-form fields, and the Gateway untrusted-data prompt boundary.

## 5. Verification status

- **Parent branch:** locally verified by the project owner on Windows / Python 3.15.2 (132 tests passed; Ruff clean).
- **This security branch:** changes and regression tests have been committed, but a local test and Ruff run on this branch is still required. Do not merge until both pass.

Run from the project root in PowerShell:

```powershell
.venv\Scripts\ruff.exe check .
.venv\Scripts\python.exe -m pytest
```

## Outcome

The changes are isolated to SQL lexical validation, LLM payload sanitization, Gateway prompt handling, tests, and this report. No changes were made to `main`; the branch is intended for review and local verification before any merge decision.
