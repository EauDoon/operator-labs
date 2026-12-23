import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tracecanary.batching import run_batch
from tracecanary.fixture import bundle
from tracecanary.gui import save_gui_report
from tracecanary.gui_controller import GuiResult, TraceCanaryController


def _gui_result(result: GuiResult) -> GuiResult:
    return result


class GuiReportExportProtectionTests(unittest.TestCase):
    """GUI report exports reuse CLI protection and never replace inputs."""

    @classmethod
    def setUpClass(cls):
        cls._temporary = tempfile.TemporaryDirectory()
        root = Path(cls._temporary.name)
        cls.paths: dict[str, Path] = {}
        for name, data in bundle().items():
            path = root / name
            path.write_text(json.dumps(data), encoding="utf-8", newline="\n")
            cls.paths[name] = path

    @classmethod
    def tearDownClass(cls):
        cls._temporary.cleanup()

    def _controller(self) -> TraceCanaryController:
        return TraceCanaryController()

    def test_save_rejects_replacing_contract_input(self):
        controller = self._controller()
        result = _gui_result(controller.check(self.paths["contract.json"], self.paths["safe-export.json"]))
        self.assertEqual(result.status, "pass")
        before = self.paths["contract.json"].read_bytes()
        with self.assertRaisesRegex(Exception, "must not replace an input"):
            save_gui_report(self.paths["contract.json"], result, "json")
        self.assertEqual(self.paths["contract.json"].read_bytes(), before)

    def test_save_rejects_replacing_trace_input(self):
        controller = self._controller()
        result = _gui_result(controller.check(self.paths["contract.json"], self.paths["safe-export.json"]))
        before = self.paths["safe-export.json"].read_bytes()
        with self.assertRaisesRegex(Exception, "must not replace an input"):
            save_gui_report(self.paths["safe-export.json"], result, "human")
        self.assertEqual(self.paths["safe-export.json"].read_bytes(), before)

    def test_save_rejects_hard_link_collision(self):
        controller = self._controller()
        result = _gui_result(controller.check(self.paths["contract.json"], self.paths["safe-export.json"]))
        before = self.paths["safe-export.json"].read_bytes()
        hardlink = self.paths["safe-export.json"].parent / "hardlink-report.txt"
        try:
            os.link(self.paths["safe-export.json"], hardlink)
        except (NotImplementedError, OSError):
            self.skipTest("hard links are unavailable")
        with self.assertRaisesRegex(Exception, "must not replace an input"):
            save_gui_report(hardlink, result, "human")
        self.assertEqual(self.paths["safe-export.json"].read_bytes(), before)

    def test_save_rejects_symlink_collision(self):
        controller = self._controller()
        result = _gui_result(controller.check(self.paths["contract.json"], self.paths["safe-export.json"]))
        before = self.paths["safe-export.json"].read_bytes()
        symlink = self.paths["safe-export.json"].parent / "symlink-report.txt"
        try:
            os.symlink(self.paths["safe-export.json"].name, symlink)
        except (NotImplementedError, OSError):
            self.skipTest("symlinks are unavailable")
        with self.assertRaisesRegex(Exception, "must not replace an input"):
            save_gui_report(symlink, result, "human")
        self.assertEqual(self.paths["safe-export.json"].read_bytes(), before)

    def test_save_rejects_destination_inside_scanned_batch_directory(self):
        result = GuiResult(
            status="pass",
            exit_code=0,
            human="TraceCanary: PASS (0 finding(s))",
            json="{}",
            inputs=(self.paths["contract.json"],),
            input_dir=self.paths["safe-export.json"].parent,
        )
        with self.assertRaisesRegex(Exception, "outside the input directory"):
            save_gui_report(self.paths["safe-export.json"].parent / "batch-report.json", result, "json")

    def test_a_page_that_would_show_a_canary_is_withheld(self):
        contract = json.loads(json.dumps(bundle()["contract.json"]))
        contract["canaries"].append({"label": "clash", "category": "prompt", "value": "guarantee of privacy"})
        path = self.paths["contract.json"].parent / "clash-contract.json"
        path.write_text(json.dumps(contract), encoding="utf-8")
        exports = self.paths["contract.json"].parent / "clash-exports"
        exports.mkdir()
        (exports / "safe.json").write_bytes(self.paths["safe-export.json"].read_bytes())
        controller = self._controller()
        for result in (controller.check(path, self.paths["safe-export.json"]), controller.batch(path, exports),
                       controller.run_campaign_selections(contract_path=path, input_path=self.paths["safe-export.json"], baseline_path=None, batch_path=None)):
            with self.subTest(mode=result.mode):
                self.assertNotEqual(result.json, "")
                self.assertEqual(result.page, "")
                destination = path.parent / f"withheld-{result.mode}.html"
                with self.assertRaisesRegex(Exception, "no web page"):
                    save_gui_report(destination, result, "html")
                self.assertFalse(destination.exists())
        self.assertIn("<h1", controller.check(self.paths["contract.json"], self.paths["safe-export.json"]).page)

    def _contract_with(self, value: str) -> Path:
        contract = json.loads(json.dumps(bundle()["contract.json"]))
        contract["canaries"].append({"label": "clash", "category": "prompt", "value": value})
        path = Path(tempfile.mkdtemp(dir=self._temporary.name)) / "contract.json"
        path.write_text(json.dumps(contract), encoding="utf-8")
        return path

    def _exports(self) -> Path:
        directory = Path(tempfile.mkdtemp(dir=self._temporary.name))
        (directory / "safe.json").write_bytes(self.paths["safe-export.json"].read_bytes())
        return directory

    def test_a_canary_in_a_page_title_or_table_label_withholds_the_page(self):
        for value in ("passed | TraceCanary", "File, Status, Findings"):
            with self.subTest(value=value):
                result = self._controller().batch(self._contract_with(value), self._exports())
                self.assertEqual((result.status, result.page), ("pass", ""))

    def test_batch_text_with_a_canary_is_withheld_like_the_command_line(self):
        for value in ("file(s)", '"items":['):
            with self.subTest(value=value):
                result = self._controller().batch(self._contract_with(value), self._exports())
                self.assertEqual((result.exit_code, result.human, result.json, result.page), (2, "", "", ""))

    def test_guidance_after_the_contract_loaded_is_checked_too(self):
        result = self._controller().check(self._contract_with("guarantee of privacy"), self.paths["invalid-export.json"])
        self.assertIn("GUI005", result.human)
        self.assertEqual(result.page, "")

    def test_a_run_keeps_the_contract_it_started_with(self):
        contract, exports = self._contract_with("TCANARY_FIRST"), self._exports()

        def run_then_edit(*args, **options):
            report = run_batch(*args, **options)
            contract.write_text("{}", encoding="utf-8")
            return report

        with patch("tracecanary.gui_controller.run_batch", run_then_edit):
            result = self._controller().batch(contract, exports)
        self.assertEqual(result.status, "pass")
        self.assertNotEqual(result.page, "")

    def test_failed_write_cleans_up_temporary_files(self):
        controller = self._controller()
        result = _gui_result(controller.check(self.paths["contract.json"], self.paths["safe-export.json"]))
        blocker = self.paths["safe-export.json"].parent / "occupied-destination"
        blocker.mkdir()
        with self.assertRaises(OSError):
            save_gui_report(blocker, result, "json")
        leftovers = [entry.name for entry in blocker.parent.iterdir() if entry.name.startswith(".tracecanary-")]
        self.assertEqual(leftovers, [])

    def test_failed_protection_preserves_existing_report_file(self):
        controller = self._controller()
        result = _gui_result(controller.check(self.paths["contract.json"], self.paths["safe-export.json"]))
        destination = self.paths["safe-export.json"].parent / "previous-report.json"
        destination.write_text("previous report", encoding="utf-8")
        with self.assertRaisesRegex(Exception, "must not replace an input"):
            save_gui_report(self.paths["safe-export.json"], result, "json")
        self.assertEqual(destination.read_text(encoding="utf-8"), "previous report")

    def test_successful_save_writes_rendered_report(self):
        controller = self._controller()
        result = _gui_result(controller.check(self.paths["contract.json"], self.paths["safe-export.json"]))
        destination = self.paths["safe-export.json"].parent / "saved-report.json"
        save_gui_report(destination, result, "json")
        saved = json.loads(destination.read_text(encoding="utf-8"))
        self.assertEqual(saved["status"], "pass")
        self.assertNotIn("TCANARY", destination.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
