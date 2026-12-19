# Proposal

## Why

Business and analytics exports frequently arrive as Excel (`.xlsx`) workbooks rather than plain CSV files. AAE already has a deterministic profiling contract (`DatasetProfile`), quality heuristics, JSON/Markdown CLI reporting, and a privacy-gated LLM Gateway. Adding `.xlsx` ingestion reuses the exact same `DatasetProfile` pipeline so analysts can profile Excel sheets directly without manual CSV conversion.

## What Changes

- Add `openpyxl>=3.1.5` to project dependencies (`openpyxl-3.1.5-py2.py3-none-any.whl` is a pure-Python universal wheel, requiring no compilation on Python 3.15.2 / Windows / macOS).
- Add `profile_excel(path: str | Path, *, sheet_name: str | int | None = 0) -> DatasetProfile` inside `src/aae/data/` (exported from `aae.data`), reusing the existing internal profiling and quality-issue logic.
- Handle Excel-specific edge cases cleanly:
  - Missing file (`FileNotFoundError`).
  - Missing or invalid `sheet_name` (`ValueError` listing available sheet names).
  - Empty sheets or header-only sheets returning a valid `DatasetProfile` with `empty_dataset` warning.
  - Formula cells read via cached values (`data_only=True` in `openpyxl`) without attempting to execute Excel formulas.
- Extend `aae profile` CLI to accept `.xlsx` paths and an optional `--sheet` flag.

**Out of scope for this change:** legacy `.xls` files, writing/exporting `.xlsx`, evaluating formulas via LibreOffice/Excel, merged-cell unmerging heuristics, and multi-sheet combined profiling in one call.

## Capabilities

### New Capabilities
None.

### Modified Capabilities
- `data-profiling`: Add `.xlsx` workbook profiling with `sheet_name` selection, empty-sheet handling, and cached formula-value behavior returning the existing `DatasetProfile` structure.

## Impact

- Updated dependency: `pyproject.toml` (`openpyxl>=3.1.5`).
- Updated code: `src/aae/data/profiler.py` (extract shared `_profile_dataframe` helper internally, add `_load_excel` and `profile_excel`), `src/aae/data/__init__.py`, and `src/aae/cli.py` (optional `--sheet` flag for `.xlsx`).
- New tests under `tests/unit/` covering sheet selection, missing sheet, empty sheet, cached formula values, and CLI `.xlsx` routing.
- No changes to `src/aae/data/models.py`, `src/aae/reporting/`, or `src/aae/llm/`.
