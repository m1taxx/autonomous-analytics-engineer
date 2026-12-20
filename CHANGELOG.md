# Changelog

All notable changes to Autonomous Analytics Engineer (AAE) are documented in this file.

## [v0.3.0-beta] - 2026-12-20

### Added
- Graphite Liquid Glass dashboard with locally bundled optical-glass photo, light and dark themes, responsive navigation and offline optical refraction with a translucent fallback.
- Evidence-first A/B results: visible SRM warning, proportional comparison, allocation, significance table and collapsible configuration and interactive diagnostics.
- Pointer-responsive highlights and short transitions, with reduced-motion support.
- Frontend regression coverage and desktop/mobile demonstration screenshots in README.

### Changed
- Removed painted purple hover outlines; navigation hover and selection share the same corner radius and differ in lighting.
- Aligned Python/API version to `0.3.0b0` and frontend to `0.3.0-beta`; no analytics calculation or API contract changes apart from version metadata.
- Archived the UI redesign OpenSpec change.

### Known Limitations
- Optical refraction appearance varies by browser; mobile and reduced-motion visual QA used Chromium, while desktop Zen was reviewed by the maintainer.
- Existing local-deployment, SQL, MCP, LLM and Apple Silicon runtime limitations remain.

## [v0.2.0-beta] - 2026-12-20

### Added
- **Web Dashboard (`frontend/`, PR #10)**: Self-contained React + TypeScript + Vite + Tailwind CSS v4 interface using local `plotly.js-dist-min` and `lucide-react` (zero external CDN requests), light/dark themes, responsive sidebar navigation, drag-and-drop CSV/XLSX upload, KPI cards, interactive Plotly charts, loading/error states, and real JSON/Markdown export.
- **Allowlisted Read-Only SQL Editor & AI Insights (PR #11)**:
  - `GET /api/v1/sql/databases` and `POST /api/v1/sql` gated by `AAE_ALLOWED_DBS` (deny-by-default, opaque aliases, no raw filesystem path leaks, `max_rows` cap, SQLite `mode=ro` + `PRAGMA query_only = ON`).
  - SQLite authorization-layer denial for filesystem-path metadata while keeping schema introspection, HTTP `400` on invalid/mutating queries, HTTP `408` on timeout, `BLOB` → hex string, and non-finite floats → `null`.
  - Server-configured AI Insights (`AAE_OLLAMA_URL`, `AAE_OLLAMA_MODEL`) with deterministic `DisabledProvider` fallback (`SummaryPanel.tsx` and toggles across Profile, A/B Experiment, and Retention views).
  - Offline SQL syntax-highlighted editor (`SqlEditorView.tsx`), results table, and JSON/Markdown export.
- **Multi-stage Docker build**: Builds `frontend/dist` natively and serves both the dashboard and FastAPI from a single hardened non-root container.
- **Release E2E tests (PR #12)**: Autonomous offline E2E test verifying SQL allowlist isolation, deny-by-default behavior, AI Insights deterministic fallback, and mocked Ollama provider integration (`tests/e2e/test_full_pipeline_e2e.py`).

### Changed
- **Version sync**: Aligned Python package (`pyproject.toml`, `src/aae/__init__.py`, FastAPI `/health`) to `0.2.0b0` (PEP 440) and frontend (`frontend/package.json`) to `0.2.0-beta` (SemVer).
- **CI/CD**: Added workflow-level `concurrency` cancellation, switched `docker-arm64` from QEMU emulation to native `ubuntu-24.04-arm`, and enabled scoped Buildx GitHub Actions cache (`type=gha`) for both AMD64 and ARM64 Docker builds.
- **Frontend dependencies**: Upgraded `vitest` (`5.1.2`) and `@testing-library/jest-dom` to resolve all `npm audit` advisories (`0 vulnerabilities`).

### Known Limitations
- Designed for local/self-hosted use: `AAE_ALLOWED_DBS` is not a substitute for authentication on public deployments.
- `SQLite` / SQL validator is lexical defense-in-depth alongside read-only transactions and least-privilege DB roles.
- LLM sanitizer uses conservative regex masking and does not guarantee removal of arbitrary non-email/phone PII.
- MCP server does not yet enforce a global serialized response-size cap.
- Native `ubuntu-24.04-arm` Docker build is verified in CI; manual runtime testing on Apple Silicon hardware is still pending.

## [v0.1.0-beta] - 2026-12-19

### Added
- Deterministic CSV/XLSX data profiling (`aae/data/`), schema validation (`aae/validation/`), retention/cohort and A/B statistical evaluation (`aae/analytics/`).
- Defense-in-depth read-only SQL validator and SQLite/PostgreSQL execution engine (`aae/sql/`).
- Privacy-gated LLM gateway (`aae/llm/`) with local Ollama support and deterministic fallback.
- JSON/Markdown renderers and `aae` CLI (`aae/reporting/`, `aae/cli.py`).
- FastAPI REST layer (`aae/api/`), LangGraph orchestrator (`aae/orchestrator/`), offline-first Plotly chart builders (`aae/viz/`), and scoped `stdio` MCP server (`aae/mcp/`).
- Hardened Docker packaging (`Dockerfile`, `docker-compose.yml`), GitHub Actions CI, and autonomous cross-interface E2E test suite (`tests/e2e/test_full_pipeline_e2e.py`).
