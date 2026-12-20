# Change: Conversational AI Analyst

## Why
AAE provides one-shot AI Insights and Autonomous Analysis, but lacks a multi-turn conversational analyst that remembers prior messages, selects and executes deterministic AAE tools on demand, renders charts inline inside chat messages, and streams answers through the existing privacy-gated LLM Gateway.

## What Changes
- **Backend chat engine (`src/aae/chat/`)**:
  - Multi-turn conversation models and history caps (max 20 messages, max 1,000 chars per turn).
  - EN/RU intent-aware, context-carrying tool router executing existing deterministic AAE tools (`profile_dataset`, `detect_anomalies`, `evaluate_ab`, `compute_retention`, `pearson_correlation`, and optional Plotly chart generation).
  - Privacy-gated synthesis through the existing `LLMGateway` (Ollama or deterministic factual fallback with exact computed numbers).
- **REST API (`src/aae/api/app.py`)**:
  - `POST /api/v1/chat` (JSON response) and `POST /api/v1/chat/stream` (`text/event-stream` SSE streaming `tool`, `chart`, `token`, and `done` events).
- **Frontend UI (`frontend/src/views/AiAnalystView.tsx`, `frontend/src/App.tsx`)**:
  - New lazy-loaded **AI Analyst** tab matching the Graphite Liquid Glass design system.
  - Persistent `localStorage` chat history, starter question chips, executed-tool badges, inline `PlotlyChart` rendering, and live SSE streaming.

## Non-Goals
- No raw-row data dumps sent to LLMs.
- No arbitrary code execution or LLM-generated arithmetic.
