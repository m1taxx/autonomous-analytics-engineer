# Design: Final E2E Tests

## Synthetic Ground-Truth Dataset
A single pytest fixture creates a deterministic CSV and matching SQLite database (`players` table) with 10 rows across two groups (`control`, `treatment`):
- Columns: `user_id` (int, unique), `version` (`control` x 5, `treatment` x 5), `retention_1` (0/1), `retention_7` (0/1), `score` (float with 1 missing value).
- Precomputed ground-truth values:
  - `rows = 10`, `columns = 5`, `duplicate_rows = 0`, `score.missing_count = 1`.
  - `control` (`n=5`): `retention_1 = 3/5 = 0.6`, `retention_7 = 1/5 = 0.2`.
  - `treatment` (`n=5`): `retention_1 = 4/5 = 0.8`, `retention_7 = 2/5 = 0.4`.
  - Overall: `retention_1 = 7/10 = 0.7`, `retention_7 = 3/10 = 0.3`.
  - SRM observed counts: `control = 5`, `treatment = 5`, balanced (`status = "ok"`).

## Test Scenarios (`tests/e2e/test_full_pipeline_e2e.py`)
1. **CLI + SQLite E2E**: execute `aae.cli.main` for `profile`, `validate` (valid exit `0`, invalid exit `1`), `sql`, `ab`, and `retention` with `--format json`, asserting exact ground-truth metrics and deterministic repeat runs.
2. **LangGraph Orchestrator E2E**: run `run_analytics_workflow` with valid schema (checking `profile_report`, `validation_report`, `ab_report`, `retention_report`, and offline `DisabledProvider` summary fallback) and with a violating schema (verifying `ab` and `retention` steps are skipped).
3. **FastAPI + Plotly E2E**: call `/health`, `/api/v1/profile`, `/api/v1/validate`, `/api/v1/ab`, and `/api/v1/retention` with `include_charts=true`, validating exact ground-truth values, strict JSON (`allow_nan=False`), and offline HTML chart rendering without CDN script tags.
4. **Cross-Interface Consistency**: assert that CLI, FastAPI, LangGraph, and MCP produce identical key metrics (`rows`, `columns`, `retention_1`, `retention_7`, `control` vs `treatment` rates).
5. **MCP `stdio` Subprocess E2E**: launch a Python subprocess serving `create_mcp_server([tmp_path]).run()` over `stdio` using `mcp.client.stdio.stdio_client` + `ClientSession`, list all 5 tools, invoke `profile_dataset`, `validate_dataset`, `evaluate_ab`, `compute_retention`, and `query_sqlite_readonly`, verify exact payloads, and confirm path traversal and SQL `DROP TABLE` mutations are rejected while preserving row count.
