## ADDED Requirements

### Requirement: Multi-Provider Registry and Factory
The LLM Gateway SHALL expose a `ProviderRegistry` and factory supporting `ollama`, `lm_studio`, `openai`, `anthropic`, `gemini`, `openrouter`, and `custom_openai` with typed `ProviderCapabilities` and dynamic model discovery without hard-coded model lock-in.

#### Scenario: List supported providers
- **WHEN** a client requests `/api/v1/llm/providers`
- **THEN** all 7 providers are returned with capabilities, allowed endpoints, and `api_key_configured` without exposing any secret key values.

### Requirement: Explicit External Consent and Sanitization Policy
External cloud providers SHALL be blocked by default across planning, research, Text-to-SQL, synthesis, and summary endpoints unless `allow_external` is explicitly enabled and payloads are sanitized.

#### Scenario: External provider blocked without consent
- **WHEN** an external provider is configured and `allow_external` is `false`
- **THEN** the gateway returns a deterministic fallback or policy block reason without issuing an outbound HTTP request.

### Requirement: Server-Side Secret Handling and SSRF Protection
API keys SHALL remain strictly server-side and never appear in API responses, SSE events, browser storage, or logs. Custom endpoints SHALL be validated against an allowlist with HTTP redirect following disabled.

#### Scenario: Disallowed endpoint rejected
- **WHEN** a client attempts to configure an unapproved or metadata endpoint URL
- **THEN** validation rejects it with an `ssrf_blocked` error and no outbound request is sent.

### Requirement: Honest Usage and Cost Tracking
`UsageRecord` SHALL track tokens, TTFT, total latency, LLM call count, synthesis mode, fallback reason, verification status, and estimated cost, flagging unknown pricing or usage honestly so the UI displays `N/A`.

#### Scenario: Unknown model pricing
- **WHEN** a provider does not return cost metadata and no tariff is configured for the model
- **THEN** `cost_known` is `false` and the UI displays `N/A` instead of `$0.00`.
