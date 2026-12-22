"""Declarative reports: the LLM selects content, the server resolves evidence."""

from __future__ import annotations

import re
import time
import uuid
from typing import Any

from aae.agent.dashboard import _step_refs, build_dashboard, dashboard_response_schema

_KINDS = ("executive", "findings", "hypotheses", "recommendations", "limitations")


def requested_report(message: str) -> bool:
    if re.search(r"\b(?:without (?:a )?report|no report|без отч[её]т\w*|без звіт\w*)\b",
                 message, re.IGNORECASE):
        return False
    return bool(re.search(
        r"\b(?:reports?|отч[её]т\w*|звіт\w*)\b|报告", message, re.IGNORECASE
    ))


def report_response_schema(chart_properties: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "title": {"type": "string", "maxLength": 120},
            "target_artifact_id": {"type": ["string", "null"]},
            "sections": {
                "type": "array", "minItems": 1, "maxItems": 6,
                "items": {
                    "type": "object",
                    "properties": {
                        "kind": {"type": "string", "enum": list(_KINDS)},
                        "heading": {"type": "string", "maxLength": 120},
                        "evidence_ids": {
                            "type": "array", "maxItems": 8,
                            "items": {"type": "string"},
                        },
                        "commentary": {"type": "string", "maxLength": 600},
                    },
                    "required": ["kind", "heading", "evidence_ids"],
                    "additionalProperties": False,
                },
            },
            "visuals": dashboard_response_schema(chart_properties),
        },
        "required": ["title", "sections"],
        "additionalProperties": False,
    }


def _text(value: Any, limit: int) -> bool:
    return isinstance(value, str) and bool(value.strip()) and len(value) <= limit


def parse_report_spec(raw: Any) -> tuple[dict[str, Any] | None, str | None]:
    if not isinstance(raw, dict) or set(raw) - {
        "title", "sections", "target_artifact_id", "visuals"
    } or not _text(raw.get("title"), 120):
        return None, "Invalid report title or fields."
    target = raw.get("target_artifact_id")
    if target is not None and not _text(target, 120):
        return None, "Invalid report target."
    sections = raw.get("sections")
    if not isinstance(sections, list) or not 1 <= len(sections) <= 6:
        return None, "Report requires one to six sections."
    for section in sections:
        if not isinstance(section, dict) or set(section) - {
            "kind", "heading", "evidence_ids", "commentary"
        }:
            return None, "Invalid report section."
        ids = section.get("evidence_ids")
        kind = section.get("kind")
        if (
            kind not in _KINDS or not _text(section.get("heading"), 120)
            or not isinstance(ids, list) or len(ids) > 8
            or any(not _text(eid, 120) for eid in ids)
            or len(set(ids)) != len(ids)
        ):
            return None, "Invalid report section references."
        if kind in {"executive", "findings"} and not ids:
            return None, "Factual sections need current evidence references."
        if "commentary" in section and not _text(section["commentary"], 600):
            return None, "Invalid report commentary."
    if "visuals" in raw and (
        not isinstance(raw["visuals"], dict)
        or raw["visuals"].get("target_artifact_id")
    ):
        return None, "Report visuals must be freshly designed."
    return raw, None


def build_report(
    raw: Any, ctx: dict[str, Any], active_artifacts: list[dict[str, Any]] | None,
) -> tuple[dict[str, Any] | None, str | None]:
    spec, error = parse_report_spec(raw)
    if spec is None:
        return None, error
    if not ctx.get("execution_id") or not ctx.get("dataset_fingerprint"):
        return None, "Current report provenance missing."
    refs = [
        ref for step in ctx.get("step_evidence", {}) for ref in _step_refs(ctx, step)
    ]
    sections = []
    for section in spec["sections"]:
        rows = []
        for eid in section["evidence_ids"]:
            matches = [ref for ref in refs if ref.id == eid]
            if len(matches) != 1:
                return None, f"Report evidence missing or ambiguous: {eid}"
            ref = matches[0]
            rows.append({
                "id": ref.id, "label": ref.label, "display": ref.display,
                "source_step_id": ref.source_step_id, "source": ref.source,
                "metric": ref.metric, "group": ref.group, "unit": ref.unit,
                "conditions": ref.conditions,
            })
        sections.append({
            "kind": section["kind"], "heading": section["heading"],
            "evidence": rows, "commentary": section.get("commentary", ""),
        })
    if not any(s["evidence"] for s in sections):
        return None, "Report requires current analytical evidence."
    visuals = None
    if spec.get("visuals"):
        visuals, error = build_dashboard(spec["visuals"], ctx)
        if visuals is None:
            return None, error
    target = spec.get("target_artifact_id")
    matches = [
        a for a in active_artifacts or []
        if isinstance(a, dict) and a.get("id") == target
        and a.get("kind") == "report"
        and a.get("dataset_fingerprint") == ctx["dataset_fingerprint"]
        and a.get("dataset") == ctx.get("source_name")
    ] if target else []
    if target and len(matches) != 1:
        return None, "Report target does not belong to the current dataset."
    version = matches[0].get("current_version") if matches else 0
    if type(version) is not int or not 0 <= version < 1_000_000:
        return None, "Invalid report version."
    selected_ids = {row["id"] for section in sections for row in section["evidence"]}
    checked = []
    for h in (ctx.get("report_hypotheses") or [])[-6:]:
        ids = h.get("evidence_ids") or []
        if (
            h.get("status") in {"criterion_met", "criterion_not_met"}
            and ids and set(ids) <= selected_ids
        ):
            checked.append({
                "text": h.get("text", ""), "status": h["status"],
                "criterion": h.get("criterion"), "evidence_ids": ids,
                "interpretation": "exploratory_descriptive_comparison",
            })
    report = {
        "checked_hypotheses": checked,
        "title": spec["title"], "sections": sections, "visuals": visuals,
        "execution_id": ctx["execution_id"], "dataset": ctx.get("source_name"),
        "dataset_fingerprint": ctx["dataset_fingerprint"],
        "research_scope": ctx.get("research_scope"),
    }
    return {
        "id": target or f"report_{uuid.uuid4().hex[:12]}",
        "title": spec["title"], "kind": "report",
        "dataset": report["dataset"],
        "dataset_fingerprint": report["dataset_fingerprint"],
        "current_version": version + 1,
        "versions": [{
            "version": version + 1, "created_at": time.time(),
            "change_note": "Evidence-bound analytical report",
            "report": report, "verified": False,
            "execution_id": report["execution_id"],
            "dataset": report["dataset"],
            "dataset_fingerprint": report["dataset_fingerprint"],
            "research_scope": report["research_scope"],
        }],
    }, None
