# Proposal

## Why

AAE can now profile CSV datasets and detect deterministic data quality issues, including identifier-like columns and IQR outliers, via `aae.data.profile_csv()`. However, users still have to run inline Python snippets to invoke it and inspect results. Adding a thin CLI and deterministic JSON/Markdown report renderers closes the end-to-end loop (`CSV → DatasetProfile → report.md / profile.json`) with zero new dependencies and verifies JSON serializability of the dataclass contract before introducing LLM integrations.

## What Changes

- Add deterministic report rendering for `DatasetProfile` in two formats:
  - **JSON** (`profile.json` / stdout) via explicit dictionary/JSON serialization.
  - **Markdown** (`report.md` / stdout) with dataset summary, column metrics table, numeric statistics, and quality issues (highlighting suspicious/ID-like columns).
- Add a thin CLI entry point registered in `pyproject.toml`:
  - `aae profile <path.csv> --format md|json [--out <path>]`
- Return explicit non-zero exit codes with clear `stderr` messages for missing files, encoding errors, or invalid output paths.
- Add unit tests covering JSON/Markdown rendering determinism, CLI stdout/file output, and error exit codes.

**Out of scope for this change:** LLM-generated narrative summaries, HTML/PDF exports, Plotly charts, interactive TUI, Excel/database inputs, and external CLI libraries (uses stdlib `argparse`).

## Capabilities

### New Capabilities
- `cli-reporting`: Command-line profiling interface and deterministic JSON/Markdown report generation over `DatasetProfile` results.

### Modified Capabilities
None.

## Impact

- New module `src/aae/reporting/` (`renderer.py`, `__init__.py`) — no Pandas imports.
- New module `src/aae/cli.py` — thin `argparse` wrapper with no profiling logic.
- Updated `pyproject.toml` to register `[project.scripts] aae = "aae.cli:main"`.
- New unit tests under `tests/unit/`.
- No changes to `src/aae/data/models.py` or `src/aae/data/profiler.py`.
- No new third-party dependencies.
