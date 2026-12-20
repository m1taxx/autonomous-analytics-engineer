"""Deterministic ResultValidator for agentic analytical outputs."""

import math
from typing import Any

from aae.agent.evidence import EvidenceStore, resolve_evidence_refs
from aae.agent.models import ValidationCheck


def _is_valid_prob(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    return math.isfinite(value) and 0.0 <= float(value) <= 1.0


def validate_agent_results(
    payload: dict[str, Any],
    executed_tools: list[str],
    store: EvidenceStore,
) -> tuple[list[ValidationCheck], bool]:
    """Validate statistical assumptions, finiteness, and numeric integrity.

    Returns (checks, is_valid). Warnings keep is_valid=True; hard errors set False.
    """
    checks: list[ValidationCheck] = []
    has_error = False

    rows = payload.get("rows", 0)
    if not isinstance(rows, int) or rows <= 0:
        checks.append(
            ValidationCheck(
                name="dataset_non_empty",
                status="error",
                message="Dataset contains no rows; statistical tests cannot run.",
            )
        )
        has_error = True
    else:
        checks.append(
            ValidationCheck(
                name="dataset_non_empty",
                status="ok",
                message=f"Verified {rows:,} rows.",
            )
        )

    ab = payload.get("ab_report")
    if "ab" in executed_tools and ab:
        srm = ab.get("srm") or {}
        srm_p = srm.get("p_value")
        if not _is_valid_prob(srm_p):
            checks.append(
                ValidationCheck(
                    name="ab_srm_p_bounds",
                    status="error",
                    message=f"SRM p-value is invalid: {srm_p!r}.",
                )
            )
            has_error = True
        elif srm.get("status") == "mismatch":
            checks.append(
                ValidationCheck(
                    name="ab_srm_check",
                    status="warn",
                    message="SRM mismatch detected; interpret A/B lift with caution.",
                )
            )
        elif srm.get("status") == "borderline":
            checks.append(
                ValidationCheck(
                    name="ab_srm_check",
                    status="warn",
                    message="Borderline SRM detected; verify randomization.",
                )
            )
        else:
            checks.append(
                ValidationCheck(
                    name="ab_srm_check",
                    status="ok",
                    message="SRM check passed.",
                )
            )

        bad_prop_p = False
        for test in ab.get("proportion_tests") or []:
            if not _is_valid_prob(test.get("p_value")) or not _is_valid_prob(
                test.get("adjusted_p_value")
            ):
                bad_prop_p = True
        if bad_prop_p:
            checks.append(
                ValidationCheck(
                    name="ab_prop_p_bounds",
                    status="error",
                    message="Proportion test returned invalid p-value outside [0, 1].",
                )
            )
            has_error = True
        elif ab.get("proportion_tests"):
            checks.append(
                ValidationCheck(
                    name="ab_prop_p_bounds",
                    status="ok",
                    message="All A/B p-values are finite and within [0, 1].",
                )
            )

    if "retention" in executed_tools:
        ret = payload.get("retention_report")
        if ret:
            bad_rate = any(
                not _is_valid_prob(w.get("rate"))
                for w in (ret.get("overall_windows") or [])
            )
            if bad_rate:
                checks.append(
                    ValidationCheck(
                        name="retention_rate_bounds",
                        status="error",
                        message="Retention rate outside [0, 1] or non-finite.",
                    )
                )
                has_error = True
            else:
                checks.append(
                    ValidationCheck(
                        name="retention_rate_bounds",
                        status="ok",
                        message="Retention rates are finite and within [0, 1].",
                    )
                )

    evidence_count = len(store.all())
    checks.append(
        ValidationCheck(
            name="evidence_registry",
            status="ok" if evidence_count > 0 else "warn",
            message=f"{evidence_count} verified evidence reference(s) registered.",
        )
    )
    return checks, not has_error


def validate_synthesized_text(
    text: str, store: EvidenceStore
) -> tuple[str, ValidationCheck]:
    """Resolve [[ev_id]] references and report whether any were unverified."""
    resolved, unresolved = resolve_evidence_refs(text, store)
    if unresolved:
        missing = ", ".join(unresolved)
        return resolved, ValidationCheck(
            name="evidence_grounding",
            status="warn",
            message=f"Unverified evidence reference(s) flagged: {missing}.",
        )
    return resolved, ValidationCheck(
        name="evidence_grounding",
        status="ok",
        message="All evidence references resolved to verified tool outputs.",
    )
