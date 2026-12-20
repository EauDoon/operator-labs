import unittest

from corridor_lab.canonical import InputError
from corridor_lab.report import render_report
from corridor_lab.scenario import parse_scenario
from corridor_lab.scenario_diff import diff_scenarios
from helpers import route, scenario


class ScenarioDiffTests(unittest.TestCase):
    def test_changed_fees_and_route_membership(self):
        a = scenario([route("common"), route("removed")])
        b = scenario([route("common"), route("added")])
        b["routes"][0]["fixed_fee_send"] = "2"
        report = diff_scenarios(parse_scenario(a), parse_scenario(b))
        self.assertEqual(report["added_routes"], ["added"])
        self.assertEqual(report["removed_routes"], ["removed"])
        cost = next(r for r in report["rows"] if r["metric"] == "expected_sender_cost")
        self.assertEqual(cost["delta"], "1")
        for format in ("json", "markdown", "csv"):
            self.assertIn("expected_sender_cost", render_report(report, format))

    def test_route_pairing_is_explicit_and_one_to_one(self):
        a = parse_scenario(scenario([route("a"), route("b"), route("common")]))
        b = parse_scenario(scenario([route("x"), route("y"), route("common")]))
        report = diff_scenarios(a, b, route_map=["a=x", "b=y"])
        self.assertEqual(report["mapped_routes"], {"a": "x", "b": "y"})
        self.assertEqual(report["removed_routes"], [])
        self.assertEqual(report["added_routes"], [])
        self.assertEqual(len(report["rows"]), 12)
        for bad in (["a=x", "b=x"], ["a=y", "a=x"], ["common=x"], ["a=common"], ["x=y"]):
            with self.assertRaises(InputError):
                diff_scenarios(a, b, route_map=bad)

    def test_regression_gate_preserves_direction_and_rejects_missing_comparisons(self):
        a = parse_scenario(scenario([route("prior")]))
        raw = route("next")
        raw["fixed_fee_send"] = "2.00"
        raw["outcomes"][0]["delay_hours"] = "4"
        b = parse_scenario(scenario([raw]))
        limits = ["expected_sender_cost=1", "probability_by_deadline=0.8"]
        mapped = diff_scenarios(a, b, route_map=["prior=next"], max_regression=limits)
        self.assertTrue(mapped["regression_gate_passed"])
        failed = diff_scenarios(a, b, route_map=["prior=next"], max_regression=["probability_by_deadline=0.79"])
        self.assertFalse(failed["regression_gate_passed"])
        self.assertIn("Regression gate: fail", render_report(failed, "markdown"))
        self.assertIn("baseline_route_id", render_report(failed, "csv"))
        missing = diff_scenarios(a, b, max_regression=limits)
        self.assertFalse(missing["regression_gate_passed"])
        self.assertIn("removed_route", render_report(missing, "csv"))
        reverse = diff_scenarios(b, a, route_map=["next=prior"], max_regression=["expected_sender_cost=0"])
        self.assertTrue(reverse["regression_gate_passed"])
        for invalid in (["expected_sender_cost=-1"], ["probability_by_deadline=2"], limits + limits):
            with self.assertRaises(InputError):
                diff_scenarios(a, b, max_regression=invalid)

    def test_currency_mismatch_and_identity(self):
        raw = scenario([route()])
        a = parse_scenario(raw)
        self.assertTrue(all(r["delta"] == "0" for r in diff_scenarios(a, a)["rows"]))
        raw["transaction"]["receive_currency"] = "OTHER"
        with self.assertRaises(InputError):
            diff_scenarios(a, parse_scenario(raw))
