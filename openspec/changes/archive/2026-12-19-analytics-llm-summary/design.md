## Context

`LLMGateway` already enforces allowlist sanitization (`sanitize_report_payload`), `allow_external=False` privacy gating, structured `UsageRecord` logging, and deterministic fallback for `DatasetProfile`. `aae ab` and `aae retention` already produce clean JSON dicts (`ab_report_to_dict`, `retention_to_dict`).

## Goals / Non-Goals

**Goals:**
- Reuse `LLMGateway` and `OllamaProvider` without duplicating privacy-gating, logging, or error-handling logic.
- Keep `sanitize_report_payload` and `build_deterministic_summary` backward-compatible.
- Extract a tiny internal helper inside `LLMGateway._execute_summary(...)` to share timing/gating/fallback across `profile`, `ab`, and `retention`.
- Keep `--summarize` strictly opt-in in `aae ab` and `aae retention`.

**Non-Goals:**
- Do not add cloud/external provider SDKs or API keys.
- Do not change any statistical calculations in `src/aae/analytics/`.
