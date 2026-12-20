# Tasks

- [x] Create OpenSpec change (`proposal.md`, `design.md`, `tasks.md`)
- [ ] Add `ExecutionBudget`, `research_mode_limits`, `OllamaProvider.generate_stream`, compact payloads, and `keep_alive`
- [ ] Add real-time non-buffered SSE streaming, heartbeats, cancellation propagation, and `replace` event
- [ ] Harden `verify_claims_with_context` (intra-sentence group swaps, direction/sign) and `AnalysisCache`
- [ ] Add Fast/Deep toggle and `onReplace` handling in `AnalyticsWorkspaceView.tsx`
- [ ] Add unit/integration evaluation suite and reproducible `scripts/benchmark_ollama_agent.py`
- [ ] Update `README.md`, `CHANGELOG.md`, `EVALUATION.md`
- [ ] Run Ruff, pytest, TypeScript, Vitest, Playwright E2E, frontend build
