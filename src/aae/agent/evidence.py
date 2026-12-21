"""Structured Evidence References for verifiable numeric grounding."""

import hashlib
import math
import re
from dataclasses import replace
from typing import Any

from aae.agent.models import EvidenceRef
from aae.agent.reasoning import finite, matching_retention_tests, test_status

_EVIDENCE_REF_RE = re.compile(r"\[\[(ev_[a-zA-Z0-9_]+)\]\]")


def _clean_value(value: Any) -> Any:
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def _fmt_number(value: Any, *, percent: bool = False, digits: int = 2) -> str:
    cleaned = _clean_value(value)
    if cleaned is None:
        return "n/a"
    if isinstance(cleaned, bool):
        return "yes" if cleaned else "no"
    if isinstance(cleaned, int):
        return f"{cleaned:,}"
    if isinstance(cleaned, float):
        if percent:
            return f"{cleaned * 100:.{digits}f}%"
        return f"{cleaned:.{digits}f}"
    return str(cleaned)


class EvidenceStore:
    """Registry mapping deterministic evidence IDs to verified tool outputs."""

    def __init__(self) -> None:
        self._items: dict[str, EvidenceRef] = {}

    def add(
        self,
        ev_id: str,
        label: str,
        value: Any,
        source: str,
        *,
        percent: bool = False,
        digits: int = 2,
        display: str | None = None,
        metric: str | None = None,
        group: str | None = None,
        unit: str | None = None,
        conditions: str | None = None,
    ) -> EvidenceRef:
        cleaned = _clean_value(value)
        rendered = (
            display
            if display is not None
            else _fmt_number(cleaned, percent=percent, digits=digits)
        )
        inferred_unit = unit
        if inferred_unit is None:
            if percent or rendered.endswith("%"):
                inferred_unit = "pct"
            elif rendered.endswith(" pp"):
                inferred_unit = "pp"
            elif isinstance(cleaned, (int, float)) and not isinstance(cleaned, bool):
                inferred_unit = "number"
        ref = EvidenceRef(
            id=ev_id,
            label=label,
            value=cleaned,
            display=rendered,
            source=source,
            metric=metric,
            group=group,
            unit=inferred_unit,
            conditions=conditions,
        )
        self._items[ref.id] = ref
        return ref

    def register(self, ref: EvidenceRef) -> None:
        """Import an immutable server-side reference; never overwrite a collision."""
        previous = self._items.get(ref.id)
        if previous is not None and previous != ref:
            raise ValueError(f"Conflicting evidence ID: {ref.id}")
        self._items[ref.id] = ref

    def get(self, ev_id: str) -> EvidenceRef | None:
        return self._items.get(ev_id)

    def all(self) -> list[EvidenceRef]:
        return list(self._items.values())

    def to_list(self) -> list[dict[str, Any]]:
        return [item.to_dict() for item in self._items.values()]


def scope_step_evidence(
    store: EvidenceStore,
    *,
    tool: str,
    step_id: str,
    execution_id: str,
    dataset_fingerprint: str,
) -> tuple[EvidenceRef, ...]:
    """Freeze evidence under an execution/step identity, excluding other tools."""
    namespace = hashlib.sha256(
        f"{dataset_fingerprint}:{execution_id}:{step_id}".encode()
    ).hexdigest()[:20]
    return tuple(
        replace(
            ref,
            id=(
                f"ev_s_{namespace}_{ref.id.removeprefix('ev_')}"
                if len(ref.id) <= 70
                else f"ev_s_{namespace}_{hashlib.sha256(ref.id.encode()).hexdigest()}"
            ),
            base_id=ref.id,
            source_step_id=step_id,
            execution_id=execution_id,
            dataset_fingerprint=dataset_fingerprint,
        )
        for ref in store.all()
        if ref.source == tool
    )


def merge_research_evidence(
    latest: EvidenceStore,
    snapshots: dict[str, tuple[EvidenceRef, ...]],
    *,
    execution_id: str | None,
    dataset_fingerprint: str | None,
) -> EvidenceStore:
    """Preserve all accepted step results; suppress ambiguous legacy aliases."""
    accepted = [
        ref
        for step_id, refs in snapshots.items()
        for ref in refs
        if ref.source_step_id == step_id
        and ref.execution_id == execution_id
        and ref.dataset_fingerprint == dataset_fingerprint
    ]
    steps: dict[str, set[str]] = {}
    for ref in accepted:
        steps.setdefault(ref.source, set()).add(str(ref.source_step_id))
    merged = EvidenceStore()
    for ref in latest.all():
        candidates = [r for r in accepted if r.base_id == ref.id]
        if len(steps.get(ref.source, set())) <= 1 and (
            not candidates or all(
                replace(
                    r, id=ref.id, base_id=None, source_step_id=None,
                    execution_id=None, dataset_fingerprint=None,
                ) == ref
                for r in candidates
            )
        ):
            merged.register(ref)
    for ref in accepted:
        merged.register(ref)
    return merged


def populate_evidence_from_payload(
    store: EvidenceStore,
    payload: dict[str, Any],
    executed_tools: list[str],
) -> None:
    """Register verified metrics from an autonomous EDA payload."""
    store.add("ev_rows", "Rows", payload.get("rows"), "profile", digits=0)
    store.add("ev_cols", "Columns", payload.get("columns"), "profile", digits=0)
    store.add(
        "ev_duplicates",
        "Duplicate rows",
        payload.get("duplicate_rows", 0),
        "profile",
        digits=0,
    )

    ab = payload.get("ab_report")
    if ab and "ab" in executed_tools:
        srm = ab.get("srm") or {}
        store.add(
            "ev_ab_srm_status",
            "SRM status",
            srm.get("status", "unknown"),
            "ab",
            display=str(srm.get("status", "unknown")),
        )
        store.add(
            "ev_ab_srm_p",
            "SRM p-value",
            srm.get("p_value"),
            "ab",
            digits=4,
        )
        store.add("ev_ab_control_name", "Control group", ab.get("control_group"), "ab")
        store.add(
            "ev_ab_treatment_name", "Treatment group", ab.get("treatment_group"), "ab"
        )
        store.add("ev_ab_alpha", "Alpha", ab.get("alpha"), "ab", digits=4)
        for idx, prop in enumerate(ab.get("proportion_tests") or []):
            metric = str(prop.get("metric", f"m{idx}"))
            store.add(
                f"ev_ab_prop_{idx}_control",
                f"{metric} control rate",
                prop.get("control_rate"),
                "ab",
                percent=True,
            )
            store.add(
                f"ev_ab_prop_{idx}_treatment",
                f"{metric} treatment rate",
                prop.get("treatment_rate"),
                "ab",
                percent=True,
            )
            store.add(
                f"ev_ab_prop_{idx}_diff",
                f"{metric} absolute diff (pp, treatment minus control)",
                prop.get("absolute_diff"),
                "ab",
                display=(
                    f"{prop['absolute_diff'] * 100:.2f} pp"
                    if finite(prop.get("absolute_diff")) else "n/a"
                ),
            )
            store.add(
                f"ev_ab_prop_{idx}_p",
                f"{metric} adjusted p-value",
                prop.get("adjusted_p_value"),
                "ab",
                digits=4,
            )

            store.add(
                f"ev_ab_prop_{idx}_status", f"{metric} inference status",
                test_status(prop, ab.get("alpha"), proportion=True), "ab",
            )
        for idx, test in enumerate(ab.get("continuous_tests") or []):
            metric = str(test.get("metric", f"m{idx}"))
            for side in ("control", "treatment"):
                store.add(
                    f"ev_ab_cont_{idx}_{side}", f"{metric} {side} median",
                    test.get(f"{side}_median"), "ab", digits=4,
                )
            store.add(
                f"ev_ab_cont_{idx}_p", f"{metric} adjusted p-value",
                test.get("adjusted_p_value"), "ab", digits=4,
            )
            store.add(
                f"ev_ab_cont_{idx}_status", f"{metric} inference status",
                test_status(test, ab.get("alpha"), proportion=False), "ab",
            )
        matched = matching_retention_tests(payload)
        store.add(
            "ev_ret_ab_matched", "Matched retention windows",
            ", ".join(matched), "ab",
        )

    ret = payload.get("retention_report")
    if ret and "retention" in executed_tools:
        store.add(
            "ev_ret_users",
            "Retention users",
            ret.get("total_users"),
            "retention",
            digits=0,
        )
        for idx, win in enumerate(ret.get("overall_windows") or []):
            label = str(win.get("label", f"W{idx}"))
            store.add(
                f"ev_ret_win_{idx}_rate",
                f"{label} retention rate",
                win.get("rate"),
                "retention",
                percent=True,
            )

            store.add(
                f"ev_ret_win_{idx}_count",
                f"{label} retained count",
                win.get("retained_count"),
                "retention",
                digits=0,
            )
        cohorts = ret.get("cohorts") or []
        # Register winners before the per-cohort references so even a compact
        # LLM evidence list includes the answer to a group comparison.
        for win_idx, win in enumerate(ret.get("overall_windows") or []):
            ranked = [
                (cohort, cohort["windows"][win_idx]["rate"])
                for cohort in cohorts
                if not cohort.get("is_empty")
                and cohort.get("cohort_key") != "<missing>"
                and len(cohort.get("windows") or []) > win_idx
                and cohort["windows"][win_idx].get("rate") is not None
            ]
            if len(ranked) < 2:
                continue
            best = max(rate for _, rate in ranked)
            names = ", ".join(
                str(cohort["cohort_key"])
                for cohort, rate in ranked if rate == best
            )
            store.add(
                f"ev_ret_win_{win_idx}_best_names",
                f"{win.get('label')} highest observed cohort name(s)",
                names, "retention",
            )
        for group_idx, cohort in enumerate(cohorts):
            prefix = f"ev_ret_cohort_{group_idx}"
            group_label = f"Cohort {group_idx + 1}"
            cohort_name = str(cohort.get("cohort_key", "unknown"))
            store.add(
                f"{prefix}_name", f"{group_label} name",
                cohort_name, "retention",
                group=cohort_name,
            )
            store.add(
                f"{prefix}_size", f"{group_label} size",
                cohort.get("cohort_size"), "retention", digits=0,
                metric="cohort_size", group=cohort_name,
            )
            for win_idx, win in enumerate(cohort.get("windows") or []):
                label = str(win.get("label", "Window"))
                store.add(
                    f"{prefix}_win_{win_idx}_rate", f"{group_label} {label} rate",
                    win.get("rate"), "retention", percent=True,
                    metric=f"{label} retention", group=cohort_name, unit="pct",
                )
                store.add(
                    f"{prefix}_win_{win_idx}_count",
                    f"{group_label} {label} retained count",
                    win.get("retained_count"), "retention", digits=0,
                    metric=f"{label} retained count", group=cohort_name,
                )

    if "group_agg" in executed_tools:
        result = (payload.get("workspace_results") or {}).get("group_agg") or {}
        metric_name = str(result.get("metric", "aggregate"))
        agg_name = str(result.get("agg", "value"))
        for i, group in enumerate(result.get("groups", [])[:20]):
            prefix = f"ev_group_{i}"
            group_name = str(group["group"])
            store.add(
                f"{prefix}_name", f"Group {i + 1} name",
                group["group"], "group_agg",
                group=group_name,
            )
            store.add(
                f"{prefix}_value", f"Group {i + 1} aggregate",
                group["value"], "group_agg", digits=6,
                metric=f"{agg_name}({metric_name})",
                group=group_name,
            )
            store.add(
                f"{prefix}_count", f"Group {i + 1} size",
                group["count"], "group_agg", digits=0,
                metric="count", group=group_name,
            )

    ws = payload.get("workspace_results") or {}
    if "segment_compare" in executed_tools:
        result = ws.get("segment_compare") or {}
        metric_name = str(result.get("metric_column", "metric"))
        segment_column = str(result.get("segment_column", "segment"))
        overall = result.get("overall_mean")
        if finite(overall):
            store.add(
                "ev_segment_overall_mean", f"Overall mean of {metric_name}",
                overall, "segment_compare", digits=6,
                metric=f"mean({metric_name})",
            )
        for i, segment in enumerate(result.get("segments", [])[:20]):
            if not isinstance(segment, dict) or "segment" not in segment:
                continue
            prefix = f"ev_segment_{i}"
            name = str(segment["segment"])
            store.add(
                f"{prefix}_name", f"{segment_column}: {name}", name,
                "segment_compare", group=name,
            )
            for key in ("count", "mean", "median", "std", "min", "max"):
                value = segment.get(key)
                if not finite(value):
                    continue
                metric = "count" if key == "count" else f"{key}({metric_name})"
                store.add(
                    f"{prefix}_{key}", f"{name}: {metric}", value,
                    "segment_compare", digits=0 if key == "count" else 6,
                    metric=metric, group=name,
                )
            lift = segment.get("lift_vs_overall_pct")
            if finite(lift):
                store.add(
                    f"{prefix}_lift", f"{name}: lift vs overall (%)", lift,
                    "segment_compare", display=f"{lift:.2f}%",
                    metric="lift_vs_overall_pct", group=name, unit="pct",
                )

    for sql_tool in ("sql_query", "text_to_sql"):
        if sql_tool not in executed_tools:
            continue
        raw_sql = ws.get(sql_tool)
        if not isinstance(raw_sql, dict):
            continue
        qres = raw_sql.get("result") if sql_tool == "text_to_sql" else raw_sql
        if not isinstance(qres, dict):
            continue
        sql_text = str(raw_sql.get("sql") or qres.get("sql") or "").strip()
        # Preserve the complete predicate identity without long prompt payloads.
        cond = (
            f"sql:{sql_text}" if len(sql_text) <= 180
            else "sql_sha256:" + hashlib.sha256(sql_text.encode()).hexdigest()
        ) if sql_text else None
        row_count = qres.get("row_count")
        if row_count is not None:
            store.add(
                f"ev_{sql_tool}_row_count",
                f"{sql_tool} row count",
                row_count,
                sql_tool,
                digits=0,
                metric="row_count",
                conditions=cond,
            )
        rows = qres.get("rows") or []
        cols = list(qres.get("columns") or [])
        for r_idx, row in enumerate(rows[:20]):
            if isinstance(row, (list, tuple)) and len(row) == len(cols):
                row = dict(zip(cols, row, strict=True))
            if not isinstance(row, dict):
                continue
            row_group: str | None = None
            for col in cols:
                cell = row.get(col)
                if isinstance(cell, str) and cell.strip():
                    row_group = cell.strip()
                    break
            for col in cols:
                cell = row.get(col)
                if isinstance(cell, bool) or not isinstance(cell, (int, float)):
                    continue
                safe_col = re.sub(r"[^a-zA-Z0-9_]", "_", str(col))
                if sum(
                    re.sub(r"[^a-zA-Z0-9_]", "_", str(c)) == safe_col
                    for c in cols
                ) > 1:
                    safe_col += f"_col_{cols.index(col)}"
                store.add(
                    f"ev_{sql_tool}_r{r_idx}_{safe_col}",
                    f"{sql_tool} row {r_idx + 1} {col}",
                    cell,
                    sql_tool,
                    digits=0 if isinstance(cell, int) else 4,
                    metric=str(col),
                    group=row_group,
                    conditions=cond,
                )

    anomalies = payload.get("anomalies") or []
    if "anomalies" in executed_tools:
        store.add(
            "ev_anomaly_cols",
            "Columns with anomalies",
            len(anomalies),
            "anomalies",
            digits=0,
        )
        if anomalies:
            top = anomalies[0]
            store.add(
                "ev_anomaly_top_count",
                f"{top.get('column')} IQR outliers",
                top.get("iqr_outlier_count", 0),
                "anomalies",
                digits=0,
            )

    correlations = payload.get("correlations") or []
    if "correlations" in executed_tools:
        store.add(
            "ev_corr_count",
            "Notable correlations",
            len(correlations),
            "correlations",
            digits=0,
        )
        if correlations:
            top = correlations[0]
            store.add(
                "ev_corr_top_r",
                f"Pearson r ({top.get('column_a')}, {top.get('column_b')})",
                top.get("pearson_r"),
                "correlations",
                digits=3,
            )


_UNAMBIGUOUS_BAD_REF_RE = re.compile(
    r"`+\[\[\s*(ev_[a-zA-Z0-9_]+)\s*\]\]`+"
    r"|`+(ev_[a-zA-Z0-9_]+)`+"
    r"|\[\[\[\s*(ev_[a-zA-Z0-9_]+)\s*\]\]\]"
    r"|\[\[\s+(ev_[a-zA-Z0-9_]+)\s*\]\]"
    r"|\[\[\s*(ev_[a-zA-Z0-9_]+)\s+\]\]"
    r"|\[\[\s*(ev_[a-zA-Z0-9_]+)\](?!\])"
    r"|(?<!\[)\[(ev_[a-zA-Z0-9_]+)\]\]"
    r"|(?<!\[)\[\s*(ev_[a-zA-Z0-9_]+)\s*\](?!\])"
)


def normalize_evidence_refs(text: str, store: EvidenceStore) -> str:
    """Safely normalize unambiguous bracket typos ONLY for existing Evidence IDs.

    Never invents or allows nonexistent Evidence IDs; unknown IDs remain
    untouched so strict validation still flags them.
    """

    def _fix(match: re.Match[str]) -> str:
        ev_id = next((g for g in match.groups() if g), "")
        if ev_id and store.get(ev_id) is not None:
            return f"[[{ev_id}]]"
        return match.group(0)

    return _UNAMBIGUOUS_BAD_REF_RE.sub(_fix, text)


def resolve_evidence_refs(text: str, store: EvidenceStore) -> tuple[str, list[str]]:
    """Replace [[ev_id]] placeholders with exact verified display values.

    Returns (resolved_text, unresolved_ids).
    """
    normalized = normalize_evidence_refs(text, store)
    unresolved: list[str] = []

    def _replace(match: re.Match[str]) -> str:
        ev_id = match.group(1)
        ref = store.get(ev_id)
        if ref is None:
            if ev_id not in unresolved:
                unresolved.append(ev_id)
            return f"[unverified:{ev_id}]"
        return ref.display

    # Check the normalized text so literal bracket sequences in dataset labels
    # inserted by substitution are not mistaken for model references.
    residue = _EVIDENCE_REF_RE.sub("", normalized)
    if re.search(r"\[\[|\]\]|\bev_[a-zA-Z0-9_]+\b", residue):
        unresolved.append("malformed evidence reference")
    return _EVIDENCE_REF_RE.sub(_replace, normalized), unresolved
