"""Deterministic interpretation of experiment evidence, not model prose."""

import math
import re
from typing import Any


def finite(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def probability(value: Any) -> bool:
    return finite(value) and 0 <= value <= 1


def test_status(test: dict[str, Any], alpha: Any, *, proportion: bool) -> str:
    """Use adjusted p-values only; check sample adequacy before inference."""
    p = test.get("adjusted_p_value")
    n1, n2 = test.get("control_size"), test.get("treatment_size")
    if not probability(p) or not probability(alpha) or alpha in (0, 1):
        return "insufficient"
    if not all(type(n) is int and n > 0 for n in (n1, n2)):
        return "insufficient"
    if proportion:
        r1, r2 = test.get("control_rate"), test.get("treatment_rate")
        if not probability(r1) or not probability(r2):
            return "insufficient"
        pooled = (r1 * n1 + r2 * n2) / (n1 + n2)
        if min(n1 * pooled, n2 * pooled, n1 * (1-pooled),
               n2 * (1-pooled)) < 5:
            return "insufficient"
    elif min(n1, n2) < 10:
        # The core uses a normal approximation for Mann-Whitney.
        return "insufficient"
    return "significant" if p < alpha else "not_significant"


def matching_retention_tests(payload: dict[str, Any]) -> dict[str, int]:
    """Only compare the same group, flag, denominator, and observed rates."""
    ab = payload.get("ab_report") or {}
    ret = payload.get("retention_report") or {}
    group_col = payload.get("retention_group_column")
    if not group_col or ab.get("group_column") != group_col:
        return {}
    cohorts = {
        c["cohort_key"]: c for c in ret.get("cohorts", [])
        if not c.get("is_empty") and c.get("cohort_key") != "<missing>"
    }
    names = (ab.get("control_group"), ab.get("treatment_group"))
    if len(cohorts) != 2 or set(names) != set(cohorts):
        return {}
    flags = payload.get("retention_flag_columns") or {}
    matched = {}
    for label, metric in flags.items():
        windows = [
            next((w for w in cohorts[name]["windows"] if w["label"] == label), {})
            for name in names
        ]
        for i, test in enumerate(ab.get("proportion_tests") or []):
            if test.get("metric") != metric:
                continue
            if all(
                probability(w.get("rate"))
                and probability(test.get(f"{side}_rate"))
                and w.get("cohort_size") == test.get(f"{side}_size")
                and math.isclose(w["rate"], test[f"{side}_rate"], abs_tol=1e-12)
                for w, side in zip(windows, ("control", "treatment"), strict=True)
            ):
                matched[label] = i
    return matched


def recommendation(
    payload: dict[str, Any], question: str, *, ru: bool, valid: bool
) -> str:
    """Prefer the requested horizon, otherwise the longest observed horizon."""
    prefix = "**Рекомендация:** " if ru else "**Recommendation:** "
    ab = payload.get("ab_report") or {}
    matched = matching_retention_tests(payload)
    if not valid or not matched:
        return prefix + (
            "Недостаточно сопоставимых проверенных данных для выбора группы."
            if ru else "Not enough comparable verified evidence to select a group."
        )
    if (ab.get("srm") or {}).get("status") not in {"ok", "borderline"}:
        return prefix + (
            "Не выбирайте победителя до проверки распределения групп (SRM)."
            if ru else "Do not select a winner until group allocation (SRM) is checked."
        )
    requested = re.search(r"\b(?:d|day\s*|retention_?)(\d+)\b", question, re.I)
    labels = payload.get("retention_flag_columns") or {}
    label = (
        f"D{requested.group(1)}" if requested else
        max(labels, key=lambda x: int(x[1:]))
    )
    if label not in matched:
        return prefix + (
            "Для выбранного окна нет сопоставимого A/B-теста."
            if ru else "The selected window has no comparable A/B test."
        )
    i = matched[label]
    tests = ab["proportion_tests"]
    test = tests[i]
    status = test_status(test, ab.get("alpha"), proportion=True)
    if status != "significant" or not finite(test.get("absolute_diff")):
        return prefix + (
            f"Для {label} убедительного преимущества не установлено. "
            "Не объявляйте победителя."
            if ru else f"No reliable advantage is established for {label}. "
            "Do not declare a winner."
        )
    diff = test["absolute_diff"]
    if not diff:
        return prefix + ("Разницы нет." if ru else "No difference observed.")
    if not requested and any(
        test_status(tests[j], ab.get("alpha"), proportion=True) == "significant"
        and finite(tests[j].get("absolute_diff"))
        and tests[j]["absolute_diff"] * diff < 0
        for j in matched.values()
    ):
        return prefix + (
            "Окна retention дают разнонаправленные значимые результаты; "
            "сначала определите приоритетную метрику."
            if ru else "Retention windows disagree; choose a primary metric first."
        )
    winner = "[[ev_ab_treatment_name]]" if diff > 0 else "[[ev_ab_control_name]]"
    return prefix + (
        f"Предварительно **{winner}** по {label} (adj. p = "
        f"[[ev_ab_prop_{i}_p]]). Проверьте рандомизацию, SRM и практическую "
        "значимость перед внедрением."
        if ru else f"Provisionally prefer **{winner}** on {label} (adj. p = "
        f"[[ev_ab_prop_{i}_p]]). Verify randomization, SRM and practical "
        "significance before rollout."
    )
