## 1. Specification
- [x] 1.1 Add `autonomous-analytics` OpenSpec proposal, design, spec, and tasks and validate with `--strict`.

## 2. Backend Analytics, Reporting, LLM & Orchestrator
- [ ] 2.1 Add `src/aae/analytics/autonomous.py` with Auto-EDA, anomaly detection, correlations, test selection, and safe auto-execution.
- [ ] 2.2 Add `src/aae/reporting/autonomous_renderer.py` (JSON-safe dict & Markdown renderer).
- [ ] 2.3 Add `sanitize_autonomous_payload`, deterministic fallback summary, and `LLMGateway.generate_autonomous_summary`.
- [ ] 2.4 Extend `src/aae/orchestrator/` (`WorkflowState`, `build_analytics_graph`, `run_autonomous_workflow`) with `"autonomous"` task.
- [ ] 2.5 Add `POST /api/v1/autonomous` endpoint in `src/aae/api/app.py` and `kind="autonomous"` in `attach_optional_summary`.
- [ ] 2.6 Add comprehensive unit and integration tests in `tests/unit/test_autonomous.py`.

## 3. Frontend UI
- [ ] 3.1 Add `AutonomousResponse` types in `frontend/src/types/api.ts`, `runAutonomous` in `api/client.ts`, and `autonomousToMarkdown` in `utils/export.ts`.
- [ ] 3.2 Add `frontend/src/views/AutonomousAnalysisView.tsx` and wire it into `frontend/src/App.tsx`.
- [ ] 3.3 Add `frontend/src/views/AutonomousAnalysisView.test.tsx`.

## 4. Verification, Archive & Docs
- [ ] 4.1 Verify `ruff check .`, `pytest -q`, `npm.cmd run typecheck`, `npm.cmd test`, and `npm.cmd run build`.
- [ ] 4.2 Archive `autonomous-analytics` OpenSpec change and update `README.md`.
