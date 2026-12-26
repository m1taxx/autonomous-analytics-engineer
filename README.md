# Autonomous Analytics Engineer (AAE)

Open-source platform for automating analytics and data engineering workflows with controlled autonomy.

**Core principle:** the LLM plans workflows and interprets results; deterministic tools (Python, Pandas, SQL, profiling/validation libraries) perform all calculations.

## Current Status

**`v1.0.0`** (release candidate; feature freeze) combines deterministic analytics, Autonomous Analysis, read-only SQL, an Agentic AI Analyst, a multi-dataset Analytics Workspace with isolated DuckDB/Parquet support, and report history/comparison/exports in one local-first Docker package. CI covers Ubuntu, Windows, frontend and AMD64/ARM64 Docker builds. The deterministic evaluation baseline is measured; real local Ollama evaluation is pending.

- **Docs:** [`ARCHITECTURE.md`](ARCHITECTURE.md) · [`SECURITY.md`](SECURITY.md) · [`BENCHMARKS.md`](BENCHMARKS.md) · [`EVALUATION.md`](EVALUATION.md) · [`DEMO.md`](DEMO.md) · [`CONTRIBUTING.md`](CONTRIBUTING.md) · [`CHANGELOG.md`](CHANGELOG.md)

## Dashboard preview

![A/B Experiment dashboard in dark mode](docs/screenshots/aae-ab-demo.webp)

*Demonstration with mocked API results, not a live calculation. [Mobile preview](docs/screenshots/aae-mobile-demo.webp).*

### Implemented
- **`data-profiling` (`src/aae/data/`)**: Deterministic CSV (`profile_csv`) and Excel `.xlsx` (`profile_excel` via `openpyxl>=3.1.5`, `read_only=True, data_only=True`, `sheet_name` selection, empty-sheet and cached formula-value handling) powered internally by Pandas (`>=3.1`) and returning frozen `@dataclass` models (`DatasetInfo`, `NumericStats`, `ColumnProfile`, `QualityIssue`, `DatasetProfile`) with zero `pd.DataFrame` leakage outside `aae/data/`. Includes quality checks for `empty_dataset`, `duplicate_rows`, `missing_values`, `high_missing_rate` (> 20%), `constant_column`, `possible_id_column` (integer/string, all unique non-null), and Tukey IQR `outliers_detected` (excluding booleans, ID columns, `< 4` non-null columns, and `IQR == 0`).
- **`cli-reporting` (`src/aae/reporting/`, `src/aae/cli.py`, `src/aae/cli_helpers.py`)**: Deterministic JSON and Markdown report renderers for dataset profiles (`profile_to_dict`, `render_json`, `render_markdown`), retention/cohorts (`retention_to_dict`, `render_retention_json`, `render_retention_markdown`), A/B experiments (`ab_report_to_dict`, `render_ab_json`, `render_ab_markdown`), SQL query results (`query_result_to_dict`, `render_query_json`, `render_query_markdown`), and schema validation reports (`validation_report_to_dict`, `render_validation_json`, `render_validation_markdown`). Thin stdlib `argparse` CLI registered as `aae` with shared parsing/output/error/summary helpers in `cli_helpers.py` and subcommands `aae profile`, `aae sql`, `aae ab`, `aae retention`, and `aae validate` (accepting either local CSV/XLSX files or read-only `--db`/`--sql` queries, plus opt-in `--summarize` / `--ollama-url` / `--model`). Preserves `None` as JSON `null` / Markdown `—`, empty cohorts, truncation markers, and all warning flags; `aae validate` returns exit code `0` when valid and `1` when violations exist (still writing the full report).
- **`rest-api` (`src/aae/api/`, optional `.[api]` extra)**: Thin FastAPI REST layer (`create_app`, `app`) exposing `GET /health`, `POST /api/v1/profile`, `POST /api/v1/validate`, `POST /api/v1/ab`, and `POST /api/v1/retention` over `.csv`/`.xlsx` uploads stored inside isolated temporary directories with chunked size limits (`413` on overflow), strict extension checks (`400`), clean error mapping, opt-in `summarize` (using `DisabledProvider` fallback by default to prevent SSRF), and opt-in `include_charts=true` (returns HTTP `501` if `plotly` is not installed).
- **`orchestrator` (`src/aae/orchestrator/`, optional `.[orchestrator]` extra)**: Minimal LangGraph `StateGraph` workflow (`build_analytics_graph`, `run_analytics_workflow`, `WorkflowState`) with plain Python state, step tracking (`executed_steps`), conditional routing (`profile` → optional `validate` → `ab` / `retention` → optional `summarize` via `LLMGateway`), schema-violation gate (skips analytics when `is_valid == False`), and safe error capture in `errors`.
- **`visualization` (`src/aae/viz/`, optional `.[viz]` extra)**: Deterministic Plotly chart builders (`build_missingness_chart`, `build_ab_srm_chart`, `build_ab_proportion_chart`, `build_retention_chart`) returning strict JSON-safe figure dicts (`None` preserved, `NaN`/`Inf` converted to `None`, no raw rows, no metric recalculation) plus offline-first `render_figure_html` (embedded Plotly.js, HTML-escaped labels).
- **`mcp-server` (`src/aae/mcp/`, optional `.[mcp]` extra)**: Strictly scoped `stdio` MCP server (`create_mcp_server`, `resolve_allowed_path`) built on `mcp.server.MCPServer` with deny-by-default `allowed_roots`, canonical `Path.resolve()` containment (blocking traversal, symlinks, and Windows junctions), file size/extension caps, compact JSON tool-payload size cap (`max_response_bytes`, default 1 MiB), loaded analytics-table row cap for validation, A/B and retention (`max_table_rows`, default 200,000), SQL length cap (`max_sql_length`, default 20,000), `bytes` -> hex encoding, zero automatic LLM calls, strict JSON responses, and 5 deterministic tools (`profile_dataset`, `validate_dataset`, `evaluate_ab`, `compute_retention`, `query_sqlite_readonly`).
- **`llm-gateway` (`src/aae/llm/`)**: Provider-agnostic, privacy-gated gateway (`LLMGateway`, `LLMProvider` protocol, `DisabledProvider`, local `OllamaProvider`) with strict scalar/bounded allowlist sanitization (`sanitize_report_payload`, `sanitize_ab_payload`, `sanitize_retention_payload`; drops nested objects, `NaN`/`Inf`, `issues[].message`, and `cohorts[].cohort_key`, caps strings at 256 chars / lists at 50 items, normalizes `source_name` to basename, masks emails/phones/paths including forward-slash Windows paths, and frames payloads as untrusted data), `allow_external=False` default gating for external providers, structured `UsageRecord` audit metadata, and deterministic fallback builders on disabled/blocked/error/timeout/unreachable paths.
- **`sql-engine` (`src/aae/sql/`)**: Defense-in-depth read-only SQL lexical validator (`validate_read_only_sql`: supports `E'...'`, dollar-quoted strings, nested block comments, quoted identifiers, and dangerous function denylist including `load_extension` and `dblink_*`) and execution layer (`SQLiteReadOnlyEngine`, `execute_readonly_url`) blocking mutations/DDL/multi-statement injection, enforcing `max_rows`/`timeout_s` validation, SQLite `mode=ro` + `PRAGMA query_only = ON`, and lazy PostgreSQL (`DATABASE_URL`) read-only transactions, returning frozen `QueryResult` dataclasses without exposing raw DB-API objects.
- **`analytics-metrics` (`src/aae/analytics/`)**: Pure-stdlib-math deterministic retention/cohort calculations (`compute_retention_from_flags`, `compute_cohort_retention` with empty-cohort safety) and A/B evaluation (`check_srm` with `ok`/`borderline`/`mismatch` statuses, `two_proportion_z_test`, `mann_whitney_u_test` with tie correction and IQR outlier flagging, `adjust_p_values` for `holm`/`bonferroni`, `evaluate_ab_experiment`). Validates alpha levels, group counts, expected ratios, probabilities, and non-finite/non-numeric source values. Accepts `QueryResult`, plain row mappings, and local CSV/XLSX files into immutable `AnalyticsTable` with frozen `@dataclass` outputs.
- **`schema-validation` (`src/aae/validation/`)**: Zero-dependency deterministic table validator (`validate_table_schema`) and strict UTF-8 JSON schema loader (`load_table_schema`, `schema_from_dict`: validates boolean options, numeric bounds, hashable `allowed_values`, and rejects unknown fields) over `AnalyticsTable` returning frozen `@dataclass` contracts (`ColumnRule`, `TableSchema`, `ValidationViolation`, `SchemaValidationReport`). Validates missing/unexpected columns (`strict_columns`), nullability, logical types (`int` vs `bool`, `float`, `str`, `bool`, `date`), min/max bounds, `allowed_values`, and uniqueness with bounded sample examples.
- **Hardening & bug fixes (`BUGFIX_REPORT.md`)**: Input-validation and SQL/LLM security hardening merged via PR #1 (`security/sql-llm-hardening` → `fix/input-validation-hardening`) and PR #2 (`fix/input-validation-hardening` → `main`).
- **`docker-packaging` (`Dockerfile`, `.dockerignore`, `docker-compose.yml`, `.github/workflows/ci.yml`)**: Hardened `python:3.12-slim` image installing `.[api,orchestrator,viz,mcp]` with `--no-cache-dir`, non-root user (`aae`), stdlib Python `HEALTHCHECK` (no `curl`), restricted `.dockerignore` excluding secrets/datasets/databases/local reports, and `docker-compose.yml` enforcing loopback-only binding (`127.0.0.1:8000:8000`), `read_only: true`, `tmpfs: /tmp`, `cap_drop: [ALL]`, `no-new-privileges:true`, and CPU/RAM limits. CI cancels superseded runs (`concurrency`), caches Docker layers with scoped `type=gha` Buildx caches, runs an AMD64 runtime smoke check (`/health`, `/`, and synthetic CSV `/api/v1/profile`), and builds `linux/arm64` natively on `ubuntu-24.04-arm`.
- **`final-e2e-tests` (`tests/e2e/test_full_pipeline_e2e.py`)**: Autonomous offline E2E suite on a deterministic synthetic CSV + SQLite dataset verifying ground-truth metrics (`rows`, `columns`, missing counts, retention rates, SRM, A/B proportions), cross-interface parity across CLI, FastAPI + Plotly, LangGraph, and MCP, determinism on repeated runs, schema-gate blocking, real MCP client-server communication over `stdio`, allowlisted read-only SQL Editor isolation, AI Insights deterministic fallback, and mocked Ollama summarization with `0` skips for optional extras.
- **`web-dashboard` (`frontend/`, `src/aae/api/app.py`, `Dockerfile`, `.github/workflows/ci.yml`)**: Self-contained React + TypeScript + Vite + Tailwind CSS v4 dashboard using local `plotly.js-dist-min` and `lucide-react` (zero external CDN scripts), light/dark themes, responsive sidebar navigation, drag-and-drop CSV/XLSX upload, KPI cards, interactive Plotly charts, loading/error states, and real JSON/Markdown export without recalculating metrics in the frontend. FastAPI safely serves `frontend/dist` at `/` while preserving `/api/v1/*`, `/health`, `/docs`, and blocking path traversal.
- **`web-sql-insights` (`src/aae/api/`, `frontend/src/views/SqlEditorView.tsx`, `frontend/src/components/SummaryPanel.tsx`)**: Deny-by-default allowlisted read-only SQL API (`GET /api/v1/sql/databases`, `POST /api/v1/sql`) configured solely via `AAE_ALLOWED_DBS` (opaque aliases, zero filesystem path leaks, `max_rows` cap, SQLite `mode=ro` + `PRAGMA query_only = ON`, path-metadata denial, `400`/`408` errors, `BLOB` → hex, non-finite floats → `null`), offline SQL syntax-highlighted editor with results table and JSON/Markdown export, and server-env AI Insights (`AAE_OLLAMA_URL`, `AAE_OLLAMA_MODEL`) with deterministic `DisabledProvider` fallback.
- **Graphite Liquid Glass UI**: Responsive navigation, local optical-glass photography, refracted translucent controls with browser-compatible fallback, stable hover/selected geometry, reduced-motion support, and evidence-first A/B results. Existing analytics calculations remain unchanged.
- **`performance-benchmarks` (`scripts/benchmark.py`, `BENCHMARKS.md`)**: Reproducible benchmark runner generating deterministic synthetic CSV datasets (100k and 1M rows) and measuring wall-clock time and peak Python memory (`tracemalloc`) across profiling, table loading, schema validation, A/B testing, and retention without modifying the UI or analytics core.
- **Markdown export**: Profile reports include quality issues; A/B reports include Mann–Whitney U, medians and raw/adjusted p-values; retention reports include cohort windows and empty cohorts. Generated AI Insights include fallback provenance when applicable. All dashboard Markdown tables escape pipes and line breaks, including SQL results.
- **`autonomous-analytics` (`src/aae/analytics/autonomous.py`, `src/aae/orchestrator/`, `POST /api/v1/autonomous`, `frontend/src/views/AutonomousAnalysisView.tsx`)**: Deterministic Auto-EDA, data-quality findings, IQR/Z-score anomaly scan, pairwise Pearson correlations, EN/RU business-question-aware statistical test selection, safe auto-execution of unambiguous A/B and retention-flag analyses, LangGraph orchestration (`run_autonomous_workflow`), privacy-gated AI Insights with deterministic fallback, and a dedicated dashboard tab with JSON/Markdown/clipboard export.
- **`workspace-reporting` (`frontend/src/utils/workspace.ts`, `frontend/src/views/WorkspaceView.tsx`, `frontend/src/utils/export.ts`)**: Local-first analysis history (`localStorage`, max 50 runs) with auto-saving across all analysis tabs, type filtering, report reopening, delete/clear, side-by-side comparison with numeric deltas, HTML-escaped printable PDF export (`Export PDF` + `@media print`), and lazy-loaded `WorkspaceView`/`SqlEditorView` chunks.
- **`conversational-ai` (`src/aae/chat/`, `POST /api/v1/chat`, `POST /api/v1/chat/stream`, `frontend/src/views/AiAnalystView.tsx`)**: Multi-turn **AI Analyst** chat with dataset context, EN/RU tool routing & follow-up carryover, deterministic Python tool execution, inline Plotly charts, SSE streaming (`tool`, `chart`, `token`, `done`), PII/path redaction, capped history persistence (`localStorage`, max 40 messages), optional local Ollama synthesis via `LLMGateway` with deterministic fallback, and a lazy-loaded Graphite Liquid Glass tab.
- **`agentic-engine` (`src/aae/agent/`, `POST /api/v1/agent`, `POST /api/v1/agent/stream`)**: Bounded LangGraph agent (`planner -> param_validator -> tool_executor -> result_validator -> synthesizer`) with configurable `AgentLimits` (`max_iterations=5`, `max_tool_calls=10`, `max_plan_retries=2`, `timeout_s=120.0`, `max_history=20`), strict Pydantic tool parameter validation (no arbitrary code execution), `ResultValidator` checks, structured **Evidence References** (`[[ev_id]]` resolution to exact verified values), and SSE status streaming (`plan`, `tool`, `validation`, `chart`, `evidence`, `token`, `done`).
- **`ai-evaluation` (`src/aae/eval/`, `scripts/evaluate_agent.py`, `EVALUATION.md`)**: Reproducible 50-task EN/RU evaluation suite covering profiling, A/B testing/SRM, retention, anomalies/correlations, multi-turn context retention, and prompt-injection/empty-data safety (offline deterministic mode + optional local Ollama run), plus wall-clock tool execution timeout enforcement and a Cookie Cats-style `retention_1`/`retention_7` detection fix.
- **AI-Native Analytics & Interactive Artifacts (`feat/ai-native-analytics`)**: Explicit `deterministic` mode alongside `fast` (1 LLM call combining synthesis + optional `chart-spec`) and `deep` autonomous discovery; strictly typed `ChartSpec` visualization engine (`line`, `bar`, `grouped_bar`, `stacked_bar`, `scatter`, `histogram`, `box`, `heatmap`, `funnel`) with XSS/code rejection and verified data grounding; expandable versioned `ArtifactsPanel` (charts, SQL, tables, reports, fullscreen, export, version history) with follow-up refinement via `active_artifacts_json`; and real SSE `timeline_step` / `artifact` events powering the interactive `ResearchTimeline`.
- **OpenSpec (`openspec/`)**: Spec-driven workflow (`schema: spec-driven`) with archived changes under `openspec/changes/archive/` and active specs under `openspec/specs/` (`data-profiling`: 12, `cli-reporting`: 15, `llm-gateway`: 7, `analytics-metrics`: 5, `rest-api`: 5, `orchestrator`: 4, `docker-packaging`: 4, `final-e2e-tests`: 4, `web-dashboard`: 4, `autonomous-analytics`: 4, `workspace-reporting`: 4, `conversational-ai`, `agentic-engine`, `ai-evaluation`, `sql-engine`: 3, `visualization`: 3, `mcp-server`: 3, `mcp-resource-limits`: 3, `web-sql-insights`: 3, `release-preparation`: 3, `ui-redesign`: 3, `frontend-performance`: 3, `playwright-e2e`: 3, `performance-benchmarks`: 2, `markdown-export`: 3, `schema-validation`: 2).

### Visual review in CI

Every CI run produces real Chromium screenshots of the built dashboard on synthetic, mocked API data. Open the workflow run's **Artifacts** section and download `ui-previews-<commit SHA>` (retained for 14 days). It includes schema validation, profile, A/B results and interactive charts, retention in both themes, and a mobile view. These are visual review captures, not pixel-diff baselines or real dataset calculations.

### Dashboard report export

Once a report is available, use **Export JSON** for the original API response, **Export Markdown** for a readable report, or **Copy Markdown** to copy the same Markdown to the clipboard. Copy requires browser clipboard permission (localhost or HTTPS); if it fails, download the Markdown file instead. Report generation remains local and does not recalculate metrics or invoke the LLM.

See [release notes](CHANGELOG.md) for the upcoming v0.4.0-beta and [benchmark results](BENCHMARKS.md) for reproducible performance measurements.

### Known Limitations
- **Glass rendering**: Optical effects vary by browser; a translucent fallback is provided. Native Zen desktop appearance was reviewed; mobile layout was checked in Chromium.
- **Local deployment scope**: Designed for local/self-hosted use. `AAE_ALLOWED_DBS` allowlisting does not replace authentication or TLS on public deployments.
- **MCP server**: `allowed_roots` containment and resource limits do not replace OS-level sandboxing. The payload cap is checked after serialization (not a byte cap on the MCP transport envelope); the analytics-table row cap is checked after loading and does not constrain profiling. Neither cap guarantees peak process memory.
- **SQL validator**: Lexical defense-in-depth (not a full dialect SQL parser, e.g. PostgreSQL `U&"..."` Unicode escape identifiers). Always rely on read-only DB transactions (`PRAGMA query_only = ON`, `SET TRANSACTION READ ONLY`) and least-privilege DB roles.
- **LLM sanitizer**: Conservative regex redaction may mask long numeric IDs/timestamps; non-email/phone PII (such as person names) is not guaranteed to be stripped.
- **REST API**: `POST /api/v1/sql` is deny-by-default unless `AAE_ALLOWED_DBS` is configured on the server (no arbitrary filesystem paths over HTTP). `summarize=true` uses only server-configured `AAE_OLLAMA_URL` / `AAE_OLLAMA_MODEL` and falls back deterministically when unset or unreachable (preventing SSRF).
- **ARM64 Docker**: `linux/arm64` image build runs natively in CI on `ubuntu-24.04-arm`, while manual runtime verification on Apple Silicon hardware is still pending.

### Planned
- Optional Pandera backend check/adapter (`pandera 0.37.1` supports `pandas >= 3`; classifiers list Python 3.10–3.14; `pydantic-core 2.50.5` already ships `cp315` Windows wheels).

## Project Structure

```text
autonomous-analytics-engineer/
├── src/
│   └── aae/
│       ├── __init__.py
│       ├── cli.py
│       ├── cli_helpers.py
│       ├── data/
│       │   ├── __init__.py
│       │   ├── models.py
│       │   └── profiler.py
│       ├── reporting/
│       │   ├── __init__.py
│       │   ├── analytics_renderer.py
│       │   ├── renderer.py
│       │   ├── sql_renderer.py
│       │   └── validation_renderer.py
│       ├── llm/
│       │   ├── __init__.py
│       │   ├── gateway.py
│       │   ├── models.py
│       │   ├── ollama.py
│       │   └── sanitizer.py
│       ├── sql/
│       │   ├── __init__.py
│       │   ├── engine.py
│       │   ├── models.py
│       │   └── validator.py
│       ├── analytics/
│       │   ├── __init__.py
│       │   ├── ab.py
│       │   ├── inputs.py
│       │   ├── models.py
│       │   └── retention.py
│       └── validation/
│           ├── __init__.py
│           ├── loader.py
│           ├── models.py
│           └── validator.py
├── tests/
│   └── unit/
│       ├── test_analytics_cli.py
│       ├── test_analytics_llm_summary.py
│       ├── test_analytics_metrics.py
│       ├── test_cli.py
│       ├── test_cookie_cats_e2e.py
│       ├── test_excel_profiler.py
│       ├── test_llm_gateway.py
│       ├── test_ollama_provider.py
│       ├── test_profiler.py
│       ├── test_reporting.py
│       ├── test_schema_validation.py
│       ├── test_sql_cli.py
│       ├── test_sql_engine.py
│       └── test_validation_cli.py
├── examples/
│   ├── cookie_cats_sqlite_e2e.py
│   └── profile_sample_csv.py
├── openspec/
│   ├── config.yaml
│   ├── specs/
│   └── changes/
│       └── archive/
├── frontend/
├── docs/
│   └── screenshots/
├── .gitignore
├── BUGFIX_REPORT.md
├── pyproject.toml
└── README.md
```

## Setup (Local Development)

Requires Python 3.12+.

```bash
python -m venv .venv
```

Activate the environment:
- **Windows (PowerShell):** `.venv\Scripts\Activate.ps1`
- **macOS / Linux:** `source .venv/bin/activate`

Install the package in editable mode with dev tools:

```bash
pip install -e ".[dev]"
```

## Usage & Checks

Profile a CSV/XLSX sheet, query SQLite/PostgreSQL read-only, validate table contracts, or run retention and A/B reports via CLI:

```bash
aae profile path/to/data.csv --format md
aae profile path/to/data.csv --format json --out out/profile.json
aae profile path/to/workbook.xlsx --sheet Sales --format md
aae profile path/to/data.csv --format md --summarize
aae sql --db path/to/data.db --query "SELECT * FROM players LIMIT 20" --format md
aae validate path/to/players.csv --schema path/to/schema.json --format md
aae ab path/to/players.csv --group-col version --control gate_30 --treatment gate_40 --prop-metrics retention_1,retention_7 --cont-metrics sum_gamerounds --format md --summarize
aae ab --db path/to/data.db --sql "SELECT version, retention_1, sum_gamerounds FROM players" --group-col version --control gate_30 --treatment gate_40 --prop-metrics retention_1 --cont-metrics sum_gamerounds --format json
aae retention path/to/players.csv --flag-cols D1=retention_1,D7=retention_7 --cohort-col version --format json --summarize
```

Run the sample Python examples:

```bash
python examples/profile_sample_csv.py
python examples/cookie_cats_sqlite_e2e.py --csv path/to/players.csv --out-dir out/cookie_cats
```

Run tests and linter:

```bash
pytest
ruff check .
```

## Docker

Build and start the hardened API container in the background:

```bash
docker compose up --build -d
```

After startup, the single hardened container serves both the Web Dashboard and FastAPI on `127.0.0.1:8000`:
- Web Dashboard: `127.0.0.1:8000/`
- Swagger UI: `/docs`
- Healthcheck: `/health`

### Optional local Ollama (Docker Desktop on Windows/macOS)

The default Docker configuration does not start or download a model. Without
`AAE_OLLAMA_URL`, AAE uses its deterministic fallback. Install Ollama on the host
from [ollama.com/download](https://ollama.com/download), start it, and pull a model:

```bash
ollama pull qwen2.5:7b
ollama list
```

From the repository root in PowerShell:

```powershell
$env:AAE_OLLAMA_URL = "http://host.docker.internal:11434"
$env:AAE_OLLAMA_MODEL = "qwen2.5:7b"
docker compose up --build -d --force-recreate api
```

On macOS with a POSIX shell, set the same variables using `export` instead of
PowerShell's `$env:` syntax. Alternatively put the two values in an ignored
local `.env` file at the repository root to persist the configuration.

Check reachability from inside AAE's container:

```bash
docker compose exec api python -c "import urllib.request; print(urllib.request.urlopen('http://host.docker.internal:11434/api/tags', timeout=5).read().decode())"
```

For slower CPU inference, the web agent defaults to 120 seconds per LLM call and
a 300-second total scheduling budget. Configure `AAE_LLM_TIMEOUT_S` (1–600)
and `AAE_AGENT_TIMEOUT_S` (1–900) on the server or in the Compose environment.
Clear retention-by-group questions use deterministic planning and synthesis, report observed
cohort rates and ties, and do not infer statistical significance. They do not require
LLM interpretation.
The remaining budget caps interpretation requests; provider failures bypass
further LLM attempts. In-flight native tools and model work may not stop
immediately when a browser disconnects. The chat shows stages, elapsed time,
fallback reasons and a Stop control. `GET /api/v1/llm/status` checks the
configured model without generating text.

Select **Ollama** at the top of Analytics Workspace or AI Analyst. Tool
calculations remain deterministic, and a provider timeout, invalid output, or
unreachable server can still trigger the verified fallback. Preloading the model
with `ollama run qwen2.5:7b` may help with a cold-start timeout (exit the chat with
`/bye`). If the container cannot reach the host service, check Docker Desktop
networking and local firewall settings rather than exposing Ollama publicly.
Ollama's local API is intended for trusted clients; this setup does not publish
port 11434 from the AAE container.

### Frontend Development (`frontend/`)

```bash
cd frontend
npm ci
npm run dev       # Vite dev server proxying /api and /health to 127.0.0.1:8000
npm run typecheck # tsc --noEmit
npm test          # Vitest unit tests
npm run build     # Production bundle in frontend/dist
node scripts/check-bundle.mjs # Verify startup JS budget after build
npx playwright install chromium # One-time browser install for E2E
npm run test:e2e  # Playwright Chromium E2E tests against vite preview
```

See [frontend performance measurements](docs/frontend-performance.md) for the startup bundle and deferred chart loading.

View logs:

```bash
docker compose logs -f api
```

Stop and remove the container:

```bash
docker compose down
```

### Rich analytical chat replies

Both AI Analyst and Analytics Workspace use the same evidence-driven reply renderer:
retention group comparisons and A/B proportion tables, compact evidence disclosure,
copy, Markdown export, retry, and reduced-motion-compatible chart animation.
Group-retention comparisons are synthesized deterministically even with Ollama enabled,
to avoid contradictory model rankings and unnecessary inference. Other AI interpretation
is distinguished from validated calculations: numeric checks do not establish semantic
correctness. Malformed evidence references are rejected. Existing chat records remain
readable; raw model text is disclosed separately rather than labeled as verified.

### Conversational follow-ups and tool reliability

Short retention-choice and significance follow-ups use preceding user turns to
preserve group context. A significance request runs the A/B tool rather than asking
a model to infer significance from observed proportions. Workspace tools consume
positional AnalyticsTable rows; a failed tool is reported as incomplete validation
instead of interrupting the stream. Unexpected stream errors have a generic error
event; detailed tracebacks remain in server logs. Interrupted replies show a retry
control for the latest question and are excluded from subsequent assistant history.


### Agent experiment interpretation

Retention recommendations run a targeted A/B analysis of detected binary retention
flags, using Holm-adjusted p-values and the assumed equal allocation. A recommendation
requires matching group columns, cohort names, denominators and rates, adequate
sample counts for the normal approximation, and valid tool results. The requested
retention horizon is preferred (otherwise the longest detected window); contradictory
significant windows require an explicit priority. SRM mismatch blocks a recommendation;
borderline SRM and even a passed SRM check still require reviewing randomization and
practical importance. General A/B auto-selection excludes obvious identifiers and
diagnostic flags unless explicitly requested. This is a naming heuristic, not a metric
catalog. The selected test family affects adjusted p-values.

A/B interpretations use deterministic evidence rather than free-form model claims.
Rates are percentages, differences are percentage points (treatment minus control),
and unavailable adjusted p-values are not replaced with raw p-values. Unrelated LLM
interpretations are still unverified for meaning; general semantic verification is
not guaranteed.


### Contextual analyst follow-ups

After comparing retention groups, ask "Why?", "А если только D1?" or
"Что посоветуешь выбрать?". Short answers keep the full analytical response
and evidence available. Verified profile, retention and retention-specific A/B
aggregates may be reused for five minutes within the same conversation, file
content and sheet. The bounded in-process cache is not persistent memory;
uploads still need to be parsed. Multi-file requests bypass the cache.
Statistical recommendations remain deterministic, including with Ollama enabled.
