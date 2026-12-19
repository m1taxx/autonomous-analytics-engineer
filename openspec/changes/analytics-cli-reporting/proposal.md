## Why

With `analytics-metrics` implemented inside `src/aae/analytics/`, AAE can compute deterministic retention, cohort, and A/B experiment reports, but users still have to invoke Python functions manually. Adding `aae ab` and `aae retention` CLI subcommands with deterministic JSON and Markdown renderers closes the loop from calculation to reproducible artifact, verifies serialization of `None` values and edge-case flags (`srm_borderline`, `outliers_detected`, `borderline_result`), and prepares clean structured inputs for a future LLMGateway summary step.

## What Changes

- Add deterministic JSON and Markdown renderers for `RetentionReport` and `ABExperimentReport` in `src/aae/reporting/analytics_renderer.py` (re-exported from `src/aae/reporting/__init__.py`).
- Extend `src/aae/cli.py` with two new subcommands while keeping `aae profile` unchanged:
  - `aae ab` — evaluates an A/B experiment from a local `.csv` or `.xlsx` file (with optional `--sheet`), running SRM, two-proportion z-tests, Mann-Whitney U tests, and Holm/Bonferroni corrections.
  - `aae retention` — computes retention and optional cohort breakdowns from either binary flag columns (`--flag-cols`) or event/offset activity rows (`--user-col` + `--event-col` / `--offset-col` + `--windows`).
- Ensure `None` values remain explicit (`null` in JSON, `—` in Markdown), empty cohorts remain visible, and all flags (`srm_borderline`, `srm_mismatch`, `outliers_detected`, `borderline_result`, `insufficient_data`) are preserved verbatim.
- Add unit tests covering JSON/Markdown serialization, CLI argument handling, error exit codes, and an optional end-to-end check on Cookie Cats `players.csv`.

## Capabilities

### Modified Capabilities
- `cli-reporting`: Add deterministic JSON/Markdown renderers and `aae ab` / `aae retention` CLI subcommands on top of `aae.analytics`.

## Impact

- New file: `src/aae/reporting/analytics_renderer.py`
- Updated files: `src/aae/reporting/__init__.py`, `src/aae/cli.py`
- New tests: `tests/unit/test_analytics_cli.py`
- Zero new dependencies; no changes to `src/aae/analytics/`, `src/aae/sql/`, `src/aae/data/`, or `src/aae/llm/`.
