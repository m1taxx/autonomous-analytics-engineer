# web-sql-insights Specification

## Purpose

TBD - created by archiving change web-sql-insights. Update Purpose after archive.

## Requirements

### Requirement: Allowlist-Gated Read-Only SQL API
FastAPI SHALL expose `GET /api/v1/sql/databases` (returning only configured aliases without raw paths) and `POST /api/v1/sql` executing strictly read-only SQLite queries against server-configured `AAE_ALLOWED_DBS` entries, denying unknown aliases and mutating SQL statements.

#### Scenario: Unknown alias and mutation blocked
- **WHEN** a client requests `POST /api/v1/sql` with an unregistered `db_alias` or a `DROP TABLE` / `INSERT` / `DELETE` statement
- **THEN** the API returns HTTP `403` (for unknown alias) or HTTP `400` (for blocked SQL) and never modifies the database

#### Scenario: Valid read-only query returns structured JSON
- **WHEN** a client queries a registered alias with a valid `SELECT` statement
- **THEN** the API returns HTTP `200` with `columns`, `rows`, `row_count`, and `truncated` matching `query_result_to_dict`

### Requirement: Server-Controlled AI Insights With Deterministic Fallback
FastAPI SHALL configure `OllamaProvider` solely from server environment variables (`AAE_OLLAMA_URL`, `AAE_OLLAMA_MODEL`) and fall back to deterministic summaries when unconfigured or unreachable, without accepting provider URLs from client requests.

#### Scenario: Deterministic fallback without Ollama
- **WHEN** a client submits `summarize=true` and Ollama is not configured or unreachable
- **THEN** the API returns HTTP `200` with a `summary` object containing deterministic summary text and fallback metadata

### Requirement: Web Dashboard SQL Editor and AI Insights Panel
The React dashboard SHALL provide a `SQL Editor` navigation view with syntax highlighting, alias selection, and results table, plus an `AI Insights` toggle and summary panel on `Profile`, `A/B Experiment`, and `Retention` views.

#### Scenario: Navigation and offline rendering
- **WHEN** a user opens `SQL Editor` or enables `AI Insights`
- **THEN** all UI components render offline without external CDN resources and display clear states for empty allowlist, loading, errors, and fallback summaries
