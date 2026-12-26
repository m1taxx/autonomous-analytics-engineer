"""Test the independent live QA harness without running Ollama or Docker."""

import importlib.util
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

# The CLI lives outside the installable aae package.
SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "auto_qa.py"
SPEC = importlib.util.spec_from_file_location("aae_auto_qa", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
qa = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = qa
SPEC.loader.exec_module(qa)


class AutoQATest(unittest.TestCase):
    def test_independent_expected_values(self):
        self.assertEqual(
            qa.expected_means(qa.LOGISTICS, "hub_region", "delay_hours"),
            {"north": 4, "south": 40},
        )
        self.assertEqual(
            qa.expected_means(qa.LOGISTICS, "hub_region", "delay_hours", True),
            {"north": 4, "south": 12},
        )

    def test_stream_frames_and_multipart(self):
        raw = [
            b": heartbeat\n", b"\n", b"event: token\n",
            b'data: {"text":\n', b'data: "ok"}\n', b"\n",
            b"event: done\n", b'data: {"verified": true}\n', b"\n",
        ]
        self.assertEqual(
            list(qa.sse_events(raw)),
            [("token", {"text": "ok"}), ("done", {"verified": True})],
        )
        body, ctype = qa.multipart({"message": "test"}, "qa.csv", qa.SALES)
        self.assertIn(b'name="message"\r\n\r\ntest', body)
        self.assertIn(qa.SALES, body)
        self.assertTrue(ctype.startswith("multipart/form-data; boundary="))

    def test_http_stream_captures_final_replacement_and_evidence(self):
        import io

        response = io.BytesIO(
            b'event: token\ndata: {"text":"draft","preliminary":true}\n\n'
            b'event: replace\ndata: {"text":"books 20, tools 80"}\n\n'
            b'event: evidence\ndata: {"items": []}\n\n'
            b'event: done\ndata: {"verified":true,"used_fallback":false}\n\n'
        )
        with patch.object(qa.OPENER, "open", return_value=response) as opened:
            turn = qa.run_turn(
                "http://127.0.0.1:8000", "fast", "Compare",
                "qa.csv", qa.SALES, "qa-test", [], 10,
            )
        req = opened.call_args.args[0]
        self.assertTrue(req.full_url.endswith("/api/v1/agent/stream"))
        self.assertIn(b'qa-test', req.data)
        self.assertEqual(turn.reply, "books 20, tools 80")
        self.assertIs(turn.done["verified"], True)
        self.assertIsNotNone(turn.ttft_s)

    def test_wrong_group_and_unrelated_metric_fail(self):
        turn = qa.Turn(evidence=[
            {"group": "north", "metric": "mean(delay_hours)", "value": 40},
            {"group": "south", "metric": "mean(delay_hours)", "value": 4},
            {"group": "north", "metric": "mean(cost)", "value": 4},
        ])
        self.assertEqual(
            qa.oracle_matches(turn, {"north": 4, "south": 40}, "delay_hours"),
            {"north": False, "south": False},
        )

    def test_verified_flag_alone_does_not_pass(self):
        turn = qa.Turn(
            done={"verified": True, "used_fallback": False,
                  "plan_mode": "llm_research"},
            reply="some answer",
        )
        result = qa.summarize(
            turn, "synthetic", "fast", {"north": 4}, "delay_hours"
        )
        self.assertFalse(result["passed"])
        self.assertFalse(result["checks"]["ground_truth"])

    def test_chart_requires_pinned_correct_values(self):
        version = {
            "verified": True, "source_step_id": "step_1",
            "figure": {"data": [{"x": ["north", "south"], "y": [4, 40]}]},
        }
        turn = qa.Turn(artifacts=[{"kind": "chart", "versions": [version]}])
        self.assertTrue(qa.chart_matches(turn, {"north": 4, "south": 40}))
        self.assertFalse(qa.chart_matches(turn, {"north": 40, "south": 4}))
        version["source_step_id"] = None
        self.assertFalse(qa.chart_matches(turn, {"north": 4, "south": 40}))

    def test_local_only_and_no_raw_diagnostics_in_report(self):
        self.assertTrue(qa.safe_local_url("http://host.docker.internal:11434"))
        self.assertFalse(qa.safe_local_url("https://api.example.com"))
        self.assertFalse(qa.safe_local_url("http://localhost@evil.example"))
        self.assertFalse(qa.safe_local_url("http://host.docker.internal", api=True))
        turn = qa.Turn(
            done={"fallback_reason": "timeout secret-value"},
            reply="secret-value",
            timeline=[{"summary": "SQL error secret-value", "tool": "text_to_sql"}],
        )
        result = qa.summarize(
            turn, "synthetic", "deep", {"north": 4}, "delay_hours"
        )
        self.assertNotIn("secret-value", str(result))
        self.assertIn("timeout", result["error_categories"])


    def test_precise_synthesis_failure_categories_are_sanitized(self):
        turn = qa.Turn(done={
            "fallback_reason": "unsupported_number",
            "synthesis_mode": "deterministic_fallback",
            "diagnostics": [
                {"reason": "context_mismatch", "claim": "private-value"},
                {"reason": "malformed_evidence_reference", "expected": "private-value"},
            ],
        })
        report = qa.summarize(turn, "synthetic", "fast", {"books": 20}, "revenue")
        self.assertEqual(report["fallback_categories"], ["unsupported_number"])
        self.assertEqual(report["synthesis_mode"], "deterministic_fallback")
        self.assertIn("context_mismatch", report["error_categories"])
        self.assertIn("malformed_evidence_reference", report["error_categories"])
        self.assertNotIn("private-value", str(report))


if __name__ == "__main__":
    unittest.main()
