# Tasks: Web SQL Editor & AI Insights

- [x] 1. Add `parse_allowed_dbs`, `build_server_llm_provider_factory`, `GET /api/v1/sql/databases`, and `POST /api/v1/sql` in `src/aae/api/`.
- [x] 2. Add `tests/unit/test_api_sql_insights.py` covering allowlist isolation, alias hiding, SQL mutation blocking, server-env Ollama config, and deterministic fallback.
- [x] 3. Add frontend `SqlEditorView.tsx` (with offline SQL syntax highlighting), `SummaryPanel.tsx`, API client calls, `AI Insights` toggles, and update `App.tsx` navigation.
- [x] 4. Update `frontend/src/App.test.tsx`, upgrade vulnerable dev dependencies (`vitest`), and verify `npm audit --omit=dev`.
- [x] 5. Run backend (`ruff check .`, `pytest -q`) and frontend (`typecheck`, `test`, `build`) checks.
- [x] 6. Archive OpenSpec change and update `README.md`.
