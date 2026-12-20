# playwright-e2e Specification

## Purpose

TBD - created by archiving change playwright-e2e. Update Purpose after archive.

## Requirements

### Requirement: Production Bundle Browser Navigation and Theme Persistence
The Playwright E2E suite SHALL verify navigation across all primary views, API health indicator rendering, dark/light theme toggling persisted via `localStorage`, and mobile drawer navigation against the built `vite preview` bundle.

#### Scenario: Desktop navigation, theme reload, and mobile drawer
- **WHEN** a user opens the dashboard in Chromium, switches through all five tabs, toggles the theme, reloads the page, and resizes to a mobile viewport (`390x844`)
- **THEN** each view renders its heading, the chosen theme persists across reload, and the mobile navigation drawer opens and switches views.

### Requirement: Core Analytics and SQL Editor Browser Flows
The Playwright E2E suite SHALL verify CSV upload and report rendering for Dataset Profile (with `AI Insights` deterministic fallback) and A/B Experiment, plus SQL Editor deny-by-default empty state, allowlisted query execution, and error feedback.

#### Scenario: Upload, analyze, and execute read-only SQL
- **WHEN** synthetic API responses are served via `page.route`
- **THEN** Profile and A/B views display returned metrics and fallback badges, and SQL Editor renders both empty allowlist guidance and query result/error states.

### Requirement: CI Execution and Artifact Hygiene
The GitHub Actions `frontend` job SHALL run Playwright E2E tests against the production build without leaking report artifacts into git.

#### Scenario: Automated CI verification
- **WHEN** CI runs the `frontend` job
- **THEN** Playwright installs Chromium, runs `npm run test:e2e`, and passes after the production build and startup bundle budget check.
