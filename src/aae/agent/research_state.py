"""Typed, isolated ResearchState for the LLM-first analytics loop."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

_FILTER_PARAM_KEYS: frozenset[str] = frozenset(
    {"filter", "filters", "where", "cohort", "group", "segment"}
)


def extract_filters_from_params(params: dict[str, Any] | None) -> dict[str, Any]:
    """Extract canonical filter/segment parameters from a tool call."""
    if not isinstance(params, dict):
        return {}
    return {k: params[k] for k in sorted(params) if k in _FILTER_PARAM_KEYS}


def canonical_result_key(
    *,
    dataset_fingerprint: str,
    research_scope: str,
    tool: str,
    params: dict[str, Any] | None = None,
    filters: dict[str, Any] | None = None,
) -> str:
    """Build a collision-free key isolated by dataset, scope, tool, and filters."""
    merged_filters = dict(extract_filters_from_params(params))
    if isinstance(filters, dict):
        merged_filters.update(filters)
    payload = {
        "fp": str(dataset_fingerprint or ""),
        "scope": str(research_scope or ""),
        "tool": str(tool or "").strip().lower(),
        "params": params if isinstance(params, dict) else {},
        "filters": merged_filters,
    }
    return json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)


@dataclass
class ResearchState:
    """Mutable typed state scoped to one dataset, session, and filter context."""

    user_goal: str
    dataset_fingerprint: str
    execution_id: str
    research_scope: str
    active_filters: dict[str, Any] = field(default_factory=dict)
    subtasks: list[str] = field(default_factory=list)
    completed_actions: list[dict[str, Any]] = field(default_factory=list)
    available_results: dict[str, dict[str, Any]] = field(default_factory=dict)
    evidence_ids: list[str] = field(default_factory=list)
    hypotheses: list[dict[str, Any]] = field(default_factory=list)
    semantic_catalog: dict[str, Any] = field(default_factory=dict)
    confirmed_knowledge: dict[str, Any] = field(default_factory=dict)
    open_questions: list[str] = field(default_factory=list)
    available_artifacts: list[dict[str, Any]] = field(default_factory=list)
    plan_revisions: list[str] = field(default_factory=list)
    reused_calls: int = 0
    completion_assessment: dict[str, Any] | None = None
    is_incomplete: bool = False

    def result_key(
        self,
        tool: str,
        params: dict[str, Any] | None = None,
        filters: dict[str, Any] | None = None,
    ) -> str:
        eff_filters = dict(extract_filters_from_params(params))
        if isinstance(filters, dict):
            eff_filters.update(filters)
        return canonical_result_key(
            dataset_fingerprint=self.dataset_fingerprint,
            research_scope=self.research_scope,
            tool=tool,
            params=params,
            filters=eff_filters,
        )

    def lookup_reusable(
        self,
        tool: str,
        params: dict[str, Any] | None = None,
        filters: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        """Return an existing verified computation matching exact scope & filters."""
        key = self.result_key(tool, params, filters=filters)
        entry = self.available_results.get(key)
        if not isinstance(entry, dict):
            return None
        if entry.get("dataset_fingerprint") != self.dataset_fingerprint:
            return None
        if entry.get("research_scope") != self.research_scope:
            return None
        return entry

    def record_evidence_ids(self, ids: list[str]) -> None:
        seen = set(self.evidence_ids)
        for ev_id in ids:
            clean = str(ev_id).strip()
            if clean and clean not in seen:
                self.evidence_ids.append(clean)
                seen.add(clean)

    def record_artifact(self, meta: dict[str, Any]) -> None:
        art_id = str(meta.get("id") or "").strip()
        if not art_id:
            return
        compact = {
            "id": art_id,
            "kind": str(meta.get("kind") or ""),
            "title": str(meta.get("title") or "")[:100],
            "source_step_id": meta.get("source_step_id"),
        }
        for idx, existing in enumerate(self.available_artifacts):
            if existing.get("id") == art_id:
                self.available_artifacts[idx] = compact
                return
        self.available_artifacts.append(compact)

    def record_action(
        self,
        *,
        step_id: str,
        tool: str,
        params: dict[str, Any] | None,
        status: str,
        summary: str,
        filters: dict[str, Any] | None = None,
        source_step_id: str | None = None,
        data: Any = None,
        evidence_ids: list[str] | None = None,
        row_count: int | None = None,
        columns: list[str] | None = None,
        decision: dict[str, Any] | None = None,
        reused: bool = False,
    ) -> None:
        meta = decision or {}
        ev_list = [str(e) for e in (evidence_ids or []) if str(e).strip()]
        if ev_list:
            self.record_evidence_ids(ev_list)

        hypothesis = str(meta.get("hypothesis") or "").strip()
        if hypothesis:
            criterion = meta.get("hypothesis_test")
            if isinstance(criterion, dict) or not any(
                h.get("text") == hypothesis for h in self.hypotheses
            ):
                entry = {
                    "id": f"hyp_{len(self.hypotheses) + 1}",
                    "text": hypothesis[:220],
                    "status": "proposed",
                    "step_id": step_id,
                }
                if isinstance(criterion, dict):
                    entry["criterion"] = criterion
                self.hypotheses.append(entry)
        plan_rev = str(meta.get("plan_revision") or "").strip()
        if plan_rev and plan_rev not in self.plan_revisions:
            self.plan_revisions.append(plan_rev[:220])

        eff_filters = dict(extract_filters_from_params(params))
        if isinstance(filters, dict):
            eff_filters.update(filters)
        key = self.result_key(tool, params, filters=eff_filters)
        self.completed_actions.append(
            {
                "step_id": step_id,
                "tool": tool,
                "status": status,
                "reused": reused,
                "source_step_id": source_step_id or step_id,
                "summary": summary[:220],
                "evidence_ids": ev_list[:12],
            }
        )
        if status == "ok" and not reused:
            self.available_results[key] = {
                "step_id": source_step_id or step_id,
                "tool": tool,
                "params": dict(params) if isinstance(params, dict) else {},
                "filters": eff_filters,
                "dataset_fingerprint": self.dataset_fingerprint,
                "research_scope": self.research_scope,
                "summary": summary[:300],
                "row_count": row_count,
                "columns": list(columns or []),
                "evidence_ids": ev_list[:20],
                "data": data,
            }

    def record_hypothesis_outcome(
        self, step_id: str, outcome: dict[str, Any]
    ) -> dict[str, Any] | None:
        """Attach a server-computed outcome to its declared, step-bound criterion."""
        for entry in reversed(self.hypotheses):
            if entry["step_id"] == step_id and "criterion" in entry:
                entry.update(outcome)
                return entry
        return None

    def set_completion_assessment(self, assessment: dict[str, Any]) -> None:
        completed = [
            str(x).strip()[:160]
            for x in (assessment.get("completed_parts") or [])
            if str(x).strip()
        ]
        remaining = [
            str(x).strip()[:160]
            for x in (assessment.get("remaining_parts") or [])
            if str(x).strip()
        ]
        limitations = [
            str(x).strip()[:180]
            for x in (assessment.get("limitations") or [])
            if str(x).strip()
        ]
        # Only the latest attempt at the exact same criterion is authoritative.
        latest: dict[str, dict[str, Any]] = {}
        for hypothesis in self.hypotheses:
            if "criterion" in hypothesis:
                key = json.dumps(
                    [hypothesis["text"], hypothesis["criterion"]], sort_keys=True
                )
                latest[key] = hypothesis
        unresolved = [
            h for h in latest.values()
            if h.get("status") not in {"criterion_met", "criterion_not_met"}
        ]
        ev_sufficient = assessment.get("evidence_sufficient")
        needs_more = bool(assessment.get("needs_more_checks", False))
        if unresolved:
            ev_sufficient = False
            needs_more = True
            limitations.insert(0, "One or more hypothesis criteria remain unevaluated.")
        self.completion_assessment = {
            "completed_parts": completed[:8],
            "remaining_parts": remaining[:8],
            "evidence_sufficient": (
                bool(ev_sufficient)
                if ev_sufficient is not None else not remaining and not needs_more
            ),
            "needs_more_checks": needs_more,
            "limitations": limitations[:6],
        }
        self.is_incomplete = bool(remaining or ev_sufficient is False or needs_more)
        self.open_questions = remaining[:8]

    def to_compact_prompt_dict(self) -> dict[str, Any]:
        """Return a bounded snapshot suitable for LLM planner/synthesizer context."""
        out: dict[str, Any] = {
            "user_goal": self.user_goal[:240],
            "dataset_fingerprint": self.dataset_fingerprint,
            "completed_actions": [
                {
                    "step_id": a["step_id"],
                    "tool": a["tool"],
                    "status": a["status"],
                    **({"reused": True} if a.get("reused") else {}),
                    "evidence_ids": a.get("evidence_ids", [])[:6],
                }
                for a in self.completed_actions[-8:]
            ],
            "available_evidence_ids": self.evidence_ids[:24],
            "reused_calls": self.reused_calls,
        }
        if self.active_filters:
            out["active_filters"] = self.active_filters
        if self.hypotheses:
            out["hypotheses"] = self.hypotheses[-6:]
        if any(self.confirmed_knowledge.values()):
            out["confirmed_knowledge"] = self.confirmed_knowledge
        if any(self.semantic_catalog.values()):
            out["semantic_catalog"] = self.semantic_catalog
        if self.open_questions:
            out["open_questions"] = self.open_questions[:6]
        if self.available_artifacts:
            out["available_artifacts"] = self.available_artifacts[-6:]
        if self.plan_revisions:
            out["plan_revisions"] = self.plan_revisions[-4:]
        if self.completion_assessment:
            out["completion_assessment"] = self.completion_assessment
        return out
