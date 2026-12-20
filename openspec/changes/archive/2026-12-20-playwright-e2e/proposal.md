# Proposal: Playwright Browser E2E Tests

## Why
Vitest and jsdom validate React components in isolation, but real browser behavior — theme persistence, responsive drawer navigation, deferred Plotly chunk loading, file upload flows, and SQL Editor interaction — needs automated browser end-to-end coverage in CI.

## What Changes
- Add `@playwright/test` and `frontend/playwright.config.ts` targeting the production `vite preview` bundle.
- Add `frontend/e2e/dashboard.spec.ts` covering navigation, theme toggle + `localStorage` persistence, mobile drawer navigation, CSV upload + `AI Insights` deterministic fallback, A/B Experiment evaluation, SQL Editor allowlist/query/error states, and graceful handling of blocked chart chunks.
- Add `npm run test:e2e`, ignore Playwright artifacts in `.gitignore`, and run Playwright Chromium E2E tests in the GitHub Actions `frontend` CI job.
