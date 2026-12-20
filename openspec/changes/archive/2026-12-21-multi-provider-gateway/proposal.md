# Proposal: Multi-Provider AI Gateway

## Why
Autonomous Analytics Engineer (AAE) currently supports only a local Ollama backend via `OllamaProvider` and hard-blocks `is_external` providers across agentic planning, Text-to-SQL, research, and synthesis. Before releasing `v2.0.0`, users need to choose between local models (Ollama, LM Studio) and cloud providers (OpenAI, Anthropic, Google Gemini, OpenRouter, Custom OpenAI-compatible APIs) directly in the UI without rebuilding Docker, while keeping local-only privacy, strict SSRF protection, server-side secret handling, and independent Evidence Validator verification.

## What Changes
- Extend `src/aae/llm/` with `ProviderRegistry`, `ProviderFactory`, `ProviderCapabilities`, typed configuration (`ProviderConfig`, `GatewaySettings`), server-side `SettingsStore` (non-secret persistence safe for read-only Docker filesystems; API keys strictly in memory/env), SSRF/redirect guards, secret redaction, normalized errors, and expanded `UsageRecord`.
- Implement stdlib-only adapters reusing `OpenAICompatibleProvider` for LM Studio, OpenAI, OpenRouter, and Custom OpenAI-compatible APIs, plus dedicated `AnthropicProvider` and `GeminiProvider` adapters, preserving `OllamaProvider` compatibility.
- Replace scattered `is_external` hard-blocks in `planner.py`, `research.py`, `text_to_sql.py`, `live_research.py`, and `synthesis.py` with a unified external generation policy requiring explicit user consent and mandatory payload sanitization.
- Add REST endpoints `/api/v1/llm/providers`, `/api/v1/llm/settings`, `/api/v1/llm/test`, `/api/v1/llm/models`, and `/api/v1/llm/usage`.
- Add the React AI Settings view and a compact provider/model switcher inside Analytics Workspace without changing existing visual style.
- Add comprehensive unit, integration, and frontend tests using mock HTTP APIs (zero real paid API calls in CI).

## Impact
- Affected specs: `llm-gateway` (MODIFIED/ADDED requirements)
- Affected code: `src/aae/llm/*`, `src/aae/agent/*`, `src/aae/api/*`, `frontend/src/*`, `tests/unit/*`, `README.md`, `CHANGELOG.md`, `EVALUATION.md`, `.env.example`
- Backward compatibility: Existing `AAE_OLLAMA_URL`, `AAE_OLLAMA_MODEL`, deterministic no-AI mode, CLI, MCP, and Docker Compose work unchanged with zero mandatory migration.
