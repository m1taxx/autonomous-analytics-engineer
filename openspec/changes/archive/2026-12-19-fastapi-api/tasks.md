## 1. Packaging & CI
- [x] 1.1 Add optional `api` extra to `pyproject.toml` (`fastapi`, `uvicorn`, `python-multipart`, `httpx`)
- [x] 1.2 Update `.github/workflows/ci.yml` to install `.[api,dev]`

## 2. FastAPI Layer
- [x] 2.1 Create `src/aae/api/helpers.py` for bounded temp uploads, list parsing, and optional local LLM summary handling
- [x] 2.2 Create `src/aae/api/app.py` with `create_app` and endpoints `/health`, `/api/v1/profile`, `/api/v1/validate`, `/api/v1/ab`, `/api/v1/retention`
- [x] 2.3 Create `src/aae/api/__init__.py` exporting `create_app` and `app`

## 3. Verification
- [x] 3.1 Add `tests/unit/test_api.py` covering health, profile, validate (valid/invalid), ab, retention, upload limits, bad extension, malformed schema JSON, and summary fallback
- [x] 3.2 Run `ruff check .` and `pytest -q` and confirm all checks pass
