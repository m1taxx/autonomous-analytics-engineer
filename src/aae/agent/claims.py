"""Structured Analytical Claim Protocol for strictly verified LLM synthesis."""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from typing import Any, Literal

from aae.agent.evidence import EvidenceStore, resolve_evidence_refs
from aae.agent.models import EvidenceRef, ValidationCheck
from aae.agent.validator import (
    _extract_candidate_numbers,
    check_statistical_conclusion,
    verify_claims_with_context,
    verify_numeric_claims,
)

ClaimType = Literal["fact", "comparison", "hypothesis", "recommendation", "limitation"]

_VALID_CLAIM_TYPES: frozenset[str] = frozenset(
    {"fact", "comparison", "hypothesis", "recommendation", "limitation"}
)
_FACTUAL_TYPES: frozenset[str] = frozenset({"fact", "comparison"})

_CLAIMS_FENCE_RE = re.compile(r"```claims\s*([\s\S]*?)```", re.IGNORECASE)

_UNIT_ALIASES: dict[str, str] = {
    "%": "pct",
    "pct": "pct",
    "percent": "pct",
    "percentage": "pct",
    "pp": "pp",
    "percentage_point": "pp",
    "percentage_points": "pp",
    "п.п.": "pp",
    "number": "number",
    "count": "number",
    "numeric": "number",
}


def _norm_unit(value: str | None) -> str | None:
    if not value:
        return None
    low = value.strip().lower()
    return _UNIT_ALIASES.get(low, low)


def _norm_token(value: str | None) -> str:
    if not value:
        return ""
    return re.sub(r"[^a-z0-9а-яёіїєґ]+", " ", value.lower()).strip()


@dataclass(frozen=True)
class StructuredClaim:
    """Typed analytical claim linking qualitative prose to verified Evidence ID."""

    claim_type: ClaimType
    text: str
    metric: str | None = None
    group: str | None = None
    conditions: str | None = None
    evidence_id: str | None = None
    unit: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "claim_type": self.claim_type,
            "text": self.text,
            "metric": self.metric,
            "group": self.group,
            "conditions": self.conditions,
            "evidence_id": self.evidence_id,
            "unit": self.unit,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> StructuredClaim | None:
        if not isinstance(raw, dict):
            return None
        ctype = str(raw.get("claim_type") or raw.get("type") or "").strip().lower()
        if ctype not in _VALID_CLAIM_TYPES:
            return None
        text = str(raw.get("text") or raw.get("interpretation") or "").strip()
        if not text:
            return None
        ev_id = raw.get("evidence_id")
        return cls(
            claim_type=ctype,  # type: ignore[arg-type]
            text=text[:600],
            metric=str(raw["metric"]).strip()[:120] if raw.get("metric") else None,
            group=str(raw["group"]).strip()[:120] if raw.get("group") else None,
            conditions=(
                str(raw["conditions"]).strip()[:200] if raw.get("conditions") else None
            ),
            evidence_id=str(ev_id).strip()[:100] if ev_id else None,
            unit=str(raw["unit"]).strip()[:40] if raw.get("unit") else None,
        )


def extract_structured_claims(
    raw_text: str,
) -> tuple[str, list[StructuredClaim] | None]:
    """Extract optional structured claims from a fenced block or JSON object.

    Returns ``(remaining_prose, claims_or_none)``. Leaves plain conversational
    prose untouched when no structured claims payload is present.
    """
    if not raw_text or not raw_text.strip():
        return "", None

    match = _CLAIMS_FENCE_RE.search(raw_text)
    if match:
        cleaned = (raw_text[: match.start()] + raw_text[match.end() :]).strip()
        try:
            parsed = json.loads(match.group(1).strip())
        except json.JSONDecodeError:
            return cleaned, None
        raw_list = parsed.get("claims") if isinstance(parsed, dict) else parsed
        if isinstance(raw_list, list):
            claims = [
                c
                for item in raw_list
                if isinstance(item, dict)
                and (c := StructuredClaim.from_dict(item)) is not None
            ]
            return cleaned, claims or None
        return cleaned, None

    stripped = raw_text.strip()
    if stripped.startswith("{") and stripped.endswith("}"):
        try:
            parsed = json.loads(stripped)
        except json.JSONDecodeError:
            return stripped, None
        if isinstance(parsed, dict) and isinstance(parsed.get("claims"), list):
            claims = [
                c
                for item in parsed["claims"]
                if isinstance(item, dict)
                and (c := StructuredClaim.from_dict(item)) is not None
            ]
            return "", claims or None

    return raw_text.strip(), None


def _ref_matches_metric(claim_metric: str | None, ref: EvidenceRef) -> bool:
    if not claim_metric:
        return True
    cm = _norm_token(claim_metric)
    if not cm:
        return True
    haystack = _norm_token(f"{ref.metric or ''} {ref.label or ''}")
    if not haystack:
        return False
    tokens = [t for t in cm.split() if len(t) >= 2]
    if not tokens:
        return True
    return all(t in haystack for t in tokens)


def _ref_matches_group(claim_group: str | None, ref: EvidenceRef) -> bool:
    if not claim_group:
        return True
    if not ref.group:
        # Allow if the group name appears explicitly in the Evidence label.
        return _norm_token(claim_group) in _norm_token(ref.label)
    return _norm_token(claim_group) == _norm_token(ref.group)


def _ref_matches_conditions(claim_cond: str | None, ref: EvidenceRef) -> bool:
    # Filter literals/operators are significant, even single-character values.
    return (claim_cond or "").strip() == (ref.conditions or "").strip()


def _ref_matches_unit(claim_unit: str | None, ref: EvidenceRef) -> bool:
    cu = _norm_unit(claim_unit)
    if not cu:
        return True
    ru = _norm_unit(ref.unit)
    if not ru:
        return False
    return cu == ru


def validate_structured_claims(
    claims: list[StructuredClaim],
    store: EvidenceStore,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[ValidationCheck]]:
    """Validate structured claims strictly against EvidenceStore bindings.

    Facts and comparisons require a valid evidence_id with matching metric,
    group, unit, and conditions. Hypotheses, recommendations, and limitations
    permit free qualitative interpretation but still reject invented numbers.
    """
    verified: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []

    for claim in claims:
        if claim.claim_type in _FACTUAL_TYPES:
            if not claim.evidence_id:
                rejected.append(
                    {
                        **claim.to_dict(),
                        "status": "rejected",
                        "reason": "missing_evidence_id",
                        "detail": (
                            f"{claim.claim_type} claim requires a verified evidence_id."
                        ),
                    }
                )
                continue
            ref = store.get(claim.evidence_id)
            if ref is None:
                rejected.append(
                    {
                        **claim.to_dict(),
                        "status": "rejected",
                        "reason": "unknown_evidence_id",
                        "detail": f"Evidence ID '{claim.evidence_id}' not found.",
                    }
                )
                continue
            if not _ref_matches_group(claim.group, ref):
                rejected.append(
                    {
                        **claim.to_dict(),
                        "status": "rejected",
                        "reason": "group_mismatch",
                        "detail": (
                            f"Claim group '{claim.group}' does not match "
                            f"evidence group '{ref.group}'."
                        ),
                    }
                )
                continue
            if not _ref_matches_metric(claim.metric, ref):
                rejected.append(
                    {
                        **claim.to_dict(),
                        "status": "rejected",
                        "reason": "metric_mismatch",
                        "detail": (
                            f"Claim metric '{claim.metric}' does not match "
                            f"evidence '{ref.metric or ref.label}'."
                        ),
                    }
                )
                continue
            if not _ref_matches_unit(claim.unit, ref):
                rejected.append(
                    {
                        **claim.to_dict(),
                        "status": "rejected",
                        "reason": "unit_mismatch",
                        "detail": (
                            f"Claim unit '{claim.unit}' does not match "
                            f"evidence unit '{ref.unit}'."
                        ),
                    }
                )
                continue
            if not _ref_matches_conditions(claim.conditions, ref):
                rejected.append(
                    {
                        **claim.to_dict(),
                        "status": "rejected",
                        "reason": "conditions_mismatch",
                        "detail": (
                            f"Claim conditions '{claim.conditions}' do not match "
                            f"evidence conditions '{ref.conditions}'."
                        ),
                    }
                )
                continue

            resolved_text, unresolved = resolve_evidence_refs(claim.text, store)
            if unresolved:
                rejected.append(
                    {
                        **claim.to_dict(),
                        "status": "rejected",
                        "reason": "unresolved_evidence_ref",
                        "detail": f"Unresolved refs: {', '.join(unresolved)}.",
                    }
                )
                continue

            stat_issue = check_statistical_conclusion(
                resolved_text, store, evidence_ref=ref, strict=True
            )
            if stat_issue:
                rejected.append({
                    **claim.to_dict(), "status": "rejected",
                    "reason": "invalid_statistical_conclusion",
                    "detail": stat_issue,
                })
                continue

            # Explicit references must agree with this claim's binding.
            bound = EvidenceStore()
            bound.register(ref)
            ref_ids = re.findall(r"\[\[(ev_[a-zA-Z0-9_]+)\]\]", claim.text)
            bad_ref = False
            for evidence_id in ref_ids:
                if evidence_id == ref.id:
                    continue
                other = store.get(evidence_id)
                if (
                    claim.claim_type == "comparison"
                    and other is not None
                    and other.metric == ref.metric
                    and other.unit == ref.unit
                ):
                    bound.register(other)
                else:
                    bad_ref = True
            if bad_ref:
                rejected.append({
                    **claim.to_dict(), "status": "rejected",
                    "reason": "evidence_binding_mismatch",
                    "detail": "Claim refers to evidence outside its binding.",
                })
                continue
            ctx_issues, _ = verify_claims_with_context(resolved_text, bound)
            small_issues, small_check = verify_numeric_claims(
                resolved_text, bound, include_small_integers=True
            )
            if small_issues:
                ctx_issues.append(small_check.message)
            global_issues, _ = verify_claims_with_context(resolved_text, store)
            ctx_issues.extend(global_issues)
            if ctx_issues:
                rejected.append(
                    {
                        **claim.to_dict(),
                        "status": "rejected",
                        "reason": "unsupported_number",
                        "detail": "; ".join(ctx_issues[:2]),
                    }
                )
                continue

            # If text omits the verified value entirely, inject server display value.
            if (
                f"[[{ref.id}]]" not in claim.text
                and ref.display
                and ref.display not in resolved_text
                and isinstance(ref.value, (int, float))
                and not isinstance(ref.value, bool)
                and math.isfinite(float(ref.value))
            ):
                resolved_text = f"{resolved_text.rstrip('.')} ({ref.display})."

            verified.append(
                {
                    **claim.to_dict(),
                    "status": "verified",
                    "resolved_text": resolved_text,
                    "resolved_value": ref.display,
                }
            )
            continue

        # Qualitative types: hypothesis, recommendation, limitation
        resolved_text, unresolved = resolve_evidence_refs(claim.text, store)
        if unresolved:
            rejected.append(
                {
                    **claim.to_dict(),
                    "status": "rejected",
                    "reason": "unresolved_evidence_ref",
                    "detail": f"Unresolved refs: {', '.join(unresolved)}.",
                }
            )
            continue
        stat_issue = check_statistical_conclusion(resolved_text, store, strict=True)
        if stat_issue:
            rejected.append({
                **claim.to_dict(), "status": "rejected",
                "reason": "invalid_statistical_conclusion", "detail": stat_issue,
            })
            continue
        if _extract_candidate_numbers(resolved_text):
            ctx_issues, _ = verify_claims_with_context(resolved_text, store)
            if ctx_issues:
                rejected.append(
                    {
                        **claim.to_dict(),
                        "status": "rejected",
                        "reason": "unsupported_number",
                        "detail": "; ".join(ctx_issues[:2]),
                    }
                )
                continue
        verified.append(
            {
                **claim.to_dict(),
                "status": "verified",
                "resolved_text": resolved_text,
            }
        )

    checks: list[ValidationCheck] = [
        ValidationCheck(
            name="structured_claims_check",
            status="warn" if rejected else "ok",
            message=(
                f"{len(verified)} verified claim(s), {len(rejected)} rejected claim(s)."
                if rejected
                else f"All {len(verified)} structured claim(s) verified."
            ),
        )
    ]
    return verified, rejected, checks


def render_structured_claims_natural(
    verified_claims: list[dict[str, Any]],
    *,
    lang: str = "en",
) -> str:
    """Render verified structured claims as natural, readable analyst prose."""
    labels = {
        "ru": {
            "hypothesis": "Гипотеза:",
            "recommendation": "Рекомендация:",
            "limitation": "Ограничение:",
        },
        "uk": {
            "hypothesis": "Гіпотеза:",
            "recommendation": "Рекомендація:",
            "limitation": "Обмеження:",
        },
        "en": {
            "hypothesis": "Hypothesis:",
            "recommendation": "Recommendation:",
            "limitation": "Limitation:",
        },
    }
    lmap = labels.get(lang, labels["en"])
    factual: list[str] = []
    qualitative: list[str] = []
    for item in verified_claims:
        txt = str(item.get("resolved_text") or item.get("text") or "").strip()
        if not txt:
            continue
        ctype = str(item.get("claim_type") or "fact")
        if ctype in _FACTUAL_TYPES:
            factual.append(txt)
        else:
            prefix = lmap.get(ctype, "")
            if prefix and not txt.lower().startswith(prefix.lower().rstrip(":")):
                qualitative.append(f"**{prefix}** {txt}")
            else:
                qualitative.append(txt)
    parts: list[str] = []
    if factual:
        parts.append(" ".join(factual))
    if qualitative:
        parts.append("\n".join(qualitative))
    return "\n\n".join(parts).strip()
