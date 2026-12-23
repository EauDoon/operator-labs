import json
import re
import tempfile
import unittest
from contextlib import redirect_stdout
from html.parser import HTMLParser
from io import StringIO
from pathlib import Path

from helpers import ROOT, route, scenario

from corridor_lab.charts import CHARACTER_WIDTH, PALETTE, _tick_texts, _ticks, report_figures, short_names
from corridor_lab.cli import main
from corridor_lab.html_report import headline, render_html
from corridor_lab.page import MAX_EMBEDDED_JSON_BYTES
from corridor_lab.report import render_markdown, render_report

VOID = {"meta"}
EXAMPLE = ROOT / "examples" / "fictional-corridor"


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
        if tag not in VOID:
            self.open.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if not self.open or self.open.pop() != tag:
            raise AssertionError(f"unbalanced </{tag}>")

    def handle_data(self, data):
        self.text.append(data)


def run(*argv: object) -> tuple[int, str]:
    stdout = StringIO()
    with redirect_stdout(stdout):
        code = main([str(value) for value in argv])
    return code, stdout.getvalue()


class HtmlReportTests(unittest.TestCase):
    def assert_offline_page(self, page: str) -> PageReader:
        reader = PageReader(page)
        self.assertEqual(reader.open, [])
        self.assertEqual(reader.loads, [])
        self.assertNotIn("script", reader.tags)
        self.assertIn("default-src 'none'", page)
        self.assertNotRegex(page, r"url\(|@import|https?:")
        return reader

    def test_every_analysis_command_renders_one_offline_page(self):
        source = EXAMPLE / "embedded-scenario.json"
        cases = {
            "evaluate": [], "compare": ["--routes", EXAMPLE / "routes"], "pareto": ["--explain-dominance"], "deadline-profile": [],
            "sensitivity": ["--parameter", "fx_spread_bps", "--values", "10,50"],
            "stress-grid": ["--parameter-a", "fx_rate", "--values-a", "1.7,1.8", "--parameter-b", "fx_spread_bps", "--values-b", "10,50"],
            "transaction-sweep": ["--parameter", "deadline_hours", "--values", "1,8"],
            "transaction-grid": ["--parameter-a", "deadline_hours", "--values-a", "1,8", "--parameter-b", "volume_per_period", "--values-b", "10,100"],
            "cost-ledger": [], "outcome-ledger": [], "loss-profile": [],
        }
        for command, options in cases.items():
            with self.subTest(command=command):
                code, page = run(command, source, *options, "--format", "html")
                self.assertEqual(code, 0)
                reader = self.assert_offline_page(page)
                self.assertEqual(reader.tags.count("h1"), 1)
                self.assertEqual(run(command, source, *options, "--format", "html")[1], page)

    def test_batch_page_names_the_failed_item(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            (folder / "good.json").write_text(json.dumps(scenario(routes=[route()])), encoding="utf-8")
            (folder / "bad.json").write_text("{}", encoding="utf-8")
            _, page = run("batch", folder, "--format", "html")
        self.assert_offline_page(page)
        self.assertIn("1 of 2 scenarios evaluated", page)
        self.assertIn('class="fail"', page)

    def test_committed_example_page_matches_the_renderer(self):
        _, page = run("compare", EXAMPLE / "scenario.json", "--routes", EXAMPLE / "routes", "--format", "html")
        self.assertEqual(page, (EXAMPLE / "expected" / "compare.html").read_text(encoding="utf-8"))

    def test_output_suffix_selects_html(self):
        with tempfile.TemporaryDirectory() as directory:
            for name in ("report.html", "report.HTM"):
                path = Path(directory) / name
                self.assertEqual(main(["evaluate", str(EXAMPLE / "embedded-scenario.json"), "--output", str(path)]), 0)
                self.assertTrue(path.read_text(encoding="utf-8").startswith("<!doctype html>"))

    def test_report_text_cannot_add_markup(self):
        hostile = "<img src=x onerror=alert(1)>|`<b>`"
        report = {"report_version": "corridor-lab.analysis/v1", "analysis": hostile, "scope": hostile,
                  "scenario_id": hostile, "columns": ["name", "status"], "rows": [{"name": hostile, "status": hostile}], "note": hostile}
        page = render_html(report, render_markdown(report))
        reader = self.assert_offline_page(page)
        self.assertNotIn("img", reader.tags)
        self.assertNotIn("b", reader.tags)
        self.assertIn("<img src=x onerror=alert(1)>", "".join(reader.text))

    def test_page_shows_every_markdown_table_value(self):
        report = json.loads(run("evaluate", EXAMPLE / "embedded-scenario.json")[1])
        text = "".join(PageReader(render_report(report, "html")).text)
        for line in render_markdown(report).splitlines():
            if line.startswith("|") and "---" not in line:
                for cell in line.strip("|").split("|"):
                    self.assertIn(cell.strip().strip("`"), text)

    def test_large_reports_leave_out_the_embedded_json(self):
        report = {"report_version": "corridor-lab.analysis/v1", "analysis": "large", "scope": "s", "columns": [], "rows": [], "note": "x" * MAX_EMBEDDED_JSON_BYTES}
        self.assertNotIn("<details>", render_html(report, "# Large\n"))

    def test_every_colour_role_is_declared(self):
        page = render_report(json.loads(run("evaluate", EXAMPLE / "embedded-scenario.json")[1]), "html")
        self.assertLessEqual(set(re.findall(r"var\(--(\w+)\)", page)), set(PALETTE))


class HeadlineTests(unittest.TestCase):
    def report(self, value: dict) -> dict:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "scenario.json"
            path.write_text(json.dumps(value), encoding="utf-8")
            return json.loads(run("evaluate", path)[1])

    def test_no_objective_means_no_ranking_claim(self):
        self.assertEqual(headline(self.report(scenario(routes=[route("a"), route("b")])))[1], "2 declared routes compared")

    def test_no_eligible_route_is_the_headline(self):
        limits = {"metric": "minimize_expected_sender_cost", "guardrails": {"minimum_probability_by_deadline": "0.99"}}
        title = headline(self.report(scenario(routes=[route("a"), route("b")], objective=limits)))[1]
        self.assertEqual(title, "No route meets every guardrail")


class ChartTests(unittest.TestCase):
    def test_short_names_drop_only_a_shared_prefix_and_stay_unique(self):
        self.assertEqual(short_names(["fictional-a", "fictional-b"]), {"fictional-a": "a", "fictional-b": "b"})
        self.assertEqual(short_names(["one"]), {"one": "one"})
        for tail in ("", "same-ending" * 3):
            names = short_names(["long" * 20 + str(index) + tail for index in range(12)])
            self.assertEqual(len(set(names.values())), 12)
            self.assertTrue(all(len(name) <= 21 for name in names.values()))

    def test_axis_labels_stay_distinct_for_close_values(self):
        self.assertEqual(_tick_texts(*_ticks(1_500_000, 1_504_000)), ["1,500,000", "1,502,000", "1,504,000"])
        for low, high in ((1000.001, 1000.004), (0, 1), (-3, 7), (1e-9, 4e-9), (1e13, 3e13), (1e12, 1e12 + 5)):
            with self.subTest(low=low, high=high):
                texts = _tick_texts(*_ticks(low, high))
                self.assertEqual(len(set(texts)), len(texts))

    def test_x_labels_stay_inside_the_figure_and_apart(self):
        for low, high in ((1504000.10, 1504000.20), (1_100_000, 1_400_000), (1000000000.01, 1000000000.04), (1e-9, 4e-9), (0, 1)):
            with self.subTest(low=low, high=high):
                rows = [{"route_id": "a", "parameter": "send_amount", "value": repr(value), "expected_sender_cost": cost}
                        for value, cost in ((low, "1"), (high, "2"))]
                figure = report_figures({"report_version": "corridor-lab.sensitivity/v1", "rows": rows})[0]
                baseline = max(mark.points[1] for mark in figure.marks if mark.kind == "text" and mark.text != "send_amount")
                spans = [(mark.points[0] - len(mark.text) * CHARACTER_WIDTH / 2, mark.points[0] + len(mark.text) * CHARACTER_WIDTH / 2)
                         for mark in figure.marks if mark.kind == "text" and mark.points[1] == baseline]
                self.assertGreaterEqual(len(spans), 2)
                self.assertGreaterEqual(spans[0][0], 0)
                self.assertLessEqual(spans[-1][1], figure.width)
                self.assertTrue(all(left[1] < right[0] for left, right in zip(spans, spans[1:])))

    def test_hover_text_keeps_the_decimals_of_the_report(self):
        rows = [{"route_id": "a", "parameter": "send_amount", "value": value, "expected_sender_cost": cost}
                for value, cost in (("1504000.10", "1504321.55"), ("1504000.20", "1504999.25"))]
        figure = report_figures({"report_version": "corridor-lab.sensitivity/v1", "rows": rows})[0]
        self.assertIn("a: 1504000.10, 1504321.55", [mark.title for mark in figure.marks if mark.kind == "dot"])

    def test_marks_stay_inside_their_figure(self):
        for argv in (["evaluate"], ["deadline-profile"], ["pareto"], ["sensitivity", "--parameter", "fx_rate", "--values", "1.5,1.9"]):
            report = json.loads(run(argv[0], EXAMPLE / "embedded-scenario.json", *argv[1:])[1])
            for figure in report_figures(report):
                for mark in figure.marks:
                    with self.subTest(figure=figure.title, mark=mark):
                        self.assertIn(mark.role, PALETTE)
                        x, y = mark.points[:2]
                        right = x + mark.points[2] if mark.kind == "rect" else x
                        self.assertTrue(0 <= x <= right <= figure.width + 0.5)
                        self.assertTrue(0 <= y <= figure.height)

    def test_stress_grid_charts_the_metric_that_moves(self):
        cell = {"route_id": "a", "parameter_a": "fx_rate", "value_a": "1", "parameter_b": "fx_spread_bps", "expected_sender_cost": "5"}
        rows = [cell | {"value_b": "10", "expected_recipient_amount": "90"}, cell | {"value_b": "20", "expected_recipient_amount": "80"}]
        report = {"report_version": "corridor-lab.stress-grid/v1", "parameter_a": "fx_rate", "parameter_b": "fx_spread_bps", "rows": rows}
        self.assertIn("Expected recipient amount", report_figures(report)[0].summary)
        rows[1]["expected_sender_cost"] = "6"
        self.assertIn("Expected sender cost", report_figures(report)[0].summary)


if __name__ == "__main__":
    unittest.main()
