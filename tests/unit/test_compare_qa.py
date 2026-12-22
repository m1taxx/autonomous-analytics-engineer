"""Compare QA reports without making network requests."""

import copy
import importlib.util
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "compare_qa.py"
SPEC = importlib.util.spec_from_file_location("aae_compare_qa", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
compare = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(compare)


class CompareQATest(unittest.TestCase):
    def setUp(self):
        self.report = {
            "status": "PASS", "suite_version": 2, "suite": "quick",
            "model": "model-a", "budgets_s": {"fast_budget_s": 90},
            "cases": [{
                "case": "sales", "mode": "fast", "expected_means": {"books": 20},
                "checks": {"ground_truth": True}, "elapsed_s": 10, "ttft_s": 2,
            }],
        }

    def test_compare_scores_and_missing_ttft(self):
        other = copy.deepcopy(self.report)
        other["model"] = "model-b"
        other["status"] = "FAIL"
        other["cases"][0]["checks"]["ground_truth"] = False
        other["cases"][0]["ttft_s"] = None
        results = compare.compare_reports([self.report, other])["models"]
        self.assertEqual(results[0]["cases_passed"], 1)
        self.assertEqual(results[1]["cases_passed"], 0)
        self.assertIsNone(results[1]["median_ttft_s"])

    def test_rejects_incomparable_and_blocked_reports(self):
        other = copy.deepcopy(self.report)
        other["budgets_s"]["fast_budget_s"] = 120
        with self.assertRaises(ValueError):
            compare.compare_reports([self.report, other])
        other["status"] = "BLOCKED"
        with self.assertRaises(ValueError):
            compare.compare_reports([self.report, other])
