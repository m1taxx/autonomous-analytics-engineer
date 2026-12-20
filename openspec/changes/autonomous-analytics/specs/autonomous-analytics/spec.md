# autonomous-analytics Specification

## Purpose
Provide a deterministic, business-question-aware autonomous analytics workflow across AAE's analytics core, LangGraph orchestrator, LLM gateway, REST API, and web dashboard.

## ADDED Requirements

### Requirement: Deterministic Auto-EDA and Anomaly Detection
The system SHALL compute deterministic dataset quality findings, numeric anomalies (IQR fences and Z-score extremes), and numeric Pearson correlations over any valid `AnalyticsTable` without executing LLM-generated code.

#### Scenario: Numeric column contains extreme outliers
- **WHEN** `run_autonomous_eda` runs on a table with a numeric column containing values far outside the IQR fences
- **THEN** the report records an `AnomalyFinding` with exact outlier counts, ratios, fences, and bounded sample values

### Requirement: Question-Aware Statistical Test Selection
The system SHALL deterministically select and prioritize statistical tests based on column types/cardinality and optional English or Russian business-question text, and SHALL safely auto-execute unambiguous A/B or retention flag analyses when matching columns exist.

#### Scenario: Business question asks about conversion A/B test
- **WHEN** a dataset contains a two-group split column and binary conversion column and the question mentions A/B testing or conversion
- **THEN** the report recommends SRM, two-proportion z-test, and executes `evaluate_ab_experiment` deterministically

### Requirement: Orchestrator, API, and Privacy-Gated Insights
The LangGraph orchestrator and `POST /api/v1/autonomous` endpoint SHALL execute the autonomous workflow and attach an optional AI Insights summary that falls back deterministically when no LLM provider is configured or reachable.

#### Scenario: Summarization requested with disabled provider
- **WHEN** `POST /api/v1/autonomous` is called with `summarize=true` and no Ollama URL configured
- **THEN** the response returns `200 OK` with `summary.used_fallback == true` and deterministic factual insights

### Requirement: Autonomous Analysis Dashboard Tab
The web dashboard SHALL provide an `Autonomous Analysis` view allowing CSV/XLSX upload, optional business-question entry, optional AI Insights toggle, inspection of plan/anomalies/quality/correlations/executed results, and JSON/Markdown/clipboard export.

#### Scenario: User runs autonomous analysis in browser
- **WHEN** the user uploads a CSV file and submits a business question in `Autonomous Analysis`
- **THEN** the UI calls `POST /api/v1/autonomous` and renders KPIs, selected tests, anomalies, findings, summary, and export controls
