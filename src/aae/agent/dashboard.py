"""LLM-authored dashboard layouts with strictly server-bound tile data."""

from __future__ import annotations

import math
import re
import time
import uuid
from dataclasses import fields
from typing import Any

from aae.agent.artifacts import (
    ChartSpec,
    _clean_text,
    _contains_unsafe_code,
    resolve_verified_rows,
    validate_and_build_plotly_figure,
    validate_chart_text_claims,
)
from aae.agent.evidence import EvidenceStore

MAX_TILES = 6
MAX_CHARTS = 3
_DASHBOARD_RE = re.compile(
    r"\b(?:dashboards?|дашборд\w*|дашбоард\w*|панел\w+ показател\w*|"
    r"інформаційн\w* панел\w*)\b|仪表板", re.IGNORECASE,
)


def requested_dashboard(message: str) -> bool:
    if re.search(
        r"\b(?:no dashboard|without (?:a )?dashboard|без дашборд\w*)\b",
        message, re.IGNORECASE,
    ):
        return False
    return bool(_DASHBOARD_RE.search(message))


def dashboard_response_schema(chart_properties: dict[str, Any]) -> dict[str, Any]:
    """Declarative layout only: no arbitrary figure, code, or cell values."""
    def tile(kind: str, props: dict, required: list[str]) -> dict:
        return {
            "type": "object",
            "properties": {
                "kind": {"type": "string", "enum": [kind]},
                "span": {"type": "integer", "enum": [1, 2]},
                **props,
            },
            "required": ["kind", *required],
            "additionalProperties": False,
        }

    chart = {
        "type": "object",
        "properties": {
            k: v for k, v in chart_properties.items() if k != "target_artifact_id"
        },
        "required": ["chart_type", "data_ref", "source_step_id", "title"],
        "additionalProperties": False,
    }
    return {
        "type": "object",
        "properties": {
            "title": {"type": "string", "minLength": 1, "maxLength": 120},
            "target_artifact_id": {"type": ["string", "null"]},
            "tiles": {
                "type": "array", "minItems": 2, "maxItems": MAX_TILES,
                "items": {"anyOf": [
                    tile("metric", {"evidence_id": {"type": "string"}},
                         ["evidence_id"]),
                    tile("chart", {"chart_spec": chart}, ["chart_spec"]),
                    tile("table", {
                        "data_ref": {"type": "string"},
                        "source_step_id": {"type": "string"},
                        "columns": {
                            "type": "array", "minItems": 1, "maxItems": 8,
                            "items": {"type": "string"},
                        },
                    }, ["data_ref", "source_step_id", "columns"]),
                ]},
            },
        },
        "required": ["title", "tiles"],
        "additionalProperties": False,
    }


def parse_dashboard_spec(raw: Any) -> tuple[dict[str, Any] | None, str | None]:
    """Strictly accept only supported tile recipes and layout metadata."""
    if not isinstance(raw, dict) or set(raw) - {
        "title", "tiles", "target_artifact_id"
    }:
        return None, "dashboard_spec must contain only title, tiles and target ID."
    if _contains_unsafe_code(raw):
        return None, "Dashboard spec rejected: unsafe content."
    title = raw.get("title")
    if not isinstance(title, str) or not title.strip() or len(title) > 120:
        return None, "Dashboard requires a descriptive title (max 120 characters)."
    title = _clean_text(title, 120)
    if not title:
        return None, "Dashboard requires a nonempty descriptive title."
    if re.search(r"(?<![\w])\d+(?:[.,]\d+)?(?![\w])", title):
        return None, "Dashboard title must be descriptive without numeric claims."
    target = raw.get("target_artifact_id")
    if target is not None and (
        not isinstance(target, str) or not target.strip() or len(target) > 100
    ):
        return None, "Invalid dashboard target_artifact_id."
    tiles = raw.get("tiles")
    if not isinstance(tiles, list) or not 2 <= len(tiles) <= MAX_TILES:
        return None, f"Dashboard requires 2–{MAX_TILES} tiles."
    parsed = []
    charts = 0
    metric_ids: set[str] = set()
    for item in tiles:
        if not isinstance(item, dict):
            return None, "Each dashboard tile must be an object."
        kind = item.get("kind")
        if kind not in ("metric", "chart", "table"):
            return None, "Unknown dashboard tile kind."
        span = item.get("span", 1 if kind == "metric" else 2)
        if type(span) is not int or span not in (1, 2):
            return None, "Tile span must be 1 or 2."
        tile = {"kind": kind, "span": span}
        if kind == "metric":
            if set(item) - {"kind", "span", "evidence_id"}:
                return None, "Metric tiles accept only an evidence ID."
            eid = item.get("evidence_id")
            if not isinstance(eid, str) or not eid or len(eid) > 160:
                return None, "Metric tile requires an exact evidence ID."
            if eid in metric_ids:
                return None, "Duplicate metric tiles are not allowed."
            metric_ids.add(eid)
            tile["evidence_id"] = eid
        elif kind == "chart":
            if set(item) - {"kind", "span", "chart_spec"}:
                return None, "Chart tiles accept only a ChartSpec."
            chart_raw = item.get("chart_spec")
            if not isinstance(chart_raw, dict) or set(chart_raw) - {
                f.name for f in fields(ChartSpec)
            } or chart_raw.get("target_artifact_id"):
                return None, "Dashboard chart must contain only ChartSpec fields."
            chart, err = ChartSpec.from_dict(chart_raw)
            if chart is None or err or not chart.source_step_id:
                return None, err or "Dashboard charts require source_step_id."
            charts += 1
            tile["chart_spec"] = chart.to_dict()
        else:
            if set(item) - {"kind", "span", "data_ref", "source_step_id", "columns"}:
                return None, "Table tiles accept only source and column references."
            for key in ("data_ref", "source_step_id"):
                value = item.get(key)
                if not isinstance(value, str) or not value or len(value) > 120:
                    return None, f"Table requires {key}."
                tile[key] = value
            columns = item.get("columns")
            if not isinstance(columns, list) or not 1 <= len(columns) <= 8 or any(
                not isinstance(col, str) or not col for col in columns
            ):
                return None, "Table requires 1–8 exact column names."
            if len(set(columns)) != len(columns):
                return None, "Table column names must be distinct."
            tile["columns"] = list(columns)
        parsed.append(tile)
    if not 1 <= charts <= MAX_CHARTS:
        return None, f"Dashboard requires 1–{MAX_CHARTS} chart tiles."
    return {
        "title": _clean_text(title, 120),
        "target_artifact_id": target,
        "tiles": parsed,
    }, None


def _step_refs(ctx: dict[str, Any], step_id: str) -> list[Any]:
    if not ctx.get("execution_id") or not ctx.get("dataset_fingerprint"):
        return []
    return [
        ref for ref in ctx.get("step_evidence", {}).get(step_id, ())
        if ref.source_step_id == step_id
        and ref.execution_id == ctx["execution_id"]
        and ref.dataset_fingerprint == ctx["dataset_fingerprint"]
    ]


def _numeric(value: Any) -> bool:
    try:
        return (
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and math.isfinite(value)
        )
    except OverflowError:
        return False


def _snapshot(ctx: dict[str, Any], step: str, tool: str) -> dict | None:
    snap = ctx.get("result_snapshots", {}).get(step)
    if not isinstance(snap, dict):
        return None
    if (
        snap.get("execution_id") != ctx.get("execution_id")
        or snap.get("dataset_fingerprint") != ctx.get("dataset_fingerprint")
        or snap.get("dataset") != ctx.get("source_name")
        or snap.get("research_scope") != ctx.get("research_scope")
        or snap.get("tool") != tool
        or not any(ref.source == tool for ref in _step_refs(ctx, step))
    ):
        return None
    return snap


def dashboard_context(ctx: dict[str, Any], *, external: bool) -> dict[str, Any]:
    """Give the planner bounded references, not figures or raw query cells."""
    metrics = []
    sources = []
    # Remote providers get only dataset-wide profile KPIs here. Other
    # aggregate outputs remain governed by the existing sanitization policy.
    public_aggregate_tools = {"profile"}
    for step in reversed(list(ctx.get("step_evidence", {}))):
        for ref in _step_refs(ctx, step):
            if len(metrics) >= 18:
                break
            if _numeric(ref.value) and (
                not external or ref.source in public_aggregate_tools
            ):
                # SQL may contain individually identifying cells. Do not send
                # their value, label or group to a remote planning provider.
                metrics.append({
                    "evidence_id": ref.id,
                    "label": ref.label[:120],
                    "display": ref.display[:80],
                    "metric": ref.metric,
                    "group": ref.group,
                    "unit": ref.unit,
                })
    for step, snap in ctx.get("result_snapshots", {}).items():
        if len(sources) >= 8:
            break
        tool = str(snap.get("tool") or "")
        if _snapshot(ctx, step, tool) is not None:
            columns = list(snap.get("columns") or [])[:40]
            rows = snap.get("rows") or ()
            numeric_columns = [
                col for col in columns
                if any(_numeric(row.get(col)) for row in rows[:200]
                       if isinstance(row, dict))
            ]
            sources.append({
                "data_ref": tool, "source_step_id": step,
                "columns": columns, "numeric_columns": numeric_columns,
            })
    ready = any(source["numeric_columns"] for source in sources)
    return {"metrics": metrics, "sources": sources, "ready": ready}


def _target(
    spec: dict[str, Any], ctx: dict[str, Any],
    active_artifacts: list[dict[str, Any]] | None,
) -> dict | None:
    target = spec.get("target_artifact_id")
    if not target:
        return None
    for artifact in active_artifacts or []:
        if (
            isinstance(artifact, dict)
            and artifact.get("id") == target
            and artifact.get("kind") == "dashboard"
            and ctx.get("dataset_fingerprint")
            and artifact.get("dataset_fingerprint") == ctx["dataset_fingerprint"]
            and artifact.get("dataset") == ctx.get("source_name")
        ):
            return artifact
    return None


def build_dashboard(
    raw: Any,
    ctx: dict[str, Any],
    *,
    active_artifacts: list[dict[str, Any]] | None = None,
) -> tuple[dict[str, Any] | None, str | None]:
    """Build all tiles atomically from verified current-turn evidence/snapshots."""
    spec, error = parse_dashboard_spec(raw)
    if spec is None:
        return None, error
    if spec.get("target_artifact_id") and _target(spec, ctx, active_artifacts) is None:
        return None, "Dashboard target not found for this dataset fingerprint."
    refs = [
        ref for step in ctx.get("step_evidence", {}) for ref in _step_refs(ctx, step)
    ]
    output = []
    for i, tile in enumerate(spec["tiles"], start=1):
        kind = tile["kind"]
        item = {"kind": kind, "span": tile["span"], "id": f"tile_{i}"}
        if kind == "metric":
            matches = [ref for ref in refs if ref.id == tile["evidence_id"]]
            if len(matches) != 1 or not _numeric(matches[0].value):
                return None, f"Tile {i}: metric evidence is missing or nonnumeric."
            ref = matches[0]
            item.update(
                title=ref.label, display=ref.display, value=ref.value,
                metric=ref.metric, group=ref.group, unit=ref.unit,
                evidence_ids=[ref.id], source_step_id=ref.source_step_id,
                data_ref=ref.source, conditions=ref.conditions,
            )
        else:
            chart = None
            if kind == "chart":
                chart, error = ChartSpec.from_dict(tile["chart_spec"])
                if chart is None:
                    return None, error
                step, tool = chart.source_step_id or "", chart.data_ref
                if chart.execution_id and chart.execution_id != ctx.get("execution_id"):
                    return None, f"Tile {i}: chart execution does not match."
            else:
                step, tool = tile["source_step_id"], tile["data_ref"]
            snap = _snapshot(ctx, step, tool)
            if snap is None:
                return None, f"Tile {i}: source lacks current validated evidence."
            rows, error = resolve_verified_rows(tool, ctx, source_step_id=step)
            if not rows or error:
                return None, f"Tile {i}: {error or 'empty snapshot'}."
            step_refs = _step_refs(ctx, step)
            item.update(
                source_step_id=step, data_ref=tool,
                snapshot_rows=len(rows),
                evidence_ids=[ref.id for ref in step_refs[:12]],
            )
            if chart is not None:
                store = EvidenceStore()
                for ref in step_refs:
                    store.register(ref)
                ok, issues, _claims = validate_chart_text_claims(
                    chart, rows, evidence_store=store
                )
                if not ok:
                    return None, f"Tile {i}: {'; '.join(issues)[:400]}"
                figure, error = validate_and_build_plotly_figure(
                    chart, ctx, resolved_rows=rows
                )
                if figure is None or error:
                    return None, f"Tile {i}: {error or 'invalid chart'}."
                item.update(
                    title=chart.title, chart_spec=chart.to_dict(), figure=figure,
                )
            else:
                columns = tile["columns"]
                if any(col not in snap.get("columns", ()) for col in columns):
                    return None, f"Tile {i}: table contains unknown columns."
                item.update(
                    title="Result table",
                    table_data={
                        "columns": columns,
                        "rows": [
                            [row.get(col) for col in columns] for row in rows[:50]
                        ],
                        "row_count": len(rows),
                        "truncated": len(rows) > 50 or len(rows) >= 200,
                    },
                )
        output.append(item)
    return {
        "title": spec["title"], "tiles": output,
        "dataset": ctx.get("source_name"),
        "dataset_fingerprint": ctx.get("dataset_fingerprint"),
        "execution_id": ctx.get("execution_id"),
        "research_scope": ctx.get("research_scope"),
    }, None


def build_dashboard_artifact(
    raw: dict[str, Any], ctx: dict[str, Any],
    active_artifacts: list[dict[str, Any]] | None, change_note: str,
) -> tuple[dict[str, Any] | None, str | None]:
    """Assemble a fresh server version without echoing client tile data."""
    dashboard, error = build_dashboard(raw, ctx, active_artifacts=active_artifacts)
    if dashboard is None:
        return None, error
    previous = _target(raw, ctx, active_artifacts)
    version = 1
    if previous:
        # Client history is used only to select a version number. Never echo
        # client-provided figures or tile data; the UI retains its own history.
        current = previous.get("current_version")
        if type(current) is int and 0 < current < 1_000_000:
            version = current + 1
        else:
            return None, "Invalid existing dashboard version."
    return {
        "id": previous["id"] if previous else f"dashboard_{uuid.uuid4().hex[:12]}",
        "kind": "dashboard",
        "title": dashboard["title"],
        "dataset": dashboard["dataset"],
        "dataset_fingerprint": dashboard["dataset_fingerprint"],
        "current_version": version,
        "versions": [{
            "version": version,
            "created_at": time.time(),
            "change_note": change_note,
            "dashboard": dashboard,
            "verified": True,
            "execution_id": dashboard["execution_id"],
            "dataset": dashboard["dataset"],
            "dataset_fingerprint": dashboard["dataset_fingerprint"],
            "research_scope": dashboard["research_scope"],
        }],
    }, None
