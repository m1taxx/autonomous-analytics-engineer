# Bug Fix Report — Input Validation Hardening

**Project:** Autonomous Analytics Engineer (AAE)  
**Branch:** `fix/input-validation-hardening`  
**Base branch:** `main`  
**Scope:** correctness and input-validation fixes found during static review.

## Summary

This change set hardens statistical input validation, analytics value conversion, declarative JSON schema parsing, and SQLite read-only execution. It also adds regression tests for the reported edge cases.

## Fixes implemented

### 1. A/B analytics

File: `src/aae/analytics/ab.py`

- Validate significance levels: values must be finite and strictly between 0 and 1.
- Validate SRM observed counts: each count must be a non-negative integer (booleans and floats are rejected).
- Validate SRM expected ratios: each ratio must be finite and positive; their sum must also be finite.
- Validate that `srm_alpha < borderline_alpha`.
- Validate two-proportion test inputs: group sizes and successes must be integers, sizes non-negative, and successes within the corresponding group size.
- Validate Mann–Whitney inputs: reject booleans and non-finite values; normalize numeric inputs before ranking.
- Validate p-values passed to multiple-testing correction.
- Treat non-numeric and non-finite source metric values as missing instead of allowing conversion errors or invalid statistics to propagate.

### 2. JSON schema loader

File: `src/aae/validation/loader.py`

- Boolean schema options now require actual JSON booleans. For example, the string `"false"` is no longer silently interpreted as `True`.
- Reject unknown schema and column-rule fields to catch misspellings early.
- Convert unhashable `allowed_values` entries into a clear `ValueError` instead of leaking a raw `TypeError`.
- Reject non-finite numeric bounds.
- Reject ranges where `min_value > max_value`.

### 3. SQLite read-only enforcement and execution limits

File: `src/aae/sql/engine.py`

- Enable SQLite `PRAGMA query_only = ON` when the engine wraps a connection. This adds a database-level read-only guard in addition to SQL text validation.
- Reject boolean/non-integer `max_rows` values.
- Reject non-finite, boolean, zero, and negative timeout values.

**Compatibility note:** wrapping an existing SQLite connection now enables query-only mode on that connection. Code using the same connection after wrapping it must not expect to perform writes.

## Regression tests added

- `tests/unit/test_analytics_metrics.py`
  - Invalid SRM counts and expected ratios.
  - Invalid alpha values.
  - Impossible two-proportion counts.
  - Non-finite Mann–Whitney inputs and invalid p-values.
  - Non-numeric and non-finite metric values in experiment data.
- `tests/unit/test_validation_cli.py`
  - String values supplied for boolean schema fields.
  - Invalid and non-finite numeric ranges.
  - Unhashable allowed values.
  - Unknown schema fields.
- `tests/unit/test_sql_engine.py`
  - Invalid row/timeout limits.
  - Attempted writes through a connection wrapped by the read-only engine.

## Verification status

- Changes and regression tests have been committed to the feature branch.
- **Automated test execution has not yet been confirmed.** The repository was edited through the GitHub integration; a local `pytest` run has not been performed in the developer's Windows environment.
- Do not treat the branch as verified or merge it into `main` until the full test suite and Ruff checks pass.

Suggested local verification:

```powershell
uv run pytest
uv run ruff check .
```

If the project environment is managed without uv:

```powershell
python -m pytest
python -m ruff check .
```

## Remaining review items (not changed in this patch)

1. **SQL parser coverage:** the current SQL validator uses lexical checks rather than a dialect-aware SQL parser. SQLite query-only mode strengthens SQLite execution, but this does not turn the validator into a complete SQL security boundary for every dialect.
2. **PostgreSQL:** the read-only transaction setting remains an important second defense. It still needs integration tests against a real PostgreSQL instance and adversarial SQL cases.
3. **LLM sanitization:** allowlisted aggregate metadata may still contain user-controlled strings. Review what metadata is sent to external providers before describing the payload as fully anonymized.
4. **Frozen dataclasses:** `frozen=True` does not make nested mutable objects deeply immutable.

## Outcome

The branch addresses concrete input-validation and SQLite read-only enforcement defects without changing the project's module layout or introducing new runtime dependencies. Merge only after local and CI verification.
