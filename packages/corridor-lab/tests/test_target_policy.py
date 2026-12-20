import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import route, scenario


class TargetPolicyTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "target.json"
        red = route("red")
        red["outcomes"][0]["delay_hours"] = "5"
        self.doc = scenario([red, route("blue")], {
            "metric": "minimize_expected_sender_cost",
            "guardrails": {"minimum_probability_by_deadline": "0.8", "maximum_tail_hours": "5"},
        })
        self.doc["transaction"]["deadline_hours"] = "6"

    def search(self, values, *args, code=0):
        self.path.write_text(json.dumps(self.doc), encoding="utf-8")
        result = subprocess.run(
            [sys.executable, "-m", "corridor_lab", "target-search", str(self.path),
             "--parameter", "deadline_hours", "--values", values, "--format", "json",
             "--constraint", "expected_sender_cost_at_most=baseline",
             "--shared-route", "red", "--shared-route", "blue", *args],
            capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, code, result.stderr)
        return json.loads(result.stdout) if code != 2 else None

    def test_guardrails_add_to_explicit_limits(self):
        self.assertEqual(self.search("1,2,5")["shared_values"], ["1", "2", "5"])
        option = "--respect-guardrails"
        result = self.search("1,2,5", option)
        self.assertEqual(result["shared_values"], ["5"])
        self.assertEqual({r["route_id"]: r["value"] for r in result["rows"] if r["status"] == "summary"},
                         {"red": "5", "blue": "2"})
        self.search("5,7", option, "--constraint", "expected_sender_cost_at_most=0", code=1)
        self.doc["objective"]["guardrails"]["maximum_tail_hours"] = "4"
        self.search("5,7", option, code=1)
        del self.doc["objective"]
        self.search("5,7", option, code=2)

    def test_nearest_keeps_ties_and_requires_shared_feasibility(self):
        def choices(values, code=0):
            data = self.search(values, "--respect-guardrails", "--nearest-current", code=code)
            return [(r["route_id"], r["value"], r["observed"]) for r in data["rows"] if r["status"] == "nearest"]

        self.assertEqual(choices("7,2,5"), [(key, value, delta) for key in ("blue", "red", "blue, red")
                                            for value, delta in (("5", "-1"), ("7", "1"))])
        self.assertEqual(choices("2,1", code=1), [("blue", "2", "-4")])
        self.assertEqual(choices("6,7")[-1], ("blue, red", "6", "0"))
