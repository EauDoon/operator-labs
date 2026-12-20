import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import route, scenario


class ParetoReviewTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "scenario.json"
        self.a, self.b = route("a"), route("b")
        self.a["outcomes"][0]["delay_hours"] = "4"
        self.b["fixed_fee_send"] = "1.001"
        self.objective = {
            "metric": "minimize_expected_sender_cost",
            "guardrails": {"minimum_probability_by_deadline": "0.8"},
        }

    def review(self, *args, code=0):
        self.path.write_text(json.dumps(scenario([self.b, self.a], self.objective)), encoding="utf-8")
        result = subprocess.run(
            [sys.executable, "-m", "corridor_lab", "pareto", str(self.path), *args],
            capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, code, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        if code:
            self.assertEqual(result.stdout, "")
            return
        return json.loads(result.stdout)

    def test_guardrails_can_reveal_a_previously_dominated_route(self):
        default = self.review()
        self.assertNotIn("excluded", default)
        self.assertNotIn("dominated", default)
        self.assertEqual(default["frontier"][0]["route_id"], "a")
        filtered = self.review("--eligible-only", "--explain-dominance")
        self.assertEqual(filtered["frontier"][0]["route_id"], "b")
        self.assertEqual(filtered["dominated"], [])
        self.assertEqual(filtered["excluded"], [{"route_id": "a", "failed_guardrails": ["minimum_probability_by_deadline"]}])
        self.objective["guardrails"]["minimum_probability_by_deadline"] = "1"
        self.assertEqual(self.review("--eligible-only")["frontier"], [])
        self.objective = None
        self.review("--eligible-only", code=2)

    def test_unrounded_differences_and_exact_ties(self):
        row, = self.review("--explain-dominance")["dominated"]
        self.assertEqual(row, {"route_id": "b", "by": [
            {"route_id": "a", "sender_saving": "0.001", "recipient_gain": "0.001584"}
        ]})
        self.b["fixed_fee_send"] = "1"
        tied = self.review("--explain-dominance")
        self.assertEqual(tied["dominated"], [])
        self.assertEqual([r["route_id"] for r in tied["frontier"]], ["a", "b"])
