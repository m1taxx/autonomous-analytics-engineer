## Why

With `data-profiling`, `cli-reporting`, `llm-gateway` (with local Ollama), and the read-only `sql-engine` in place, AAE can ingest files, profile data quality, query SQLite/PostgreSQL safely, and summarize profiles. The next missing core layer for real product analytics workflows (such as retention tracking and A/B experiments like Cookie Cats) is a deterministic, well-typed metrics module that calculates retention, cohorts, SRM checks, non-parametric tests, and multiple-testing corrections without leaking `pd.DataFrame` or DB-API objects outside the module.

## What Changes

- Add a new `src/aae/analytics/` package returning strictly frozen `@dataclass` result models (no `pd.DataFrame` or raw cursor objects exposed in the public API).
- Add input adapters supporting both `QueryResult` from `aae.sql.models` and local CSV/XLSX files (plus plain row mappings) normalized into an immutable `AnalyticsTable`.
- Add retention and cohort calculations with explicit windows (e.g., `D1`, `D7`), supporting both pre-computed binary retention flag columns and event/activity tables, with explicit empty-cohort handling.
- Add A/B experiment evaluation:
  - Sample Ratio Mismatch (SRM) chi-square goodness-of-fit test with explicit `ok` / `borderline` / `mismatch` / `insufficient_data` status.
  - Two-sided pooled two-proportion z-test for binary metrics (e.g., `retention_1`, `retention_7`).
  - Two-sided Mann-Whitney U test with tie correction for skewed continuous metrics (e.g., `sum_gamerounds`), with IQR outlier counting and explicit flagging.
  - Multiple-testing corrections (`holm` and `bonferroni`) applied across test families.
  - Explicit flags for borderline p-values, SRM warnings/mismatches, and extreme outliers.
- Add comprehensive unit tests covering synthetic edge cases (empty cohorts, ties, zero variance, SRM mismatch/borderline, Holm/Bonferroni math, `QueryResult` and CSV/XLSX inputs) and verification against the real Cookie Cats `players.csv` slice when available.
- Keep zero new runtime dependencies (pure Python stdlib `math` for statistical distributions and existing `pandas`/`openpyxl` strictly inside the local-file reader adapter).

## Capabilities

### New Capabilities
- `analytics-metrics`: Deterministic retention, cohort, and A/B experimentation calculations encapsulated inside `src/aae/analytics/` with immutable dataclass outputs and compatibility with `sql-engine` `QueryResult` and local CSV/XLSX inputs.

## Impact

- New package: `src/aae/analytics/{__init__.py,models.py,inputs.py,retention.py,ab.py}`
- New tests: `tests/unit/test_analytics_metrics.py`
- No breaking changes to existing `aae.data`, `aae.sql`, `aae.llm`, `aae.reporting`, or `aae.cli` modules.
- No changes to `pyproject.toml` dependencies.
