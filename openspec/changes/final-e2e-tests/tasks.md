# Tasks: Final E2E Tests

- [ ] 1. Create `tests/e2e/test_full_pipeline_e2e.py` with synthetic ground-truth CSV and SQLite fixtures.
- [ ] 2. Implement E2E tests for CLI + SQLite, LangGraph orchestrator + schema gate, FastAPI + Plotly (strict JSON + offline HTML), cross-interface consistency, and determinism.
- [ ] 3. Implement real MCP `stdio` subprocess integration test verifying all 5 tools, payload contents, path containment, and SQL mutation blocking.
- [ ] 4. Run `ruff check .` and `pytest -q` (confirming `0 skipped` in `tests/e2e`), then archive OpenSpec change and update `README.md` with `v0.1.0-beta` readiness notes and known limitations.
