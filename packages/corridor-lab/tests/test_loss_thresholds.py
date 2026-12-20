import json
import subprocess
import sys
import unittest
from pathlib import Path


class LossThresholdsTests(unittest.TestCase):
    def profile(self, *args, code=0):
        example = Path(__file__).resolve().parents[1] / "examples/fictional-corridor/embedded-scenario.json"
        result = subprocess.run([sys.executable, "-m", "corridor_lab", "loss-profile", str(example),
                                 "--format", "json", *args], capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, code, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        if code == 2:
            self.assertFalse(result.stdout)
            return
        return json.loads(result.stdout)["rows"]

    def test_common_thresholds_in_declared_order(self):
        rows = self.profile("--thresholds", "20,10")
        self.assertEqual([(r["loss_threshold_send"], r["expected_excess_loss_send"]) for r in rows],
                         [("20", "0"), ("10", "0.2"), ("20", "0.075"), ("10", "0.225")])
        self.profile("--thresholds", "10,10.0", code=2)
        self.profile("--thresholds", "-1", code=2)

    def test_minimum_uses_all_breakpoints(self):
        def solve(cap):
            rows = self.profile("--thresholds", "10", "--max-exceedance", cap)
            return [r["minimum_threshold_send"] for r in rows]
        self.assertEqual(solve("0.015"), ["20", "0"])
        self.assertEqual(solve("0"), ["20", "25"])
        self.assertEqual(solve("1"), ["0", "0"])
        self.profile("--max-exceedance", "1.01", code=2)
