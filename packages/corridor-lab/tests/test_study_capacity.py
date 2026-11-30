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
from corridor_lab.allocation_flow import allocate_units
from corridor_lab.canonical import InputError
from corridor_lab.cli import main
from corridor_lab.study import load_design, starter
from corridor_lab.study_capacity import allocate, template


class FlowTests(unittest.TestCase):
    def test_reassignment_prevents_stranding_a_restricted_case(self):
        # Cheapest first augmentation can take a -> x. It must later move to
        # y so that b can use its only route, even though y is more expensive.
        demand = {"a": 1, "b": 1}
        capacity = {"x": 1, "y": 1}
        self.assertEqual({("a", "y"): 1, ("b", "x"): 1}, allocate_units(
            demand, capacity, {("a", "x"): 0, ("a", "y"): 10, ("b", "x"): 2}
        ))

    def test_flow_matches_exhaustive_oracle_on_200_small_networks(self):
        randomizer = random.Random(1204)
        for _ in range(200):
            demand = {k: randomizer.randrange(3) for k in "abc"}
            capacity = {k: randomizer.randrange(3) for k in "xy"}
            costs = {(c, r): randomizer.randrange(5) for c in demand for r in capacity if randomizer.randrange(4)}
            lanes = list(costs)
            best = (0, 0)
            for counts in itertools.product(*(range(1 + min(demand[c], capacity[r])) for c, r in lanes)):
                units = dict(zip(lanes, counts))
                if any(sum(v for (c, _), v in units.items() if c == name) > n for name, n in demand.items()):
                    continue
                if any(sum(v for (_, r), v in units.items() if r == name) > n for name, n in capacity.items()):
                    continue
                best = max(best, (sum(counts), -sum(v * costs[lane] for lane, v in units.items())))
            actual = allocate_units(demand, capacity, costs)
            self.assertEqual(best, (sum(actual.values()), -sum(v * costs[lane] for lane, v in actual.items())))
            self.assertEqual(actual, allocate_units(demand, capacity, dict(reversed(list(costs.items())))))


class CapacityTests(unittest.TestCase):
    def test_baseline_shock_conservation_and_unit_objectives(self):
        for metric, base_total, shock_total in (("maximize_expected_recipient_amount", "250", "340"),
                                                 ("minimize_expected_sender_cost", "50", "60")):
            study = load_design(starter(baseline(metric)))
            plan = template(study)
            plan["demand"] = {"control": 2, "stress": 1}
            plan["route_capacity"] = {"a": 2, "b": 2}
            plan["allowed_routes"] = {"control": ["a"], "stress": ["a", "b"]}
            shock = {"version": "corridor-lab.demand-shock/v1", "demand": {"control": 3, "stress": 2}}
            before = deepcopy(plan)
            result = allocate(study, plan, shock)
            base, later = result["baseline"], result["shock"]
            self.assertEqual(("served", 3, 3, 0, base_total), tuple(base[k] for k in (
                "status", "demand", "served", "unserved", "objective_total")))
            self.assertEqual(("shortfall", 5, 4, 1, shock_total), tuple(later[k] for k in (
                "status", "demand", "served", "unserved", "objective_total")))
            self.assertEqual({"b": 2}, later["cases"]["stress"]["allocation"])
            self.assertEqual("capacity_limited", later["cases"]["control"]["reason"])
            self.assertEqual({"a": 2, "b": 2}, {k: row["used"] for k, row in later["routes"].items()})
            self.assertEqual(1, result["delta"]["unserved"])
            self.assertEqual(before, plan)

    def test_guardrails_disconnected_cases_zero_demand_and_capacity(self):
        study = load_design(sample())
        plan = template(study)
        plan["allowed_routes"]["stress"] = ["a"]
        result = allocate(study, plan)["baseline"]
        self.assertEqual("no_eligible_route", result["cases"]["stress"]["reason"])
        self.assertEqual(["minimum_probability_by_deadline"], result["cases"]["stress"]["rejected_routes"]["a"])
        plan["allowed_routes"]["control"] = []
        self.assertEqual(2, allocate(study, plan)["baseline"]["unserved"])
        plan["demand"] = {"control": 0, "stress": 0}
        self.assertEqual("served", allocate(study, plan)["status"])
        plan["allowed_routes"]["control"] = ["b"]
        plan["demand"]["control"] = 1
        plan["route_capacity"]["b"] = 0
        self.assertEqual("capacity_limited", allocate(study, plan)["baseline"]["cases"]["control"]["reason"])

    def test_invalid_counts_lanes_versions_and_work_limits(self):
        s = load_design(sample())
        for change in (lambda p: p["demand"].update(control=True), lambda p: p["route_capacity"].update(a=-1),
                       lambda p: p["demand"].update(control="5"), lambda p: p["demand"].update(control=4096),
                       lambda p: p["allowed_routes"].update(control=["a", "a"]),
                       lambda p: p["allowed_routes"].update(control=[[]]), lambda p: p["route_capacity"].pop("b"),
                       lambda p: p["allowed_routes"].update(control=["missing"]), lambda p: p.update(version="new")):
            plan = template(s)
            change(plan)
            with self.assertRaises(InputError):
                allocate(s, plan)
        for shock in ({}, {"version": "unknown", "demand": {}},
                      {"version": "corridor-lab.demand-shock/v1", "demand": {"control": 0}}):
            with self.assertRaises(InputError):
                allocate(s, template(s), shock)

    def test_cycle_in_existing_report_destination_returns_usage_error(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / "scenario.json"
            source.write_text(json.dumps(baseline()), encoding="utf-8")
            cycle = root / "cycle"
            try:
                cycle.symlink_to("cycle")
            except OSError:
                self.skipTest("file symlinks unavailable")
            for destination in (cycle, root / "missing" / ".." / "cycle"):
                with contextlib.redirect_stderr(io.StringIO()) as err:
                    self.assertEqual(2, main(["evaluate", str(source), "--output", str(destination)]))
                self.assertIn("report path cannot be resolved", err.getvalue())
                self.assertTrue(cycle.is_symlink())
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(0, main(["evaluate", str(source), "--output", str(root / "new" / "valid.json")]))

    def test_cli_no_overwrite_and_replay_after_move(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source, plan, shock, report = [root / f for f in ("study", "plan", "shock", "report")]
            source.write_text(json.dumps(sample()), encoding="utf-8")
            shock.write_text(json.dumps({"version": "corridor-lab.demand-shock/v1",
                                         "demand": {"control": 8, "stress": 1}}), encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(0, main(["study", "capacity-template", str(source), "--output", str(plan)]))
                saved = plan.read_bytes()
                self.assertEqual(2, main(["study", "capacity-template", str(source), "--output", str(plan)]))
                self.assertEqual(saved, plan.read_bytes())
                args = ["study", "allocate", str(source), "--capacity", str(plan), "--shock", str(shock)]
                self.assertEqual(1, main([*args, "--output", str(report)]))
                expected = report.read_bytes()
                self.assertEqual(2, main([*args, "--output", str(report)]))
                moved = root / "new report"
                report.rename(moved)
                self.assertEqual(1, main([*args, "--output", str(report)]))
                self.assertEqual(expected, report.read_bytes())
                self.assertEqual(moved.read_bytes(), report.read_bytes())
