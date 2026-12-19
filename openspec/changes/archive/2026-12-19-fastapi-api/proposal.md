# Proposal: FastAPI REST API (`fastapi-api`)

## Why
AAE already has a tested, hardened deterministic analytics core (`data`, `validation`, `sql`, `analytics`, `reporting`, `llm`) accessible through Python and CLI (`aae`). Exposing the file-based analysis workflows through a thin FastAPI layer enables web/UI integrations, external automation, and portfolio demonstrations without rewriting core modules.

## What Changes
- Add optional `[project.optional-dependencies].api` in `pyproject.toml` (`fastapi>=0.115`, `uvicorn>=0.30`, `python-multipart>=0.0.12`, `httpx>=0.27`).
- Add `src/aae/api/` as a thin HTTP adapter over existing modules:
  - `GET /health`
  - `POST /api/v1/profile`
  - `POST /api/v1/validate`
  - `POST /api/v1/ab`
  - `POST /api/v1/retention`
- Enforce a strict upload size limit (`MAX_UPLOAD_BYTES = 25 * 1024 * 1024` by default, configurable via `create_app(max_upload_bytes=...)`), allowed file extensions (`.csv`, `.xlsx`), temporary file cleanup, and consistent JSON error mapping (`400`, `413`, `422`, `500`).
- Do **not** expose arbitrary filesystem database paths via `/api/v1/sql` in v1 (deferred to a future allowlist-based SQL endpoint change).
- Update `.github/workflows/ci.yml` to install `.[api,dev]` so CI validates both core and API tests on Ubuntu/3.12 and Windows/3.15.
- Add `tests/unit/test_api.py` covering all endpoints, validation/error cases, upload limits, and optional LLM summary fallback.
