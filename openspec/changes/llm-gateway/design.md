# Design

## Architectural Approach

Create a small, stdlib-only package under `src/aae/llm/` with clear separation between data contracts, privacy sanitization, and gateway execution:

- `src/aae/llm/models.py`:
  - Frozen dataclasses: `UsageRecord`, `LLMRequest`, `LLMResponse`, `SummaryResult`.
  - No Pandas or external SDK imports.
- `src/aae/llm/sanitizer.py`:
  - `sanitize_report_payload(report: Mapping[str, Any]) -> dict[str, Any]` — strict allowlist copier preserving only safe aggregate fields (`info`, `columns`, `duplicate_rows`, `issues`).
  - `build_deterministic_summary(sanitized_report: Mapping[str, Any]) -> str` — deterministic, reproducible fallback text built strictly from the sanitized report.
- `src/aae/llm/gateway.py`:
  - `LLMProvider(Protocol)` with `name: str`, `model: str`, `is_external: bool`, and `generate(self, request: LLMRequest) -> LLMResponse`.
  - `DisabledProvider` (local no-op default provider that raises/signals disabled state or triggers fallback cleanly).
  - `LLMGateway` class with `generate_summary(report: Mapping[str, Any], *, allow_external: bool = False, timeout_s: float = 30.0) -> SummaryResult`.
  - Optional lightweight audit logger hook using stdlib `logging.getLogger("aae.llm")`.
- `src/aae/llm/__init__.py`:
  - Re-export public models, `sanitize_report_payload`, `build_deterministic_summary`, `LLMProvider`, `DisabledProvider`, and `LLMGateway`.

## Key Decisions

1. **Zero new dependencies:** Python 3.15.2 stays fast and clean without pulling LangGraph or vendor SDKs prematurely.
2. **Allowlist over blocklist:** Trying to guess PII column names is fragile; allowing only known aggregate keys guarantees raw rows cannot leak accidentally.
3. **Fail closed for external providers:** `allow_external` defaults to `False` so no caller can accidentally send metadata outside the machine.
4. **Deterministic fallback:** If the LLM is disabled, disallowed, or fails/times out, the caller still receives a useful, reproducible summary built strictly from the sanitized metrics.
5. **Non-mutating inputs:** `sanitize_report_payload` constructs fresh dicts/lists without mutating caller objects.

## Non-Goals

- Concrete cloud SDK adapters (OpenAI/Anthropic/Gemini) or Ollama HTTP client — add later as separate provider modules once the gateway contract is validated.
- LangGraph workflow orchestration or agent loops.
- CLI flags for `--summarize` (follow-up change after `llm-gateway` is archived).
