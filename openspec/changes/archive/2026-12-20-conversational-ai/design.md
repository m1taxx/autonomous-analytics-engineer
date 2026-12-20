# Design: Conversational AI Analyst

## Architecture
1. `src/aae/chat/service.py`
   - Normalizes and caps incoming history (`MAX_CHAT_HISTORY = 20`, `MAX_MESSAGE_CHARS = 1000`).
   - Redacts emails/phones/paths in user messages and history via `aae.llm.sanitizer._safe_text`.
   - `select_chat_tools(message, history, report)` determines which deterministic tool outputs to emphasize (carrying forward A/B / retention / anomaly context across follow-up questions).
   - Builds verified aggregate facts via `run_autonomous_eda` (and optional `aae.viz` Plotly charts when `plotly` is installed).
   - Calls `LLMGateway.generate_autonomous_summary` (reusing existing allowlist + fallback) or builds a direct conversational deterministic answer tailored to the user's question (EN/RU).
2. Streaming (`POST /api/v1/chat/stream`)
   - Emits Server-Sent Events:
     - `event: tool` — executed tool metadata
     - `event: chart` — Plotly figure JSON dict (if available)
     - `event: token` — incremental response text chunks
     - `event: done` — final usage/fallback metadata
3. Frontend (`frontend/src/views/AiAnalystView.tsx`)
   - Lazy-loaded via `React.lazy` in `App.tsx` so initial JS bundle stays lean.
   - Persists conversation turns in `localStorage` (`aae-chat-history-v1`, bounded to 40 turns).
   - Reuses `PlotlyChart` for inline figures inside AI messages.
