# Design: Web Dashboard

## Architecture
- **Frontend (`frontend/`)**:
  - `vite` + `react` + `typescript` + `@tailwindcss/vite` + `tailwindcss` (v4).
  - `plotly.js-dist-min` wrapped in a small typed `<PlotlyChart />` component (auto-resizes via `ResizeObserver` and applies AAE light/dark layout theme tokens).
  - `lucide-react` icons.
  - Clean API client (`src/api/client.ts`) calling existing endpoints:
    - `GET /health`
    - `POST /api/v1/profile` (`include_charts=true`)
    - `POST /api/v1/validate`
    - `POST /api/v1/ab` (`include_charts=true`)
    - `POST /api/v1/retention` (`include_charts=true`)
  - Local report export helper (`src/utils/export.ts`) exporting the actual API JSON response or a clean Markdown summary derived strictly from returned fields (no recalculated statistics).
  - Strict separation: zero metric computation in TypeScript.
- **Backend static serving (`src/aae/api/app.py`)**:
  - Optional `frontend_dist_dir: Path | None = None` parameter in `create_app`, defaulting to `<repo>/frontend/dist` (or `/app/frontend/dist` inside Docker via `AAE_FRONTEND_DIST` env var).
  - When the built directory exists, mount `/assets` and serve `index.html` at `/` (and non-API fallback paths) while keeping `/api/v1/*`, `/health`, `/docs`, `/redoc`, and `/openapi.json` completely intact.
  - Guard SPA fallback against path traversal (`Path.resolve()` containment inside `dist_dir`).
- **Docker multi-stage (`Dockerfile`)**:
  - Stage 1 (`node:22-alpine`): `npm ci && npm run build` inside `/frontend`.
  - Stage 2 (`python:3.12-slim`): install `.[api,orchestrator,viz,mcp]` with `--no-cache-dir`, copy `frontend/dist` to `/app/frontend/dist`, run as non-root `aae`, stdlib Python `HEALTHCHECK`.
- **CI (`.github/workflows/ci.yml`)**:
  - Add a `frontend` job on `ubuntu-latest` (`actions/setup-node@v4`, Node `22`): `npm ci`, `npm run typecheck`, `npm test`, `npm run build`.
  - Existing `checks`, `docker` (AMD64 smoke test), and `docker-arm64` jobs continue to run; `docker` smoke test additionally confirms `GET /` serves the dashboard HTML.
- **Local tests**:
  - Vitest + `@testing-library/react` + `jsdom` verifying theme toggle, navigation, file upload state, and export formatting helpers.
  - Backend unit test in `tests/unit/test_api_static.py` verifying SPA serving, `/health` and `/api/v1/*` preservation, and traversal protection.
