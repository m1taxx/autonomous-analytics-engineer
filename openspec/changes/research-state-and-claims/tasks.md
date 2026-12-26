## 1. Backend Architecture
- [x] 1.1 Create `src/aae/agent/research_state.py` with typed `ResearchState`, dataset/filter/scope isolation, compact prompt view, and reuse lookup.
- [x] 1.2 Create `src/aae/agent/claims.py` with `StructuredClaim` extraction, server-side Evidence resolution, strict metric/group/condition/unit binding, and natural-language rendering.
- [x] 1.3 Integrate `ResearchState` and Intelligent Result Reuse into `src/aae/agent/research_runner.py` (no duplicate recomputation, preserve loop limits, emit `reused` timeline step, support `incomplete_research`).
- [x] 1.4 Extend `src/aae/agent/research.py` schema and planner payload with compact `research_state` and optional completion assessment fields on `finish`.
- [x] 1.5 Integrate Structured Claim validation into `src/aae/agent/synthesis.py` and emit `verified_claim` / `rejected_claim` / `incomplete_research` timeline steps in `src/aae/agent/live_research.py`.

## 2. Frontend Timeline
- [x] 2.1 Extend `ResearchTimelineStep` type in `frontend/src/types/api.ts` for reuse and completion metadata.
- [x] 2.2 Update `frontend/src/components/ResearchTimeline.tsx` with distinct status badges for `reused`, `verified_claim`, `incomplete_research`, and `rejected_claim`.

## 3. Tests, Docs & Validation
- [x] 3.1 Add `tests/unit/test_research_state_and_claims.py` covering reuse, different filters, loop guards, state isolation, completion control, structured claim validation, group swaps, free qualitative interpretation, and streaming compatibility.
- [x] 3.2 Extend `frontend/src/components/ResearchTimeline.test.tsx`.
- [x] 3.3 Run full backend `pytest`, `ruff`, frontend `tsc --noEmit`, `vitest`, `npm run build`, and `openspec validate --strict`.
- [x] 3.4 Update `EVALUATION.md` objectively separating mock tests from real Ollama `qwen2.5:7b` Auto-QA results.


## 4. Adaptive execution and completion (follow-up)
- [x] 4.1 Pass bounded execution policy to the live Fast/Deep planner; keep optional chart design out of Fast unless requested, and reserve additional synthesis time in Fast.
- [x] 4.2 Retry incomplete finish decisions when a further check is feasible; mark no-progress repetition and exhausted limits incomplete rather than claiming completion.
- [x] 4.3 Check requested chart delivery against validated server artifacts; preserve verified analytical results when the chart is missing.
- [x] 4.4 Include exact rejected-claim diagnostics in synthesis repair, and revalidate structured repairs with the same binding rules.
- [x] 4.5 Add regression tests for continuation, reuse guard, chart policy, completion reset, statistical repair and missing artifacts.
- [ ] 4.6 Confirm full CI and live Ollama QA on the updated commit. Local syntax and isolated state/budget checks do not replace those runs.
