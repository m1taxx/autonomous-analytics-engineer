# Change: Autonomous Analytics Workflow

## Why
Users currently have to know which tab or statistical test to run (Profile, Validate, A/B Test, Retention). For v0.5.0-beta, AAE needs a deterministic autonomous analysis pipeline that inspects any CSV/XLSX dataset, detects data-quality issues and numeric anomalies, selects appropriate statistical tests based on data structure and an optional business question, executes safe deterministic checks through LangGraph, and surfaces privacy-gated AI Insights with deterministic fallback in a dedicated dashboard tab.

## What Changes
- **Deterministic Auto-EDA & anomaly engine (`src/aae/analytics/autonomous.py`)**:
  - Data quality findings (missingness, constant columns, high cardinality, duplicates).
  - Numeric anomaly detection using IQR fences and Z-score extremes.
  - Pairwise Pearson correlation scanning for numeric columns.
  - Rule-based statistical test selection driven by schema traits and English/Russian business-question keywords.
  - Safe automatic execution of unambiguous checks (e.g. A/B experiment evaluation when a clear 2-group column and binary/numeric metrics exist; retention-from-flags when `d1`/`d7` style flag columns exist).
- **Reporting & LLM summary (`src/aae/reporting/autonomous_renderer.py`, `src/aae/llm/`)**:
  - Plain JSON-safe serializer (`autonomous_report_to_dict`) and Markdown renderer (`autonomous_report_to_markdown`).
  - Privacy-gated `sanitize_autonomous_payload`, deterministic fallback summary builder, and `LLMGateway.generate_autonomous_summary`.
- **LangGraph Orchestrator (`src/aae/orchestrator/`)**:
  - Add `"autonomous"` task, `question` input, `autonomous_report` state, `_autonomous_node`, and `run_autonomous_workflow`.
- **REST API (`src/aae/api/`)**:
  - Add `POST /api/v1/autonomous` accepting CSV/XLSX upload, optional `sheet`, `question`, and `summarize`.
- **Frontend UI (`frontend/src/`)**:
  - Add `AutonomousAnalysisView.tsx` ("Autonomous Analysis" tab) matching the Graphite Liquid Glass design system with business question input, AI Insights toggle, KPI cards, analysis plan, anomaly table, quality findings, correlations, `SummaryPanel`, and JSON/Markdown/Copy exports.

## Non-Goals
- No LLM-generated calculations or arbitrary code execution.
- No persistence/history/PDF export yet (scoped for PR #22 `feat/workspace-reporting`).
