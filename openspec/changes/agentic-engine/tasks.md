## 1. Specification
- [x] 1.1 Add `agentic-engine` OpenSpec change and validate with `--strict`.

## 2. Backend Agentic Engine & API
- [ ] 2.1 Add `src/aae/agent/` (`models.py`, `tools.py`, `evidence.py`, `validator.py`, `graph.py`, `__init__.py`).
- [ ] 2.2 Add `POST /api/v1/agent` and SSE `POST /api/v1/agent/stream` in `src/aae/api/app.py`.
- [ ] 2.3 Add `tests/unit/test_agent.py` covering limits, Pydantic parameter validation, Evidence References, Result Validator, retries/fallback, and API SSE streaming.

## 3. Frontend UI
- [ ] 3.1 Add agent types in `frontend/src/types/api.ts` and `streamAgent` SSE client in `frontend/src/api/client.ts`.
- [ ] 3.2 Update `AiAnalystView.tsx` and `AiAnalystView.test.tsx` to stream from `/api/v1/agent/stream` and display plan/validation statuses and Evidence pills.

## 4. Verification, Archive & Docs
- [ ] 4.1 Verify `ruff check .`, `pytest -q`, `npm.cmd run typecheck`, `npm.cmd test`, and `npm.cmd run build`.
- [ ] 4.2 Archive `agentic-engine` OpenSpec change and update `README.md`, `CHANGELOG.md`, and `ARCHITECTURE.md`.
