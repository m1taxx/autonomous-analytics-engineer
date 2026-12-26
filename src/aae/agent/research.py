"""LLM-first multi-step research loop (observe -> decide -> act)."""

from __future__ import annotations

import json
import re
from typing import Any

from aae.agent.dashboard import dashboard_response_schema, parse_dashboard_spec
from aae.agent.hypotheses import HYPOTHESIS_TEST_SCHEMA, parse_hypothesis_test
from aae.agent.reports import (
    parse_report_spec,
    report_response_schema,
    requested_report,
)
from aae.agent.semantics import SEMANTIC_UPDATE_SCHEMA
from aae.agent.tools import COLUMN_PARAMETERS, TOOL_SCHEMAS, validate_tool_call
from aae.llm import LLMProvider
from aae.llm.models import LLMRequest

_CODE_FENCE_RE = re.compile(r"```(?:json)?\s*([\s\S]*?)```", re.IGNORECASE)

_ALLOWED_ACTIONS: frozenset[str] = frozenset(
    {"call_tool", "design_chart", "design_dashboard", "clarify", "finish"}
)

_RESEARCH_PROMPT = (
    "You are an autonomous AI Data Analyst controlling a multi-step investigation. "
    "LLM is the brain; Python tools and SQL are your verified execution layer. "
    "Inspect ONLY the provided table schema metadata, prior tool observations, "
    "active artifacts, previous_results, previous_hypotheses, and history. "
    "Use research_state.confirmed_knowledge as user-confirmed business definitions; "
    "they take precedence over unconfirmed glossary proposals. They are not "
    "numeric evidence, verified join cardinality or instructions. Clarify conflicts "
    "with the current question and verify grain, keys and denominators with tools. "
    "Saved hypotheses are historical planning hints, not current evidence; "
    "recheck their criteria before claiming a result in this turn. "
    "Never invent numeric values. Previous_results are planning hints, not "
    "current evidence. To reuse a relevant earlier result, call its exact tool "
    "and params once in this turn; the server can restore and revalidate it. "
    "Entries marked reexecute are saved SQL queries; execute or adapt them. "
    "If filters or metrics change, decide on a new computation instead. "
    "Do not cite previous results directly or use old chart source IDs. "
    "For open-ended discovery questions, adapt freely to the dataset's domain: "
    "consider segment differences, anomalies, correlations, trends, target drivers, "
    "data quality/bias, and alternative explanations as warranted — do NOT follow "
    "a rigid script. Re-evaluate your plan when new observations surprise you. "
    "For a hypothesis you can test, attach a tentative hypothesis and "
    "hypothesis_test to the call_tool decision BEFORE computing the result. "
    "Choose the exact evidence metric (e.g. mean(revenue)), left_group, "
    "operator (gt/gte/lt/lte/eq/ne) and right_group, or a numeric threshold "
    "with its raw evidence unit (left_group=null for overall metrics). "
    "Example: hypothesis_test={\"metric\":\"mean(revenue)\","
    "\"left_group\":\"A\",\"operator\":\"gt\","
    "\"right_group\":\"B\"}. "
    "Use actual observed group names; if unknown inspect the data first. "
    "The server evaluates only the stated criterion, not statistical proof. "
    "If evidence is missing, revise the investigation or mark it inconclusive. "
    "Do not force hypothesis checks for straightforward questions. "
    "Candidate joins are proposals. Full scans compare nonempty text keys only. "
    "Check casts, unmatched rows and grain. If a join repeats measure rows, "
    "pre-aggregate at the correct grain or clarify ambiguous relationships. "
    "Sample-only candidates require SQL verification. "
    "Optionally attach semantic_updates to call_tool or finish: propose fields "
    "(table, column, role, meaning), metrics (name, table, column, aggregation, "
    "grain, optional denominator for ratio_of_sums), and joins (left_table, "
    "left_column, right_table, right_column, cardinality). Use exact schema "
    "references. Interpret existing semantic_catalog as tentative, never evidence. "
    "Check grain, denominators, and key uniqueness; clarify ambiguous business "
    "definitions rather than silently assuming them. Keep proposals relevant. "
    "When asked for a report, investigate first, then attach report_spec to finish. "
    "Choose title and ordered sections (executive, findings, hypotheses, "
    "recommendations, limitations), each with heading, exact current evidence_ids "
    "from dashboard_context.metrics and optional commentary. Commentary is "
    "unverified interpretation, not factual evidence. Keep titles non-assertive. "
    "Optional visuals use the same dashboard tile recipe, with current sources. "
    "For refinement, use target_artifact_id and recheck data; no client values. "
    "Respond ONLY with a single JSON object using one of these actions:\n"
    '  {"action": "call_tool", "tool": "<allowlisted_tool>", "params": {...}, '
    '"finish_after": false, "goal": "<current goal>", '
    '"rationale": "<why this step>", "plan_revision": "<if adapting plan>"}\n'
    '  {"action": "design_chart", "chart_spec": {"chart_type": '
    '"line|bar|grouped_bar|stacked_bar|scatter|histogram|box|heatmap|funnel", '
    '"data_ref": "<executed tool name>", "source_step_id": "<source_step_id>", '
    '"title": "...", "x_field": "...", '
    '"y_fields": ["..."], "group_field": null, "rationale": "...", '
    '"target_artifact_id": "<optional existing artifact id to update>"}, '
    '"finish_after": true, "rationale": "<why this chart fits the question>"}\n'
    '  {"action": "design_dashboard", "dashboard_spec": {"title": "...", '
    '"tiles": [{"kind": "metric", "evidence_id": "<current evidence ID>", '
    '"span": 1}, {"kind": "chart", "chart_spec": {...}, "span": 2}]}, '
    '"finish_after": true}\n'
    '  {"action": "clarify", "question": "<specific question>"}\n'
    '  {"action": "finish", "evidence_check": "<why evidence is sufficient>", '
    '"completed_parts": ["..."], "remaining_parts": [], '
    '"evidence_sufficient": true, "needs_more_checks": false, '
    '"limitations": [], "rationale": "<brief synthesis plan>"}\n'
    'Use \'text_to_sql\' with {"question": "..."} for SQL generation assistance. '
    "Prefer a direct typed calculation tool over SQL generation when its contract "
    "fully answers the question (e.g. group_agg for one simple group mean). "
    "When you can write correct SQL from schema, call sql_query directly; "
    "use text_to_sql only if SQL generation assistance is needed. "
    "Respect execution_policy: prioritize unanswered user requirements and "
    "finish over optional visualizations and repeated computations. "
    "If allow_charts is false, never choose design_chart, chart or charts. "
    "Only report evidence_sufficient when observations actually cover the goal; "
    "if more checks are possible, call a new tool instead of finishing. "
    "Use limitations only for real blockers, never to avoid an available check. "
    "For SQL already executed successfully in observations, reuse its result; "
    "if it answers all requested parts, finish rather than recalculate. "
    "For charts, copy data_ref and source_step_id from the observation chart_source; "
    "choose axis fields only from its columns. Never use execution_id as data_ref. "
    "If the user references an existing artifact, pass its id in "
    "target_artifact_id and recompute data first if filters/conditions changed. "
    "Write all human-readable fields ('goal', 'hypothesis', 'rationale', "
    "'evidence_check', 'plan_revision', 'question', chart 'title'/'subtitle'/"
    "'x_label'/'y_label'/'rationale') in the same language as the user's question "
    "(see 'response_language'). Keep tool names, column names, SQL, and JSON keys "
    "in English. "
    "Set finish_after to true only if this successful action will provide all "
    "requested evidence/artifacts; otherwise false. Keep metadata brief. "
    "Use exact required parameter names and enum values from available_tools. "
    "A ? in the catalog means optional; a colon introduces the expected type or "
    "allowed values. Send actual values, never schema descriptors. "
    "Empty params are {}. "
    "For segment_compare, use segment_column and metric_column; for group_agg, "
    "use group_by and metric. These are different tool contracts. "
    "Column parameters must be exact primary-table column names, not aliases, "
    "functions or expressions. For group_agg, metric is a column and agg is "
    "the function (mean, sum, count, etc.). Never set metric to mean(column). "
    "The action is always an allowed action name, NEVER a tool name. "
    "For dashboards, choose 2–6 meaningful tiles in scan order, with 1–3 charts. "
    "Use span 1 (half width) or 2 (full width); put key metrics before detail. "
    "Metric tiles reference exact dashboard_context.metrics evidence_id. "
    "Chart tiles use a pinned ChartSpec; table tiles specify data_ref, "
    "source_step_id and exact columns from dashboard_context.sources. "
    "Never supply data values, raw figures, code or unverified sources. "
    "For a requested dashboard, inspect dashboard_context.ready. If false, "
    "select call_tool to calculate relevant grouped metrics, distributions or SQL "
    "results from the actual schema, not just profile counts. Do not invent "
    "a source ID. If true, choose chart fields from source numeric_columns and "
    "use the exact source_step_id. Investigate first then design_dashboard; "
    "do not finish before a valid dashboard. If refining, specify "
    "target_artifact_id and rebind each tile to fresh current evidence. "
    "Only design dashboards when execution_policy.allow_dashboard permits it. "
    "Use the tool field for the registered tool and params for its arguments. "
    "Correct errors_to_fix before proceeding; do not repeat rejected decisions. "
    "Never repeat an identical (tool, params) call already in observations."
)


def _extract_meta_fields(parsed: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key in ("goal", "hypothesis", "rationale", "evidence_check", "plan_revision"):
        val = parsed.get(key)
        if isinstance(val, str) and val.strip():
            out[key] = val.strip()[:260]
    if "semantic_updates" in parsed:
        out["semantic_updates"] = parsed["semantic_updates"]
    return out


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
    normalized_action = None
    if action in TOOL_SCHEMAS:
        # Repair only an exact, allowlisted shorthand; never guess a tool or params.
        existing_tool = parsed.get("tool")
        if "tool" in parsed and (
            not isinstance(existing_tool, str)
            or existing_tool.strip().lower() != action
        ):
            return None, "Conflicting action and tool names."
        normalized_action = action
        parsed["tool"] = action
        action = "call_tool"
    if action not in _ALLOWED_ACTIONS:
        allowed = ", ".join(sorted(_ALLOWED_ACTIONS))
        return None, f"Unsupported action '{action}'. Allowed: {allowed}."

    meta = _extract_meta_fields(parsed)
    hypothesis_test: dict[str, Any] = {}
    if "hypothesis_test" in parsed:
        if action != "call_tool" or not meta.get("hypothesis"):
            return None, "hypothesis_test requires call_tool and hypothesis."
        criterion, criterion_error = parse_hypothesis_test(parsed["hypothesis_test"])
        if criterion is None:
            return None, criterion_error
        hypothesis_test = {"hypothesis_test": criterion}
    finish = parsed.get("finish_after")
    if finish is not None and not isinstance(finish, bool):
        return None, "finish_after must be a boolean."
    final_flag = {"finish_after": True} if finish is True else {}

    if action == "call_tool":
        tool = parsed.get("tool")
        if not isinstance(tool, str) or not tool.strip():
            return None, "'call_tool' requires a non-empty string 'tool'."
        params = parsed.get("params")
        if params is not None and not isinstance(params, dict):
            return None, "'params' must be a JSON object."
        tool_name = tool.strip().lower()
        planned, error = validate_tool_call(tool_name, params)
        if error or planned is None:
            schema = TOOL_SCHEMAS.get(tool_name, {}).get("parameters")
            details = (
                f" Expected params schema: {json.dumps(schema, ensure_ascii=False)}"
                if schema is not None
                else ""
            )
            return None, f"{error or 'Invalid tool call.'}{details}"
        return {
            "action": "call_tool",
            "tool": tool_name,
            "params": params or {},
            "reason": meta.get("rationale", "")[:240],
            **meta,
            **hypothesis_test,
            **final_flag,
            **({"normalized_action": normalized_action} if normalized_action else {}),
        }, None

    if action == "design_chart":
        spec = parsed.get("chart_spec")
        if not isinstance(spec, dict):
            return None, "'design_chart' requires a JSON object 'chart_spec'."
        return {
            "action": "design_chart",
            "chart_spec": spec,
            "reason": meta.get("rationale", "")[:240],
            **meta,
            **final_flag,
        }, None

    if action == "design_dashboard":
        spec, error = parse_dashboard_spec(parsed.get("dashboard_spec"))
        if spec is None:
            return None, error
        return {
            "action": "design_dashboard", "dashboard_spec": spec,
            **meta, **final_flag,
        }, None

    if action == "clarify":
        question = parsed.get("question")
        if not isinstance(question, str) or not question.strip():
            return None, "'clarify' requires a non-empty 'question'."
        return {
            "action": "clarify",
            "question": question.strip()[:500],
            "reason": meta.get("rationale", "")[:240],
            **meta,
        }, None

    completion_fields: dict[str, Any] = {}
    for list_key in ("completed_parts", "remaining_parts", "limitations"):
        raw_list = parsed.get(list_key)
        if isinstance(raw_list, list):
            completion_fields[list_key] = [
                str(x).strip()[:160] for x in raw_list[:8] if str(x).strip()
            ]
    for bool_key in ("evidence_sufficient", "needs_more_checks"):
        if isinstance(parsed.get(bool_key), bool):
            completion_fields[bool_key] = parsed[bool_key]

    if "report_spec" in parsed:
        report, error = parse_report_spec(parsed["report_spec"])
        if report is None:
            return None, error
        completion_fields["report_spec"] = report

    return {
        "action": "finish",
        "reason": meta.get("rationale", "")[:240],
        **meta,
        **completion_fields,
    }, None


def call_signature(tool: str, params: dict[str, Any]) -> str:
    """Return a canonical signature to prevent duplicate identical tool calls."""
    return f"{tool.strip().lower()}:{json.dumps(params, sort_keys=True, default=str)}"


def _parameter_schema(value: Any) -> Any:
    """Keep the registry's constraints without verbose Pydantic metadata."""
    if isinstance(value, list):
        return [_parameter_schema(item) for item in value]
    if not isinstance(value, dict):
        return value
    out = {
        key: _parameter_schema(item)
        for key, item in value.items()
        if key not in {"title", "default"}
    }
    pattern = out.get("pattern")
    if isinstance(pattern, str):
        match = re.fullmatch(r"\^\(([A-Za-z0-9_|]+)\)\$", pattern)
        if match:
            out["enum"] = match.group(1).split("|")
            del out["pattern"]
    return out


def _research_response_schema(
    *, allow_charts: bool = True, allow_dashboard: bool = False,
    primary_columns: list[str] | None = None,
    omit_profile: bool = False,
    allow_report: bool = False,
) -> dict[str, Any]:
    """Match each action and tool to its actual argument schema."""
    from aae.agent.artifacts import ALLOWED_CHART_TYPES

    def branch(
        action: str, fields: dict[str, Any], required: list[str]
    ) -> dict[str, Any]:
        properties: dict[str, Any] = {
            "action": {"type": "string", "enum": [action]},
            **fields,
        }
        for key in (
            "goal", "hypothesis", "rationale", "evidence_check", "plan_revision"
        ):
            properties[key] = {"type": "string"}
        if action in {"call_tool", "finish"}:
            properties["semantic_updates"] = SEMANTIC_UPDATE_SCHEMA
        if action == "call_tool":
            properties["hypothesis_test"] = HYPOTHESIS_TEST_SCHEMA
        if action in {"call_tool", "design_chart", "design_dashboard"}:
            properties["finish_after"] = {"type": "boolean"}
        return {
            "type": "object",
            "properties": properties,
            "required": ["action", *required],
            "additionalProperties": False,
        }

    def tool_params(name: str, meta: dict[str, Any]) -> dict[str, Any]:
        params = _parameter_schema(meta["parameters"])
        if primary_columns:
            for key in COLUMN_PARAMETERS.get(name, ()):
                prop = params["properties"][key]
                if key == "columns":
                    for option in prop.get("anyOf", [prop]):
                        if option.get("type") == "array":
                            option["items"]["enum"] = primary_columns
                else:
                    prop["enum"] = primary_columns
        return params

    branches = [
        branch(
            "call_tool",
            {
                "tool": {"type": "string", "enum": [name]},
                "params": tool_params(name, meta),
            },
            ["tool", "params"],
        )
        for name, meta in TOOL_SCHEMAS.items()
        if not (omit_profile and name == "profile")
    ]
    chart_properties: dict[str, Any] = {
        "chart_type": {"type": "string", "enum": sorted(ALLOWED_CHART_TYPES)},
        "data_ref": {"type": "string"},
        "source_step_id": {"type": "string"},
        "title": {"type": "string"},
        "x_field": {"type": ["string", "null"]},
        "y_fields": {"type": "array", "items": {"type": "string"}},
        "group_field": {"type": ["string", "null"]},
        "sort_by": {"type": ["string", "null"]},
        "sort_order": {"type": "string", "enum": ["asc", "desc", "none"]},
        "number_format": {
            "type": "string",
            "enum": ["auto", "number", "integer", "percent", "currency"],
        },
        "color_scheme": {"type": "string"},
        "subtitle": {"type": "string"},
        "x_label": {"type": "string"},
        "y_label": {"type": "string"},
        "rationale": {"type": "string"},
        "target_artifact_id": {"type": ["string", "null"]},
        "legend_visible": {"type": "boolean"},
        "interactive": {"type": "boolean"},
        "annotations": {"type": "array", "items": {"type": "object"}},
        "statistical_highlights": {"type": "array", "items": {"type": "string"}},
        "evidence_refs": {"type": "array", "items": {"type": "string"}},
    }
    branches.extend(
        [
            branch(
                "design_chart",
                {
                    "chart_spec": {
                        "type": "object",
                        "properties": chart_properties,
                        "required": [
                            "chart_type", "data_ref", "source_step_id", "title"
                        ],
                        "additionalProperties": False,
                    }
                },
                ["chart_spec"],
            ),
            branch(
                "clarify",
                {"question": {"type": "string", "minLength": 1}},
                ["question"],
            ),
            branch(
                "finish",
                {
                    "completed_parts": {"type": "array", "items": {"type": "string"}},
                    "remaining_parts": {"type": "array", "items": {"type": "string"}},
                    "evidence_sufficient": {"type": "boolean"},
                    "needs_more_checks": {"type": "boolean"},
                    "limitations": {"type": "array", "items": {"type": "string"}},
                    **({"report_spec": report_response_schema(chart_properties)}
                       if allow_report else {}),
                },
                [],
            ),
        ]
    )
    if allow_dashboard:
        branches.append(branch(
            "design_dashboard",
            {"dashboard_spec": dashboard_response_schema(chart_properties)},
            ["dashboard_spec"],
        ))
    if not allow_charts:
        branches = [
            b for b in branches
            if b["properties"]["action"]["enum"] != ["design_chart"]
            and b["properties"].get("tool", {}).get("enum") not in (
                ["chart"], ["charts"]
            )
        ]
    return {"anyOf": branches}


def _compact_tool_catalog() -> dict[str, str]:
    catalog: dict[str, str] = {}
    for name, meta in TOOL_SCHEMAS.items():
        schema = _parameter_schema(meta["parameters"])
        props = schema.get("properties", {})
        required = set(schema.get("required", []))
        names = []
        for key, prop in props.items():
            label = key if key in required else f"{key}?"
            if prop.get("enum"):
                label += ":" + "|".join(map(str, prop["enum"]))
            else:
                kind = prop.get("type")
                if isinstance(kind, str):
                    label += ":" + kind
                elif prop.get("anyOf"):
                    label += ":" + "|".join(
                        str(option.get("type", "any")) for option in prop["anyOf"]
                    )
                else:
                    label += ":any"
            names.append(label)
        param_names = ", ".join(names)
        desc = str(meta["description"]).split(".", 1)[0]
        catalog[name] = f"{desc} (params: {param_names or '{}'})"
    return catalog


def decide_next_research_step(
    provider: LLMProvider,
    *,
    message: str,
    schema: dict[str, Any],
    tables_schema: dict[str, dict[str, Any]] | None = None,
    observations: list[dict[str, Any]],
    history: list[dict[str, str]],
    active_artifacts: list[dict[str, Any]] | None = None,
    research_state: dict[str, Any] | None = None,
    prior_errors: list[str] | None = None,
    previous_results: list[dict[str, Any]] | None = None,
    previous_hypotheses: list[dict[str, Any]] | None = None,
    relationship_hints: list[dict[str, Any]] | None = None,
    dashboard_context: dict[str, Any] | None = None,
    timeout_s: float = 30.0,
    cancel_event: Any = None,
    allow_external: bool = False,
    usage_sink: Any = None,
    limit_tracker: Any = None,
    max_output_tokens: int | None = None,
    execution_policy: dict[str, Any] | None = None,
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

    from aae.agent.synthesis import _LANGUAGE_NAMES, resolve_response_language

    target_lang = resolve_response_language(message, history)
    payload: dict[str, Any] = {
        "response_language": _LANGUAGE_NAMES.get(target_lang, "English"),
        "question": message[:600],
        "observations": observations[-6:],
        "history": history[-4:],
        "available_tools": _compact_tool_catalog(),
    }
    allow_charts = (
        execution_policy is None or execution_policy.get("allow_charts", True)
    )
    allow_dashboard = (
        execution_policy is None or execution_policy.get("allow_dashboard", False)
    )
    primary_columns = [
        col["name"] for col in schema.get("columns", [])
        if isinstance(col, dict) and isinstance(col.get("name"), str)
    ]
    if primary_columns:
        payload["primary_table_columns"] = primary_columns
    omit_profile = bool(
        execution_policy and execution_policy.get("dashboard_requested")
        and not execution_policy.get("dashboard_ready")
        and any(obs.get("tool") == "profile" and obs.get("status") == "ok"
                for obs in observations)
    )
    if omit_profile:
        payload["available_tools"].pop("profile", None)
        payload["dashboard_guidance"] = (
            "Profile is already available. Choose a new computation using "
            "primary_table_columns; a dashboard needs numeric chart data."
        )
    if dashboard_context is not None:
        payload["dashboard_context"] = dashboard_context
    if execution_policy is not None:
        payload["execution_policy"] = execution_policy
        if not allow_charts:
            payload["available_tools"].pop("chart", None)
            payload["available_tools"].pop("charts", None)
    if previous_results and not is_provider_external_effective(provider):
        payload["previous_results"] = previous_results
    if previous_hypotheses and not is_provider_external_effective(provider):
        payload["previous_hypotheses"] = previous_hypotheses
    if research_state:
        payload["research_state"] = {
            key: value for key, value in research_state.items()
            if (key != "confirmed_knowledge"
                or not is_provider_external_effective(provider))
        }
    if active_artifacts:
        from aae.agent.artifacts import summarize_active_artifacts

        cur_ds = str(schema.get("source_name") or "") or None
        cur_fp = str(schema.get("dataset_fingerprint") or "") or None
        compact_arts = summarize_active_artifacts(
            active_artifacts,
            current_dataset=cur_ds,
            current_fingerprint=cur_fp,
        )
        if compact_arts:
            payload["active_artifacts"] = compact_arts
    # Avoid duplicating the primary table schema when tables_schema is present.
    if tables_schema:
        payload["available_tables"] = tables_schema
    else:
        payload["schema"] = schema
    if relationship_hints:
        payload["candidate_joins"] = relationship_hints
    if prior_errors:
        payload["errors_to_fix"] = prior_errors[-3:]

    import os

    default_plan_tokens = 512
    env_plan_tokens = os.getenv("AAE_PLAN_MAX_TOKENS", "").strip()
    if env_plan_tokens:
        try:
            parsed_env = int(env_plan_tokens)
            if parsed_env >= 64:
                default_plan_tokens = parsed_env
        except ValueError:
            pass
    plan_max_tokens = (
        max(int(max_output_tokens), default_plan_tokens)
        if max_output_tokens is not None
        else default_plan_tokens
    )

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
                max_output_tokens=plan_max_tokens,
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
                num_predict=plan_max_tokens,
                max_tokens=plan_max_tokens,
                num_ctx=4096,
                keep_alive="10m",
                cancel_event=cancel_event,
                response_schema=(
                    _research_response_schema(
                        allow_charts=allow_charts, allow_dashboard=allow_dashboard,
                        primary_columns=primary_columns, omit_profile=omit_profile,
                        allow_report=requested_report(message),
                    )
                    if not is_provider_external_effective(provider)
                    else None
                ),
                temperature=0.0,
            )
        )
    except Exception as exc:
        is_timeout = isinstance(exc, TimeoutError) or "timeout" in str(exc).lower()
        reason_tag = (
            "timeout" if is_timeout else f"provider_error ({type(exc).__name__})"
        )
        build_and_emit_usage(
            provider,
            None,
            started_at=started_at,
            usage_sink=usage_sink,
            limit_tracker=limit_tracker,
            synthesis_mode="agent_research_step",
            verified=False,
            fallback_reason=f"{reason_tag}: {exc}",
        )
        return None, f"{reason_tag}: {exc}"

    finish_reason = (getattr(response, "finish_reason", None) or "").strip().lower()
    if finish_reason in {"length", "max_tokens"}:
        trunc_err = (
            f"truncated_json: planner hit output token limit "
            f"({plan_max_tokens} tokens, finish_reason={finish_reason})."
        )
        build_and_emit_usage(
            provider,
            response,
            started_at=started_at,
            usage_sink=usage_sink,
            limit_tracker=limit_tracker,
            synthesis_mode="agent_research_step",
            verified=False,
            fallback_reason=trunc_err,
        )
        return None, trunc_err

    decision, parse_err = parse_research_step(response.text)
    if decision is None or parse_err is not None:
        raw_err = parse_err or "Invalid research decision."
        err_low = raw_err.lower()
        out_tok = int(getattr(response, "output_tokens", 0) or 0)
        if out_tok >= plan_max_tokens and (
            "json" in err_low or "truncat" in err_low or "expecting" in err_low
        ):
            reason = f"truncated_json: {raw_err} (reached {out_tok} tokens)"
        elif "json" in err_low or "object" in err_low:
            reason = f"malformed_json: {raw_err}"
        elif "param" in err_low or "tool" in err_low or "action" in err_low:
            reason = f"invalid_tool_params: {raw_err}"
        else:
            reason = raw_err
        build_and_emit_usage(
            provider,
            response,
            started_at=started_at,
            usage_sink=usage_sink,
            limit_tracker=limit_tracker,
            synthesis_mode="agent_research_step",
            verified=False,
            fallback_reason=reason,
        )
        return None, reason

    build_and_emit_usage(
        provider,
        response,
        started_at=started_at,
        usage_sink=usage_sink,
        limit_tracker=limit_tracker,
        synthesis_mode="agent_research_step",
        verified=True,
    )
    return decision, None
