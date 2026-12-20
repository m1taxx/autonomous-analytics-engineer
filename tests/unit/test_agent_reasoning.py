"""Ground-truth tests for deterministic analytical decisions."""

from copy import deepcopy

import pytest

from aae.agent.reasoning import matching_retention_tests, recommendation
from aae.agent.reasoning import test_status as inference_status


@pytest.fixture
def payload():
    tests = [
        {
            "metric": "retention_1", "control_size": 200, "treatment_size": 200,
            "control_rate": .5, "treatment_rate": .5, "absolute_diff": 0.0,
            "adjusted_p_value": 1.0,
        },
        {
            "metric": "retention_7", "control_size": 200, "treatment_size": 200,
            "control_rate": .6, "treatment_rate": .3, "absolute_diff": -.3,
            "adjusted_p_value": .001,
        },
    ]
    return {
        "retention_group_column": "version",
        "retention_flag_columns": {"D1": "retention_1", "D7": "retention_7"},
        "ab_report": {
            "group_column": "version", "control_group": "a", "treatment_group": "b",
            "alpha": .05, "srm": {"status": "ok"}, "proportion_tests": tests,
        },
        "retention_report": {"cohorts": [
            {
                "cohort_key": name, "windows": [
                    {"label": label, "cohort_size": 200, "rate": rate}
                    for label, rate in zip(("D1", "D7"), rates, strict=True)
                ],
            }
            for name, rates in (("a", (.5, .6)), ("b", (.5, .3)))
        ]},
    }


def test_matched_retention_requires_equal_denominators_and_group(payload):
    assert matching_retention_tests(payload) == {"D1": 0, "D7": 1}
    different = deepcopy(payload)
    different["retention_group_column"] = "country"
    assert matching_retention_tests(different) == {}
    payload["ab_report"]["proportion_tests"][1]["control_size"] = 199
    assert matching_retention_tests(payload) == {"D1": 0}


def test_recommendation_blocks_srm_mismatch_and_invalid_evidence(payload):
    text = recommendation(payload, "Choose", ru=False, valid=True)
    assert "[[ev_ab_control_name]]" in text and "D7" in text
    assert "Not enough" in recommendation(payload, "Choose", ru=False, valid=False)
    payload["ab_report"]["srm"]["status"] = "mismatch"
    assert "Do not select" in recommendation(payload, "Choose", ru=False, valid=True)


def test_explicit_horizon_and_conflicting_significant_effects(payload):
    text = recommendation(payload, "Choose D1", ru=False, valid=True)
    assert "Do not declare a winner" in text
    first = payload["ab_report"]["proportion_tests"][0]
    first.update(treatment_rate=.8, absolute_diff=.3, adjusted_p_value=.001)
    payload["retention_report"]["cohorts"][1]["windows"][0]["rate"] = .8
    assert "windows disagree" in recommendation(payload, "Choose", ru=False, valid=True)
    assert "[[ev_ab_treatment_name]]" in recommendation(
        payload, "Choose D1", ru=False, valid=True,
    )


def test_sparse_and_unadjusted_results_do_not_support_inference(payload):
    test = payload["ab_report"]["proportion_tests"][1]
    assert inference_status(test, .05, proportion=True) == "significant"
    test["adjusted_p_value"] = None
    assert inference_status(test, .05, proportion=True) == "insufficient"
    test.update(adjusted_p_value=.001, control_rate=.001, treatment_rate=.002)
    assert inference_status(test, .05, proportion=True) == "insufficient"
