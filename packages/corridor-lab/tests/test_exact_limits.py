"""A limit is checked on the calculated amount, not on the amount rounded for display."""

import unittest
from decimal import Decimal

from corridor_lab.canonical import settled
from corridor_lab.scenario import parse_scenario
from corridor_lab.scenario_diff import diff_scenarios
from corridor_lab.targeting import robustness_review, target_search
from helpers import route, scenario


def whole_units(fixed_fee: str):
    """One route that costs its fixed fee plus 11.10, shown in whole currency units."""
    raw = scenario([dict(route(), fixed_fee_send=fixed_fee)])
    raw["transaction"]["send_precision"] = 0
    return parse_scenario(raw)


class ExactLimitTests(unittest.TestCase):
    def test_cost_above_a_ceiling_fails_although_it_rounds_to_it(self):
        case = whole_units("1.30")  # Costs 12.40 and shows 12.
        constraint = ["expected_sender_cost_at_most=12"]
        report = robustness_review([case], ["a"], constraint, min_passing_routes=1, worst_margin=True)
        row = report["rows"][0]
        self.assertEqual((row["satisfied"], row["observed"], row["margin"]), (False, "12.4", "-0.4"))
        self.assertFalse(report["coverage_gate_passed"])
        search = target_search(case, "volume_per_period", [Decimal(100)], constraint)
        self.assertEqual(search["rows"][-1]["constraint"], "unreachable_within_tested_set")

    def test_cost_below_a_fractional_ceiling_passes_although_it_rounds_above_it(self):
        row = robustness_review([whole_units("1.50")], ["a"], ["expected_sender_cost_at_most=12.7"])["rows"][0]
        self.assertEqual((row["satisfied"], row["observed"]), (True, "12.6"))

    def test_displayed_amount_stays_when_it_agrees_with_the_verdict(self):
        row = robustness_review([whole_units("1.30")], ["a"], ["expected_sender_cost_at_most=20"])["rows"][0]
        self.assertEqual((row["satisfied"], row["observed"]), (True, "12"))

    def test_baseline_limit_compares_exact_amounts(self):
        # The liquidity share is 0.10 at 100 transactions and 0.104166... at 96.
        rows = target_search(whole_units("1.00"), "volume_per_period", [Decimal(96), Decimal(100)],
                             ["expected_sender_cost_at_most=baseline"])["rows"]
        self.assertEqual([row["satisfied"] for row in rows[:2]], [False, True])
        self.assertEqual(rows[0]["threshold"], "12.1")
        self.assertGreater(Decimal(rows[0]["observed"]), Decimal("12.104"))

    def test_regression_limit_sees_a_change_that_rounding_hides(self):
        report = diff_scenarios(whole_units("1.00"), whole_units("1.30"), max_regression=["expected_sender_cost=0"])
        row = next(item for item in report["rows"] if item["metric"] == "expected_sender_cost")
        self.assertEqual((row["baseline"], row["candidate"], row["delta"]), ("12.1", "12.4", "0.3"))
        self.assertFalse(row["within_limit"] or report["regression_gate_passed"])

    def test_regression_limit_ignores_a_jump_that_only_rounding_makes(self):
        report = diff_scenarios(whole_units("1.30"), whole_units("1.50"), max_regression=["expected_sender_cost=0.5"])
        self.assertTrue(report["regression_gate_passed"])

    def test_regression_limit_allows_exactly_its_amount_across_a_power_of_ten(self):
        # Both costs have repeating decimals: 9.704166... and 10.004166...
        def case(fee):
            raw = scenario([dict(route(), fixed_fee_send=fee)])
            raw["transaction"].update(send_precision=2, volume_per_period="96")
            return parse_scenario(raw)
        fees = [("8.60", "8.90"), ("8.90", "8.60"), ("98.60", "98.90"), ("8.60", "98.60")]
        for before, after in fees:
            with self.subTest(before=before, after=after):
                allowed = max(Decimal(after) - Decimal(before), Decimal(0))
                for limit, passes in ((allowed, True), (allowed - Decimal("0.01"), False)):
                    if limit < 0:
                        continue
                    report = diff_scenarios(case(before), case(after), max_regression=[f"expected_sender_cost={limit}"])
                    self.assertEqual(report["regression_gate_passed"], passes)

    def test_division_noise_is_not_a_change(self):
        self.assertEqual(settled(Decimal(1) / 3 + Decimal("1e-45")), settled(Decimal(1) / 3))


if __name__ == "__main__":
    unittest.main()
