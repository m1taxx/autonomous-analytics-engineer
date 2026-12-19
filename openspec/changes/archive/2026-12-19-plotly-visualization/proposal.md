# Proposal: Plotly Visualization (`plotly-visualization`)

## Why
AAE produces deterministic JSON and Markdown reports for profiling, A/B experiments, and retention. Adding an optional, zero-recalculation Plotly visualization layer gives analysts interactive charts (as strict JSON dicts and self-contained offline HTML) both directly from Python and via FastAPI `include_charts=true`.

## What Changes
- Add optional `[project.optional-dependencies].viz` in `pyproject.toml` (`plotly>=6.0`).
- Add `src/aae/viz/` (`charts.py`, `__init__.py`):
  - `build_missingness_chart(profile)`
  - `build_ab_srm_chart(ab_report)`
  - `build_ab_proportion_chart(ab_report)`
  - `build_retention_chart(retention_report)`
  - `render_figure_html(figure_dict, *, include_plotlyjs=True)` (offline-first, no CDN by default, safely serialized via `plotly.io.to_html` without raw HTML/JS string interpolation).
  - Recursive strict-JSON normalization converting non-finite floats (`NaN`/`Inf`) to `None` and preserving missing values as `None` (never `0`).
- Extend FastAPI endpoints (`/api/v1/profile`, `/api/v1/ab`, `/api/v1/retention`) with optional `include_charts: bool = Form(default=False)` returning HTTP `501` when `plotly` is not installed.
- Update `.github/workflows/ci.yml` to install `.[api,orchestrator,viz,dev]`.
- Add `tests/unit/test_viz.py` covering all 4 charts, strict JSON (`allow_nan=False`), `None` preservation, offline HTML export, HTML safety, and FastAPI `include_charts`.
- Out of scope: Dash, Streamlit, separate frontend, PNG/PDF export.
