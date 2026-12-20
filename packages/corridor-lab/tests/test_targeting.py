import csv
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from decimal import Decimal
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from corridor_lab.canonical import InputError
from corridor_lab.cli import main as cli_main
from corridor_lab.scenario import parse_scenario
from corridor_lab.targeting import parse_constraint, robustness_review, target_search
from helpers import route, scenario


def hand_derived_cost(send_amount: Decimal) -> Decimal:
    """Independent recomputation of the helper route's expected sender cost.

    fixed 1.00 + percent 1% of send + liquidity carry
    (36500 * 1000 bps * 1 day / 365 = 10.00 per period, divided by the
    declared volume of 100) + failure loss 0.2 * max(0, send - recovery 50).
    """
    loss = Decimal("0.2") * max(Decimal(0), send_amount - Decimal(50))
    return Decimal("1.00") + send_amount * Decimal("0.01") + Decimal("0.10") + loss


class ConstraintParsingTests(unittest.TestCase):
    def test_kinds_ops_and_currency_units(self):
        parsed = parse_constraint("expected_sender_cost_at_most=10.50", "SND", "RCV")
        self.assertEqual(parsed["metric"], "expected_sender_cost")
        self.assertEqual(parsed["op"], "at_most")
        self.assertEqual(parsed["unit"], "cost SND")
        self.assertEqual(parsed["threshold"], Decimal("10.50"))
        self.assertEqual(parse_constraint("expected_recipient_amount_at_least=5", "SND", "RCV")["unit"], "amount RCV")

    def test_wrong_direction_and_unknown_names_fail_closed(self):
        with self.assertRaisesRegex(InputError, "does not support"):
            parse_constraint("expected_sender_cost_at_least=10")
        with self.assertRaisesRegex(InputError, "must be NAME=THRESHOLD"):
            parse_constraint("feeling_lucky_at_most=10")
        with self.assertRaisesRegex(InputError, "must be NAME=THRESHOLD"):
            parse_constraint("expected_sender_cost_at_most=")


class TargetSearchTests(unittest.TestCase):
    def setUp(self):
        self.scenario = parse_scenario(scenario(routes=[route("fictional-route-one"), route("fictional-route-two")]))

    def test_relative_cost_uses_each_route_before_the_sweep(self):
        a, b = route("alpha"), route("bravo")
        b["outcomes"][1]["recovery_amount_send"] = "90"
        sample = parse_scenario(scenario(routes=[a, b]))
        cap = "expected_sender_cost_at_most=baseline"
        report = target_search(sample, "send_amount", [Decimal(90), Decimal(110)], [cap])
        limits = [(row["threshold"], row["satisfied"]) for row in report["rows"] if row["status"] == "evaluated"]
        self.assertEqual(limits, [("12.1", True), ("4.1", True), ("12.1", False), ("4.1", False)])
        with self.assertRaises(InputError):
            parse_constraint(cap)
        with self.assertRaises(InputError):
            robustness_review([sample, sample], ["one", "two"], [cap])

    def test_shared_values_require_one_candidate_across_selected_routes(self):
        a, b, c = route("alpha"), route("bravo"), route("charlie")
        b["outcomes"][1]["recovery_amount_send"] = "90"
        c["outcomes"][1]["recovery_amount_send"] = "100"
        sample = parse_scenario(scenario(routes=[a, b, c]))
        values = [Decimal(100), Decimal(50), Decimal(90)]
        cap = ["expected_sender_cost_at_most=13"]
        both = target_search(sample, "send_amount", values, cap, shared_routes=["bravo", "alpha"])
        self.assertEqual(both["shared_values"], ["90", "100"])
        self.assertEqual(both["shared_routes"], ["alpha", "bravo"])
        self.assertIn("bravo", both["rows"][-3]["status_detail"])
        all_three = target_search(sample, "send_amount", values, cap, shared_routes=["alpha", "bravo", "charlie"])
        self.assertEqual(all_three["shared_values"], ["100"])
        failed = target_search(sample, "send_amount", values, ["expected_sender_cost_at_most=5"],
                               shared_routes=["alpha", "bravo"])
        self.assertFalse(failed["shared_gate_passed"])
        self.assertEqual(failed["shared_values"], [])
        for selection in ([], ["alpha"], ["bravo", "bravo"], ["alpha", "unknown"]):
            with self.assertRaises(InputError):
                target_search(sample, "send_amount", values, cap, shared_routes=selection)
        with self.assertRaisesRegex(InputError, "row budget"):
            target_search(sample, "send_amount", [Decimal(n) for n in range(51, 102)], cap * 3,
                          shared_routes=["alpha", "bravo"])

    def test_smallest_tested_feasible_value_matches_hand_derived_bounds(self):
        values = [Decimal("10"), Decimal("50"), Decimal("100")]
        report = target_search(self.scenario, "send_amount", values, ["expected_sender_cost_at_most=10"])
        rows = report["rows"]
        self.assertEqual(report["analysis"], "target-search")
        invalid = [row for row in rows if row["status"] == "invalid"]
        # send 10 is invalid for the helper routes: declared recovery 50 exceeds the principal
        self.assertEqual(len(invalid), 2)
        self.assertTrue(all(row["value"] == "10" for row in invalid))
        # hand-derived: at 50 recovery is complete so loss is zero; cost 1.55 <= 10
        at_50 = [row for row in rows if row["value"] == "50" and row["constraint"] == "expected_sender_cost_at_most"]
        self.assertEqual(Decimal(at_50[0]["observed"]), hand_derived_cost(Decimal("50")))
        self.assertTrue(at_50[0]["satisfied"])
        summaries = [row for row in rows if row["status"] == "summary"]
        self.assertEqual({row["value"] for row in summaries}, {"50"})
        self.assertEqual({row["constraint"] for row in summaries}, {"smallest_tested_feasible_value"})

    def test_multiple_constraints_and_unreachable(self):
        values = [Decimal("60"), Decimal("100")]
        report = target_search(
            self.scenario, "send_amount", values,
            ["expected_sender_cost_at_most=1.00", "probability_by_deadline_at_least=0.9"],
        )
        # probability 0.8 < 0.9 fails everywhere; sender cost 1.00 also impossible
        summaries = [row for row in report["rows"] if row["status"] == "summary"]
        self.assertEqual({row["constraint"] for row in summaries}, {"unreachable_within_tested_set"})
        self.assertIn("no tested candidate satisfied every declared constraint", summaries[0]["status_detail"])

    def test_deadline_constraint_uses_discrete_probabilities(self):
        values = [Decimal("100")]
        report = target_search(self.scenario, "deadline_hours", values, ["probability_by_deadline_at_least=0.8"])
        probability_rows = [row for row in report["rows"] if row["constraint"] == "probability_by_deadline_at_least"]
        self.assertEqual({row["satisfied"] for row in probability_rows}, {True})
        report = target_search(self.scenario, "deadline_hours", [Decimal("0.5")], ["probability_by_deadline_at_least=0.8"])
        probability_rows = [row for row in report["rows"] if row["constraint"] == "probability_by_deadline_at_least"]
        self.assertEqual({row["satisfied"] for row in probability_rows}, {False})

    def test_validation_and_budgets(self):
        with self.assertRaisesRegex(InputError, "one of"):
            target_search(self.scenario, "fx_rate", [Decimal("1")], ["expected_sender_cost_at_most=1"])
        with self.assertRaisesRegex(InputError, "distinct"):
            target_search(self.scenario, "send_amount", [Decimal("1"), Decimal("1")], ["expected_sender_cost_at_most=1"])
        with self.assertRaisesRegex(InputError, "at least one constraint"):
            target_search(self.scenario, "send_amount", [Decimal("1")], [])
        many_routes = parse_scenario(scenario(routes=[route("r-one"), route("r-two"), route("r-three")]))
        big_values = [Decimal(index) for index in range(1, 65)]
        with self.assertRaisesRegex(InputError, "row budget"):
            target_search(many_routes, "send_amount", big_values,
                          ["expected_sender_cost_at_most=1", "expected_recipient_amount_at_least=1",
                           "probability_by_deadline_at_least=0.5", "tail_completion_time_hours_at_most=1"])
        # 64 values * 4 routes * 2 constraints is 512 data rows. The per-route
        # summary is part of the same report and must stay inside the budget.
        four_routes = parse_scenario(scenario(routes=[route(f"r-{index}") for index in range(4)]))
        with self.assertRaisesRegex(InputError, "row budget"):
            target_search(four_routes, "send_amount", big_values,
                          ["expected_sender_cost_at_most=1", "probability_by_deadline_at_least=0.5"])


class RobustnessTests(unittest.TestCase):
    def test_first_failing_scenario_per_route(self):
        base = scenario(routes=[route("fictional-route-one")])
        worse = scenario(routes=[route("fictional-route-one")])
        worse["transaction"]["deadline_hours"] = "0.5"  # probability_by_deadline drops to 0
        worse["scenario_id"] = "fictional-worse-case"
        report = robustness_review([parse_scenario(base), parse_scenario(worse)], ["a.json", "b.json"],
                                   ["probability_by_deadline_at_least=0.5"])
        rows = report["rows"]
        satisfied = {(row["scenario"], row["satisfied"]) for row in rows if row["constraint"] == "probability_by_deadline_at_least"}
        self.assertEqual(satisfied, {("fictional-test-scenario", True), ("fictional-worse-case", False)})
        first = [row for row in rows if row["constraint"] == "first_failing_scenario"]
        self.assertEqual(first[0]["scenario"], "fictional-worse-case")
        self.assertEqual(first[0]["route_id"], "fictional-route-one")
        self.assertIn("declared cases, not forecasts", report["scope"])

    def test_colliding_scenario_ids_are_named_by_the_caller_label(self):
        base = scenario(routes=[route("fictional-route-one")])
        worse = scenario(routes=[route("fictional-route-one")])
        worse["transaction"]["deadline_hours"] = "0.5"
        report = robustness_review(
            [parse_scenario(base), parse_scenario(worse)],
            ["base-case", "tight"],
            ["probability_by_deadline_at_least=0.5"],
        )
        detail = {
            row["scenario"]
            for row in report["rows"]
            if row["constraint"] == "probability_by_deadline_at_least"
        }
        self.assertEqual(detail, {"base-case", "tight"})
        first = [row for row in report["rows"] if row["constraint"] == "first_failing_scenario"]
        self.assertEqual(first[0]["scenario"], "tight")
        self.assertFalse(first[0]["satisfied"])

    def test_worst_margins_keep_ties_and_distinguish_bounds_and_missing_routes(self):
        a = scenario(routes=[route("shared"), route("partial")])
        b = scenario(routes=[route("shared")])
        b["transaction"]["deadline_hours"] = "1"
        good, late = parse_scenario(a), parse_scenario(b)
        constraints = ["probability_by_deadline_at_least=0.8", "probability_by_deadline_at_least=0.7",
                       "expected_sender_cost_at_most=100"]
        report = robustness_review([good, late, late], ["a", "b", "c"], constraints, worst_margin=True)
        detail = [r for r in report["rows"] if "margin" in r]
        shared = [r for r in detail if r["route_id"] == "shared" and r["unit"] == "probability"]
        self.assertEqual([(r["scenario"], r["margin"]) for r in shared if r["worst_margin"]],
                         [("b", "-0.8"), ("b", "-0.7"), ("c", "-0.8"), ("c", "-0.7")])
        self.assertEqual(shared[0]["margin"], "0")
        for row in detail:
            if row["route_id"] == "partial":
                self.assertEqual((row["evaluated_scenarios"], row["supplied_scenarios"]), (1, 3))
            if row["constraint"] == "expected_sender_cost_at_most":
                self.assertEqual(Decimal(row["margin"]), Decimal("100") - Decimal(row["observed"]))

    def test_robust_scenario_reports_no_failure(self):
        base = scenario(routes=[route("fictional-route-one")])
        variant = scenario(routes=[route("fictional-route-one")])
        variant["scenario_id"] = "fictional-variant"
        report = robustness_review([parse_scenario(base), parse_scenario(variant)], ["a.json", "b.json"],
                                   ["probability_by_deadline_at_least=0.8"])
        first = [row for row in report["rows"] if row["constraint"] == "first_failing_scenario"][0]
        self.assertEqual(first["scenario"], "none in the supplied order")
        self.assertTrue(first["satisfied"])

    def test_mismatched_currencies_fail_closed(self):
        base = scenario(routes=[route()])
        other = scenario(routes=[route()])
        other["transaction"]["receive_currency"] = "ZZZ"
        with self.assertRaisesRegex(InputError, "matching currencies"):
            robustness_review([parse_scenario(base), parse_scenario(other)], ["a.json", "b.json"],
                              ["expected_sender_cost_at_most=1"])


class RobustnessBudgetTests(unittest.TestCase):
    def test_budget_counts_summary_rows_and_refuses_before_evaluation(self):
        case = parse_scenario(scenario(routes=[route("fictional-route-one"), route("fictional-route-two")]))
        constraints = ["expected_sender_cost_at_most=100"]
        # 255 two-route scenarios would be 510 detail rows plus two summaries;
        # use a small patched cap to test the exact same inclusive boundary.
        with patch("corridor_lab.targeting.MAX_SENSITIVITY_ROWS", 6):
            self.assertEqual(len(robustness_review([case, case], ["a", "b"], constraints)["rows"]), 6)
        with patch("corridor_lab.targeting.MAX_SENSITIVITY_ROWS", 5), patch("corridor_lab.targeting.evaluate_route") as evaluate:
            with self.assertRaisesRegex(InputError, "row budget"):
                robustness_review([case, case], ["a", "b"], constraints)
            evaluate.assert_not_called()

    def test_label_count_refused_before_evaluation(self):
        case = parse_scenario(scenario(routes=[route()]))
        for labels in ([], ["a", "b"]):
            with self.subTest(labels=labels), patch("corridor_lab.targeting.evaluate_route") as evaluate:
                with self.assertRaisesRegex(InputError, "one label per scenario"):
                    robustness_review([case], labels, ["expected_sender_cost_at_most=100"])
                evaluate.assert_not_called()


class TargetingCliTests(unittest.TestCase):
    def test_minimum_counts_routes_once_within_each_scenario(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            paths = [root / f"{name}.json" for name in ("red", "blue", "none")]
            for name, path in zip(("red", "blue", None), paths, strict=True):
                path.write_text(json.dumps(scenario([route(name)] if name else [])), encoding="utf-8")
            args = ["robustness-review", str(paths[0]), str(paths[1])]
            checks = ["--constraint", "probability_by_deadline_at_least=0.8",
                      "--constraint", "expected_sender_cost_at_most=100", "--format", "json"]
            with redirect_stdout(StringIO()) as output, redirect_stderr(StringIO()):
                self.assertEqual(cli_main([*args, *checks, "--min-passing-routes", "1"]), 0)
            report = json.loads(output.getvalue())
            self.assertTrue(report["coverage_gate_passed"])
            self.assertEqual([r["passing_routes"] for r in report["rows"] if "shortfall" in r], ["red", "blue"])
            with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
                self.assertEqual(cli_main([*args, *checks, "--min-passing-routes", "2"]), 1)
                self.assertEqual(cli_main([*args, *checks, "--min-passing-routes", "1", "--require-route", "red"]), 1)
                self.assertEqual(cli_main([*args, str(paths[2]), *checks, "--min-passing-routes", "1"]), 1)
                self.assertEqual(cli_main([*args, *checks, "--min-passing-routes", "0"]), 2)

    def test_saved_robustness_decision_and_evidence_identify_required_routes(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            a, b, evidence = root / "a.json", root / "b.json", root / "evidence.json"
            shared, partial = route("fictional-shared"), route("fictional-partial")
            a.write_text(json.dumps(scenario(routes=[shared, partial])), encoding="utf-8")
            second = scenario(routes=[shared])
            b.write_text(json.dumps(second), encoding="utf-8")
            args = ["robustness-review", str(a), str(b), "--constraint", "probability_by_deadline_at_least=0.8"]

            def report(fmt, required, exit_code):
                options = [arg for item in required for arg in ("--require-route", item)]
                with redirect_stdout(StringIO()) as output, redirect_stderr(StringIO()):
                    self.assertEqual(cli_main([*args, "--format", fmt, "--evidence", str(evidence), *options]),
                                     exit_code)
                return output.getvalue()

            ungated = json.loads(report("json", [], 0))
            self.assertNotIn("required_route_result", ungated["columns"])
            self.assertNotIn("route_gate_passed", ungated)
            selected = ["fictional-shared", "fictional-partial"]
            expected = {"fictional-shared": "pass", "fictional-partial": "incomplete"}
            decision = json.loads(report("json", selected, 1))
            self.assertEqual(json.loads(evidence.read_text(encoding="utf-8"))["report"], decision)
            self.assertFalse(decision["route_gate_passed"])
            rows = list(csv.DictReader(StringIO(report("csv", selected, 1))))
            self.assertEqual({r["route_id"]: r["required_route_result"] for r in rows if r["required_route_result"]},
                             expected)
            text = report("markdown", selected, 1)
            for route_id, result in expected.items():
                self.assertTrue(any(route_id in line and line.endswith(f"| {result} |") for line in text.splitlines()))
            passing = json.loads(report("json", ["fictional-shared"], 0))
            self.assertTrue(passing["route_gate_passed"])
            self.assertEqual([r["route_id"] for r in passing["rows"] if "required_route_result" in r],
                             ["fictional-shared"])
            second["transaction"]["deadline_hours"] = "0.1"
            b.write_text(json.dumps(second), encoding="utf-8")
            failed = json.loads(report("json", ["fictional-shared"], 1))
            self.assertEqual([r["required_route_result"] for r in failed["rows"] if "required_route_result" in r],
                             ["fail"])

    def test_missing_scenario_survives_export_even_if_it_has_no_routes(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            selected = route("fictional-selected")
            supplied = [scenario(routes=[selected]), scenario(routes=[]), scenario(routes=[selected])]
            supplied[2]["transaction"]["deadline_hours"] = "0.1"
            paths = [root / f"case-{i}.json" for i in range(3)]
            for path, item in zip(paths, supplied, strict=True):
                path.write_text(json.dumps(item), encoding="utf-8")
            args = ["robustness-review", *map(str, paths), "--constraint", "probability_by_deadline_at_least=0.8",
                    "--require-route", "fictional-selected"]
            for fmt in ("json", "csv", "markdown"):
                with redirect_stdout(StringIO()) as text, redirect_stderr(StringIO()):
                    self.assertEqual(cli_main([*args, "--format", fmt]), 1)
                if fmt == "json":
                    summary, = [row for row in json.loads(text.getvalue())["rows"] if "required_route_result" in row]
                    self.assertEqual(summary["first_missing_scenario"], str(paths[1]))
                    self.assertEqual(summary["scenario"], str(paths[2]))
                    self.assertEqual(summary["required_route_result"], "fail")
                else:
                    self.assertIn(paths[1].name, text.getvalue())
                    self.assertIn("first_missing_scenario", text.getvalue())

    def test_gate_checks_each_named_route_across_all_scenarios(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            a, b, output = root / "a.json", root / "b.json", root / "report.csv"
            shared, partial = route("fictional-shared"), route("fictional-partial")
            a.write_text(json.dumps(scenario(routes=[shared, partial])), encoding="utf-8")
            second = scenario(routes=[shared])
            b.write_text(json.dumps(second), encoding="utf-8")
            args = ["robustness-review", str(a), str(b), "--constraint", "probability_by_deadline_at_least=0.8",
                    "--output", str(output)]
            with redirect_stderr(StringIO()) as errors:
                self.assertEqual(cli_main([*args, "--require-route", "fictional-shared"]), 0)
                self.assertEqual(cli_main([*args, "--require-route", "fictional-shared",
                                          "--require-route", "fictional-partial"]), 1)
                self.assertIn("1 of 2 scenarios", errors.getvalue())
            self.assertIn("first_failing_scenario", output.read_text(encoding="utf-8"))
            second["transaction"]["deadline_hours"] = "0.1"
            b.write_text(json.dumps(second), encoding="utf-8")
            with redirect_stderr(StringIO()) as errors:
                self.assertEqual(cli_main([*args, "--require-route", "fictional-shared"]), 1)
                self.assertIn("failed a constraint", errors.getvalue())
                before = output.read_bytes()
                for selected in (["fictional-missing"], ["fictional-shared", "fictional-shared"]):
                    flags = [token for item in selected for token in ("--require-route", item)]
                    self.assertEqual(cli_main([*args, *flags]), 2)
                    self.assertEqual(output.read_bytes(), before)

    def test_oversized_robustness_input_is_refused_before_any_path_or_scenario_work(self):
        for count in (65, 80):
            with self.subTest(count=count), patch("corridor_lab.cli._protect_report_inputs") as paths, \
                    patch("corridor_lab.cli.load_scenario") as load, redirect_stderr(StringIO()) as err:
                self.assertEqual(cli_main(["robustness-review", *(["fixture.json"] * count),
                    "--constraint", "expected_sender_cost_at_most=10", "--output", "report.json"]), 2)
                self.assertIn("at most 64", err.getvalue())
                paths.assert_not_called()
                load.assert_not_called()
        case = parse_scenario(scenario(routes=[route()]))
        with patch("corridor_lab.cli.load_scenario", return_value=case) as load, redirect_stdout(StringIO()):
            self.assertEqual(cli_main(["robustness-review", *(["fixture.json"] * 64),
                "--constraint", "expected_sender_cost_at_most=10", "--format", "json"]), 0)
            self.assertEqual(load.call_count, 64)

    def test_target_search_cli_matches_library(self):
        with tempfile.TemporaryDirectory() as temporary, redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            scenario_path = Path(temporary) / "scenario.json"
            scenario_path.write_text(json.dumps(scenario(routes=[route("fictional-embedded")])), encoding="utf-8")
            output = Path(temporary) / "targets.json"
            code = cli_main(["target-search", str(scenario_path), "--parameter", "send_amount",
                             "--values", "10,50,100", "--constraint", "expected_sender_cost_at_most=10",
                             "--format", "json", "--output", str(output)])
            self.assertEqual(code, 0)
            report = json.loads(output.read_text(encoding="utf-8"))
            library = target_search(parse_scenario(scenario(routes=[route("fictional-embedded")])), "send_amount",
                                    [Decimal("10"), Decimal("50"), Decimal("100")], ["expected_sender_cost_at_most=10"])
            self.assertEqual(report, library)

    def test_cli_distinguishes_incomplete_route_coverage_from_pass_and_failure(self):
        with tempfile.TemporaryDirectory() as temporary:
            a, b = Path(temporary) / "a.json", Path(temporary) / "b.json"
            shared, only_a, only_b = map(route, ("fictional-shared", "fictional-a", "fictional-b"))
            first = scenario(routes=[shared, only_a])
            second = scenario(routes=[shared, only_b])
            second["transaction"]["deadline_hours"] = "0.1"
            for path, raw in ((a, first), (b, second)):
                path.write_text(json.dumps(raw), encoding="utf-8")
            for fmt in ("json", "csv", "markdown"):
                out = Path(temporary) / ("report." + fmt)
                self.assertEqual(cli_main(["robustness-review", str(a), str(b), "--constraint",
                                           "probability_by_deadline_at_least=0.8", "--format", fmt,
                                           "--output", str(out)]), 0)
                content = out.read_text(encoding="utf-8")
                self.assertIn("evaluated_scenarios", content)
                if fmt == "json":
                    summary = {r["route_id"]: r for r in json.loads(content)["rows"]
                               if r["constraint"] == "first_failing_scenario"}
                    self.assertIsNone(summary["fictional-a"]["satisfied"])
                    self.assertEqual(summary["fictional-a"]["evaluated_scenarios"], 1)
                    self.assertEqual(summary["fictional-a"]["supplied_scenarios"], 2)
                    self.assertIs(summary["fictional-b"]["satisfied"], False)
                    self.assertIs(summary["fictional-shared"]["satisfied"], False)

    def test_robustness_cli_reports_protection_and_errors(self):
        with tempfile.TemporaryDirectory() as temporary, redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            first = Path(temporary) / "a.json"
            second = Path(temporary) / "b.json"
            first.write_text(json.dumps(scenario(routes=[route("fictional-shared")])), encoding="utf-8")
            other = scenario(routes=[route("fictional-shared")])
            other["transaction"]["deadline_hours"] = "0.1"
            other["scenario_id"] = "fictional-strained"
            second.write_text(json.dumps(other), encoding="utf-8")
            output = Path(temporary) / "robustness.md"
            self.assertEqual(cli_main(["robustness-review", str(first), str(second), "--constraint",
                                       "probability_by_deadline_at_least=0.8", "--format", "markdown", "--output", str(output)]), 0)
            text = output.read_text(encoding="utf-8")
            self.assertIn("fictional-strained", text)
            self.assertIn("first_failing_scenario", text)
            self.assertEqual(cli_main(["robustness-review", str(first), "--constraint", "nonsense"]), 2)


if __name__ == "__main__":
    unittest.main()
