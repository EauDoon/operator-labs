import contextlib
import io
import itertools
import json
import random
import tempfile
import unittest
from copy import deepcopy
from fractions import Fraction
from pathlib import Path

from test_study import baseline, sample
from test_study_provision import assignments, period
from corridor_lab.canonical import InputError
from corridor_lab.cli import main
from corridor_lab.study import load_design, starter
from corridor_lab.study_capacity import template
from corridor_lab.study_provision import PURCHASE
from corridor_lab.study_budget import assess_budget


def example():
    study = load_design(starter(baseline()))
    capacity = template(study)
    capacity.update(route_capacity={"a": 2, "b": 0}, allowed_routes={"control": ["a"], "stress": ["b"]})
    purchase = {"version": PURCHASE, "max_additional": {"a": 2, "b": 2}, "cost_per_slot": {"a": 1, "b": 2}}
    return study, capacity, purchase, {"shift": period((4, 2))}


def ratio(value):
    return Fraction(value["numerator"], value["denominator"])


class BudgetTests(unittest.TestCase):
    def test_spend_changes_worst_coverage_and_volume_diverges(self):
        study, cap, buy, periods = example()
        original = deepcopy((cap, buy, periods))
        report = assess_budget(study, cap, buy, periods, 2)
        self.assertEqual(("shortfall", 6, 1), (report["status"], report["total_requested"], report["volume_tradeoff"]))
        for arm, vec, coverage, served in (("maximin", (0, 1), Fraction(1, 2), 3),
                                           ("max_volume", (2, 0), Fraction(0), 4)):
            row = report[arm]
            self.assertEqual((vec, coverage, served),
                             (tuple(row["added_by_route"].values()), ratio(row["worst_coverage"]), row["total_served"]))
        self.assertEqual(original, (cap, buy, periods))
        for budget, total in ((0, 2), (5, 5), (6, 6), (99, 6)):
            result = assess_budget(study, cap, buy, periods, budget)
            self.assertEqual(total, result["max_volume"]["total_served"])
            self.assertEqual("met" if budget >= 6 else "shortfall", result["status"])
            if budget >= 6:
                self.assertEqual(6, result["maximin"]["total_cost"])

    def test_reallocation_across_shared_route_respects_minimum_fraction_in_all_periods(self):
        study, cap, buy, _ = example()
        cap["allowed_routes"]["control"].append("b")
        periods = {"first": period((4, 2)), "closed": period((4, 0), ["b"])}
        res = assess_budget(study, cap, buy, periods, 2)
        self.assertEqual((5, 8), (res["maximin"]["total_served"], res["max_volume"]["total_served"]))
        self.assertEqual({"b": 1}, res["maximin"]["periods"]["first"]["allocation"]["cases"]["stress"]["allocation"])
        self.assertEqual(0, res["maximin"]["periods"]["closed"]["allocation"]["routes"]["b"]["capacity"])
        self.assertIsNone(res["maximin"]["periods"]["closed"]["coverage_by_case"]["stress"])
        # Exact allocations must realize the claimed 1/3 across two competing cases.
        cap["allowed_routes"] = {"control": ["a"], "stress": ["a"]}
        res = assess_budget(study, cap, buy, {"shared": period((3, 2))}, 0)
        for arm in ("maximin", "max_volume"):
            row = res[arm]
            cases = row["periods"]["shared"]["allocation"]["cases"]
            self.assertEqual((Fraction(1, 3), 1, 1), (ratio(row["worst_coverage"]), cases["control"]["served"],
                                                       cases["stress"]["served"]))

    def test_zero_promises_disconnected_and_guardrail_rejections(self):
        _, cap, buy, _ = example()
        study = load_design(sample())
        cap.update(route_capacity={"a": 0, "b": 0}, allowed_routes={"control": ["b"], "stress": ["a"]})
        buy["cost_per_slot"] = {"a": 0, "b": 0}
        res = assess_budget(study, cap, buy, {"p": period((1, 1))}, 0)
        self.assertEqual((1, 0), (res["maximin"]["total_served"], ratio(res["maximin"]["worst_coverage"])))
        witness = res["maximin"]["periods"]["p"]["allocation"]["cases"]["stress"]
        self.assertIn("a", witness["rejected_routes"])
        idle = assess_budget(study, cap, buy, {"idle": period((0, 0), demand=(3, 3))}, 0)
        self.assertEqual(("met", 0, Fraction(1), 0), (idle["status"], idle["total_requested"],
                         ratio(idle["maximin"]["worst_coverage"]), idle["maximin"]["total_added"]))
        self.assertEqual(0, idle["maximin"]["periods"]["idle"]["allocation"]["demand"])

    def test_exact_oracle_over_joint_purchase_and_joint_allocations(self):
        rng = random.Random(71613)
        study = load_design(starter(baseline()))
        for _ in range(80):
            cap = template(study)
            limits = {r: rng.randrange(2) for r in ("a", "b")}
            bounds = {r: rng.randrange(2) for r in limits}
            prices = {r: rng.randrange(4) for r in limits}
            lanes = {c: [r for r in limits if rng.randrange(4)] for c in ("control", "stress")}
            cap.update(route_capacity=limits, allowed_routes=lanes)
            buy = {"version": PURCHASE, "cost_per_slot": prices, "max_additional": bounds}
            budget = rng.randrange(5)
            periods, choices = {}, {}
            for name in ("first", "second"):
                floors = tuple(rng.randrange(3) for c in lanes)
                closed = [r for r in limits if rng.randrange(3) == 0]
                p = periods[name] = period(floors, closed)
                active = {c: [r for r in rs if r not in closed] for c, rs in lanes.items()}
                choices[name] = list(assignments(p["minimum_service"], active))
            outcomes = []
            for a, b in itertools.product(range(bounds["a"] + 1), range(bounds["b"] + 1)):
                spent = a * prices["a"] + b * prices["b"]
                if spent > budget:
                    continue
                legal = [[served for used, served in options
                          if used["a"] <= limits["a"] + a and used["b"] <= limits["b"] + b]
                         for options in choices.values()]
                for witnesses in itertools.product(*legal):
                    ratios = [Fraction(served[c], n) for p, served in zip(periods.values(), witnesses)
                              for c, n in p["minimum_service"].items() if n]
                    outcomes.append((min(ratios, default=Fraction(1)), sum(sum(v.values()) for v in witnesses),
                                     spent, a + b, (a, b)))
            report = assess_budget(study, cap, buy, periods, budget)
            for arm, primary, secondary in (("maximin", 0, 1), ("max_volume", 1, 0)):
                best = min(outcomes, key=lambda r: (-r[primary], -r[secondary], *r[2:]))
                row = report[arm]
                self.assertEqual(best, (ratio(row["worst_coverage"]), row["total_served"], row["total_cost"],
                                       row["total_added"], tuple(row["added_by_route"].values())))
                actual = [ratio(v) for p in row["periods"].values() for v in p["coverage_by_case"].values() if v]
                self.assertEqual(best[0], min(actual, default=Fraction(1)))
                self.assertEqual(best[1], sum(p["allocation"]["served"] for p in row["periods"].values()))

    def test_budget_validity_and_pruning_precede_expensive_work(self):
        study, cap, buy, _ = example()
        for amount in (-1, True, "2", 10**15 + 1):
            with self.assertRaises(InputError):
                assess_budget(study, cap, buy, {"p": period()}, amount)
        cap.update(route_capacity={"a": 0, "b": 0}, allowed_routes={"control": ["a", "b"], "stress": ["a", "b"]})
        buy.update(max_additional={"a": 100, "b": 100}, cost_per_slot={"a": 1, "b": 1})
        p = {"large": period((100, 100))}
        self.assertEqual(0, assess_budget(study, cap, buy, p, 0)["maximin"]["total_served"])
        with self.assertRaisesRegex(InputError, "work limit"):
            assess_budget(study, cap, buy, p, 200)

    def test_cli_incomplete_decision_survives_a_move_and_duplicate_output(self):
        study, cap, buy, periods = example()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "original"
            root.mkdir()
            for name, val in {"study": study.document, "cap": cap, "buy": buy, **periods}.items():
                (root / name).write_text(json.dumps(val), encoding="utf-8")
            def args():
                return ["study", "budget", str(root / "study"), "--capacity", str(root / "cap"), "--purchase",
                        str(root / "buy"), "--period", "shift", str(root / "shift"), "--budget", "2"]
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                for repeated in (["--budget", "6"], ["--budget=2"]):
                    target = root / "ambiguous"
                    errors = io.StringIO()
                    with contextlib.redirect_stderr(errors):
                        self.assertEqual(2, main([*args(), *repeated, "--output", str(target)]))
                    self.assertIn("--budget exactly once", errors.getvalue())
                    self.assertFalse(target.exists())
                self.assertEqual(1, main([*args(), "--output", str(root / "report")]))
                original = (root / "report").read_bytes()
                self.assertEqual(2, main([*args(), "--output", str(root / "report")]))
                self.assertEqual(2, main([*args(), "--period", "shift", str(root / "shift")]))
                root = root.rename(Path(tmp) / "moved")
                self.assertEqual(1, main([*args(), "--output", str(root / "replay")]))
                self.assertEqual(original, (root / "replay").read_bytes())
