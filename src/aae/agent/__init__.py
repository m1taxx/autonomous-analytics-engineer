"""Bounded agentic analytics engine with typed tools and Evidence References."""

from aae.agent.evidence import (
    EvidenceStore,
    populate_evidence_from_payload,
    resolve_evidence_refs,
)
from aae.agent.graph import (
    build_agent_graph,
    run_agent_turn,
    stream_agent_events,
    stream_agent_live,
)
from aae.agent.handlers import TOOL_HANDLERS
from aae.agent.live_research import run_live_research_turn, stream_live_research
from aae.agent.models import (
    AgentLimits,
    EvidenceRef,
    ExecutionBudget,
    PlannedToolCall,
    ToolExecutionRecord,
    ValidationCheck,
    normalize_research_mode,
    research_mode_limits,
)
from aae.agent.planner import parse_llm_tool_plan, plan_with_llm
from aae.agent.research import (
    call_signature,
    decide_next_research_step,
    parse_research_step,
)
from aae.agent.research_runner import ResearchLoopResult, run_research_loop
from aae.agent.schema import (
    build_table_schema_metadata,
    build_warehouse_schema_metadata,
)
from aae.agent.synthesis import SynthesisResult, synthesize_research_answer
from aae.agent.text_to_sql import (
    TextToSQLResult,
    extract_sql_text,
    run_text_to_sql,
)
from aae.agent.tools import TOOL_SCHEMAS, validate_tool_call
from aae.agent.validator import (
    validate_agent_results,
    validate_synthesized_text,
    verify_claims_with_context,
    verify_numeric_claims,
)

__all__ = [
    "AgentLimits",
    "EvidenceRef",
    "EvidenceStore",
    "ExecutionBudget",
    "PlannedToolCall",
    "ResearchLoopResult",
    "SynthesisResult",
    "TOOL_HANDLERS",
    "TOOL_SCHEMAS",
    "TextToSQLResult",
    "ToolExecutionRecord",
    "ValidationCheck",
    "build_agent_graph",
    "build_table_schema_metadata",
    "build_warehouse_schema_metadata",
    "call_signature",
    "decide_next_research_step",
    "extract_sql_text",
    "normalize_research_mode",
    "parse_llm_tool_plan",
    "parse_research_step",
    "plan_with_llm",
    "populate_evidence_from_payload",
    "research_mode_limits",
    "resolve_evidence_refs",
    "run_agent_turn",
    "run_live_research_turn",
    "run_research_loop",
    "run_text_to_sql",
    "stream_agent_events",
    "stream_agent_live",
    "stream_live_research",
    "synthesize_research_answer",
    "validate_agent_results",
    "validate_synthesized_text",
    "verify_claims_with_context",
    "verify_numeric_claims",
    "validate_tool_call",
]
