# Design: AI-Native Analytics & Interactive Artifacts

## Guiding Principle
**LLM is the brain; analytical tools are the execution layer.**
The model plans investigations, states goals and hypotheses, writes SQL, designs `ChartSpec` visualizations, and interprets evidence. All numeric computation, SQL execution, SSRF/security enforcement, `ChartSpec` validation, and Evidence grounding remain deterministic and independently verified.

## Key Architectural Choices
1. **Reuse Existing Multi-Step Loop (No Parallel Agent Framework)**:
   - Extend `decide_next_research_step` (`research.py`) to accept and return optional structured reasoning metadata (`goal`, `hypothesis`, `rationale`, `evidence_check`, `plan_revision`) and a new `design_chart` action carrying a typed `ChartSpec`.
   - Extend `run_research_loop` (`research_runner.py`) so every executed step receives a unique `step_id`, measured `duration_ms`, `goal`, `hypothesis`, `rationale`, `sql`, and `warnings`. Repeated calls to the same tool with different params never overwrite each other.
   - Keep `run_agent_turn` / `deterministic` mode intact as an explicit `research_mode="deterministic"` option, fallback, and baseline.

2. **Strictly Typed & Verified `ChartSpec` (`src/aae/agent/artifacts.py`)**:
   - Allowed chart types: `line`, `bar`, `grouped_bar`, `stacked_bar`, `scatter`, `histogram`, `box`, `heatmap`, `funnel`.
   - Rejects any executable strings (`<script`, `javascript:`, inline HTML handlers, `eval(`).
   - Data binding: `source_tool` / `data_ref` must resolve to an existing verified table, aggregate, or SQL result in the current turn's `ctx`. Numeric values are NEVER taken from LLM-invented arrays.
   - Produces a safe Plotly figure dict compatible with the existing `PlotlyChart` React component.
   - Fast Mode efficiency: `synthesis.py` parses an optional fenced ````chart-spec` JSON block from the single synthesis response, avoiding an extra LLM call.

3. **Versioned Interactive Artifacts**:
   - `ArtifactRecord` wraps `id`, `kind` (`chart` | `table` | `sql` | `report`), `title`, `current_version`, and `versions` (`version`, `created_at`, `change_note`, `spec`, `figure`, `table_data`, `sql`, `markdown`, `rationale`).
   - Follow-up turns pass compact `active_artifacts` summaries (no raw rows for external providers) so the LLM knows which artifact to update and records a new version when validated.

4. **Real SSE Research Timeline**:
   - `stream_live_research` emits `timeline_step` events on real step completion/update and `artifact` events once validated.
   - Zero synthetic timers, zero fake progress messages, zero hidden chain-of-thought dumps.

5. **Security & Multi-Provider Compatibility**:
   - All new LLM inputs (`active_artifacts`, `prior_hypotheses`, `timeline`) pass through `sanitize_external_llm_payload()` when calling any effectively external provider.
   - All calls continue through `is_provider_call_allowed`, `BudgetLimitTracker`, and `build_and_emit_usage`.
