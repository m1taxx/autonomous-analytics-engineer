# Tasks

## 1. Reporting Layer
- [x] Create `src/aae/reporting/renderer.py` with `profile_to_dict()`, `render_json()`, and `render_markdown()`.
- [x] Create `src/aae/reporting/__init__.py` re-exporting public functions.

## 2. CLI Entry Point
- [x] Create `src/aae/cli.py` with `build_parser()` and `main(argv=None) -> int` supporting `aae profile <path.csv> --format md|json [--out <path>]`.
- [x] Register `aae = "aae.cli:main"` under `[project.scripts]` in `pyproject.toml` and refresh editable install (`pip install -e ".[dev]" --no-deps --no-build-isolation` if needed).

## 3. Tests and Verification
- [x] Create `tests/unit/test_reporting.py` verifying:
  - Byte-identical repeated JSON and Markdown rendering.
  - JSON contains valid standard types with `numeric_stats` or `null`.
  - Markdown includes dataset summary, all columns table, quality issues (including `possible_id_column` and `outliers_detected`), and clean message when `issues` is empty.
- [x] Create `tests/unit/test_cli.py` verifying:
  - `aae profile <csv> --format json` writes valid JSON to stdout with exit code `0`.
  - `aae profile <csv> --format md --out <nested/report.md>` creates parent dirs and writes UTF-8 Markdown with exit code `0`.
  - Missing file returns non-zero exit code with error on `stderr`.
  - Invalid UTF-8 file returns non-zero exit code with encoding error on `stderr`.
- [x] Run `.venv\Scripts\ruff.exe check .` and `.venv\Scripts\pytest.exe`.
- [x] Run a smoke command on `C:\my_projects\cookie-cats-ab-test\data\players.csv` (to stdout or temp file, not committed).
