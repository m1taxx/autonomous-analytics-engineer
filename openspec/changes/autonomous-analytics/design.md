# Design: Autonomous Analytics Workflow

## Core Principle
All metrics, anomalies, correlations, test selections, and executed statistical tests are 100% deterministic pure-Python/Pandas computations. The LLM gateway is used solely for optional natural-language interpretation of sanitized aggregate facts, always falling back deterministically when disabled or unreachable.

## Architecture
1. `src/aae/analytics/autonomous.py`
   - Frozen dataclasses: `DataQualityFinding`, `AnomalyFinding`, `CorrelationFinding`, `RecommendedTest`, `AutonomousAnalysisReport`.
   - `detect_anomalies(table, z_threshold=3.0, max_samples=5)`
   - `compute_numeric_correlations(table, min_abs_r=0.3, max_pairs=10)`
   - `select_statistical_tests(table, question=None, anomalies=())`
   - `run_autonomous_eda(table, *, profile=None, question=None, z_threshold=3.0)`
   - Automatically invokes existing `evaluate_ab_experiment` or `compute_retention_from_flags` only when the dataset unambiguously contains compatible columns and the question/structure warrants it.
2. `src/aae/llm/sanitizer.py` & `src/aae/llm/gateway.py`
   - Allowlist sanitizer forwards only aggregate counts, test recommendations, anomaly counts, and summary metrics (never raw rows or PII).
   - `build_deterministic_autonomous_summary` emits concise factual takeaways when LLM is disabled or fails.
3. `src/aae/orchestrator/state.py` & `src/aae/orchestrator/graph.py`
   - `VALID_TASKS` expands to `{"profile", "ab", "retention", "autonomous"}`.
   - `profile -> validate (if schema) -> autonomous -> summarize (if summarize) -> END`.
4. `src/aae/api/app.py`
   - `POST /api/v1/autonomous` reuses `save_upload_tempfile`, `parse_sheet_arg`, `load_analytics_table`, `profile_csv`/`profile_excel`, and `attach_optional_summary(..., kind="autonomous")`.
5. `frontend/src/views/AutonomousAnalysisView.tsx`
   - Uses existing `FileDropzone`, `KpiCard`, `StatusBanner`, `SummaryPanel`, and `ExportButtons`.
   - Preserves null/unavailable values as `—` and escapes Markdown cells via `export.ts`.
