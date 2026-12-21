"""Deterministic ResultValidator for agentic analytical outputs."""

import math
import re
from typing import Any

from aae.agent.evidence import EvidenceStore, resolve_evidence_refs
from aae.agent.models import EvidenceRef, ValidationCheck
from aae.agent.reasoning import finite, probability


_STAT_SIGNIFICANT_RE = re.compile(
    r"("
    r"\bstatistically\s+significant\b|\bsignificant\s+difference\b|\bsignificantly\s+"
    r"(?:higher|lower|better|worse|different|outperform\w*)\b|"
    r"статистически\s+значим\w*|статистично\s+значущ\w*|"
    r"значим\w*\s+различи\w*|значущ\w*\s+різниц\w*|"
    r"значимо\s+(?:выше|ниже|лучше|хуже|отличается)|"
    r"значуще\s+(?:вище|нижче|краще|гірше|відрізняється)"
    r")",
    re.IGNORECASE,
)

_STAT_NEGATION_RE = re.compile(
    r"\b(not|no|never|without|insignificant|не|нет|ні|незначим\w*|незначущ\w*)\s+"
    r"(?:\w+\s+){0,2}(?:statistically\s+|статистически\s+|статистично\s+)?$",
    re.IGNORECASE,
)

def check_statistical_conclusion(
    sentence: str, store: EvidenceStore, *, evidence_ref: EvidenceRef | None = None,
    strict: bool = False,
) -> str | None:
    """Check scoped A/B inference rather than unrelated significant metrics."""
    match = _STAT_SIGNIFICANT_RE.search(sentence)
    if not match:
        return None
    prefix = sentence[max(0, match.start() - 28):match.start()]
    negated = bool(_STAT_NEGATION_RE.search(prefix))
    status_refs = [
        ref for ref in store.all()
        if (ref.base_id or ref.id).startswith("ev_ab_")
        and (ref.base_id or ref.id).endswith("_status")
    ]
    if strict:
        test = re.match(
            r"^(ev_ab_(?:prop|cont)_\d+)_",
            (evidence_ref.base_id or evidence_ref.id) if evidence_ref else "",
        )
        status_refs = [
            ref for ref in status_refs
            if test is not None
            and (ref.base_id or ref.id) == f"{test.group(1)}_status"
            and evidence_ref is not None
            and ref.source_step_id == evidence_ref.source_step_id
            and ref.execution_id == evidence_ref.execution_id
            and ref.dataset_fingerprint == evidence_ref.dataset_fingerprint
        ]
        wanted = "not_significant" if negated else "significant"
        if status_refs and all(
            str(ref.display).lower() == wanted for ref in status_refs
        ):
            return None
        return "Statistical conclusion is not supported by the linked test evidence."
    # Legacy prose has no explicit binding: resolve the mentioned metric, or
    # require agreement of all available statuses rather than borrowing one.
    named = [
        ref for ref in status_refs
        if ref.label.removesuffix(" inference status").lower() in sentence.lower()
    ]
    applicable = named or status_refs
    wanted = "not_significant" if negated else "significant"
    if applicable and all(str(ref.display).lower() == wanted for ref in applicable):
        return None
    return "Sentence claims statistical significance, but evidence does not confirm it."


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

        alpha = ab.get("alpha")
        invalid = not probability(alpha) or alpha in (0, 1)
        for test in ab.get("proportion_tests") or []:
            r1, r2, diff = (
                test.get("control_rate"), test.get("treatment_rate"),
                test.get("absolute_diff"),
            )
            if probability(r1) and probability(r2):
                invalid |= not finite(diff) or not math.isclose(
                    diff, r2 - r1, abs_tol=1e-12
                )
            elif any(x is not None and not probability(x) for x in (r1, r2)):
                invalid = True
        for test in [
            *(ab.get("proportion_tests") or []),
            *(ab.get("continuous_tests") or []),
        ]:
            p = test.get("adjusted_p_value")
            invalid |= not _is_valid_prob(p) or not _is_valid_prob(test.get("p_value"))
            if probability(p) and probability(alpha):
                invalid |= test.get("significant") is not (p < alpha)
            elif p is None:
                invalid |= bool(test.get("significant"))
        if invalid:
            checks.append(ValidationCheck(
                name="ab_result_consistency", status="error",
                message="A/B rates, differences, alpha or significance disagree.",
            ))
            has_error = True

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
            windows = [
                *(ret.get("overall_windows") or []),
                *(w for c in ret.get("cohorts") or []
                  for w in c.get("windows") or []),
            ]
            bad_rate = any(not _is_valid_prob(w.get("rate")) for w in windows)
            bad_count = False
            for window in windows:
                size, count = window.get("cohort_size"), window.get("retained_count")
                rate = window.get("rate")
                if (
                    isinstance(size, bool) or not isinstance(size, int)
                    or isinstance(count, bool) or not isinstance(count, int)
                    or not 0 <= count <= size
                    or (size == 0 and rate is not None)
                    or (size > 0 and (
                        rate is None or not _is_valid_prob(rate)
                        or not math.isclose(rate, count / size, abs_tol=1e-12)
                    ))
                ):
                    bad_count = True
                    break
            if bad_count:
                checks.append(ValidationCheck(
                    name="retention_count_consistency",
                    status="error",
                    message="Retention count, cohort size and rate are inconsistent.",
                ))
                has_error = True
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


def _extract_candidate_numbers(
    text: str, *, include_small_integers: bool = False
) -> list[tuple[str, float, str]]:
    import re

    stripped = re.sub(r"\bv\d+\.\d+(?:\.\d+)?\b", " ", text, flags=re.IGNORECASE)
    stripped = re.sub(r"\bD\d+\b", " ", stripped)
    stripped = re.sub(r"\[unverified:[^\]]+\]", " ", stripped)
    matches: list[tuple[str, float, str]] = []
    pattern = r"(?<![A-Za-z_0-9])([-\u2212+]?\d[\d,]*(?:\.\d+)?(?:%| pp| п\.п\.)?)"
    for raw in re.findall(pattern, stripped):
        unit = "pct" if raw.endswith("%") else (
            "pp" if raw.endswith((" pp", " п.п.")) else "number"
        )
        clean = raw.replace("\u2212", "-").replace(",", "")
        clean = clean.removesuffix("%").removesuffix(" pp").removesuffix(" п.п.")
        try:
            val = float(clean)
        except ValueError:
            continue
        if not math.isfinite(val):
            continue
        if include_small_integers or "." in raw or unit != "number" or abs(val) >= 10:
            matches.append((raw, val, unit))
    return matches


def _store_numeric_pool(
    store: EvidenceStore,
) -> tuple[list[float], list[float], list[float]]:
    """Return separate percent, plain number, and percentage-point pools."""
    pct_pool: list[float] = []
    num_pool: list[float] = []
    pp_pool: list[float] = []
    for ref in store.all():
        val = ref.value
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            fval = float(val)
            if not math.isfinite(fval):
                continue
            if ref.display.endswith("%"):
                pct_pool.append(fval * 100.0)
            elif ref.display.endswith(" pp"):
                pp_pool.append(fval * 100.0)
            else:
                num_pool.append(fval)
    return pct_pool, num_pool, pp_pool


def verify_numeric_claims(
    text: str, store: EvidenceStore, *, rel_tol: float = 0.015, abs_tol: float = 0.02,
    include_small_integers: bool = False
) -> tuple[list[str], ValidationCheck]:
    """Verify numeric claims with strict sign and unit-type matching."""
    pct_pool, num_pool, pp_pool = _store_numeric_pool(store)
    unverified: list[str] = []
    for raw, val, unit in _extract_candidate_numbers(
        text, include_small_integers=include_small_integers
    ):
        pool = pct_pool if unit == "pct" else pp_pool if unit == "pp" else num_pool
        matched = any(
            math.isclose(val, expected, rel_tol=rel_tol, abs_tol=abs_tol)
            for expected in pool
        )
        if not matched and raw not in unverified:
            unverified.append(raw)

    if unverified:
        flagged = ", ".join(unverified[:6])
        return unverified, ValidationCheck(
            name="numeric_claims_check",
            status="warn",
            message=f"Unverified numeric claim(s) in response: {flagged}.",
        )
    return [], ValidationCheck(
        name="numeric_claims_check",
        status="ok",
        message="All numeric claims match verified tool evidence (sign & unit).",
    )


def _split_sentences(text: str) -> list[str]:
    import re

    parts = re.split(r"(?<=[.!?;\n])\s+", text.strip())
    return [p.strip() for p in parts if p.strip()]


def _split_clauses(sentence: str) -> list[str]:
    import re

    parts = re.split(
        r"(?:\s*,\s*|\s*;\s*|\b(?:while|whereas|but|versus|vs\.?|and|тогда как|"
        r"против)\b|\s+а\s+)",
        sentence,
        flags=re.IGNORECASE,
    )
    return [p.strip() for p in parts if p.strip()]


def verify_claims_with_context(
    text: str,
    store: EvidenceStore,
    *,
    rel_tol: float = 0.015,
    abs_tol: float = 0.02,
) -> tuple[list[str], ValidationCheck]:
    """Verify numbers along with metric, group, unit, and direction bindings.

    Flags ungrounded numbers, intra-sentence two-group value swaps (checking
    clause-local bindings rather than whole sentences), and sign/direction
    contradictions.
    """
    unverified, num_check = verify_numeric_claims(
        text, store, rel_tol=rel_tol, abs_tol=abs_tol
    )
    issues: list[str] = []
    if unverified:
        issues.append(num_check.message)

    grouped_refs = [
        ref
        for ref in store.all()
        if ref.group
        and isinstance(ref.value, (int, float))
        and not isinstance(ref.value, bool)
        and math.isfinite(float(ref.value))
    ]
    all_groups_by_source: dict[str, set[str]] = {}
    for ref in grouped_refs:
        assert ref.group is not None
        all_groups_by_source.setdefault(ref.source, set()).add(ref.group.lower())

    for sentence in _split_sentences(text):
        for clause in _split_clauses(sentence):
            lower_clause = clause.lower()
            for raw, val, unit in _extract_candidate_numbers(clause):
                matching_refs = []
                for ref in grouped_refs:
                    ref_unit = ref.unit or "number"
                    if ref_unit != unit:
                        continue
                    expected = (
                        float(ref.value) * 100.0
                        if ref_unit in {"pct", "pp"}
                        else float(ref.value)
                    )
                    if math.isclose(val, expected, rel_tol=rel_tol, abs_tol=abs_tol):
                        matching_refs.append(ref)
                if not matching_refs:
                    continue
                matched_groups = {
                    ref.group.lower() for ref in matching_refs if ref.group
                }
                if any(g in lower_clause for g in matched_groups):
                    continue
                sources = {ref.source for ref in matching_refs}
                other_groups: set[str] = set()
                for src in sources:
                    other_groups |= all_groups_by_source.get(src, set())
                other_groups -= matched_groups
                mentioned_wrong = [
                    g
                    for g in sorted(other_groups)
                    if len(g) >= 2 and g in lower_clause
                ]
                if mentioned_wrong:
                    expected_str = ", ".join(sorted(matched_groups))
                    wrong_str = ", ".join(mentioned_wrong)
                    issues.append(
                        f"Group mismatch for {raw}: clause mentions '{wrong_str}' "
                        f"but evidence binds it to '{expected_str}'."
                    )

        # Direction/sign check against negative percentage-point or diff refs.
        lower_sent = sentence.lower()
        for raw, val, unit in _extract_candidate_numbers(sentence):
            if unit == "pp" and val > 0:
                neg_matches = [
                    ref
                    for ref in store.all()
                    if ref.unit == "pp"
                    and isinstance(ref.value, (int, float))
                    and math.isclose(
                        val,
                        abs(float(ref.value) * 100.0),
                        rel_tol=rel_tol,
                        abs_tol=abs_tol,
                    )
                    and float(ref.value) < 0
                ]
                pos_matches = [
                    ref
                    for ref in store.all()
                    if ref.unit == "pp"
                    and isinstance(ref.value, (int, float))
                    and math.isclose(
                        val,
                        float(ref.value) * 100.0,
                        rel_tol=rel_tol,
                        abs_tol=abs_tol,
                    )
                    and float(ref.value) > 0
                ]
                if (
                    neg_matches
                    and not pos_matches
                    and any(
                        w in lower_sent
                        for w in ("higher", "increase", "вырос", "выше")
                    )
                ):
                    issues.append(
                        f"Direction mismatch for {raw}: "
                        "evidence shows a negative diff."
                    )

    if issues:
        return issues, ValidationCheck(
            name="context_claims_check",
            status="warn",
            message="; ".join(issues[:4]),
        )
    return [], ValidationCheck(
        name="context_claims_check",
        status="ok",
        message="All numeric claims match verified evidence, units, and groups.",
    )
