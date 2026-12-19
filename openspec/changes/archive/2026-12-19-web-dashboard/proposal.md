# Proposal: Web Dashboard (`feat/web-dashboard`)

## Why
AAE `v0.1.0-beta` provides a complete deterministic analytics engine, CLI, FastAPI REST API, LangGraph orchestrator, Plotly visualization layer, MCP server, and hardened Docker packaging — yet end users currently only have Swagger UI (`/docs`) in the browser. A clean, offline-capable web dashboard turns AAE into a real analytics application without rewriting the analytical core.

## What Changes
- Add a **React + TypeScript + Vite + Tailwind CSS** SPA under `frontend/` using **Plotly.js** (`plotly.js-dist-min`) for interactive charts and **Lucide React** for crisp iconography.
- Implement:
  - Minimalist AAE visual design with **light and dark themes** (persisted in `localStorage`).
  - Responsive **sidebar navigation** (`Overview`, `Profile`, `Validate`, `A/B Test`, `Retention`).
  - **Drag & Drop** CSV/XLSX upload zone with optional Excel sheet name.
  - **KPI cards**, sortable/clean data tables, interactive **Plotly charts** themed for light/dark modes, loading/empty/error states, and real **JSON/Markdown report export** (downloaded client-side from API responses).
  - Zero frontend metric recalculation: every number comes directly from FastAPI (`include_charts=true`).
  - Zero external CDN dependencies: all assets, styles, and Plotly.js bundle locally.
- Serve the built SPA (`frontend/dist`) from FastAPI (`/` and SPA fallback, preserving `/api/v1/*`, `/health`, and `/docs`).
- Update `Dockerfile` to a **multi-stage build** (`node:22-alpine` → `python:3.12-slim`) keeping non-root `aae`, no pip cache, and Python stdlib `HEALTHCHECK`.
- Add **Vitest + React Testing Library** frontend unit tests, TypeScript check (`tsc --noEmit`), and Vite build to `.github/workflows/ci.yml`.
- Update `README.md` with frontend development, build, and Docker instructions.

## Out of Scope
- SQL editor and `/api/v1/sql` endpoint (planned for PR #11).
- AI Insights panel with server-configured LLM / Ollama (planned for PR #11).
- Separate database or user authentication for the frontend.
