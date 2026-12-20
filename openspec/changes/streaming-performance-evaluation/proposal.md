# Proposal: Streaming, Performance & Evaluation (Agentic Analytics 2.0)

## Problem
On CPU-only local Ollama (`qwen2.5:7b`), Analytics Workspace agent requests can stall past 180 seconds because:
1. No single global deadline bounds planning, tool execution, SQL self-correction, synthesis, and self-repair.
2. `OllamaProvider` uses blocking `stream: false` without `keep_alive`, compact payloads, or `num_predict`/`num_ctx` caps.
3. SSE tool events are buffered until `run_research_loop` completes, and cancelling on the frontend does not cancel server-side LLM/tool work.
4. `verify_claims_with_context` does not catch two-group value swaps inside a single sentence.

## Goals
- Single `ExecutionBudget` global deadline and cooperative `cancel_event`.
- Adaptive `fast` (default: 1-2 iterations, 30s budget) and `deep` (up to 5 iterations, 120s budget) research modes.
- True token-level streaming in `OllamaProvider`, non-buffered SSE tool events, lifecycle phases, heartbeats, preliminary unverified text, and clean `replace` on failed verification.
- Compact prompt payloads, `keep_alive`, and stage-specific `num_predict`/`num_ctx`.
- Hardened claim verification (clause-local group swaps, direction/sign checks) and safe validated-only caching in `AnalysisCache`.
- Multi-domain evaluation tests and reproducible local `qwen2.5:7b` benchmark script.
