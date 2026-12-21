## Context
AAE's existing `research_runner.py` already runs a bounded observe -> decide -> act loop controlled by the LLM, with `EvidenceStore`, `MemoryScope`, `ChartSpec` provenance, and SSE `timeline_step` streaming. We extend this single runtime without introducing parallel or multi-agent orchestration.

## Goals / Non-Goals
- Goals:
  - Keep LLM autonomous for strategy, tool selection, hypotheses, synthesis, and visualization design.
  - Eliminate silent duplicate-call failures via content-scoped result reuse with original provenance.
  - Eliminate free-form `unsupported_claim` mismatches via server-resolved Structured Analytical Claims.
  - Surface honest completion status (`incomplete_research`) when parts of a request remain unresolved.
  - Add clear timeline statuses (`reused`, `verified_claim`, `incomplete_research`, `rejected_claim`).
- Non-Goals:
  - No timeout increases, CPU-specific micro-optimizations, or dataset-specific routing.
  - No weakening of `EvidenceStore` validation or SQL security.

## Decisions
- **Reuse scope key**: `(dataset_fingerprint, research_scope, canonical_tool_params, canonical_filters)`. Distinct filters or datasets always miss the reuse cache and compute fresh results.
- **Loop guard**: Reusing a result increments `reused_calls` and `duplicates_blocked` without resetting `iterations`, `retries`, or `ExecutionBudget`.
- **Backward-compatible Structured Claims**: Synthesis accepts either a structured ```` ```claims ```` block / JSON claims payload OR conversational prose with `[[ev_id]]` placeholders; both go through strict server-side Evidence resolution and context binding.
- **Streaming safety**: Live streamed text always carries `preliminary: true, verified: false` until post-stream validation emits a `replace` event and claim timeline steps.
