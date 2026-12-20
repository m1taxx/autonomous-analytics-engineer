# conversational-ai Specification

## Purpose
Provide a multi-turn, tool-grounded, privacy-gated AI Analyst chat interface across AAE's backend, REST API (with SSE streaming), and web dashboard.

## ADDED Requirements

### Requirement: Context-Aware Deterministic Tool Routing
The chat service SHALL select and execute deterministic AAE analytics tools based on both the current user message (EN/RU) and prior conversation turns, without delegating calculations to an LLM.

#### Scenario: Follow-up question asks about statistical significance
- **WHEN** a previous turn discussed an A/B experiment and the user asks a follow-up about significance
- **THEN** the service routes to the A/B experiment results and responds with exact SRM status, rates, adjusted p-values, and significance flags

### Requirement: Privacy-Gated LLM Synthesis and Streaming
The API SHALL expose `POST /api/v1/chat` and `POST /api/v1/chat/stream` (SSE), capping history length, redacting obvious PII/paths from forwarded text, and falling back deterministically when no LLM provider is configured.

#### Scenario: Streaming chat response with disabled LLM
- **WHEN** a client posts a CSV and question to `POST /api/v1/chat/stream` with no Ollama provider configured
- **THEN** the server streams `tool`, `token`, and `done` SSE events and marks `used_fallback: true`

### Requirement: AI Analyst Dashboard Tab
The dashboard SHALL provide a lazy-loaded `AI Analyst` tab with persistent chat history, starter prompts, executed tool badges, inline Plotly charts, and clear-conversation controls.

#### Scenario: User sends a question in AI Analyst
- **WHEN** the user uploads a CSV and submits a question in `AI Analyst`
- **THEN** the UI streams the response, displays executed tool badges, and renders any returned Plotly charts inline
