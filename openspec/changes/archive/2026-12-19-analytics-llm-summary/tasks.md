## 1. Allowlist Sanitizers & Deterministic Fallbacks
- [x] 1.1 Add `sanitize_ab_payload`, `build_deterministic_ab_summary`, `sanitize_retention_payload`, and `build_deterministic_retention_summary` to `src/aae/llm/sanitizer.py`
- [x] 1.2 Export new sanitizer helpers from `src/aae/llm/__init__.py`

## 2. LLMGateway Extension
- [x] 2.1 Refactor `LLMGateway` with internal `_execute_summary` helper and add `generate_ab_summary` and `generate_retention_summary` in `src/aae/llm/gateway.py`

## 3. CLI Integration
- [x] 3.1 Add opt-in `--summarize`, `--ollama-url`, and `--model` flags to `aae ab` and `aae retention` in `src/aae/cli.py`, reusing `_summary_to_dict` and `_append_markdown_summary`

## 4. Verification
- [x] 4.1 Add `tests/unit/test_analytics_llm_summary.py` covering allowlist stripping, external-provider gating, deterministic fallback, and CLI `--summarize` in JSON and Markdown modes
- [x] 4.2 Run `ruff check .` and `pytest` and verify all checks pass
