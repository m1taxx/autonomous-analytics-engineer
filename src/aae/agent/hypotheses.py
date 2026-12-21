"""Exploratory hypothesis criteria evaluated against current, scoped evidence.

The model proposes the question, comparison and tool. The evaluator checks only
the declared numerical criterion, never causation or statistical significance.
"""

from __future__ import annotations

import math
import operator
from typing import Any

from aae.agent.models import EvidenceRef

_OPERATORS = {
    "gt": operator.gt,
    "gte": operator.ge,
    "lt": operator.lt,
    "lte": operator.le,
    "eq": operator.eq,
    "ne": operator.ne,
}
_MAX_TEXT = 160

HYPOTHESIS_TEST_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "metric": {"type": "string", "minLength": 1, "maxLength": _MAX_TEXT},
        "left_group": {"type": ["string", "null"]},
        "right_group": {"type": "string", "minLength": 1},
        "operator": {"type": "string", "enum": list(_OPERATORS)},
        "threshold": {"type": "number"},
        "unit": {"type": "string", "minLength": 1},
    },
    "required": ["metric", "left_group", "operator"],
    "additionalProperties": False,
}


def parse_hypothesis_test(
    raw: Any,
) -> tuple[dict[str, Any] | None, str | None]:
    """Canonicalize a model-authored comparison; do not infer missing fields."""
    if not isinstance(raw, dict):
        return None, "hypothesis_test must be an object."
    if set(raw) - set(HYPOTHESIS_TEST_SCHEMA["properties"]):
        return None, "Unknown hypothesis_test fields."
    if not set(HYPOTHESIS_TEST_SCHEMA["required"]) <= raw.keys():
        return None, "hypothesis_test requires metric, left_group, operator."
    op = raw.get("operator")
    if not isinstance(op, str) or op not in _OPERATORS:
        return None, "Invalid hypothesis_test operator."
    metric = raw.get("metric")
    left = raw.get("left_group")
    right = raw.get("right_group")
    unit = raw.get("unit")
    if not isinstance(metric, str) or not metric.strip():
        return None, "hypothesis_test metric must be a non-empty string."
    for value in (metric, left, right, unit):
        if value is not None and (
            not isinstance(value, str) or not value.strip()
            or len(value) > _MAX_TEXT
        ):
            return None, "Invalid hypothesis_test text field."
    if ("right_group" in raw) == ("threshold" in raw):
        return None, "Choose exactly one right_group or threshold."
    result = {"metric": metric, "left_group": left, "operator": op}
    if "right_group" in raw:
        if right is None or left is None or left == right:
            return None, "Group comparison requires two distinct groups."
        result["right_group"] = right
    else:
        threshold = raw["threshold"]
        if not _finite_number(threshold) or unit is None:
            return None, "A finite threshold and explicit unit are required."
        result["threshold"] = threshold
    if unit is not None:
        result["unit"] = unit
    return result, None


def _finite_number(value: Any) -> bool:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def evaluate_hypothesis_criterion(
    criterion: dict[str, Any],
    refs: tuple[EvidenceRef, ...],
    *,
    execution_id: str,
    dataset_fingerprint: str,
    step_id: str,
) -> dict[str, Any]:
    """Evaluate exact metric/group bindings within one validated tool step."""
    parsed, error = parse_hypothesis_test(criterion)
    if parsed is None:
        return {"status": "inconclusive", "reason": error, "evidence_ids": []}
    criterion = parsed
    eligible = [
        ref for ref in refs
        if ref.execution_id == execution_id
        and ref.dataset_fingerprint == dataset_fingerprint
        and ref.source_step_id == step_id
        and ref.metric == criterion["metric"]
        and _finite_number(ref.value)
        and ref.unit is not None
        and ("unit" not in criterion or ref.unit == criterion["unit"])
    ]

    def match(group: str | None) -> list[EvidenceRef]:
        return [ref for ref in eligible if ref.group == group]

    left = match(criterion["left_group"])
    right = match(criterion["right_group"]) if "right_group" in criterion else []
    if len(left) != 1 or ("right_group" in criterion and len(right) != 1):
        return {
            "status": "inconclusive",
            "reason": "Missing or ambiguous metric/group evidence in this step.",
            "evidence_ids": [],
        }
    a = left[0]
    b = right[0] if right else None
    if b is not None and (
        a.unit != b.unit or a.source != b.source
        or a.conditions != b.conditions or a.id == b.id
    ):
        return {
            "status": "inconclusive",
            "reason": "Comparison evidence has incompatible units or conditions.",
            "evidence_ids": [],
        }
    rhs = b.value if b is not None else criterion["threshold"]
    # A threshold is in the raw EvidenceRef unit/scale, not formatted display.
    met = _OPERATORS[criterion["operator"]](a.value, rhs)
    return {
        "status": "criterion_met" if met else "criterion_not_met",
        "evidence_ids": [a.id, b.id] if b is not None else [a.id],
        "source_step_id": step_id,
        "unit": a.unit,
        "left_display": a.display,
        "left_value": a.value,
        "right_value": rhs,
        **({"right_display": b.display} if b is not None else {}),
        "interpretation": "exploratory_descriptive_comparison",
    }
