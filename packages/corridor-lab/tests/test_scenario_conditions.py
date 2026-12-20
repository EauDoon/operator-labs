import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import route, scenario


class ScenarioConditionsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def review(self, left, right, *args, code=0):
        a, b = self.folder / "a.json", self.folder / "b.json"
        for path, content in [(a, left), (b, right)]:
            path.write_text(json.dumps(content), encoding="utf-8")
        result = subprocess.run([sys.executable, "-m", "corridor_lab", "diff", str(b), "--baseline", str(a), *args],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, code, result.stderr)
        return json.loads(result.stdout)

    def test_transaction_comparison_is_independent_of_metric_limits(self):
        a, b = scenario([route()]), scenario([route()])
        b["transaction"]["deadline_hours"] = "4"
        report = self.review(a, b, "--require-same-transaction", "--max-regression", "expected_sender_cost=0", code=1)
        self.assertTrue(report["regression_gate_passed"])
        self.assertEqual(list(report["transaction_changes"]), ["deadline_hours"])
        b["transaction"]["deadline_hours"] = "3.00"
        self.assertTrue(self.review(a, b, "--require-same-transaction")["transaction_gate_passed"])
        self.assertNotIn("transaction_changes", self.review(a, b))

    def test_transitions_use_route_mapping_and_distinguish_missing_rules(self):
        def case(name, floor):
            return scenario([route(name)], {"metric": "minimize_expected_sender_cost",
                                           "guardrails": {"minimum_probability_by_deadline": floor}})
        a, b = case("a", "0.8"), case("b", "0.9")
        args = ("--map-route", "a=b", "--guardrail-transitions")
        item, = self.review(a, b, *args)["guardrail_transitions"]
        self.assertEqual(item["transition"], "lost")
        self.assertEqual(item["candidate_failures"], ["minimum_probability_by_deadline"])
        del b["objective"]
        unknown, = self.review(a, b, *args)["guardrail_transitions"]
        self.assertIsNone(unknown["candidate_failures"])
        self.assertEqual(unknown["transition"], "unknown")
