## Why

Now that `aae ab` and `aae retention` produce deterministic JSON and Markdown reports with explicit `None` handling and warning flags (`srm_borderline`, `srm_mismatch`, `outliers_detected`, `borderline_result`), the next natural step is opt-in narrative summarization through `LLMGateway`. Doing this strictly via allowlist sanitization preserves AAE's core rule: deterministic Python performs all calculations, while the LLM (local Ollama by default) interprets only sanitized aggregate summaries with deterministic fallback when unavailable.

## What Changes

- Add allowlist sanitizers and deterministic fallback summary builders for A/B and retention reports inside `src/aae/llm/sanitizer.py`:
  - `sanitize_ab_payload` and `build_deterministic_ab_summary`
  - `sanitize_retention_payload` and `build_deterministic_retention_summary`
- Extend `LLMGateway` (`src/aae/llm/gateway.py`) with `generate_ab_summary` and `generate_retention_summary`, reusing `allow_external=False` privacy gating, `UsageRecord` audit logging, and deterministic fallback on disabled/blocked/error/timeout paths.
- Extend `aae ab` and `aae retention` in `src/aae/cli.py` with opt-in `--summarize`, `--ollama-url`, and `--model` flags matching `aae profile`.
- Add unit tests covering allowlist stripping of unexpected/raw keys, external-provider blocking, deterministic fallback, and CLI `--summarize` behavior in JSON and Markdown formats (with mocked provider responses).

## Capabilities

### Modified Capabilities
- `llm-gateway`: Support privacy-gated summarization of A/B experiment and retention reports using strict allowlist sanitization and deterministic fallback.
- `cli-reporting`: Add opt-in `--summarize`, `--ollama-url`, and `--model` flags to `aae ab` and `aae retention`.

## Impact

- Updated files: `src/aae/llm/sanitizer.py`, `src/aae/llm/gateway.py`, `src/aae/llm/__init__.py`, `src/aae/cli.py`
- New tests: `tests/unit/test_analytics_llm_summary.py`
- No breaking changes to existing `generate_summary` or `aae profile`.
- Zero new dependencies.
