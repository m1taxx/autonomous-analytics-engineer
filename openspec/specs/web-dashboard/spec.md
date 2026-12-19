# web-dashboard Specification

## Purpose

TBD - created by archiving change web-dashboard. Update Purpose after archive.

## Requirements

### Requirement: Self-Contained React Web Dashboard
The repository SHALL provide a React + TypeScript + Vite + Tailwind CSS dashboard under `frontend/` that communicates with existing FastAPI endpoints, renders interactive Plotly.js charts locally without external CDNs, supports light and dark themes, provides responsive sidebar navigation, drag-and-drop CSV/XLSX upload, KPI cards, tables, loading/error states, and real JSON/Markdown report export without recalculating analytical metrics in the frontend.

#### Scenario: Dashboard views and offline assets
- **WHEN** the frontend is built via `npm run build`
- **THEN** all JS/CSS/icon/Plotly assets are bundled into `frontend/dist` with zero external CDN script tags, supporting Profile, Validate, A/B Test, and Retention views

### Requirement: FastAPI SPA Serving Without Breaking Existing APIs
FastAPI SHALL serve the built frontend static bundle from `/` when `frontend/dist` exists while preserving `/health`, `/docs`, `/openapi.json`, and all `/api/v1/*` routes and blocking path traversal outside the static directory.

#### Scenario: Root serves SPA and API remains intact
- **WHEN** `frontend/dist/index.html` is present
- **THEN** `GET /` returns HTML containing the dashboard root element, `GET /health` still returns JSON `{"status": "ok"}`, and requests attempting path traversal cannot read files outside `dist`

### Requirement: Multi-Stage Hardened Docker Image
The `Dockerfile` SHALL build the frontend in a Node stage and copy only `frontend/dist` into the `python:3.12-slim` runtime stage while retaining non-root user `aae`, `--no-cache-dir`, and the stdlib Python `HEALTHCHECK`.

#### Scenario: Single-container dashboard and API startup
- **WHEN** the Docker image is built and started with `docker compose up --build -d`
- **THEN** both the React dashboard (`/`) and FastAPI API (`/api/v1/*`, `/docs`, `/health`) are served from the single hardened container on `127.0.0.1:8000`

### Requirement: Frontend CI Verification
The CI workflow SHALL verify TypeScript type checking, frontend unit tests, and the Vite production build on pull requests and pushes to `main`.

#### Scenario: Frontend CI job passes
- **WHEN** the `frontend` job runs in GitHub Actions
- **THEN** `npm run typecheck`, `npm test`, and `npm run build` complete cleanly
