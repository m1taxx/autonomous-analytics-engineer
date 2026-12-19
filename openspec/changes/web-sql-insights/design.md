# Design: Web SQL Editor & AI Insights

## SQL Allowlist (`AAE_ALLOWED_DBS`)
- Server parses `AAE_ALLOWED_DBS` as comma-separated `alias=/path/to/db.sqlite` entries (or an explicit `allowed_dbs: Mapping[str, str | Path]` passed to `create_app` for testing).
- Only existing regular files with `.db`, `.sqlite`, or `.sqlite3` extensions are registered; paths are canonicalized via `Path.resolve()`.
- `GET /api/v1/sql/databases` returns `{ "databases": [{ "alias": "..." }] }` — raw filesystem paths are **never** leaked to clients.
- `POST /api/v1/sql` accepts JSON `{ "db_alias": str, "query": str, "max_rows": int = 100 }`:
  - Rejects unknown aliases with HTTP `403`.
  - Caps `max_rows` to `1..500`.
  - Runs `SQLiteReadOnlyEngine(path).execute(query, max_rows=max_rows)` (enforcing lexical validation + SQLite `mode=ro` + `PRAGMA query_only = ON`).
  - Maps validation/mutation errors to HTTP `400`.

## Server-Controlled AI Insights (No SSRF)
- Helper `build_server_llm_provider_factory()` checks `os.environ.get("AAE_OLLAMA_URL")`:
  - When set (and optionally `AAE_OLLAMA_MODEL`), returns a factory creating `OllamaProvider(base_url=url, model=model)`.
  - When unset, returns `DisabledProvider`.
- Request forms (`summarize=true`) never accept `ollama_url` or provider names from the browser.
- `LLMGateway` handles sanitization, privacy framing, and automatic fallback to deterministic summary text when Ollama is disabled, unreachable, or times out.

## Frontend SQL Editor & AI Insights
- `SqlEditorView.tsx`:
  - Lightweight pure-React SQL syntax highlighter overlay (zero extra CDN/heavy editor dependencies like Monaco, keeping offline bundle lean).
  - Fetches available DB aliases via `GET /api/v1/sql/databases`; displays a clear empty-state hint when `AAE_ALLOWED_DBS` is not configured.
  - Displays results table, truncation badge, row count, and JSON export.
- `SummaryPanel.tsx`:
  - Reusable card shown below KPI cards when `summary` is present on `Profile`, `A/B`, or `Retention` responses, clearly labeling provider/model and whether deterministic fallback was used.

## Dev Dependency Hygiene
- Upgrade `vitest` (and `@testing-library/*` only if needed) to eliminate `npm audit` dev advisories while keeping production dependencies at 0 vulnerabilities.
