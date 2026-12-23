"""diff-dir pairs two directories by name and never passes an unpaired file."""

import json
import os
import tempfile
import unittest
import xml.etree.ElementTree as ET
from dataclasses import replace
from pathlib import Path

from support import run_cli, write_fixture
from tracecanary.canonical import InputError
from tracecanary.contract import parse_contract
from tracecanary.directory import diff_directories
from tracecanary.fixture import PROMPT, bundle
from tracecanary.report import UnsafeReportError, render_batch_human


class DirectoryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.baseline, self.candidate = self.root / "baseline", self.root / "candidate"
        self.baseline.mkdir()
        self.candidate.mkdir()
        self.contract = parse_contract(bundle()["contract.json"])

    def pair(self, name="example.json", candidate="safe-export.json", baseline="safe-export.json"):
        write_fixture(self.baseline / name, baseline)
        write_fixture(self.candidate / name, candidate)

    def report(self, **options):
        return diff_directories(self.contract, self.baseline, self.candidate, **options)

    def cli(self, *extra):
        contract = write_fixture(self.root / "contract.json", "contract.json")
        return run_cli("diff-dir", "--contract", contract, "--baseline-dir", self.baseline, "--candidate-dir", self.candidate, *extra)

    def test_safe_pairs_pass_in_a_stable_order(self):
        self.pair("z.json")
        self.pair("A.JSON")
        report = self.report(include_paths=True)
        self.assertEqual(report["status"], "pass")
        self.assertEqual([item["path"] for item in report["items"]], ["A.JSON", "z.json"])
        self.assertEqual({item["report"]["mode"] for item in report["items"]}, {"diff"})
        self.assertNotIn("path", self.report()["items"][0])

    def test_leaks_and_lost_fields_are_regressions(self):
        self.pair("leak.JSON", "leaked-prompt.json")
        self.pair("lost.json", "missing-operational-fields.json")
        report = self.report()
        self.assertEqual([item["status"] for item in report["items"]], ["regression", "regression"])
        self.assertEqual(report["status"], "regression")
        self.assertNotIn(PROMPT, json.dumps(report))

    def test_an_unpaired_file_is_unresolved_on_either_side(self):
        self.pair("leak.json", "leaked-prompt.json")
        write_fixture(self.baseline / "removed.json", "safe-export.json")
        write_fixture(self.candidate / "added.json", "safe-export.json")
        report = self.report(include_paths=True)
        self.assertEqual(report["status"], "unresolved")
        found = {item["path"]: item["report"]["violations"][0] for item in report["items"]}
        self.assertEqual(found["removed.json"]["code"], "TC007")
        self.assertIn("candidate directory has no file", found["removed.json"]["message"])
        self.assertIn("baseline directory has no file", found["added.json"]["message"])

    def test_a_bad_file_or_baseline_does_not_hide_other_results(self):
        self.pair("a.json")
        self.pair("broken.json")
        (self.candidate / "broken.json").write_text('{"broken":', encoding="utf-8")
        self.pair("failing.json", baseline="leaked-prompt.json")
        items = self.report()["items"]
        self.assertEqual([item["status"] for item in items], ["pass", "unresolved", "unresolved"])
        self.assertEqual([item["report"]["violations"][0]["code"] for item in items[1:]], ["TC006", "TC900"])

    def test_recursion_pairs_relative_paths(self):
        self.pair("nested/example.json")
        with self.assertRaises(InputError):
            self.report()
        self.assertEqual(self.report(recursive=True, include_paths=True)["items"][0]["path"], "nested/example.json")

    def test_the_file_limit_covers_all_names_together(self):
        self.contract = replace(self.contract, max_batch_files=1)
        write_fixture(self.baseline / "a.json", "safe-export.json")
        write_fixture(self.candidate / "b.json", "safe-export.json")
        with self.assertRaises(InputError):
            self.report()

    def test_symlinked_files_are_not_compared(self):
        self.pair()
        try:
            os.symlink(self.candidate / "example.json", self.candidate / "link.json")
        except (OSError, NotImplementedError):
            self.skipTest("this account cannot create symlinks")
        self.assertEqual(len(self.report()["items"]), 1)

    def test_a_shown_file_name_cannot_disclose_a_canary(self):
        self.pair(f"{PROMPT}.json")
        self.assertEqual(self.report()["status"], "pass")
        with self.assertRaises(UnsafeReportError):
            self.report(include_paths=True)
        self.assertEqual(self.cli("--include-paths"), (2, "", ""))

    def test_every_format_and_exit_status(self):
        self.pair("example.json", "leaked-prompt.json")
        for name in ("human", "json", "html", "sarif", "junit"):
            with self.subTest(name):
                code, stdout, _ = self.cli("--format", name, "--include-paths")
                self.assertEqual(code, 1)
                self.assertIn("example.json", stdout)
                self.assertNotIn(PROMPT, stdout)
                if name == "junit":
                    self.assertEqual(ET.fromstring(stdout).attrib["failures"], "1")

    def test_missing_directories_and_empty_directories_exit_2(self):
        self.assertEqual(self.cli()[0], 2)
        self.pair()
        self.baseline = self.root / "absent"
        code, stdout, stderr = self.cli()
        self.assertEqual((code, stdout), (2, ""))
        self.assertIn("--baseline-dir must be a directory", stderr)

    def test_a_report_cannot_be_written_into_either_directory(self):
        self.pair()
        for directory in (self.baseline, self.candidate):
            with self.subTest(directory.name):
                code, _, _ = self.cli("--output", directory / "report.json")
                self.assertEqual(code, 2)
                self.assertFalse((directory / "report.json").exists())
        self.assertEqual(self.cli("--output", self.root / "report.html")[0], 0)
        self.assertIn("<html", (self.root / "report.html").read_text(encoding="utf-8"))


class HumanPathTests(unittest.TestCase):
    def test_human_batches_show_requested_names_on_one_line_each(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            contract = write_fixture(root / "contract.json", "contract.json")
            exports = root / "exports"
            write_fixture(exports / "safe.json", "safe-export.json")
            arguments = ("batch", "--contract", contract, "--input-dir", exports, "--format", "human")
            self.assertIn('- item-0001: pass "safe.json"\n', run_cli(*arguments, "--include-paths")[1])
            self.assertNotIn("safe.json", run_cli(*arguments)[1])

    def test_a_line_break_in_a_name_cannot_forge_a_line(self):
        item = {"id": "item-0001", "status": "pass", "report": {}, "path": "a\n- item-0002: pass"}
        text = render_batch_human({"batch_version": "tracecanary.batch/v1", "contract_version": "tracecanary/v1", "status": "pass", "items": [item]})
        self.assertNotIn("\n- item-0002", text)


if __name__ == "__main__":
    unittest.main()
