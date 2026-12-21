"""AI Visualization Engine: strictly typed ChartSpec & versioned Artifacts."""

from __future__ import annotations

import json
import math
import re
import time
from dataclasses import dataclass, field
from typing import Any

ALLOWED_CHART_TYPES: frozenset[str] = frozenset(
    {
        "line",
        "bar",
        "grouped_bar",
        "stacked_bar",
        "scatter",
        "histogram",
        "box",
        "heatmap",
        "funnel",
    }
)

_ALLOWED_SORT_ORDERS: frozenset[str] = frozenset({"asc", "desc", "none"})
_ALLOWED_FORMATS: frozenset[str] = frozenset(
    {"number", "integer", "percent", "currency", "auto"}
)

_UNSAFE_RE = re.compile(
    r"(<\s*script|javascript:|vbscript:|data\s*:\s*text/html|"
    r"\bon[a-z]{2,}\s*=|\beval\s*\(|\bexec\s*\(|__import__|document\.|window\.)",
    re.IGNORECASE,
)

_CHART_SPEC_FENCE_RE = re.compile(
    r"```chart[-_]?spec\s*([\s\S]*?)```",
    re.IGNORECASE,
)

_FORMAT_MAP: dict[str, str] = {
    "integer": ",.0f",
    "percent": ".1%",
    "currency": "$,.2f",
    "number": ",.2f",
    "auto": "",
}

_PALETTES: dict[str, list[str]] = {
    "violet": ["#9b7fe8", "#7653aa", "#91c5b5", "#d8ae83", "#98b4e8"],
    "slate": ["#94a3b8", "#64748b", "#9b7fe8", "#67b7a4", "#d9a773"],
    "diverging": ["#7653aa", "#b69ce8", "#cbd5e1", "#67b7a4", "#3d8b74"],
}


def _contains_unsafe_code(value: Any) -> bool:
    if isinstance(value, str):
        return bool(_UNSAFE_RE.search(value))
    if isinstance(value, dict):
        return any(
            _contains_unsafe_code(k) or _contains_unsafe_code(v)
            for k, v in value.items()
        )
    if isinstance(value, (list, tuple)):
        return any(_contains_unsafe_code(item) for item in value)
    return False


def _clean_text(value: Any, limit: int = 200) -> str:
    if value is None:
        return ""
    text = re.sub(r"<[^>]*>", "", str(value)).strip()
    return text[:limit]


def _is_finite_num(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


@dataclass(frozen=True)
class ChartSpec:
    """Typed, verified specification for an AI-designed Plotly visualization."""

    chart_type: str
    data_ref: str
    title: str
    x_field: str | None = None
    y_fields: tuple[str, ...] = ()
    group_field: str | None = None
    sort_by: str | None = None
    sort_order: str = "none"
    number_format: str = "auto"
    color_scheme: str = "violet"
    subtitle: str = ""
    x_label: str = ""
    y_label: str = ""
    legend_visible: bool = True
    annotations: tuple[dict[str, Any], ...] = ()
    statistical_highlights: tuple[str, ...] = ()
    rationale: str = ""
    interactive: bool = True
    target_artifact_id: str | None = None
    source_step_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "chart_type": self.chart_type,
            "data_ref": self.data_ref,
            "source_step_id": self.source_step_id,
            "title": self.title,
            "subtitle": self.subtitle,
            "x_field": self.x_field,
            "y_fields": list(self.y_fields),
            "group_field": self.group_field,
            "sort_by": self.sort_by,
            "sort_order": self.sort_order,
            "number_format": self.number_format,
            "color_scheme": self.color_scheme,
            "x_label": self.x_label,
            "y_label": self.y_label,
            "legend_visible": self.legend_visible,
            "annotations": list(self.annotations),
            "statistical_highlights": list(self.statistical_highlights),
            "rationale": self.rationale,
            "interactive": self.interactive,
            "target_artifact_id": self.target_artifact_id,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> tuple[ChartSpec | None, str | None]:
        """Validate a raw LLM-produced ChartSpec dictionary strictly."""
        if not isinstance(raw, dict):
            return None, "ChartSpec must be a JSON object."
        if _contains_unsafe_code(raw):
            return None, "ChartSpec rejected: contains unsafe script or HTML."

        ctype = str(raw.get("chart_type", "")).strip().lower()
        if ctype not in ALLOWED_CHART_TYPES:
            allowed = ", ".join(sorted(ALLOWED_CHART_TYPES))
            return None, f"Unsupported chart_type '{ctype}'. Allowed: {allowed}."

        data_ref = str(
            raw.get("data_ref") or raw.get("source_tool") or ""
        ).strip().lower()
        if not data_ref:
            return None, "ChartSpec requires 'data_ref' naming a verified tool result."

        title = _clean_text(raw.get("title"), 120) or "Analytical Chart"
        raw_y = raw.get("y_fields")
        if raw_y is None and raw.get("y_field"):
            raw_y = [raw.get("y_field")]
        if not isinstance(raw_y, (list, tuple)):
            raw_y = []
        y_fields = tuple(
            str(col).strip() for col in raw_y[:6] if str(col).strip()
        )
        x_field = str(raw.get("x_field")).strip() if raw.get("x_field") else None
        group_field = (
            str(raw.get("group_field")).strip() if raw.get("group_field") else None
        )
        sort_by = str(raw.get("sort_by")).strip() if raw.get("sort_by") else None
        sort_order = str(raw.get("sort_order") or "none").strip().lower()
        if sort_order not in _ALLOWED_SORT_ORDERS:
            sort_order = "none"
        number_format = str(raw.get("number_format") or "auto").strip().lower()
        if number_format not in _ALLOWED_FORMATS:
            number_format = "auto"
        color_scheme = str(raw.get("color_scheme") or "violet").strip().lower()
        if color_scheme not in _PALETTES:
            color_scheme = "violet"

        raw_ann = raw.get("annotations") or []
        annotations: list[dict[str, Any]] = []
        if isinstance(raw_ann, list):
            for item in raw_ann[:6]:
                if isinstance(item, dict) and item.get("text"):
                    annotations.append(
                        {
                            "text": _clean_text(item["text"], 120),
                            "x": item.get("x"),
                            "y": item.get("y"),
                        }
                    )

        raw_stats = raw.get("statistical_highlights") or []
        stats = (
            tuple(_clean_text(s, 140) for s in raw_stats[:5] if _clean_text(s, 140))
            if isinstance(raw_stats, list)
            else ()
        )

        target_id = raw.get("target_artifact_id")
        target_str = str(target_id).strip()[:80] if target_id else None
        raw_step_id = raw.get("source_step_id") or raw.get("step_id")
        step_id_str = str(raw_step_id).strip()[:120] if raw_step_id else None

        return (
            cls(
                chart_type=ctype,
                data_ref=data_ref,
                title=title,
                x_field=x_field,
                y_fields=y_fields,
                group_field=group_field,
                sort_by=sort_by,
                sort_order=sort_order,
                number_format=number_format,
                color_scheme=color_scheme,
                subtitle=_clean_text(raw.get("subtitle"), 160),
                x_label=_clean_text(raw.get("x_label"), 80),
                y_label=_clean_text(raw.get("y_label"), 80),
                legend_visible=bool(raw.get("legend_visible", True)),
                annotations=tuple(annotations),
                statistical_highlights=stats,
                rationale=_clean_text(raw.get("rationale"), 240),
                interactive=bool(raw.get("interactive", True)),
                target_artifact_id=target_str,
                source_step_id=step_id_str,
            ),
            None,
        )


def _rows_from_matrix(
    columns: list[Any], rows: list[Any]
) -> list[dict[str, Any]]:
    col_names = [str(c) for c in columns]
    out: list[dict[str, Any]] = []
    for row in rows[:200]:
        if isinstance(row, dict):
            out.append({str(k): v for k, v in row.items()})
        elif isinstance(row, (list, tuple)) and len(row) == len(col_names):
            out.append(dict(zip(col_names, row, strict=True)))
    return out


_CHART_NUM_RE = re.compile(r"(?<![A-Za-z0-9_])(-?\d+(?:[.,]\d+)?)\s*(%?)")


def _extract_allowed_numbers(
    rows: list[dict[str, Any]] | None,
    evidence_store: Any = None,
) -> set[float]:
    allowed: set[float] = set()
    for row in rows or []:
        for val in row.values():
            if _is_finite_num(val):
                f = float(val)
                allowed.add(f)
                if 0.0 <= f <= 1.0:
                    allowed.add(f * 100.0)
    if evidence_store is not None and hasattr(evidence_store, "all"):
        try:
            for item in evidence_store.all():
                val = getattr(item, "value", None)
                if _is_finite_num(val):
                    f = float(val)
                    allowed.add(f)
                    if 0.0 <= f <= 1.0:
                        allowed.add(f * 100.0)
        except Exception:
            pass
    return allowed


def _number_matches_allowed(num: float, allowed: set[float]) -> bool:
    for ref in allowed:
        tol = max(0.05, abs(ref) * 0.015)
        if abs(num - ref) <= tol:
            return True
    return False


def validate_chart_text_claims(
    spec: ChartSpec,
    rows: list[dict[str, Any]],
    evidence_store: Any = None,
) -> tuple[bool, list[str]]:
    """Independently verify numeric claims in chart titles, annotations & highlights."""
    texts: list[tuple[str, str]] = [
        ("title", spec.title),
        ("subtitle", spec.subtitle),
    ]
    for idx, ann in enumerate(spec.annotations, start=1):
        texts.append((f"annotation_{idx}", str(ann.get("text", ""))))
    for idx, hl in enumerate(spec.statistical_highlights, start=1):
        texts.append((f"highlight_{idx}", hl))

    allowed = _extract_allowed_numbers(rows, evidence_store)
    issues: list[str] = []
    for field_name, text in texts:
        if not text:
            continue
        for match in _CHART_NUM_RE.finditer(text):
            raw_num = match.group(1).replace(",", ".")
            try:
                num = float(raw_num)
            except ValueError:
                continue
            # Skip tiny integers like "Top 3" or "Step 1" when standalone non-percent
            if (
                not match.group(2)
                and num.is_integer()
                and 0 <= num <= 10
                and "." not in raw_num
            ):
                continue
            if not _number_matches_allowed(num, allowed):
                issues.append(
                    f"Unverified numeric claim '{match.group(0)}' in {field_name}."
                )
    return len(issues) == 0, issues


def resolve_verified_rows(
    data_ref: str,
    ctx: dict[str, Any],
    source_step_id: str | None = None,
) -> tuple[list[dict[str, Any]] | None, str | None]:
    """Resolve strictly verified rows from an immutable step snapshot or context."""
    current_ds = str(ctx.get("source_name") or "")
    snapshots = ctx.get("result_snapshots")
    if source_step_id and isinstance(snapshots, dict):
        snap = snapshots.get(source_step_id)
        if not isinstance(snap, dict):
            return (
                None,
                f"Snapshot '{source_step_id}' not found in this execution.",
            )
        snap_ds = str(snap.get("dataset") or "")
        if current_ds and snap_ds and snap_ds != current_ds:
            return (
                None,
                f"Snapshot '{source_step_id}' belongs to dataset '{snap_ds}', "
                f"not '{current_ds}'.",
            )
        snap_rows = snap.get("rows")
        if isinstance(snap_rows, list) and snap_rows:
            return [dict(r) for r in snap_rows[:200] if isinstance(r, dict)], None
        return None, f"Snapshot '{source_step_id}' contains no verified rows."

    ref = data_ref.strip().lower()
    ws = ctx.get("workspace_results") or {}
    if isinstance(ws, dict):
        if ref in {"text_to_sql", "sql"} and isinstance(ws.get("text_to_sql"), dict):
            qres = ws["text_to_sql"].get("result") or {}
            rows = _rows_from_matrix(qres.get("columns") or [], qres.get("rows") or [])
            return (rows, None) if rows else (None, "text_to_sql returned no rows.")
        if ref == "sql_query" and isinstance(ws.get("sql_query"), dict):
            qres = ws["sql_query"]
            rows = _rows_from_matrix(qres.get("columns") or [], qres.get("rows") or [])
            return (rows, None) if rows else (None, "sql_query returned no rows.")
        if ref == "group_agg" and isinstance(ws.get("group_agg"), dict):
            groups = ws["group_agg"].get("groups") or []
            rows = [dict(g) for g in groups[:200] if isinstance(g, dict)]
            return (rows, None) if rows else (None, "group_agg has no groups.")
        if ref == "segment_compare" and isinstance(ws.get("segment_compare"), dict):
            segs = ws["segment_compare"].get("segments") or []
            rows = [dict(s) for s in segs[:200] if isinstance(s, dict)]
            return (rows, None) if rows else (None, "segment_compare has no segments.")
        if ref == "time_series" and isinstance(ws.get("time_series"), dict):
            pts = ws["time_series"].get("points") or []
            rows = [dict(p) for p in pts[:200] if isinstance(p, dict)]
            return (rows, None) if rows else (None, "time_series has no points.")
        if ref == "distribution" and isinstance(ws.get("distribution"), dict):
            bins = ws["distribution"].get("bins") or []
            rows = [dict(b) for b in bins[:200] if isinstance(b, dict)]
            return (rows, None) if rows else (None, "distribution has no bins.")

    if ref == "correlations" and isinstance(ctx.get("correlations"), list):
        pairs = [dict(p) for p in ctx["correlations"][:100] if isinstance(p, dict)]
        return (pairs, None) if pairs else (None, "No correlations available.")
    if ref == "anomalies" and isinstance(ctx.get("anomalies"), list):
        items = [dict(a) for a in ctx["anomalies"][:100] if isinstance(a, dict)]
        return (items, None) if items else (None, "No anomalies available.")
    if ref == "retention" and isinstance(ctx.get("retention_report"), dict):
        windows = ctx["retention_report"].get("overall_windows") or []
        rows = [dict(w) for w in windows if isinstance(w, dict)]
        return (rows, None) if rows else (None, "No retention windows available.")
    if ref == "ab" and isinstance(ctx.get("ab_report"), dict):
        tests = ctx["ab_report"].get("proportion_tests") or []
        rows = [dict(t) for t in tests if isinstance(t, dict)]
        return (rows, None) if rows else (None, "No A/B proportion tests available.")

    return None, f"Verified data source '{data_ref}' was not executed in this turn."


def _apply_sort(
    rows: list[dict[str, Any]],
    sort_by: str | None,
    sort_order: str,
) -> list[dict[str, Any]]:
    if not sort_by or sort_order == "none":
        return rows
    reverse = sort_order == "desc"

    def _key(row: dict[str, Any]) -> tuple[int, Any]:
        val = row.get(sort_by)
        if val is None:
            return (1, "")
        if _is_finite_num(val):
            return (0, float(val))
        return (0, str(val))

    try:
        return sorted(rows, key=_key, reverse=reverse)
    except TypeError:
        return rows


def validate_and_build_plotly_figure(
    spec: ChartSpec,
    ctx: dict[str, Any],
) -> tuple[dict[str, Any] | None, str | None]:
    """Validate ChartSpec fields against verified rows and build a Plotly figure."""
    rows, err = resolve_verified_rows(
        spec.data_ref, ctx, source_step_id=spec.source_step_id
    )
    if err is not None or not rows:
        return None, err or "No verified rows available."

    available_cols = list(rows[0].keys())
    if spec.x_field and spec.x_field not in available_cols:
        return (
            None,
            f"x_field '{spec.x_field}' not found in verified columns {available_cols}.",
        )
    for y_col in spec.y_fields:
        if y_col not in available_cols:
            return (
                None,
                f"y_field '{y_col}' not found in verified columns {available_cols}.",
            )
    if spec.group_field and spec.group_field not in available_cols:
        return (
            None,
            f"group_field '{spec.group_field}' not found in {available_cols}.",
        )

    ordered = _apply_sort(rows, spec.sort_by, spec.sort_order)
    palette = _PALETTES.get(spec.color_scheme, _PALETTES["violet"])
    traces: list[dict[str, Any]] = []
    barmode: str | None = None

    x_col = spec.x_field or available_cols[0]
    y_cols = list(spec.y_fields)
    if not y_cols and len(available_cols) > 1:
        y_cols = [c for c in available_cols if c != x_col][:1]

    if spec.chart_type == "histogram":
        target_col = y_cols[0] if y_cols else x_col
        vals = [r.get(target_col) for r in ordered if _is_finite_num(r.get(target_col))]
        if not vals:
            return None, f"No numeric values for histogram column '{target_col}'."
        traces.append(
            {
                "type": "histogram",
                "x": vals,
                "name": target_col,
                "marker": {"color": palette[0]},
            }
        )
    elif spec.chart_type == "box":
        for idx, y_col in enumerate(y_cols):
            vals = [r.get(y_col) for r in ordered if _is_finite_num(r.get(y_col))]
            if vals:
                traces.append(
                    {
                        "type": "box",
                        "y": vals,
                        "name": y_col,
                        "marker": {"color": palette[idx % len(palette)]},
                    }
                )
    elif spec.chart_type == "heatmap":
        y_col = y_cols[0] if y_cols else x_col
        z_col = y_cols[1] if len(y_cols) > 1 else spec.group_field
        if not z_col or z_col not in available_cols:
            return None, "heatmap requires x_field, y_fields[0], and a value column."
        xs = list(dict.fromkeys(str(r.get(x_col)) for r in ordered))
        ys = list(dict.fromkeys(str(r.get(y_col)) for r in ordered))
        grid: list[list[float | None]] = [[None for _ in xs] for _ in ys]
        x_idx = {k: i for i, k in enumerate(xs)}
        y_idx = {k: i for i, k in enumerate(ys)}
        for r in ordered:
            val = r.get(z_col)
            if _is_finite_num(val):
                grid[y_idx[str(r.get(y_col))]][x_idx[str(r.get(x_col))]] = float(val)
        traces.append(
            {
                "type": "heatmap",
                "x": xs,
                "y": ys,
                "z": grid,
                "colorscale": "Purples",
            }
        )
    elif spec.chart_type == "funnel":
        y_col = y_cols[0] if y_cols else x_col
        traces.append(
            {
                "type": "funnel",
                "y": [str(r.get(x_col)) for r in ordered],
                "x": [r.get(y_col) for r in ordered],
                "marker": {"color": palette[0]},
            }
        )
    elif spec.group_field and spec.chart_type in {
        "grouped_bar",
        "stacked_bar",
        "line",
        "scatter",
    }:
        if spec.chart_type == "grouped_bar":
            barmode = "group"
        elif spec.chart_type == "stacked_bar":
            barmode = "stack"
        y_col = y_cols[0]
        groups = list(dict.fromkeys(str(r.get(spec.group_field)) for r in ordered))
        for idx, grp in enumerate(groups[:8]):
            subset = [r for r in ordered if str(r.get(spec.group_field)) == grp]
            plotly_type = (
                "bar"
                if spec.chart_type in {"grouped_bar", "stacked_bar"}
                else "scatter"
            )
            trace: dict[str, Any] = {
                "type": plotly_type,
                "name": grp,
                "x": [r.get(x_col) for r in subset],
                "y": [r.get(y_col) for r in subset],
                "marker": {"color": palette[idx % len(palette)]},
            }
            if spec.chart_type == "line":
                trace["mode"] = "lines+markers"
            elif spec.chart_type == "scatter":
                trace["mode"] = "markers"
            traces.append(trace)
    else:
        if spec.chart_type == "grouped_bar":
            barmode = "group"
        elif spec.chart_type == "stacked_bar":
            barmode = "stack"
        plotly_type = (
            "bar"
            if spec.chart_type in {"bar", "grouped_bar", "stacked_bar"}
            else "scatter"
        )
        for idx, y_col in enumerate(y_cols):
            trace = {
                "type": plotly_type,
                "name": y_col,
                "x": [r.get(x_col) for r in ordered],
                "y": [r.get(y_col) for r in ordered],
                "marker": {"color": palette[idx % len(palette)]},
            }
            if spec.chart_type == "line":
                trace["mode"] = "lines+markers"
            elif spec.chart_type == "scatter":
                trace["mode"] = "markers"
            traces.append(trace)

    if not traces:
        return None, "Could not construct any valid traces from verified rows."

    y_fmt = _FORMAT_MAP.get(spec.number_format, "")
    title_text = (
        f"{spec.title}<br><sup>{spec.subtitle}</sup>" if spec.subtitle else spec.title
    )
    layout: dict[str, Any] = {
        "title": {"text": title_text, "x": 0},
        "showlegend": spec.legend_visible
        and (len(traces) > 1 or spec.chart_type == "box"),
        "xaxis": {"title": spec.x_label or x_col},
        "yaxis": {
            "title": spec.y_label or (y_cols[0] if y_cols else ""),
            **({"tickformat": y_fmt} if y_fmt else {}),
        },
    }
    if barmode:
        layout["barmode"] = barmode
    if spec.annotations:
        layout["annotations"] = [
            {
                "text": ann["text"],
                "x": ann.get("x"),
                "y": ann.get("y"),
                "showarrow": ann.get("x") is not None and ann.get("y") is not None,
                "xref": "x" if ann.get("x") is not None else "paper",
                "yref": "y" if ann.get("y") is not None else "paper",
            }
            for ann in spec.annotations
        ]

    return {"data": traces, "layout": layout}, None


def extract_chart_spec_from_text(
    raw_text: str,
) -> tuple[str, dict[str, Any] | None]:
    """Strip and parse an optional fenced ```chart-spec JSON block from LLM text."""
    if not raw_text:
        return "", None
    match = _CHART_SPEC_FENCE_RE.search(raw_text)
    if not match:
        return raw_text.strip(), None
    cleaned = (raw_text[: match.start()] + raw_text[match.end() :]).strip()
    try:
        parsed = json.loads(match.group(1).strip())
    except json.JSONDecodeError:
        return cleaned, None
    return cleaned, parsed if isinstance(parsed, dict) else None


@dataclass
class ArtifactVersion:
    """Single immutable version of an analytical artifact."""

    version: int
    created_at: float
    change_note: str
    figure: dict[str, Any] | None = None
    spec: dict[str, Any] | None = None
    table_data: dict[str, Any] | None = None
    sql: str | None = None
    markdown: str | None = None
    rationale: str = ""
    statistical_highlights: list[str] = field(default_factory=list)
    source_step_id: str | None = None
    dataset: str | None = None
    params: dict[str, Any] | None = None
    filters: dict[str, Any] | None = None
    verified: bool = False
    validation_issues: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "version": self.version,
            "created_at": self.created_at,
            "change_note": self.change_note,
            "rationale": self.rationale,
            "verified": self.verified,
        }
        if self.figure is not None:
            out["figure"] = self.figure
        if self.spec is not None:
            out["spec"] = self.spec
        if self.table_data is not None:
            out["table_data"] = self.table_data
        if self.sql is not None:
            out["sql"] = self.sql
        if self.markdown is not None:
            out["markdown"] = self.markdown
        if self.statistical_highlights:
            out["statistical_highlights"] = list(self.statistical_highlights)
        if self.source_step_id:
            out["source_step_id"] = self.source_step_id
        if self.dataset:
            out["dataset"] = self.dataset
        if self.params:
            out["params"] = self.params
        if self.filters:
            out["filters"] = self.filters
        if self.validation_issues:
            out["validation_issues"] = list(self.validation_issues)
        return out


@dataclass
class ArtifactRecord:
    """Versioned interactive artifact displayed in the Workspace panel."""

    id: str
    kind: str  # "chart" | "table" | "sql" | "report"
    title: str
    current_version: int
    versions: list[ArtifactVersion] = field(default_factory=list)
    dataset: str | None = None

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "id": self.id,
            "kind": self.kind,
            "title": self.title,
            "current_version": self.current_version,
            "versions": [v.to_dict() for v in self.versions],
        }
        if self.dataset:
            out["dataset"] = self.dataset
        return out


def summarize_active_artifacts(
    active_artifacts: list[dict[str, Any]] | None,
    current_dataset: str | None = None,
) -> list[dict[str, Any]]:
    """Build compact, safe artifact metadata for follow-up LLM context.

    Never includes Plotly figures, raw rows/table_data, or full version history.
    Filters out artifacts belonging to a different dataset when specified.
    """
    if not active_artifacts:
        return []
    summary: list[dict[str, Any]] = []
    for item in active_artifacts[:12]:
        if not isinstance(item, dict) or not item.get("id"):
            continue
        item_ds = item.get("dataset")
        if current_dataset and item_ds and str(item_ds) != str(current_dataset):
            continue
        versions = item.get("versions") or []
        latest = versions[-1] if isinstance(versions, list) and versions else {}
        if (
            current_dataset
            and isinstance(latest, dict)
            and latest.get("dataset")
            and str(latest.get("dataset")) != str(current_dataset)
        ):
            continue
        entry: dict[str, Any] = {
            "id": str(item["id"]),
            "kind": str(item.get("kind", "")),
            "title": _clean_text(item.get("title"), 100),
            "current_version": int(item.get("current_version", 1) or 1),
        }
        if item_ds:
            entry["dataset"] = _clean_text(item_ds, 100)
        if isinstance(latest, dict):
            if latest.get("source_step_id"):
                entry["source_step_id"] = str(latest["source_step_id"])[:120]
            if isinstance(latest.get("spec"), dict):
                entry["chart_type"] = latest["spec"].get("chart_type")
                entry["data_ref"] = latest["spec"].get("data_ref")
                entry["x_field"] = latest["spec"].get("x_field")
                entry["y_fields"] = latest["spec"].get("y_fields")
            if latest.get("sql"):
                entry["sql"] = str(latest["sql"])[:400]
        summary.append(entry)
    return summary


def build_artifacts_from_turn(
    *,
    ctx: dict[str, Any],
    chart_specs: list[ChartSpec],
    reply_text: str,
    active_artifacts: list[dict[str, Any]] | None = None,
    change_note: str = "Initial analysis",
    evidence_store: Any = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Validate specs and assemble versioned chart, SQL, table, and report artifacts."""
    now = time.time()
    current_dataset = str(ctx.get("source_name") or "") or None
    snapshots = (
        ctx.get("result_snapshots")
        if isinstance(ctx.get("result_snapshots"), dict)
        else {}
    )
    existing_by_id: dict[str, dict[str, Any]] = {}
    for a in active_artifacts or []:
        if not isinstance(a, dict) or not a.get("id"):
            continue
        art_ds = a.get("dataset")
        if current_dataset and art_ds and str(art_ds) != current_dataset:
            continue
        existing_by_id[str(a["id"])] = a

    artifacts: list[dict[str, Any]] = []
    warnings: list[str] = []

    for idx, spec in enumerate(chart_specs, start=1):
        effective_step_id = spec.source_step_id
        if not effective_step_id:
            ws = ctx.get("workspace_results")
            ref_key = spec.data_ref.strip().lower()
            if ref_key == "sql":
                ref_key = "text_to_sql"
            if isinstance(ws, dict) and isinstance(ws.get(ref_key), dict):
                cand = ws[ref_key].get("step_id")
                if cand and str(cand) in snapshots:
                    effective_step_id = str(cand)
            if not effective_step_id:
                for sid, sdata in reversed(list(snapshots.items())):
                    if not isinstance(sdata, dict):
                        continue
                    if str(sdata.get("tool") or "").lower() != ref_key:
                        continue
                    sds = str(sdata.get("dataset") or "")
                    if current_dataset and sds and sds != current_dataset:
                        continue
                    effective_step_id = str(sid)
                    break

        rows, row_err = resolve_verified_rows(
            spec.data_ref, ctx, source_step_id=effective_step_id
        )
        if row_err is not None or not rows:
            warnings.append(f"Chart '{spec.title}' skipped: {row_err}")
            continue
        fig, err = validate_and_build_plotly_figure(spec, ctx)
        if err is not None or fig is None:
            warnings.append(f"Chart '{spec.title}' skipped: {err}")
            continue
        claims_ok, claim_issues = validate_chart_text_claims(
            spec, rows, evidence_store=evidence_store
        )
        if claim_issues:
            warnings.extend(claim_issues)

        snap = snapshots.get(effective_step_id) if effective_step_id else None
        snap_params = (
            dict(snap.get("params"))
            if isinstance(snap, dict) and isinstance(snap.get("params"), dict)
            else None
        )
        snap_filters = (
            dict(snap.get("filters"))
            if isinstance(snap, dict) and isinstance(snap.get("filters"), dict)
            else None
        )
        spec_dict = spec.to_dict()
        if effective_step_id and not spec_dict.get("source_step_id"):
            spec_dict["source_step_id"] = effective_step_id
        target_id = spec.target_artifact_id
        if target_id and target_id in existing_by_id:
            prev = existing_by_id[target_id]
            prev_versions = list(prev.get("versions") or [])
            next_ver = int(prev.get("current_version", len(prev_versions)) or 0) + 1
            new_ver = ArtifactVersion(
                version=next_ver,
                created_at=now,
                change_note=change_note,
                figure=fig,
                spec=spec_dict,
                rationale=spec.rationale,
                statistical_highlights=list(spec.statistical_highlights),
                source_step_id=effective_step_id,
                dataset=current_dataset,
                params=snap_params,
                filters=snap_filters,
                verified=claims_ok,
                validation_issues=claim_issues,
            )
            artifacts.append(
                {
                    "id": target_id,
                    "kind": "chart",
                    "title": spec.title,
                    "dataset": current_dataset,
                    "current_version": next_ver,
                    "versions": [*prev_versions, new_ver.to_dict()],
                }
            )
        else:
            art_id = f"chart_{int(now * 1000)}_{idx}"
            rec = ArtifactRecord(
                id=art_id,
                kind="chart",
                title=spec.title,
                dataset=current_dataset,
                current_version=1,
                versions=[
                    ArtifactVersion(
                        version=1,
                        created_at=now,
                        change_note=change_note,
                        figure=fig,
                        spec=spec_dict,
                        rationale=spec.rationale,
                        statistical_highlights=list(spec.statistical_highlights),
                        source_step_id=effective_step_id,
                        dataset=current_dataset,
                        params=snap_params,
                        filters=snap_filters,
                        verified=claims_ok,
                        validation_issues=claim_issues,
                    )
                ],
            )
            artifacts.append(rec.to_dict())

    ws = ctx.get("workspace_results") or {}
    if isinstance(ws, dict):
        sql_entry = ws.get("text_to_sql") or ws.get("sql_query")
        if isinstance(sql_entry, dict) and sql_entry.get("sql"):
            sql_text = str(sql_entry["sql"])
            qres = sql_entry.get("result") if "result" in sql_entry else sql_entry
            sql_step_id = sql_entry.get("step_id")
            artifacts.append(
                ArtifactRecord(
                    id=f"sql_{int(now * 1000)}",
                    kind="sql",
                    title="Verified SQL Query",
                    dataset=current_dataset,
                    current_version=1,
                    versions=[
                        ArtifactVersion(
                            version=1,
                            created_at=now,
                            change_note="Executed SQL query",
                            sql=sql_text,
                            source_step_id=(
                                str(sql_step_id) if sql_step_id else None
                            ),
                            dataset=current_dataset,
                            verified=bool(sql_entry.get("ok", True)),
                            rationale=(
                                f"Engine: {sql_entry.get('engine', 'sql')} · "
                                f"rows: {qres.get('row_count', 0)}"
                                if isinstance(qres, dict)
                                else ""
                            ),
                        )
                    ],
                ).to_dict()
            )
            if isinstance(qres, dict) and qres.get("columns") and qres.get("rows"):
                artifacts.append(
                    ArtifactRecord(
                        id=f"table_{int(now * 1000)}",
                        kind="table",
                        title="Verified Query Results",
                        dataset=current_dataset,
                        current_version=1,
                        versions=[
                            ArtifactVersion(
                                version=1,
                                created_at=now,
                                change_note="Query output snapshot",
                                table_data={
                                    "columns": list(qres["columns"]),
                                    "rows": list(qres["rows"][:100]),
                                    "row_count": int(
                                        qres.get("row_count", len(qres["rows"]))
                                    ),
                                    "truncated": bool(qres.get("truncated", False)),
                                },
                            )
                        ],
                    ).to_dict()
                )

    if reply_text.strip():
        artifacts.append(
            ArtifactRecord(
                id=f"report_{int(now * 1000)}",
                kind="report",
                title="Analytical Summary",
                dataset=current_dataset,
                current_version=1,
                versions=[
                    ArtifactVersion(
                        version=1,
                        created_at=now,
                        change_note="Turn summary",
                        markdown=reply_text.strip(),
                        dataset=current_dataset,
                    )
                ],
            ).to_dict()
        )

    return artifacts, warnings
