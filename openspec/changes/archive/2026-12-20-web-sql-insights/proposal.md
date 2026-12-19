# Proposal: Web SQL Editor & AI Insights (`feat/web-sql-insights`)

## Why
PR #10 delivered the React Web Dashboard (`Profile`, `Validate`, `A/B Test`, `Retention`) with light/dark themes and local Plotly charts. To complete `v0.2.0-beta`, analysts need a controlled **read-only SQL Editor** and an **AI Insights** toggle powered by server-configured local Ollama with deterministic fallback — without exposing arbitrary local file paths or LLM URLs to the browser.

## What Changes
- **Backend — Allowlist-gated SQL API (`src/aae/api/app.py`, `src/aae/api/helpers.py`)**:
  - Add `GET /api/v1/sql/databases` listing server-configured database aliases (never exposing raw filesystem paths).
  - Add `POST /api/v1/sql` accepting `{ db_alias, query, max_rows }` and executing strictly read-only SQLite queries via `SQLiteReadOnlyEngine` against databases configured in `AAE_ALLOWED_DBS` (comma-separated `alias=path` entries). Deny-by-default when empty (`403`/`404`).
- **Backend — Server-configured LLM Insights**:
  - Resolve `llm_provider_factory` from server environment variables (`AAE_OLLAMA_URL`, `AAE_OLLAMA_MODEL`) when present; never accept `ollama_url` from request bodies (prevents SSRF).
  - Fall back to `DisabledProvider` and deterministic summaries whenever Ollama is unconfigured or unreachable.
- **Frontend (`frontend/src/`)**:
  - Add **SQL Editor** view (`SqlEditorView.tsx`) with lightweight offline SQL keyword/string/comment syntax highlighting overlay, alias selector, row-limit selector, results table, error banner, and JSON export.
  - Add **AI Insights** toggle + `SummaryPanel.tsx` on `Profile`, `A/B Experiment`, and `Retention` views showing the sanitized summary text, provider status, and deterministic fallback badge.
  - Upgrade vulnerable frontend dev dependencies (`vitest`) and verify `npm audit`.
- **Tests**:
  - Backend unit/regression tests in `tests/unit/test_api_sql_insights.py` (allowlist enforcement, alias hiding, read-only SQL blocking, server-env Ollama provider factory, deterministic fallback).
  - Frontend unit tests in `frontend/src/App.test.tsx` (SQL Editor tab, AI Insights panel rendering).

## Out of Scope
- Accepting arbitrary filesystem DB paths or external LLM provider URLs from browser requests.
- Write SQL (`INSERT`/`UPDATE`/`DELETE`/`DROP`).
- Separate user auth or metadata database.
