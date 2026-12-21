"""LLM-first multi-step research loop (observe -> decide -> act)."""

from __future__ import annotations

import json
import re
from typing import Any

from aae.agent.tools import TOOL_SCHEMAS
from aae.llm import LLMProvider
from aae.llm.models import LLMRequest

_CODE_FENCE_RE = re.compile(r"```(?:json)?\s*([\s\S]*?)```", re.IGNORECASE)

_ALLOWED_ACTIONS: frozenset[str] = frozenset({"call_tool", "clarify", "finish"})

_RESEARCH_PROMPT = (
    "You are an autonomous data analyst conducting a multi-step investigation. "
    "Inspect ONLY the provided table schema metadata, prior tool observations "
    "(including structured results under observations[i].data), "
    "and conversation history (never raw rows). "
    "Decide the single best NEXT action and respond ONLY with a JSON object:\n"
    '  {"action": "call_tool", "tool": "<allowlisted_tool>", '
    '"params": {...}, "reason": "<brief rationale>"}\n'
    '  {"action": "clarify", "question": "<specific question for the user>"}\n'
    '  {"action": "finish", "reason": "<why evidence is sufficient>"}\n'
    'Use \'text_to_sql\' with {"question": "..."} when custom aggregations, '
    "JOINs, filters, or window queries are needed; it validates and self-corrects "
    "SQL automatically. "
    "Prefer calling tools to verify hypotheses before finishing. "
    "Never repeat an identical (tool, params) call already in observations. "
    "Adapt strictly to the actual column names and domain of this dataset."
)


def parse_research_step(
    raw_text: str,
) -> tuple[dict[str, Any] | None, str | None]:
    """Parse a single structured research decision JSON object from LLM output."""
    text = raw_text.strip()
    if not text:
        return None, "Empty LLM research decision."

    fenced = _CODE_FENCE_RE.search(text)
    if fenced:
        text = fenced.group(1).strip()

    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start == -1 or end <= start:
            return None, "LLM research step did not return a JSON object."
        try:
            parsed = json.loads(text[start : end + 1])
        except json.JSONDecodeError as exc:
            return None, f"LLM research step JSON decode error: {exc}"

    if not isinstance(parsed, dict):
        return None, "LLM research decision must be a JSON object."

    action = str(parsed.get("action", "")).strip().lower()
    if action not in _ALLOWED_ACTIONS:
        allowed = ", ".join(sorted(_ALLOWED_ACTIONS))
        return None, f"Unsupported action '{action}'. Allowed: {allowed}."

    if action == "call_tool":
        tool = parsed.get("tool")
        if not isinstance(tool, str) or not tool.strip():
            return None, "'call_tool' requires a non-empty string 'tool'."
        params = parsed.get("params")
        if params is not None and not isinstance(params, dict):
            return None, "'params' must be a JSON object."
        return {
            "action": "call_tool",
            "tool": tool.strip().lower(),
            "params": params or {},
            "reason": str(parsed.get("reason", "")).strip()[:240],
        }, None

    if action == "clarify":
        question = parsed.get("question")
        if not isinstance(question, str) or not question.strip():
            return None, "'clarify' requires a non-empty 'question'."
        return {
            "action": "clarify",
            "question": question.strip()[:500],
            "reason": str(parsed.get("reason", "")).strip()[:240],
        }, None

    return {
        "action": "finish",
        "reason": str(parsed.get("reason", "")).strip()[:240],
    }, None


def call_signature(tool: str, params: dict[str, Any]) -> str:
    """Return a canonical signature to prevent duplicate identical tool calls."""
    return f"{tool.strip().lower()}:{json.dumps(params, sort_keys=True, default=str)}"


def _compact_tool_catalog() -> dict[str, str]:
    catalog: dict[str, str] = {}
    for name, meta in TOOL_SCHEMAS.items():
        props = meta["parameters"].get("properties", {})
        param_names = ", ".join(props.keys())
        desc = str(meta["description"]).split(".", 1)[0]
        catalog[name] = f"{desc} (params: {param_names})" if param_names else desc
    return catalog


def decide_next_research_step(
    provider: LLMProvider,
    *,
    message: str,
    schema: dict[str, Any],
    tables_schema: dict[str, dict[str, Any]] | None = None,
    observations: list[dict[str, Any]],
    history: list[dict[str, str]],
    prior_errors: list[str] | None = None,
    timeout_s: float = 30.0,
    cancel_event: Any = None,
    allow_external: bool = False,
    usage_sink: Any = None,
    limit_tracker: Any = None,
    max_output_tokens: int | None = None,
) -> tuple[dict[str, Any] | None, str | None]:
    """Ask the LLM to decide the next step in the multi-step research loop."""
    import time

    from aae.llm.security import (
        build_and_emit_usage,
        is_provider_call_allowed,
        is_provider_external_effective,
        sanitize_external_llm_payload,
    )

    allowed, block_reason = is_provider_call_allowed(
        provider, allow_external=allow_external
    )
    if not allowed:
        return None, block_reason or "LLM provider is blocked."
    if cancel_event is not None and cancel_event.is_set():
        return None, "Research step cancelled."

    payload: dict[str, Any] = {
        "question": message[:600],
        "observations": observations[-6:],
        "history": history[-4:],
        "available_tools": _compact_tool_catalog(),
    }
    # Avoid duplicating the primary table schema when tables_schema is present.
    if tables_schema:
        payload["available_tables"] = tables_schema
    else:
        payload["schema"] = schema
    if prior_errors:
        payload["errors_to_fix"] = prior_errors[-3:]

    outbound_payload = (
        sanitize_external_llm_payload(payload)
        if is_provider_external_effective(provider)
        else payload
    )
    if limit_tracker is not None:
        try:
            limit_tracker.check_before_call(
                provider=provider,
                prompt=_RESEARCH_PROMPT,
                payload=outbound_payload,
                max_output_tokens=max_output_tokens or 128,
            )
        except Exception as exc:
            return None, f"LLM research blocked by limit: {exc}"

    started_at = time.perf_counter()
    try:
        response = provider.generate(
            LLMRequest(
                task_type="agent_research_step",
                prompt=_RESEARCH_PROMPT,
                payload=outbound_payload,
                timeout_s=timeout_s,
                num_predict=max_output_tokens or 128,
                max_tokens=max_output_tokens or 128,
                num_ctx=4096,
                keep_alive="10m",
                cancel_event=cancel_event,
            )
        )
    except Exception as exc:
        build_and_emit_usage(
            provider,
            None,
            started_at=started_at,
            usage_sink=usage_sink,
            limit_tracker=limit_tracker,
            synthesis_mode="agent_research_step",
            verified=False,
            fallback_reason=str(exc),
        )
        return None, f"LLM research error ({type(exc).__name__}): {exc}"

    build_and_emit_usage(
        provider,
        response,
        started_at=started_at,
        usage_sink=usage_sink,
        limit_tracker=limit_tracker,
        synthesis_mode="agent_research_step",
        verified=True,
    )
    return parse_research_step(response.text)
