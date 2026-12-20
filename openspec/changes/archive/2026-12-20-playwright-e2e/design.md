# Design: Playwright Browser E2E Tests

## Scope & Constraints
- Test the real built production bundle (`frontend/dist`) served by `vite preview` on `127.0.0.1:4173`.
- Keep tests deterministic, fast, and independent of external networks, Ollama, or live user databases by intercepting `/health` and `/api/v1/*` via `page.route`.
- Do not change UI design, analytics calculations, backend API contracts, or the startup JavaScript bundle budget.

## Key Scenarios
1. Desktop navigation across all 5 views, `/health` status pill, dark/light theme toggle persisted across reload, and mobile drawer menu at `390x844`.
2. Dataset Profile CSV upload, analysis trigger, KPI display, `AI Insights` deterministic fallback badge, and lazy Plotly chunk rendering.
3. A/B Experiment CSV upload, evaluation trigger, SRM status, and proportion metrics display.
4. SQL Editor deny-by-default empty state, allowlisted read-only query execution, and HTTP `400` error feedback.
5. Resilience when backend endpoints return errors or a lazy Plotly chunk is aborted.
