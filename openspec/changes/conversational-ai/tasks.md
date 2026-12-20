## 1. Specification
- [x] 1.1 Add `conversational-ai` OpenSpec change and validate with `--strict`.

## 2. Backend Chat Engine & API
- [ ] 2.1 Add `src/aae/chat/service.py` and `src/aae/chat/__init__.py` (multi-turn router, deterministic tool execution, optional charts, privacy-gated LLM synthesis, SSE generator).
- [ ] 2.2 Add `POST /api/v1/chat` and `POST /api/v1/chat/stream` to `src/aae/api/app.py`.
- [ ] 2.3 Add `tests/unit/test_chat.py` covering routing, follow-up context, fallback answers, PII redaction, and SSE streaming.

## 3. Frontend UI
- [ ] 3.1 Add chat types in `frontend/src/types/api.ts` and `streamChat` helper in `frontend/src/api/client.ts`.
- [ ] 3.2 Add `frontend/src/views/AiAnalystView.tsx`, wire lazy-loaded **AI Analyst** tab in `frontend/src/App.tsx`, and add `frontend/src/views/AiAnalystView.test.tsx`.

## 4. Verification, Archive & Docs
- [ ] 4.1 Verify `ruff check .`, `pytest -q`, `npm.cmd run typecheck`, `npm.cmd test`, and `npm.cmd run build`.
- [ ] 4.2 Archive `conversational-ai` OpenSpec change and update `README.md`.
