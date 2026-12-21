import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import route, scenario


class BatchContinuityTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.folder = self.root / "portfolio"
        self.folder.mkdir()
        self.sample = json.dumps(scenario([route()]))
        (self.folder / "a.json").write_text(self.sample, encoding="utf-8")
        (self.folder / "b.json").write_text("{", encoding="utf-8")
        self.prior = self.root / "old.json"
        self.prior.write_text(json.dumps(self.batch(code=2)), encoding="utf-8")
        (self.folder / "b.json").rename(self.folder / "c.json")
        self.options = ["--baseline", str(self.prior)]
        self.move = ["--map-path", "b.json=c.json"]

    def batch(self, *args, code=0):
        result = subprocess.run([sys.executable, "-m", "corridor_lab", "batch", str(self.folder),
                                 "--include-paths", "--format", "json", *args],
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, code, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        return json.loads(result.stdout) if result.stdout else None

    def test_repair_and_retry_across_a_move(self):
        (self.folder / "c.json").write_text(self.sample, encoding="utf-8")
        changes = self.batch(*self.options, *self.move)["changes"]
        self.assertEqual(changes["recovered"], ["c.json"])
        self.assertFalse(changes["removed"] or changes["added"])
        retry = self.batch(*self.options, *self.move, "--retry-unresolved")
        self.assertEqual([row["path"] for row in retry["items"]], ["c.json"])
        self.assertIsNone(self.batch(*self.options, *self.move, *self.move, code=2))

    def test_move_alone_does_not_change_an_unresolved_result(self):
        before = self.prior.read_bytes()
        flags = [*self.options, *self.move, "--require-baseline-coverage"]
        report = self.batch(*flags, code=2)
        self.assertEqual(report["changes"]["unchanged"], ["a.json", "c.json"])
        self.assertFalse(report["changes"]["changed"])
        self.assertTrue(report["coverage"]["complete"])
        self.assertTrue(report["items"][1]["report"]["error"].startswith("c.json: "))
        (self.folder / "c.json").write_text("{}", encoding="utf-8")
        self.assertEqual(self.batch(*flags, code=2)["changes"]["changed"], ["c.json"])
        self.assertEqual(self.prior.read_bytes(), before)

    def test_coverage_and_evaluation_are_independent(self):
        flag = "--require-baseline-coverage"
        self.assertEqual(self.batch(*self.options, flag, code=2)["coverage"]["missing"], ["b.json"])
        (self.folder / "c.json").write_text(self.sample, encoding="utf-8")
        self.assertEqual(self.batch(*self.options, flag, code=1)["status"], "pass")
        self.assertTrue(self.batch(*self.options, flag, *self.move)["coverage"]["complete"])
        self.assertIsNone(self.batch(*self.options, flag, "--retry-unresolved", code=2))
