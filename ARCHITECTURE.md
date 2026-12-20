# Architecture

Autonomous Analytics Engineer (AAE) is a **modular monolith** built around one core rule:

> **The LLM plans workflows and interprets sanitized aggregates; deterministic Python, Pandas, and SQL tools perform every calculation.**

## High-Level Layers

```text
AAE Dashboard (React + TypeScript + Vite + Liquid Glass + Plotly)
  └─ Dataset Profile · Schema Validation · A/B Experiment · Retention
  └─ Autonomous Analysis · AI Analyst (Chat/SSE) · Workspace (History/Compare/PDF) · SQL Editor
        │
        ▼
FastAPI REST API (`src/aae/api/`) & MCP Server (`src/aae/mcp/`)
  └─ Upload caps, allowlisted SQLite aliases, compact JSON limits
        │
        ▼
LangGraph Orchestrator (`src/aae/orchestrator/`, `src/aae/agent/`)
  └─ profile -> validate (optional) -> autonomous | ab | retention -> summarize (optional)
  └─ agent: planner -> param_validator -> tool_executor -> result_validator -> synthesizer (EvidenceRefs)
        │
        ├── Data Profiling (`src/aae/data/`)        CSV/XLSX metadata & quality issues
        ├── Validation (`src/aae/validation/`)      Strict JSON schema rules
        ├── Analytics (`src/aae/analytics/`)        SRM, Z-test, Mann-Whitney U, Retention, Auto-EDA
        ├── SQL Engine (`src/aae/sql/`)             Read-only lexical validator + SQLite/Postgres
        ├── LLM Gateway (`src/aae/llm/`)            Allowlist sanitizer, Ollama adapter, deterministic fallback
        ├── Visualization (`src/aae/viz/`)          Offline Plotly figure builders
        └── Reporting (`src/aae/reporting/`)        JSON-safe dicts & escaped Markdown renderers
```

## Key Design Decisions

1. **Pure stdlib statistics (`src/aae/analytics/`)**: Avoids SciPy binary bloat and ensures reproducible, transparent math for SRM chi-square, two-proportion z-test, Mann-Whitney U with tie correction, IQR outlier fences, Holm/Bonferroni corrections, and Pearson correlation.
2. **Immutable data contracts**: Every report and table uses `@dataclass(frozen=True)` with `None` preserved for undefined metrics (never silently coerced to `0`).
3. **Local-first Workspace (`frontend/src/utils/workspace.ts`)**: Browser `localStorage` stores up to 50 saved runs with safe error handling, keeping the Docker container `read_only: true`.
4. **Deferred heavy bundles**: Plotly (`plotly.js-dist-min`), `WorkspaceView`, and `SqlEditorView` load lazily so the initial dashboard startup JS stays around `218 kB`.
5. **Spec-driven development (`openspec/`)**: Every capability is specified, validated (`--strict`), implemented, tested, and archived under `openspec/changes/archive/`.
