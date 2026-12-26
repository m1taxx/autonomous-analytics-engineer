# Tasks: Multi-Provider AI Gateway

- [x] Inspect existing `src/aae/llm/`, `src/aae/agent/`, `src/aae/api/`, and `frontend/src/`
- [x] Extend `src/aae/llm/` (`models.py`, `security.py`, `config.py`, `adapters.py`, `registry.py`, `ollama.py`, `gateway.py`, `__init__.py`)
- [x] Update `src/aae/agent/` (`planner.py`, `research.py`, `text_to_sql.py`, `live_research.py`, `synthesis.py`) to use unified external consent policy + sanitization
- [x] Add FastAPI LLM Gateway endpoints and SettingsStore wiring in `src/aae/api/`
- [x] Add AI Settings view and Analytics Workspace provider/model switcher in `frontend/src/`
- [x] Add comprehensive unit, integration, and frontend tests using mock HTTP APIs
- [x] Update `CHANGELOG.md` and `EVALUATION.md` (separating mock vs real runs)
- [x] Run `ruff`, full `pytest`, frontend typecheck/tests/build, and `openspec validate --strict`
- [x] Archive OpenSpec change `multi-provider-gateway`
