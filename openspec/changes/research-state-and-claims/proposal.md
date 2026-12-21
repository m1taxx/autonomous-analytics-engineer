# Change: Research State Management, Intelligent Reuse & Structured Claims

## Why
After commit `b45108d`, GitHub CI is 5/5 PASS and math results are accurate across all three real local `qwen2.5:7b` Auto-QA scenarios, yet two architectural failure modes persist:
1. `sales_comparison` fails with `unsupported_claim` when the LLM paraphrases or mixes numeric values, groups, or conditions in free-form synthesis.
2. `filtered_followup` fails with `duplicate call` when the LLM re-requests an identical computation instead of reusing its existing structured result and completing the turn.

Rather than adding brittle prompt patches, hardcoded routing, or longer timeouts, AAE needs typed research state, intelligent result reuse, explicit completion control, and a Structured Claim Protocol that keeps the LLM as the autonomous analytical brain while Python/DuckDB/EvidenceStore enforce integrity.

## What Changes
- **Typed Research State (`src/aae/agent/research_state.py`)**: Track `user_goal`, `subtasks`, `completed_actions`, `available_results`, verified `evidence_ids`, `hypotheses`, `open_questions`, `available_artifacts`, `plan_revisions`, `reused_calls`, and `completion_assessment` inside `research_runner.py`, isolated by `dataset_fingerprint`, `research_scope`, and filter signature.
- **Intelligent Result Reuse (`src/aae/agent/research_runner.py`)**: When the LLM requests an identical successful computation for the same dataset/scope/filters/params, return the cached structured result with original `step_id` and `evidence_ids` instead of re-executing, notify the LLM that the result is already available, keep global loop limits intact, and emit a `reused` timeline step. Never auto-complete solely from a duplicate call.
- **Research Completion Control (`src/aae/agent/research.py`, `src/aae/agent/research_runner.py`)**: Extend `finish` decisions with optional `completed_parts`, `remaining_parts`, `evidence_sufficient`, `needs_more_checks`, and `limitations` so incomplete investigations are surfaced honestly as `incomplete_research`.
- **Structured Analytical Claims (`src/aae/agent/claims.py`, `src/aae/agent/synthesis.py`, `src/aae/agent/validator.py`)**: Introduce `StructuredClaim` (`fact`, `comparison`, `hypothesis`, `recommendation`, `limitation`) with `metric`, `group`, `conditions`, `evidence_id`, `unit`, and natural interpretation. Resolve numeric values from server `EvidenceStore`, strictly verify bindings for facts/comparisons, allow free qualitative hypotheses/recommendations, and keep streaming strictly marked `preliminary` until verified.
- **Research Timeline Statuses (`frontend/src/types/api.ts`, `frontend/src/components/ResearchTimeline.tsx`)**: Render explicit statuses for `reused` (`reused result`), `verified_claim` (`verified claim`), `incomplete_research` (`incomplete research`), and `rejected_claim` (`rejected claim`), plus concise completion metadata (`completed_parts`, `remaining_parts`, `limitations`).

## Impact
- Backend: `src/aae/agent/research_state.py` (new), `src/aae/agent/claims.py` (new), `src/aae/agent/research_runner.py`, `src/aae/agent/research.py`, `src/aae/agent/synthesis.py`, `src/aae/agent/live_research.py`.
- Frontend: `frontend/src/types/api.ts`, `frontend/src/components/ResearchTimeline.tsx`.
- Tests & Docs: `tests/unit/test_research_state_and_claims.py` (new), `frontend/src/components/ResearchTimeline.test.tsx`, `EVALUATION.md`.
- Constraints: Preserves Ollama + Multi-Provider Gateway, SQL security, Evidence validation rigor, privacy policy, provenance, and existing visual style.
