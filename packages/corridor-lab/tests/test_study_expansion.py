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
from corridor_lab.study_expansion import TARGETS, expand, verify_receipt


def fixture():
    study = load_design(starter(baseline()))
    plan = template(study)
    plan["allowed_routes"] = {"control": ["a"], "stress": ["b"]}
    return study, plan, {"version": TARGETS, "minimum_service": {"control": 2, "stress": 1},
                         "max_additional": {"a": 1, "b": 1}}


class ExpansionTests(unittest.TestCase):
    def test_acceptance_exclusive_routes_and_recovery(self):
        study, plan, targets = fixture()
        shock = {"version": "corridor-lab.demand-shock/v1", "demand": {"control": 2, "stress": 1}}
        plan_before = deepcopy(plan)
        targets["max_additional"]["a"] = 0
        blocked = expand(study, plan, targets, shock)
        self.assertEqual(("infeasible", 1, 2, 3), tuple(blocked[k] for k in (
            "status", "slot_lower_bound", "max_target_service", "target_total")))
        self.assertEqual({"control": 1}, blocked["target_shortfalls_at_bounds"])
        self.assertIsNone(blocked["added_by_route"])
        self.assertIsNone(blocked["with_expansion"])
        self.assertIsNone(blocked["minimum_additional_slots"])
        targets["max_additional"]["a"] = 1
        report = expand(study, plan, targets, shock)
        self.assertEqual(("feasible", 1, 1, 3), tuple(report[k] for k in (
            "status", "slot_lower_bound", "minimum_additional_slots", "max_target_service")))
        self.assertEqual({"a": 1, "b": 0}, report["added_by_route"])
        self.assertEqual(3, report["with_expansion"]["served"])
        self.assertEqual(plan_before, plan)
        with self.assertRaises(InputError):
            verify_receipt(report, blocked)

    def test_existing_slot_can_be_reserved_without_an_expansion(self):
        study, plan, targets = fixture()
        plan["allowed_routes"] = {"control": ["a"], "stress": ["a"]}
        current = expand(study, plan, {**targets, "minimum_service": {"control": 0, "stress": 0}})
        original = current["baseline"]["cases"]
        left_out = next(n for n, row in original.items() if not row["served"])
        targets["minimum_service"] = {n: int(n == left_out) for n in original}
        targets["max_additional"] = {"a": 0, "b": 0}
        report = expand(study, plan, targets)
        self.assertEqual("feasible", report["status"])
        self.assertEqual(0, report["minimum_additional_slots"])
        self.assertEqual(1, report["with_expansion"]["cases"][left_out]["served"])
        self.assertEqual(1, report["with_expansion"]["unserved"])

    def test_guardrail_excludes_extra_slots_and_unrestricted_economics_are_secondary(self):
        study = load_design(sample())
        plan = template(study)
        plan["allowed_routes"]["stress"] = ["a"]
        targets = {"version": TARGETS, "minimum_service": {"control": 0, "stress": 1},
                   "max_additional": {"a": 10, "b": 10}}
        blocked = expand(study, plan, targets)
        self.assertEqual({"stress": 1}, blocked["target_shortfalls_at_bounds"])
        self.assertIn("a", blocked["baseline"]["cases"]["stress"]["rejected_routes"])
        plan["route_capacity"] = {"a": 0, "b": 0}
        plan["allowed_routes"]["stress"] = ["b"]
        targets["minimum_service"] = {"control": 1, "stress": 0}
        report = expand(study, plan, targets)
        self.assertEqual({"a": 0, "b": 1}, report["added_by_route"])
        self.assertEqual(1, report["with_expansion"]["cases"]["control"]["served"])

    def test_small_oracle_enumerates_expansions_and_full_allocations(self):
        rng = random.Random(94251)
        for _ in range(75):
            study, plan, targets = fixture()
            demand = {c: rng.randrange(3) for c in ("control", "stress")}
            capacity = {r: rng.randrange(2) for r in ("a", "b")}
            rooms = {r: rng.randrange(3) for r in capacity}
            goals = {c: rng.randrange(demand[c] + 1) for c in demand}
            lanes = {c: [r for r in capacity if rng.randrange(4)] for c in demand}
            plan.update(demand=demand, route_capacity=capacity, allowed_routes=lanes)
            targets.update(minimum_service=goals, max_additional=rooms)
            arcs = [(c, r) for c in demand for r in lanes[c]]
            plans = []
            for counts in itertools.product(*(range(demand[c] + 1) for c, _ in arcs)):
                by_case = {c: sum(n for (case, _), n in zip(arcs, counts) if case == c) for c in demand}
                by_route = {r: sum(n for (_, route), n in zip(arcs, counts) if route == r) for r in capacity}
                if any(not goals[c] <= by_case[c] <= demand[c] for c in demand):
                    continue
                adds = {r: max(0, by_route[r] - capacity[r]) for r in capacity}
                if all(adds[r] <= rooms[r] for r in rooms):
                    plans.append((adds, sum(counts), 80 * by_route["a"] + 90 * by_route["b"]))
            report = expand(study, plan, targets)
            if not plans:
                self.assertEqual("infeasible", report["status"])
                continue
            minimum = min(sum(adds.values()) for adds, _, _ in plans)
            self.assertEqual(minimum, report["minimum_additional_slots"])
            self.assertEqual(minimum, report["slot_lower_bound"])
            chosen = report["added_by_route"]
            self.assertEqual(minimum, sum(chosen.values()))
            best = max((served, value) for adds, served, value in plans
                       if all(adds[r] <= chosen[r] for r in capacity))
            result = report["with_expansion"]
            self.assertEqual(best, (result["served"], int(result["objective_total"])))
            self.assertTrue(all(result["cases"][c]["served"] >= goals[c] for c in goals))

    def test_invalid_bounds_and_target_shapes(self):
        study, plan, targets = fixture()
        targets["minimum_service"]["control"] = 1
        for change in (lambda t: t.update(version="bad"), lambda t: t["minimum_service"].pop("stress"),
                       lambda t: t["max_additional"].update(a=4096),
                       lambda t: t["max_additional"].update(b=False),
                       lambda t: t["minimum_service"].update(control=2)):
            bad = deepcopy(targets)
            change(bad)
            with self.assertRaises(InputError):
                expand(study, plan, bad)

    def test_changed_primary_input_and_typed_receipt_after_restart(self):
        study, plan, targets = fixture()
        targets["minimum_service"]["control"] = 1
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name, value in (("study", study.document), ("cap", plan), ("targets", targets)):
                (root / name).write_text(json.dumps(value), encoding="utf-8")
            args = ["study", "expand", str(root / "study"), "--capacity", str(root / "cap"),
                    "--targets", str(root / "targets")]
            output = root / "receipt"
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(0, main([*args, "--output", str(output)]))
                self.assertEqual(2, main([*args, "--output", str(output)]))
                self.assertEqual(0, main([*args, "--verify", str(output)]))
                original = output.read_bytes()
                fake = json.loads(original)
                fake["minimum_additional_slots"] = False
                output.write_text(json.dumps(fake), encoding="utf-8")
                self.assertEqual(2, main([*args, "--verify", str(output)]))
                output.write_bytes(original)
                targets["max_additional"]["b"] = 2
                (root / "targets").write_text(json.dumps(targets), encoding="utf-8")
                self.assertEqual(2, main([*args, "--verify", str(output)]))
                self.assertEqual(original, output.read_bytes())
