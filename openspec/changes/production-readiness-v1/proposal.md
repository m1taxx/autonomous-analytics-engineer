# Change: Production Readiness & v1.0.0 Release

## Why
AAE has completed its planned functional roadmap through Autonomous Analytics (PR #22) and Workspace & Reporting (PR #23). This final PR prepares `v1.0.0` for production-grade local/self-hosted use and portfolio presentation without adding unnecessary scope.

## What Changes
- **Version alignment to `1.0.0`**: `pyproject.toml`, `src/aae/__init__.py`, `frontend/package.json`, `frontend/package-lock.json`, and health version assertions in tests.
- **Security & Analytics Audit Suite (`tests/unit/test_v1_readiness.py`)**:
  - Determinism check for `run_autonomous_eda`.
  - Empty-dataset and missing-value edge-case checks.
  - SQL validator mutation/DDL/dangerous-function rejection audit.
  - LLM sanitizer redaction checks (email, phone, filesystem paths).
  - Statistical reference verification for two-proportion z-test and SRM chi-square.
- **Portfolio & Engineering Docs**:
  - `ARCHITECTURE.md`
  - `SECURITY.md`
  - `CONTRIBUTING.md`
  - `DEMO.md`
  - Updated `CHANGELOG.md` (`v1.0.0`) and `README.md` (including macOS ARM64 Docker launch instructions).

## Non-Goals
- No new major product features or architectural rewrites.
