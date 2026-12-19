## 1. Packaging & CI
- [ ] 1.1 Add optional `viz` extra to `pyproject.toml` (`plotly>=6.0`)
- [ ] 1.2 Update `.github/workflows/ci.yml` to install `.[api,orchestrator,viz,dev]`

## 2. Visualization Package & API Integration
- [ ] 2.1 Create `src/aae/viz/charts.py` with the 4 chart builders, strict JSON normalization, and offline-first `render_figure_html`
- [ ] 2.2 Create `src/aae/viz/__init__.py` exporting public functions
- [ ] 2.3 Add optional `include_charts: bool = Form(default=False)` to `/api/v1/profile`, `/api/v1/ab`, and `/api/v1/retention` in `src/aae/api/app.py` (HTTP `501` if `plotly` is unavailable)

## 3. Verification
- [ ] 3.1 Add `tests/unit/test_viz.py` covering all 4 charts, strict JSON (`allow_nan=False`), `None` preservation, offline HTML export, XSS safety, and FastAPI `include_charts`
- [ ] 3.2 Run `ruff check .` and `pytest -q` and confirm all checks pass
