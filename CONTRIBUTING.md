# Contributing to AAE

AAE `v1.0.0` is in **maintenance mode** (bug fixes, security patches, and documentation improvements are welcome).

## Local Development Setup

### Python Backend (Windows / Linux / macOS)
```bash
python -m venv .venv
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
# Linux / macOS:      source .venv/bin/activate
pip install -e ".[api,orchestrator,viz,mcp,dev]"
```

### Frontend Dashboard (Node 22+)
```bash
cd frontend
npm ci
npm run dev -- --host
```

### Docker (AMD64 & ARM64 / Apple Silicon)
```bash
docker compose up --build -d
```
On **macOS ARM64 (Apple Silicon)**, Docker builds natively for `linux/arm64` using the multi-stage `Dockerfile`. Open `http://127.0.0.1:8000/` and `http://127.0.0.1:8000/docs` once healthy.

## Verification Checklist Before Opening a PR

```bash
ruff check .
pytest -q
cd frontend
npm run typecheck
npm test
npm run build
```

## OpenSpec Workflow

Every substantive change follows OpenSpec (`openspec/`):
1. Create a change under `openspec/changes/<id>/` and validate with `openspec validate <id> --strict`.
2. Commit spec, implementation + tests, archive (`openspec archive <id> --yes`), and docs separately.
3. Keep all analytics calculations deterministic and never delegate arithmetic to an LLM.
