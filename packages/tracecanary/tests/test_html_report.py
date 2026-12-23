import json
import re
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path
from typing import get_args

from support import run_cli, write_fixture, write_json

from tracecanary.charts import PALETTE, report_figures
from tracecanary.findings import FINDINGS
from tracecanary.fixture import bundle
from tracecanary.html_report import headline, render_html
from tracecanary.report import ReportMode, UnsafeReportError, Violation, build_report


class PageReader(HTMLParser):
    """Checks nesting and collects what a page could load or run."""

    def __init__(self, page: str) -> None:
        super().__init__()
        self.open, self.tags, self.loads, self.text = [], [], [], []
        self.feed(page)
        self.close()

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        self.loads += [f"{tag} {name}={value}" for name, value in attrs
                       if name in {"src", "href", "srcset", "data", "action"} or name.startswith("on")]
        if tag != "meta":
            self.open.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if not self.open or self.open.pop() != tag:
            raise AssertionError(f"unbalanced </{tag}>")

    def handle_data(self, data):
        self.text.append(data)


class HtmlReportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temporary = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temporary.cleanup)
        cls.root = Path(temporary.name)
        cls.files = {name: write_fixture(cls.root / "files" / name, name) for name in bundle()}
        cls.canaries = [item["value"] for item in bundle()["contract.json"]["canaries"]]

    def assert_offline_page(self, page: str) -> PageReader:
        reader = PageReader(page)
        self.assertEqual(reader.open, [])
        self.assertEqual(reader.loads, [])
        self.assertNotIn("script", reader.tags)
        self.assertIn("default-src 'none'", page)
        self.assertNotRegex(page, r"url\(|@import|https?:")
        self.assertEqual(reader.tags.count("h1"), 1)
        for value in self.canaries:
            self.assertNotIn(value, page)
        return reader

    def test_every_single_export_command_renders_one_offline_page(self):
        contract, safe = ("--contract", self.files["contract.json"]), self.files["safe-export.json"]
        sparse, missing = self.files["sparse-retention.json"], self.files["missing-operational-fields.json"]
        cases = (
            (0, "The contract is valid", ("validate", self.files["contract.json"])),
            (0, "The contract has no direct conflicts", ("inspect-contract", self.files["contract.json"])),
            (0, "No findings in this export", ("check", *contract, "--input", safe)),
            (1, "2 findings across 2 codes", ("check", *contract, "--input", self.files["leaked-prompt.json"])),
            (0, "Every canary was exercised", ("control-check", *contract, "--input", self.files["positive-control.json"])),
            (2, "Canary not exercised, 4 times", ("control-check", *contract, "--input", safe)),
            (1, "Too few entities", ("population-gate", *contract, "--input", safe, "--scope", "span", "--minimum", "9")),
            (0, "The export declares no drops", ("dropped-telemetry", *contract, "--input", safe)),
            (0, "2 of 3 required fields complete", ("coverage", *contract, "--input", sparse)),
            (0, "1 required field missing", ("retention-matrix", *contract, "--input", sparse)),
            (1, "Coverage below the minimum", ("coverage-gate", *contract, "--input", sparse, "--minimum-ratio", "0.9")),
            (1, "Coverage rate fell", ("coverage-diff", *contract, "--baseline", safe, "--candidate", sparse)),
            (1, None, ("diff", *contract, "--baseline", safe, "--candidate", missing)),
            (0, "The contract review found nothing to fix", ("contract", "review", self.files["contract.json"])),
        )
        for expected, title, argv in cases:
            with self.subTest(argv=argv[0], title=title):
                code, page, errors = run_cli(*argv, "--format", "html")
                self.assertEqual((code, errors), (expected, ""))
                self.assert_offline_page(page)
                self.assertEqual(run_cli(*argv, "--format", "html")[1], page)
                if title is not None:
                    self.assertIn(f">{title}</h1>", page)

    def test_a_finding_shows_its_location_meaning_and_next_step(self):
        argv = ("check", "--contract", self.files["contract.json"], "--input", self.files["leaked-prompt.json"], "--format")
        report, page = json.loads(run_cli(*argv, "json")[1]), run_cli(*argv, "html")[1]
        for issue in report["violations"]:
            self.assertIn(issue["path"], page)
            self.assertIn(FINDINGS[issue["code"]].next_step, page)

    def test_batch_page_lists_every_file(self):
        for command in ("batch", "coverage-batch"):
            code, page, _ = run_cli(command, "--contract", self.files["contract.json"], "--input-dir", self.root / "files", "--include-paths", "--format", "html")
            self.assertEqual(code, 2)
            text = "".join(self.assert_offline_page(page).text)
            for name in self.files:
                self.assertIn(name, text)

    def test_campaign_and_comparison_pages(self):
        project = self.root / "project"
        for name in ("contract.json", "safe-export.json", "sparse-retention.json"):
            write_fixture(project / name, name)
        self.assertEqual(run_cli("project", "create", "--directory", project, "--project-id", "p", "--contract", project / "contract.json",
                                 "--baseline", project / "safe-export.json", "--candidate", project / "sparse-retention.json")[0], 0)
        summaries = [self.root / "one.json", self.root / "two.json"]
        for summary, options in zip(summaries, ((), ("--candidate", self.files["leaked-prompt.json"]))):
            code, page, _ = run_cli("campaign", "run", project, "--save-summary", summary, "--output", self.root / "campaign.html", *options)
            self.assert_offline_page((self.root / "campaign.html").read_text(encoding="utf-8"))
        self.assertIn("The campaign found a regression", (self.root / "campaign.html").read_text(encoding="utf-8"))
        code, page, _ = run_cli("campaign", "compare", *summaries, "--fail-on-regression", "--format", "html")
        self.assertEqual(code, 1)
        self.assert_offline_page(page)
        self.assertIn("The campaign went from pass to regression", page)

    def test_output_suffix_selects_html_only_without_a_format(self):
        argv = ("check", "--contract", self.files["contract.json"], "--input", self.files["safe-export.json"], "--output")
        run_cli(*argv, self.root / "a.HTML")
        run_cli(*argv, self.root / "b.html", "--format", "json")
        run_cli(*argv, self.root / "c.txt")
        self.assertTrue((self.root / "a.HTML").read_text(encoding="utf-8").startswith("<!doctype html>"))
        self.assertEqual(json.loads((self.root / "b.html").read_text(encoding="utf-8"))["mode"], "check")
        self.assertTrue((self.root / "c.txt").read_text(encoding="utf-8").startswith("TraceCanary: PASS"))

    def test_protected_values_fail_closed_even_when_html_escapes_them(self):
        value = 'synthetic<&"canary">'
        report = json.loads(run_cli("check", "--contract", self.files["contract.json"], "--input", self.files["leaked-prompt.json"], "--format", "json")[1])
        report["violations"][0]["path"] = f"/a/{value}/b"
        self.assertIn("&lt;&amp;&quot;canary", render_html(report))
        with self.assertRaises(UnsafeReportError):
            render_html(report, (value,))

    def test_report_text_cannot_add_markup(self):
        report = json.loads(run_cli("check", "--contract", self.files["contract.json"], "--input", self.files["leaked-prompt.json"], "--format", "json")[1])
        report["violations"][0].update(code="<b>", path="<img src=x onerror=alert(1)>", label="</main>")
        self.assertNotIn("img", self.assert_offline_page(render_html(report)).tags)

    def test_a_canary_in_an_attribute_key_never_reaches_the_page(self):
        value = "synthetic-key-canary-1"
        contract = bundle()["contract.json"]
        contract["canaries"][0]["value"] = value
        trace = json.loads(json.dumps(bundle()["safe-export.json"]))
        trace["resourceSpans"][0]["resource"]["attributes"].append({"key": f"gen_ai.prompt.{value}", "value": {"stringValue": value}})
        _, page, _ = run_cli("check", "--contract", write_json(self.root / "k.json", contract), "--input", write_json(self.root / "t.json", trace), "--format", "html")
        self.assertNotIn(value, page)

    def test_a_saved_file_is_not_reported_as_a_passed_check(self):
        for mode in ("project-save", "contract-save", "starter"):
            with self.subTest(mode=mode):
                _, title, lede, role = headline(build_report("tracecanary/v1", "pass", [], mode=mode))
                self.assertNotIn("pass", title.lower())
                self.assertEqual(role, "ink")
        self.assertIn("Nothing was checked", headline(build_report("tracecanary/v1", "pass", [], mode="project-save"))[2])

    def test_guidance_is_the_headline_when_no_check_ran(self):
        report = build_report("tracecanary/v1", "unresolved", [Violation("GUI005", "", "The files could not be read. Check the format. (bad.json)")], mode="check")
        self.assertEqual(headline(report)[1:3], ("The files could not be read", "Check the format. (bad.json)"))
        for mode in get_args(ReportMode):
            with self.subTest(mode=mode):
                guidance = build_report("tracecanary/v1", "unresolved", [Violation("GUI001", "", "Select a file.")], mode=mode)
                self.assertEqual(headline(guidance)[1], "Select a file")
                self.assertIn("GUI001", render_html(guidance))

    def test_page_markup_does_not_withhold_a_report(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            write_fixture(root / "exports" / "safe.json", "safe-export.json")
            contract = json.loads(json.dumps(bundle()["contract.json"]))
            contract["canaries"].append({"label": "style", "category": "prompt", "value": "sans-serif"})
            contract = write_json(root / "contract.json", contract)
            for command in (("batch", "--contract", contract, "--input-dir", root / "exports"), ("contract", "review", contract)):
                with self.subTest(command=command[0]):
                    code, page, _ = run_cli(*command, "--format", "html")
                    self.assertEqual(code, 0)
                    self.assertTrue(page.startswith("<!doctype html>") or page.startswith("<!DOCTYPE html>"))

    def test_descriptive_reports_make_no_verdict_colour(self):
        report = json.loads(run_cli("coverage", "--contract", self.files["contract.json"], "--input", self.files["sparse-retention.json"], "--format", "json")[1])
        self.assertEqual(headline(report)[3], "ink")

    def test_marks_stay_inside_their_figure(self):
        for argv in (("coverage-gate", "--input", self.files["sparse-retention.json"], "--minimum-ratio", "0.9"),
                     ("population-gate", "--input", self.files["safe-export.json"], "--scope", "span", "--minimum", "9"),
                     ("batch", "--input-dir", self.root / "files")):
            report = json.loads(run_cli(argv[0], "--contract", self.files["contract.json"], *argv[1:], "--format", "json")[1])
            figures = report_figures(report)
            self.assertTrue(figures)
            for mark in (mark for figure in figures for mark in figure.marks):
                with self.subTest(argv=argv[0], mark=mark):
                    self.assertIn(mark.role, PALETTE)
                    right = mark.points[0] + (mark.points[2] if mark.kind == "rect" else 0)
                    self.assertTrue(0 <= mark.points[0] <= right <= 440.5)


class FindingTableTests(unittest.TestCase):
    ROOT = Path(__file__).resolve().parents[1]

    def test_every_code_in_the_source_is_explained(self):
        used = set()
        for path in (self.ROOT / "src" / "tracecanary").glob("*.py"):
            used |= set(re.findall(r"\bTC\d{3}\b", path.read_text(encoding="utf-8")))
        self.assertEqual(used - {"TC000"}, set(FINDINGS))

    def test_the_specification_lists_the_same_codes(self):
        text = (self.ROOT / "docs" / "SPECIFICATIONS.md").read_text(encoding="utf-8")
        self.assertEqual(set(re.findall(r"^\| `(TC\d{3})` \|", text, re.MULTILINE)), set(FINDINGS))

    def test_explain_prints_one_code_every_code_or_a_clear_error(self):
        code, one, _ = run_cli("explain", "tc001")
        self.assertEqual(code, 0)
        self.assertIn(FINDINGS["TC001"].next_step, one)
        self.assertNotIn("TC002", one)
        self.assertEqual(run_cli("explain")[1].count("Next step:"), len(FINDINGS))
        code, output, errors = run_cli("explain", "TC001", "TC999")
        self.assertEqual((code, output), (2, ""))
        self.assertIn("unknown finding code", errors)


if __name__ == "__main__":
    unittest.main()
