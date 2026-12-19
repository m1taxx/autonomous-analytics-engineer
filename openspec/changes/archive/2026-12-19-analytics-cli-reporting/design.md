## Context

`aae.reporting` currently renders `DatasetProfile` to JSON and Markdown, and `aae.cli` exposes only `aae profile`. `aae.analytics` already returns strictly frozen `@dataclass` models (`RetentionReport`, `ABExperimentReport`).

## Goals / Non-Goals

**Goals:**
- Keep `src/aae/analytics/` untouched — rendering and CLI parsing stay strictly in `aae.reporting` and `aae.cli`.
- Reuse the same deterministic formatting conventions as `renderer.py` (`json.dumps(..., indent=2, ensure_ascii=False) + "\n"`, `—` for `None`, `_escape_md_cell` for Markdown table cells, UTF-8 output).
- Support both stdout and `--out` file output (creating parent directories as needed).
- Parse comma-separated CLI lists cleanly (`--prop-metrics`, `--cont-metrics`, `--expected-ratio`, `--flag-cols`, `--windows`, `--expected-cohorts`).

**Non-Goals:**
- Do not add `--summarize` / LLM calls to `aae ab` or `aae retention` in this change (that can follow as a separate change once serialized reports are verified).
- Do not add SQL execution flags (`--sql` / `--db`) to `aae ab` or `aae retention` yet; keep this change focused on local CSV/XLSX CLI reporting.

## Decisions

### 1. Separate renderer module (`src/aae/reporting/analytics_renderer.py`)
Putting `retention_to_dict`, `render_retention_json`, `render_retention_markdown`, `ab_report_to_dict`, `render_ab_json`, and `render_ab_markdown` into `analytics_renderer.py` keeps `renderer.py` focused on `DatasetProfile` and avoids inflating one file. Re-export all six functions from `src/aae/reporting/__init__.py`.

### 2. Shared helper for CLI output writing
Extract a tiny `_write_output(output: str, out_path: str | None) -> None` helper inside `src/aae/cli.py` used by `profile`, `ab`, and `retention` to avoid duplication.

### 3. Explicit flag modes in `aae retention`
Use `argparse` options where:
- `--flag-cols` triggers `compute_retention_from_flags` (accepting either `col` or `label=col` syntax, e.g. `D1=retention_1,D7=retention_7`).
- `--user-col` + `--cohort-col` + exactly one of `--event-col` / `--offset-col` triggers `compute_cohort_retention`.
- Missing or conflicting mode options return exit code `1` with a clear `Error:` message on stderr.

### 4. Explicit numerical formatting in Markdown
- Probabilities/rates: percentage with 2 decimals (e.g. `44.82%`), `—` when `None`.
- P-values: 4 decimals when `>= 0.0001`, scientific notation (`{val:.2e}`) when `< 0.0001`, `—` when `None`.
- Statistics (`z_stat`, `chi_square`, `u_stat`, medians, means): `:.4g`, `—` when `None`.

## Risks / Trade-offs
- **Floating-point readability vs precision**: JSON outputs raw Python floats (full precision) for machine consumption and Git diffs; Markdown formats values for human readability.
- **Optional external file in tests**: End-to-end Cookie Cats CLI test uses `pytest.mark.skipif` if `players.csv` is absent.
