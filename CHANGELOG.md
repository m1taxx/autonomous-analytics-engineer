# Changelog

All notable changes to Autonomous Analytics Engineer (AAE) are documented in this file.

## [Unreleased — Agentic Analytics 2.0]

Preparing for manual validation on real local Ollama (`qwen2.5:7b`) before tagging `v2.0.0`.

### Added
- **AI-Native Analytics & Interactive Artifacts (`feat/ai-native-analytics`)**: Added explicit `deterministic` mode alongside `fast` and `deep` AI Research Mode; typed, validated `ChartSpec` visualization engine (`line`, `bar`, `grouped_bar`, `stacked_bar`, `scatter`, `histogram`, `box`, `heatmap`, `funnel`) with XSS/code rejection and zero `eval`; single-call Fast Mode `chart-spec` extraction during synthesis; versioned interactive `ArtifactsPanel` (charts, SQL, tables, reports, fullscreen, export, version history) with sanitized `active_artifacts` follow-up context; real SSE `timeline_step` and `artifact` events feeding the expandable `ResearchTimeline` component with unique `step_id` and measured `duration_ms`; and synthetic unknown-schema mock evaluation tests (`tests/unit/test_ai_native_analytics.py`).
- **Multi-Provider AI Gateway (`PR #43`)**: Provider-agnostic LLM Gateway supporting `ollama`, `lm_studio`, `openai`, `anthropic`, `gemini`, `openrouter`, and `custom_openai` using Python stdlib HTTP with zero new required SDK dependencies. Includes `ProviderRegistry`/`create_provider`, `ProviderCapabilities`, dynamic model discovery, SSRF & no-redirect guards, server-side in-memory API key storage (`SettingsStore`, read-only Docker safe), secret redaction, normalized errors (`auth_error`, `rate_limit`, `timeout`, `unreachable`, `invalid_response`, `cancelled`, `ssrf_blocked`), unified external-generation consent gate (`allow_external=False` default) across gateway/planner/research/text-to-sql/synthesis, honest `UsageRecord` (`cost_known`/`usage_known` displaying `N/A` when unknown), FastAPI `/api/v1/llm/*` routes, React **AI Settings** view, and compact **ProviderSwitcher** in Analytics Workspace.
- **Streaming Reliability & Language Consistency (`PR #42`)**: Preserved verified partial answers during streaming verification failures, localized RU/EN/UK/ZH fallback notes, `60`/`90`/`120`s configurable Fast Mode budget (`DEFAULT_FAST_BUDGET_S = 90.0`), claim categorization (`factual_claim`, `hypothesis`, `recommendation`), compact universal analytical context, Language Consistency Guard (`language_mismatch`), correlation `interpretation_note` (`possible_derived_or_flag` / `origin_unknown`), and `Response details` UI diagnostics.
- **Streaming, Performance & Evaluation (`PR #41`)**: Single `ExecutionBudget` global deadline and cooperative cancellation across planning, tools, SQL self-correction, synthesis, and self-repair; adaptive `Fast` (2 iterations, 30s) and `Deep` (5 iterations, 120s) research modes with a compact workspace toggle; real NDJSON token streaming, compact JSON prompts, `keep_alive`, and `num_predict`/`num_ctx` caps in `OllamaProvider`; non-buffered SSE tool events with phases (`Planning`, `Querying data`, `Executing tools`, `Validating results`, `Generating answer`), heartbeats, and `replace` on failed verification; clause-local intra-sentence group-swap and direction checks in `verify_claims_with_context()`; validated-only caching in `AnalysisCache`; multi-domain evaluation tests (`tests/unit/test_streaming_perf_eval.py`) and reproducible `scripts/benchmark_ollama_agent.py`.
- **Conversational Synthesis (`PR #40`)**: Free-form LLM answer generation with conversation history, SQL evidence registration, group-aware claim verification, 1-shot self-repair, and `MemoryScope` caching.
- **Text-to-SQL Intelligence (`PR #39`)**: Read-only Text-to-DuckDB/SQLite SQL generation with bounded self-correction wired into the live research loop alongside structured tool observations.
- **Multi-step Research Loop (`PR #38`)**: LLM-first `observe -> decide -> act` loop with domain-general schema metadata.

## [v1.0.0] - 2026-12-20

Stable-release candidate for Autonomous Analytics Engineer (AAE). Release publication follows final validation; no local-LLM benchmark is claimed yet.

### Added
- **Autonomous Analytics (`PR #22`)**: Deterministic Auto-EDA, IQR/Z-score anomaly scan, pairwise Pearson correlations, EN/RU question-aware statistical test selection, safe auto-execution of unambiguous A/B and retention-flag analyses, LangGraph `autonomous` node, `POST /api/v1/autonomous`, privacy-gated AI Insights with deterministic fallback, and the **Autonomous Analysis** dashboard tab.
- **Workspace & Reporting (`PR #23`)**: Local-first `localStorage` analysis history (max 50 runs), type filtering, saved report reopening, side-by-side comparison with numeric deltas, HTML-escaped printable **Export PDF** with `@media print` CSS, and lazy-loaded `WorkspaceView`/`SqlEditorView` chunks.
- **Production Readiness (`PR #24`)**: Complete documentation suite ([`ARCHITECTURE.md`](ARCHITECTURE.md), [`SECURITY.md`](SECURITY.md), [`CONTRIBUTING.md`](CONTRIBUTING.md), [`DEMO.md`](DEMO.md)), macOS ARM64 Docker guide, and v1.0.0 audit tests (`tests/unit/test_v1_readiness.py`).
- **Conversational AI Analyst (`PR #25`)**: Multi-turn **AI Analyst** chat tab (`src/aae/chat/`, `POST /api/v1/chat`, `POST /api/v1/chat/stream`, lazy-loaded `AiAnalystView.tsx`) with tool-grounded EN/RU routing, inline Plotly charts, SSE streaming, PII/path redaction, capped `localStorage` persistence, and optional local Ollama synthesis with deterministic fallback.
- **Agentic AI Engine (`PR #26`)**: Bounded LangGraph agent (`src/aae/agent/`, `POST /api/v1/agent`, `POST /api/v1/agent/stream`) with configurable autonomy limits, strict Pydantic tool validation, `ResultValidator`, verifiable **Evidence References** (`[[ev_id]]`), and live SSE status/validation/evidence pills in `AiAnalystView`.
- **AI Reliability & Evaluation (`PR #27–28`)**: 58-task deterministic EN/RU evaluation suite with independent ground truth, strict tool accuracy, injection and insufficient-data cases, and a separate pending local Ollama run. See [`EVALUATION.md`](EVALUATION.md).
- **Advanced Analytics Workspace (`PR #29`)**: Multi-dataset and persisted chat workspace, isolated DuckDB/Parquet warehouse, validated read-only JOIN queries, new deterministic analyst tools, tool/evidence status, inline charts, and API integration tests.

### Changed
- Aligned Python/API (`pyproject.toml`, `src/aae/__init__.py`) and frontend (`frontend/package.json`) versions to `1.0.0`.

## [v0.4.0-beta] - 2026-12-20

### Added
- **PR #15 — Browser E2E:** Playwright regression coverage for dashboard workflows and UI behavior in CI.
- **PR #16 — Benchmarks:** deterministic 100k/1M-row synthetic datasets, wall-clock timings and peak Python allocation measurements in [BENCHMARKS.md](BENCHMARKS.md).
- **PR #17 — MCP limits:** configurable compact JSON payload cap (1 MiB), loaded analytics-table row cap (200,000), and SQL text limit (20,000 characters); binary values are encoded as hex.
- **PR #18 — Markdown reports:** quality issues, continuous A/B tests, per-cohort retention, generated AI Insights and fallback provenance; Copy Markdown with success/error feedback.
- **PR #19 — Graphite polish & typography:** neutral graphite palette, animated chart marks, self-hosted Manrope typography, and CI visual review screenshot checks.

### Changed
- **Version sync:** aligned Python/API version to `0.4.0b0` (PEP 440) and frontend to `0.4.0-beta` (SemVer).
- **PR #14 — Frontend performance:** defer the Plotly bundle until interactive charts are needed, with a build-time initial-bundle budget.
- **PR #18 — Markdown integrity:** escape pipes, line breaks and HTML in report text, including SQL cells; preserve unavailable statistics and mark truncated SQL results.
- No analytical calculation or API contract changes apart from version metadata.

### Known Limitations
- Clipboard access depends on browser permissions and a secure context; downloading remains available.
- Benchmark allocation peaks measure Python allocations, not total process RSS.
- MCP payload and table row caps apply after serialization/loading, respectively; profiling is not subject to the analytics-table row limit.

## [v0.3.0-beta] - 2026-12-20

### Added
- Graphite Liquid Glass dashboard with locally bundled optical-glass photo, light and dark themes, responsive navigation and offline optical refraction with a translucent fallback.
- Evidence-first A/B results: visible SRM warning, proportional comparison, allocation, significance table and collapsible configuration and interactive diagnostics.
- Pointer-responsive highlights and short transitions, with reduced-motion support.
- Frontend regression coverage and desktop/mobile demonstration screenshots in README.

### Changed
- Removed painted purple hover outlines; navigation hover and selection share the same corner radius and differ in lighting.
- Aligned Python/API version to `0.3.0b0` and frontend to `0.3.0-beta`; no analytics calculation or API contract changes apart from version metadata.
- Archived the UI redesign OpenSpec change.

### Known Limitations
- Optical refraction appearance varies by browser; mobile and reduced-motion visual QA used Chromium, while desktop Zen was reviewed by the maintainer.
- Existing local-deployment, SQL, MCP, LLM and Apple Silicon runtime limitations remain.

## [v0.2.0-beta] - 2026-12-20

### Added
- **Web Dashboard (`frontend/`, PR #10)**: Self-contained React + TypeScript + Vite + Tailwind CSS v4 interface using local `plotly.js-dist-min` and `lucide-react` (zero external CDN requests), light/dark themes, responsive sidebar navigation, drag-and-drop CSV/XLSX upload, KPI cards, interactive Plotly charts, loading/error states, and real JSON/Markdown export.
- **Allowlisted Read-Only SQL Editor & AI Insights (PR #11)**:
  - `GET /api/v1/sql/databases` and `POST /api/v1/sql` gated by `AAE_ALLOWED_DBS` (deny-by-default, opaque aliases, no raw filesystem path leaks, `max_rows` cap, SQLite `mode=ro` + `PRAGMA query_only = ON`).
  - SQLite authorization-layer denial for filesystem-path metadata while keeping schema introspection, HTTP `400` on invalid/mutating queries, HTTP `408` on timeout, `BLOB` → hex string, and non-finite floats → `null`.
  - Server-configured AI Insights (`AAE_OLLAMA_URL`, `AAE_OLLAMA_MODEL`) with deterministic `DisabledProvider` fallback (`SummaryPanel.tsx` and toggles across Profile, A/B Experiment, and Retention views).
  - Offline SQL syntax-highlighted editor (`SqlEditorView.tsx`), results table, and JSON/Markdown export.
- **Multi-stage Docker build**: Builds `frontend/dist` natively and serves both the dashboard and FastAPI from a single hardened non-root container.
- **Release E2E tests (PR #12)**: Autonomous offline E2E test verifying SQL allowlist isolation, deny-by-default behavior, AI Insights deterministic fallback, and mocked Ollama provider integration (`tests/e2e/test_full_pipeline_e2e.py`).

### Changed
- **Version sync**: Aligned Python package (`pyproject.toml`, `src/aae/__init__.py`, FastAPI `/health`) to `0.2.0b0` (PEP 440) and frontend (`frontend/package.json`) to `0.2.0-beta` (SemVer).
- **CI/CD**: Added workflow-level `concurrency` cancellation, switched `docker-arm64` from QEMU emulation to native `ubuntu-24.04-arm`, and enabled scoped Buildx GitHub Actions cache (`type=gha`) for both AMD64 and ARM64 Docker builds.
- **Frontend dependencies**: Upgraded `vitest` (`5.1.2`) and `@testing-library/jest-dom` to resolve all `npm audit` advisories (`0 vulnerabilities`).

### Known Limitations
- Designed for local/self-hosted use: `AAE_ALLOWED_DBS` is not a substitute for authentication on public deployments.
- `SQLite` / SQL validator is lexical defense-in-depth alongside read-only transactions and least-privilege DB roles.
- LLM sanitizer uses conservative regex masking and does not guarantee removal of arbitrary non-email/phone PII.
- MCP server does not yet enforce a global serialized response-size cap.
- Native `ubuntu-24.04-arm` Docker build is verified in CI; manual runtime testing on Apple Silicon hardware is still pending.

## [v0.1.0-beta] - 2026-12-19

### Added
- Deterministic CSV/XLSX data profiling (`aae/data/`), schema validation (`aae/validation/`), retention/cohort and A/B statistical evaluation (`aae/analytics/`).
- Defense-in-depth read-only SQL validator and SQLite/PostgreSQL execution engine (`aae/sql/`).
- Privacy-gated LLM gateway (`aae/llm/`) with local Ollama support and deterministic fallback.
- JSON/Markdown renderers and `aae` CLI (`aae/reporting/`, `aae/cli.py`).
- FastAPI REST layer (`aae/api/`), LangGraph orchestrator (`aae/orchestrator/`), offline-first Plotly chart builders (`aae/viz/`), and scoped `stdio` MCP server (`aae/mcp/`).
- Hardened Docker packaging (`Dockerfile`, `docker-compose.yml`), GitHub Actions CI, and autonomous cross-interface E2E test suite (`tests/e2e/test_full_pipeline_e2e.py`).
