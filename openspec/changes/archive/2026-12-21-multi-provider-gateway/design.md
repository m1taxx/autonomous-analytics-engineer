# Design: Multi-Provider AI Gateway

## Context
AAE's `src/aae/llm/` already defines `LLMProvider`, `LLMGateway`, `LLMRequest`, `LLMResponse`, `UsageRecord`, `DisabledProvider`, `OllamaProvider`, and allowlist sanitizers using only Python's standard library. We extend this exact layer rather than introducing a parallel framework or heavy SDK dependencies.

## Decisions
1. **Shared OpenAI-compatible adapter + dedicated adapters**:
   - `OpenAICompatibleProvider` serves `lm_studio`, `openai`, `openrouter`, and `custom_openai` (`POST /chat/completions`, `GET /models`, SSE streaming).
   - `AnthropicProvider` implements Anthropic Messages API (`/v1/messages`, `x-api-key`, `anthropic-version: 2023-06-01`, SSE `message_start`/`content_block_delta`/`message_delta`).
   - `GeminiProvider` implements Google Gemini REST API (`/v1beta/models/{model}:generateContent` and `:streamGenerateContent?alt=sse`, `x-goog-api-key` header so keys never appear in URLs).
   - `OllamaProvider` remains unchanged for `/api/generate` and gains `capabilities`, `list_models()`, and `test_connection()`.
   - Ollama-specific fields (`num_ctx`, `keep_alive`, `num_predict`) are never sent to external providers.
2. **Security & Privacy**:
   - Default mode is local-only (`allow_external=False`).
   - Unified `is_provider_call_allowed(provider, allow_external=...)` enforces explicit consent across gateway, planner, research, text-to-sql, and synthesis.
   - `validate_endpoint_url()` blocks non-HTTP(S) schemes, cloud metadata/link-local hosts, and non-allowlisted endpoints.
   - `_NoRedirectHandler` prevents HTTP redirects from bypassing endpoint allowlists.
   - API keys live only in server memory or environment variables, never in `localStorage`/`sessionStorage`, plaintext config files, API responses, SSE payloads, or logs.
   - Errors and diagnostics pass through `redact_secrets()`.
   - No automatic cross-provider failover on error.
3. **Read-Only Docker Filesystem Compatibility**:
   - `SettingsStore` writes non-secret settings (provider, model, timeout, budget, limits) to `AAE_CONFIG_DIR` or `/tmp/aae_state` when configured, gracefully staying in-memory if the directory is read-only.
4. **Honest Usage & Cost Tracking**:
   - `UsageRecord` records `input_tokens`, `output_tokens`, `total_tokens`, `ttft_ms`, `latency_ms`, `estimated_cost_usd`, `cost_known`, `llm_calls`, `fallback_reason`, `synthesis_mode`, and `verified`. When pricing or usage is unknown, `cost_known=False` and UI renders `N/A`.
