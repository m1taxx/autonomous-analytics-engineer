# Tasks: Web Dashboard

- [x] 1. Scaffold `frontend/` with Vite, React, TypeScript, Tailwind CSS, `plotly.js-dist-min`, `lucide-react`, and Vitest.
- [x] 2. Build modular UI (sidebar layout, light/dark theme toggle, Drag & Drop uploader, KPI cards, reusable `<PlotlyChart />`, Profile, Validate, A/B Test, Retention views, JSON/Markdown export).
- [x] 3. Add frontend unit tests (`frontend/src/**/*.test.tsx`) and verify `typecheck`, `test`, and `build`.
- [x] 4. Add safe SPA static serving to `src/aae/api/app.py` and backend unit tests in `tests/unit/test_api_static.py`.
- [x] 5. Update `Dockerfile` (multi-stage), `.dockerignore`, and `.github/workflows/ci.yml` (`frontend` job + root HTML check in `docker` smoke test).
- [x] 6. Run `ruff check .`, `pytest -q`, archive OpenSpec change, and update `README.md`.
