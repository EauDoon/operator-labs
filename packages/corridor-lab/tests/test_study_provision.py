import contextlib
import io
import itertools
import json
import random
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from test_study import baseline, sample
from corridor_lab.canonical import InputError
from corridor_lab.cli import main
from corridor_lab.study import load_design, starter
from corridor_lab.study_capacity import template
from corridor_lab.study_expansion_holdout import HOLDOUT
from corridor_lab.study_provision import PURCHASE, provision


def period(goals=(1, 0), closed=(), demand=None):
    names = ("control", "stress")
    return {"version": HOLDOUT, "demand": dict(zip(names, goals if demand is None else demand)),
            "minimum_service": dict(zip(names, goals)), "unavailable_routes": list(closed)}


def fixture():
    scenario = baseline()
    third = deepcopy(scenario["routes"][0])
    third["route_id"] = "c"
    scenario["routes"].append(third)
    study = load_design(starter(scenario))
    cap = template(study)
    cap["route_capacity"] = {"a": 0, "b": 0, "c": 0}
    buy = {"version": PURCHASE, "max_additional": {"a": 1, "b": 1, "c": 1},
           "cost_per_slot": {"a": 2, "b": 2, "c": 3}}
    periods = {"a-closed": period(closed=["a"]), "b-closed": period(closed=["b"])}
    return study, cap, buy, periods


def assignments(demand, lanes):
    keys = [(c, r) for c, choices in lanes.items() for r in choices]
    for nums in itertools.product(*(range(demand[c] + 1) for c, _ in keys)):
        used = {r: sum(n for (_, route), n in zip(keys, nums) if route == r) for r in ("a", "b")}
        served = {c: sum(n for (case, _), n in zip(keys, nums) if case == c) for c in demand}
        if all(served[c] <= demand[c] for c in demand):
            yield used, served


class ProvisionTests(unittest.TestCase):
    def test_joint_purchase_is_cheaper_than_union_and_reusable(self):
        study, cap, buy, periods = fixture()
        before = deepcopy((cap, buy, periods))
        for name, p in periods.items():
            single = provision(study, cap, buy, {name: p})
            self.assertEqual(2, single["total_cost"])
            self.assertEqual(0, single["added_by_route"]["c"])
        joint = provision(study, cap, buy, periods)
        self.assertEqual(("feasible", 3, 1, {"a": 0, "b": 0, "c": 1}),
                         tuple(joint[k] for k in ("status", "total_cost", "total_added", "added_by_route")))
        self.assertTrue(all(row["with_purchase"]["target_served"] == 1 for row in joint["periods"].values()))
        self.assertEqual(joint, provision(study, cap, buy, dict(reversed(list(periods.items())))))
        self.assertEqual(before, (cap, buy, periods))
        for name, p in periods.items():
            self.assertEqual(p, joint["periods"][name]["period"])
        # When spending ties, C uses fewer slots. If C costs more, buy A and B.
        for price, slots, vector in ((4, 1, {"a": 0, "b": 0, "c": 1}), (5, 2, {"a": 1, "b": 1, "c": 0})):
            buy["cost_per_slot"]["c"] = price
            changed = provision(study, cap, buy, periods)
            self.assertEqual((4, slots, vector), (changed["total_cost"], changed["total_added"], changed["added_by_route"]))
        buy["max_additional"]["c"] = 0
        self.assertEqual({"a": 1, "b": 1, "c": 0}, provision(study, cap, buy, periods)["added_by_route"])
        periods["all-closed"] = period(closed=["a", "b", "c"])
        blocked = provision(study, cap, buy, periods)
        self.assertEqual(["all-closed"], blocked["blocked_periods"])
        self.assertIsNone(blocked["total_cost"])
        self.assertIsNone(blocked["added_by_route"])
        for name, row in blocked["periods"].items():
            self.assertIsNone(row["with_purchase"])
            self.assertEqual(int(name != "all-closed"), row["at_bounds"]["target_served"])

    def test_zero_prices_ties_free_existing_slots_and_noncommitted_demand(self):
        study, cap, buy, _ = fixture()
        buy["cost_per_slot"] = dict.fromkeys(buy["cost_per_slot"], 0)
        held = {"same": period(demand=(2, 0))}
        report = provision(study, cap, buy, held)
        self.assertEqual((0, 1, {"a": 0, "b": 0, "c": 1}),
                         (report["total_cost"], report["total_added"], report["added_by_route"]))
        self.assertEqual(1, report["periods"]["same"]["with_purchase"]["allocation"]["unserved"])
        cap["route_capacity"]["a"] = 1
        report = provision(study, cap, buy, held)
        self.assertEqual((0, 0), (report["total_cost"], report["total_added"]))

    def test_guardrail_exclusion_and_secondary_objective(self):
        study = load_design(sample())
        cap = template(study)
        cap["route_capacity"] = {"a": 0, "b": 0}
        buy = {"version": PURCHASE, "max_additional": {"a": 1, "b": 1}, "cost_per_slot": {"a": 0, "b": 10}}
        p = {"stress": period((0, 1))}
        result = provision(study, cap, buy, p)
        self.assertEqual(10, result["total_cost"])
        witness = result["periods"]["stress"]["with_purchase"]["allocation"]["cases"]["stress"]
        self.assertIn("a", witness["rejected_routes"])
        self.assertEqual({"b": 1}, witness["allocation"])

    def test_seeded_joint_purchase_and_allocation_against_complete_enumeration(self):
        rng = random.Random(608613)
        study = load_design(starter(baseline()))
        for _ in range(100):
            cap = template(study)
            limits = {r: rng.randrange(2) for r in ("a", "b")}
            bounds = {r: rng.randrange(3) for r in limits}
            prices = {r: rng.randrange(4) for r in limits}
            lanes = {c: [r for r in limits if rng.randrange(4)] for c in ("control", "stress")}
            cap.update(route_capacity=limits, allowed_routes=lanes)
            buy = {"version": PURCHASE, "cost_per_slot": prices, "max_additional": bounds}
            periods = {}
            alternatives = {}
            for i in range(2):
                demand = tuple(rng.randrange(3) for _ in lanes)
                floors = tuple(rng.randrange(n + 1) for n in demand)
                blocked = [r for r in limits if rng.randrange(4) == 0]
                p = periods[str(i)] = period(floors, blocked, demand)
                choices = {c: [r for r in rs if r not in blocked] for c, rs in lanes.items()}
                alternatives[str(i)] = [(used, sum(served.values()), 80 * used["a"] + 90 * used["b"])
                                        for used, served in assignments(p["demand"], choices)
                                        if all(served[c] >= p["minimum_service"][c] for c in served)]
            expected = []
            for a, b in itertools.product(range(bounds["a"] + 1), range(bounds["b"] + 1)):
                scores = {}
                for name, options in alternatives.items():
                    valid = [(n, value) for used, n, value in options
                             if used["a"] <= limits["a"] + a and used["b"] <= limits["b"] + b]
                    if valid:
                        scores[name] = max(valid)
                if len(scores) == len(periods):
                    expected.append((a * prices["a"] + b * prices["b"], a + b, (a, b), scores))
            result = provision(study, cap, buy, periods)
            if not expected:
                self.assertEqual("infeasible", result["status"])
                continue
            cost, units, chosen, scores = min(expected)
            self.assertEqual((cost, units, chosen), (result["total_cost"], result["total_added"],
                                                     tuple(result["added_by_route"][r] for r in ("a", "b"))))
            for name, score in scores.items():
                actual = result["periods"][name]["with_purchase"]["allocation"]
                self.assertEqual(score, (actual["served"], int(actual["objective_total"])))

    def test_malformed_declarations_and_bounded_search(self):
        study, cap, buy, periods = fixture()
        for changes in ({"version": "wrong"}, {"extra": 0}, {"cost_per_slot": {"a": 0}},
                        {"cost_per_slot": {"a": True, "b": 0, "c": 0}},
                        {"cost_per_slot": {"a": 0, "b": -1, "c": 0}},
                        {"max_additional": {"a": 4097, "b": 0, "c": 0}}):
            with self.subTest(changes=changes), self.assertRaises(InputError):
                provision(study, cap, {**buy, **changes}, periods)
        for values in ({}, {" name": period()}, {str(i): period() for i in range(17)}):
            with self.assertRaises(InputError):
                provision(study, cap, buy, values)
        buy["max_additional"] = dict.fromkeys(buy["max_additional"], 16)
        with self.assertRaisesRegex(InputError, "search exceeds"):
            provision(study, cap, buy, {"big": period((16, 0))})
        # Caps of 16 do not enlarge the search for a one-transaction commitment.
        self.assertEqual(3, provision(study, cap, buy, periods)["total_cost"])

    def test_cli_duplicate_periods_create_only_relocation_and_infeasible_output(self):
        study, cap, buy, periods = fixture()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "start"
            root.mkdir()
            for name, value in {"study": study.document, "cap": cap, "buy": buy, **periods}.items():
                (root / name).write_text(json.dumps(value), encoding="utf-8")
            def args():
                return ["study", "provision", str(root / "study"), "--capacity", str(root / "cap"),
                        "--purchase", str(root / "buy"), "--period", "A", str(root / "a-closed"),
                        "--period", "B", str(root / "b-closed")]
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(0, main([*args(), "--output", str(root / "out")]))
                saved = (root / "out").read_bytes()
                self.assertEqual(2, main([*args(), "--output", str(root / "out")]))
                self.assertEqual(2, main([*args(), "--period", "A", str(root / "a-closed")]))
                moved = root.rename(Path(tmp) / "moved")
                root = moved
                self.assertEqual(0, main([*args(), "--output", str(root / "again")]))
                self.assertEqual(saved, (root / "again").read_bytes())
                (root / "b-closed").write_text(json.dumps(period(closed=["a", "b", "c"])), encoding="utf-8")
                self.assertEqual(1, main([*args(), "--output", str(root / "blocked")]))
                self.assertEqual(["B"], json.loads((root / "blocked").read_text())["blocked_periods"])
