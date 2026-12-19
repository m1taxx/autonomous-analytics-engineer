# Tasks

## 1. Models and Sanitizer
- [x] Create `src/aae/llm/models.py` with frozen dataclasses: `UsageRecord`, `LLMRequest`, `LLMResponse`, `SummaryResult`.
- [x] Create `src/aae/llm/sanitizer.py` with `sanitize_report_payload()` (strict allowlist) and `build_deterministic_summary()`.

## 2. Gateway and Protocol
- [x] Create `src/aae/llm/gateway.py` with `LLMProvider` protocol, `DisabledProvider`, and `LLMGateway.generate_summary()` implementing permission gating, timeout/error catching, audit `UsageRecord`, and deterministic fallback.
- [x] Create `src/aae/llm/__init__.py` re-exporting public types and classes.

## 3. Testing and Verification
- [x] Create `tests/unit/test_llm_gateway.py` covering:
  - Allowlist strips unexpected raw/PII fields (`sample_rows`, `raw_emails`, extra nested keys) without mutating input.
  - External provider is NOT called when `allow_external=False` and returns `used_fallback=True`.
  - External provider IS called with sanitized payload only when `allow_external=True` and returns `used_fallback=False` with `UsageRecord`.
  - Local provider (`is_external=False`) is called even when `allow_external=False`.
  - Provider raising `TimeoutError` or `RuntimeError` returns deterministic fallback with `used_fallback=True` and `fallback_reason`.
  - Integration check with `aae.reporting.profile_to_dict()` output from a sample CSV.
- [x] Run `.venv\Scripts\ruff.exe check .` and `.venv\Scripts\pytest.exe`.
