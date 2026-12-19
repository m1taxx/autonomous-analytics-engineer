## Context

AAE currently has:
- `src/aae/data/` — CSV/XLSX profiling returning frozen `@dataclass` models (`DatasetProfile`).
- `src/aae/sql/` — read-only SQLite/PostgreSQL engine returning frozen `QueryResult`.
- `src/aae/reporting/` — deterministic Markdown/JSON renderers.
- `src/aae/llm/` — privacy-gated gateway and local Ollama adapter.

The runtime is Python `3.15.2` on Windows (with planned macOS portability in January 2027). We deliberately avoid adding `scipy` because it is a heavy dependency unnecessary for standard chi-square, normal, and Mann-Whitney U calculations.

## Goals / Non-Goals

**Goals:**
- Provide deterministic, reproducible product analytics primitives inside `src/aae/analytics/`.
- Enforce strict immutability: all public outputs are frozen `@dataclass` instances using tuples (no mutable lists or dicts in public models, no `pd.DataFrame`, no DB-API objects).
- Support both `QueryResult` (from `aae.sql.models`) and local `.csv` / `.xlsx` files via a unified `AnalyticsTable`.
- Cover retention/cohorts (with empty-cohort safety), SRM checks, two-proportion z-tests, Mann-Whitney U tests with tie correction, IQR outlier flagging, and Holm/Bonferroni multiple-testing corrections.

**Non-Goals:**
- Do not add `scipy`, `statsmodels`, or Polars.
- Do not modify `src/aae/cli.py`, `src/aae/reporting/`, `src/aae/llm/`, or `src/aae/sql/` in this change.
- Do not implement LLM interpretation or prompt generation here (that belongs to a later orchestration/reporting change).

## Decisions

### 1. Module layout (`src/aae/analytics/`)
- `models.py` — frozen `@dataclass` contracts (`AnalyticsTable`, `RetentionWindow`, `CohortRetention`, `RetentionReport`, `GroupCount`, `SRMResult`, `ProportionTestResult`, `MannWhitneyResult`, `ABExperimentReport`).
- `inputs.py` — `table_from_query_result`, `table_from_mappings`, and `load_analytics_table` (`.csv` / `.xlsx` with `sheet_name` support; `pandas` stays strictly local to the loader function).
- `retention.py` — `compute_retention_from_flags` (for pre-computed binary retention columns like `retention_1`, `retention_7`) and `compute_cohort_retention` (for user/cohort/offset or date event tables).
- `ab.py` — `check_srm`, `two_proportion_z_test`, `mann_whitney_u_test`, `adjust_p_values`, and `evaluate_ab_experiment`.
- `__init__.py` — clean public re-exports.

### 2. Zero new dependencies (pure stdlib `math`)
- Normal two-sided p-value: `math.erfc(abs(z) / math.sqrt(2.0))`.
- Chi-square survival function for SRM:
  - For `df == 1` (standard 2-group A/B): `math.erfc(math.sqrt(chi2 / 2.0))`.
  - For `df >= 2`: regularized upper incomplete gamma function `Q(df / 2, chi2 / 2)` implemented via series/continued-fraction expansion in stdlib `math`.
- Mann-Whitney U test:
  - Assign average ranks to tied observations across the combined sample.
  - Compute tie correction term `sum(t^3 - t) / (N * (N - 1))` where `t` is the count of each tied value.
  - Compute `z = (U - n1 * n2 / 2) / sqrt(n1 * n2 * (N + 1 - tie_term) / 12)`.
  - Return two-sided `p = erfc(|z| / sqrt(2))`.
  - Handle degenerate cases (`n1 == 0`, `n2 == 0`, or zero variance when all values are identical) without raising exceptions.

### 3. Explicit status thresholds and flags
- SRM default thresholds: `srm_alpha = 0.001` (strict mismatch), `borderline_alpha = 0.01` (warning). Note how this matches Cookie Cats (`p ≈ 0.0086` -> `"borderline"`).
- Outlier detection on continuous metrics uses the standard IQR fence `[Q1 - 1.5 * IQR, Q3 + 1.5 * IQR]` (consistent with `aae.data.profiler`), storing `outlier_count` and `outlier_max` and attaching `"outliers_detected"` when `outlier_count > 0`.
- Borderline result flagging: when a raw or adjusted p-value lies in `[alpha, min(1.0, alpha * 2.0))` (e.g., `0.05 <= p < 0.10` for `alpha = 0.05`), attach `"borderline_result"`.

### 4. Multiple-testing correction
- `adjust_p_values(p_values, method="holm")`:
  - `"holm"`: sort ascending by p-value; for rank `i` (0-indexed) compute `(m - i) * p`, enforce cumulative maximum (monotonicity), clamp to `1.0`, map back to original order.
  - `"bonferroni"`: `min(1.0, p * m)`.
- `evaluate_ab_experiment` collects all valid p-values across `proportion_tests` and `continuous_tests` into one family and applies the selected correction method.

## Risks / Trade-offs

- **Normal approximation in Mann-Whitney U for tiny samples**: For very small samples (`n1, n2 < 10`), the normal approximation is less exact than exact permutation p-values. Document this clearly in docstrings; product analytics samples are normally large enough for asymptotic accuracy.
- **Memory footprint for large tables**: Converting a table into tuple-of-tuples is clean and safe for typical analytical slices (e.g., ~90k rows of Cookie Cats is small in memory). Streaming/chunking can be added later if needed.
- **Optional external file in tests**: The Cookie Cats test should use `pytest.mark.skipif` if `C:\my_projects\cookie-cats-ab-test\data\players.csv` is not present on another machine (e.g., after migrating to macOS or in CI).
