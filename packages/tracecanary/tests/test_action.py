"""Runs the entry point of the GitHub Action the way a runner does."""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from support import write_fixture

PACKAGE = Path(__file__).resolve().parents[1]


@unittest.skipIf(os.name == "nt" or shutil.which("bash") is None, "needs a POSIX bash")
class ActionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        write_fixture(self.root / "contract.json", "contract.json")
        write_fixture(self.root / "exports" / "safe.json", "safe-export.json")

    def run_action(self, *, recursive="false", action_path=PACKAGE):
        output = self.root / "output"
        output.write_text("", encoding="utf-8")
        environment = dict(
            os.environ,
            PATH=os.pathsep.join((str(Path(sys.executable).parent), os.environ["PATH"])),
            GITHUB_ACTION_PATH=str(action_path), GITHUB_OUTPUT=str(output), GITHUB_STEP_SUMMARY=str(self.root / "summary"),
            TRACECANARY_CONTRACT=str(self.root / "contract.json"), TRACECANARY_INPUT_DIR=str(self.root / "exports"),
            TRACECANARY_BASELINE="", TRACECANARY_RECURSIVE=recursive, TRACECANARY_REPORT_DIR=str(self.root / "report"),
        )
        environment.pop("PYTHONPATH", None)
        done = subprocess.run(["bash", str(PACKAGE / "action.sh")], env=environment, cwd=self.root, capture_output=True, text=True, timeout=120)
        outputs = dict(line.split("=", 1) for line in output.read_text(encoding="utf-8").splitlines())
        return done, outputs

    def test_a_clean_directory_passes_and_names_both_reports(self):
        done, outputs = self.run_action()
        self.assertEqual((done.returncode, outputs["status"]), (0, "pass"), done.stdout + done.stderr)
        self.assertTrue(Path(outputs["html"]).is_file() and Path(outputs["sarif"]).is_file())

    def test_any_spelling_of_true_reaches_a_nested_leak(self):
        write_fixture(self.root / "exports" / "nested" / "leak.json", "leaked-prompt.json")
        for recursive in ("true", "True", "TRUE"):
            with self.subTest(recursive=recursive):
                done, outputs = self.run_action(recursive=recursive)
                self.assertEqual((done.returncode, outputs["status"]), (1, "regression"))

    def test_an_unclear_recursive_value_is_refused(self):
        done, outputs = self.run_action(recursive="yes")
        self.assertEqual((done.returncode, outputs), (2, {"status": "unresolved"}))
        self.assertIn("must be true or false", done.stdout)

    def test_a_tool_that_cannot_start_is_not_a_regression(self):
        done, outputs = self.run_action(action_path=self.root)
        self.assertEqual((done.returncode, outputs), (2, {"status": "unresolved"}))


if __name__ == "__main__":
    unittest.main()
