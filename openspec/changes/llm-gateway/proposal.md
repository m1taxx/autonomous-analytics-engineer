# Proposal

## Why

AAE now produces deterministic `DatasetProfile` objects and reproducible JSON/Markdown reports (`cli-reporting`), but it has no controlled way to ask a language model to interpret and prioritize those findings. Adding a minimal, privacy-first **LLM Gateway** establishes the core architectural boundary between deterministic computation and AI interpretation: models only receive allowlisted aggregate metadata (never raw rows), external calls require explicit user permission, usage is logged, and failures fall back deterministically.

## What Changes

- Add an explicit **allowlist sanitizer** that extracts only safe aggregate fields (`info`, `columns` metadata/stats, `duplicate_rows`, `issues`) from profile report payloads and strips any unexpected or raw fields.
- Add a unified, provider-agnostic **LLM Gateway** (`src/aae/llm/`) with:
  - Plain frozen `@dataclass` request/response/audit contracts (`LLMRequest`, `LLMResponse`, `SummaryResult`, `UsageRecord`).
  - A `LLMProvider` protocol so callers do not depend on a specific cloud or local model SDK.
  - Explicit `allow_external: bool = False` privacy gating (blocks external/cloud providers unless explicitly permitted).
  - Timeout handling, structured audit logging (`provider`, `model`, `latency_ms`, `input_tokens`, `output_tokens`, `estimated_cost_usd`, `used_fallback`), and deterministic fallback summarization when disabled, disallowed, or on provider/network errors.
- Add a unit-testable `DisabledProvider` (default) and mock-friendly protocol without installing LangGraph or heavy vendor SDKs.

**Out of scope for this change:** LangGraph, multi-step AI agents, prompt tuning pipelines, live API keys in Git, automatic retries/circuit breakers, Excel ingestion (`xlsx-ingestion`), and CLI changes.

## Capabilities

### New Capabilities
- `llm-gateway`: Privacy-gated, provider-agnostic gateway for summarizing allowlisted dataset profile reports with structured audit metadata and deterministic fallback behavior.

### Modified Capabilities
None.

## Impact

- New package `src/aae/llm/` (`models.py`, `sanitizer.py`, `gateway.py`, `__init__.py`).
- New unit tests under `tests/unit/test_llm_gateway.py`.
- No changes to `src/aae/data/` or `src/aae/reporting/`.
- Zero new third-party dependencies (stdlib only).
