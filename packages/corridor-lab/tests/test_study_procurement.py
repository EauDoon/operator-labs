import contextlib
import io
import json
import random
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from test_study import baseline, sample
from test_study_provision import assignments, period
from corridor_lab.canonical import InputError
from corridor_lab.cli import main
from corridor_lab.study import load_design, starter
from corridor_lab.study_capacity import template
from corridor_lab.study_provision import PURCHASE
from corridor_lab.study_procurement import SCHEDULE, audit


def stage(name, funds=0, a=0, b=0):
    return {"period": name, "funds": funds, "order": {"a": a, "b": b}}


def example():
    study = load_design(starter(baseline()))
    cap = template(study)
    cap.update(route_capacity={"a": 0, "b": 0}, allowed_routes={"control": ["a"], "stress": ["b"]})
    purchase = {"version": PURCHASE, "max_additional": {"a": 2, "b": 1}, "cost_per_slot": {"a": 1, "b": 2}}
    periods = {"first": period((0, 1)), "second": period((0, 1))}
    schedule = {"version": SCHEDULE, "lead_periods": {"a": 0, "b": 1},
                "stages": [stage("first", 2, b=1), stage("second")]}
    return study, cap, purchase, periods, schedule


class ProcurementTests(unittest.TestCase):
    def test_one_order_two_timings_with_distinct_service_and_prefix_recovery(self):
        study, cap, buy, periods, plan = example()
        early = audit(study, cap, buy, periods, plan)
        self.assertEqual([0, 1], [s["service"]["target_served"] for s in early["stages"]])
        self.assertEqual(["first"], early["missed_periods"])
        plan["stages"] = [stage("first", 2), stage("second", b=1)]
        late = audit(study, cap, buy, periods, plan)
        self.assertEqual([0, 0], [s["service"]["target_served"] for s in late["stages"]])
        self.assertEqual((2, 0, {"a": 0, "b": 1}), (late["total_spent"], late["ending_cash"], late["committed_by_route"]))
        self.assertEqual([{"ordered_stage": 2, "ordered_period": "second", "due_stage": 3, "route": "b",
                           "quantity": 1}], late["pending_deliveries"])
        plan["stages"].append(stage("third"))
        extended = audit(study, cap, buy, {**periods, "third": period((0, 1))}, plan)
        self.assertEqual(late["stages"], extended["stages"][:2])
        self.assertEqual(1, extended["stages"][2]["service"]["target_served"])
        self.assertEqual([], extended["pending_deliveries"])

    def test_batch_refusal_preserves_cash_never_implicitly_retries_and_does_not_lose_due_deliveries(self):
        study, cap, buy, _, plan = example()
        buy["max_additional"]["a"] = 1
        plan["stages"] = [stage("first", 1, b=1), stage("later", 1), stage("explicit", a=0, b=1),
                          stage("failed", a=1, b=1), stage("open")]
        periods = {s["period"]: period((0, 1), ["b"] if s["period"] == "failed" else []) for s in plan["stages"]}
        result = audit(study, cap, buy, periods, plan)
        first, later, explicit, failed, last = result["stages"]
        self.assertEqual(("rejected", ["insufficient_funds"], 1), (first["order_status"], first["reasons"], first["closing_cash"]))
        self.assertEqual(("none", 2, 0), (later["order_status"], later["closing_cash"], later["committed_by_route"]["b"]))
        self.assertEqual(("accepted", 2, 0), (explicit["order_status"], explicit["spent"], explicit["closing_cash"]))
        self.assertEqual((["insufficient_funds", "purchase_limit"], ["b"], 0),
                         (failed["reasons"], failed["over_limit_routes"], failed["committed_by_route"]["a"]))
        self.assertEqual(1, failed["arrivals_by_route"]["b"])
        self.assertEqual(0, failed["service"]["allocation"]["routes"]["b"]["capacity"])
        self.assertEqual((0, 1), (last["arrivals_by_route"]["b"], last["service"]["target_served"]))

    def test_zero_cost_immediate_delivery_guardrail_and_pending_alone(self):
        _, cap, buy, _, plan = example()
        study = load_design(sample())
        cap["allowed_routes"]["stress"] = ["a", "b"]
        buy["cost_per_slot"]["a"] = 0
        plan["stages"] = [stage("now", a=1)]
        bad = audit(study, cap, buy, {"now": period((0, 1))}, plan)
        row = bad["stages"][0]
        self.assertEqual(("accepted", 0, 1), (row["order_status"], row["spent"], row["arrivals_by_route"]["a"]))
        self.assertIn("a", row["service"]["allocation"]["cases"]["stress"]["rejected_routes"])
        plan["stages"] = [stage("now", 2, b=1)]
        pending = audit(study, cap, buy, {"now": period((0, 0), demand=(1, 1))}, plan)
        self.assertEqual(("clear", [], 1), (pending["status"], pending["missed_periods"], len(pending["pending_deliveries"])))

    def test_seeded_event_reconciliation_with_exhaustive_stage_allocations(self):
        rng = random.Random(80423)
        for _ in range(110):
            study, cap, buy, _, plan = example()
            routes = ["a", "b"]
            cap["route_capacity"] = {r: rng.randrange(2) for r in routes}
            cap["allowed_routes"] = {c: [r for r in routes if rng.randrange(4)] for c in ("control", "stress")}
            buy["max_additional"] = {r: rng.randrange(4) for r in routes}
            buy["cost_per_slot"] = {r: rng.randrange(3) for r in routes}
            plan["lead_periods"] = {r: rng.randrange(4) for r in routes}
            plan["stages"], periods = [], {}
            for i in range(rng.randint(2, 5)):
                name = str(i)
                demand = [rng.randrange(3) for c in cap["allowed_routes"]]
                floors = [rng.randrange(n + 1) for n in demand]
                periods[name] = period(floors, [r for r in routes if rng.randrange(3) == 0], demand)
                plan["stages"].append(stage(name, rng.randrange(5), rng.randrange(3), rng.randrange(3)))
            originals = deepcopy((cap, buy, periods, plan))
            result = audit(study, cap, buy, periods, plan)
            accepted = []
            funds = spent = 0
            for i, (s, row) in enumerate(zip(plan["stages"], result["stages"])):
                funds += s["funds"]
                order = s["order"]
                cost = sum(order[r] * buy["cost_per_slot"][r] for r in routes)
                within_caps = all(sum(v[r] for _, v in accepted) + order[r] <= buy["max_additional"][r] for r in routes)
                if within_caps and cost + spent <= funds:
                    accepted.append((i, order))
                    spent += cost
                self.assertEqual(funds - spent, row["closing_cash"])
                installed = {r: sum(v[r] for j, v in accepted if j + plan["lead_periods"][r] <= i) for r in routes}
                arrived = {r: sum(v[r] for j, v in accepted if j + plan["lead_periods"][r] == i) for r in routes}
                self.assertEqual((installed, arrived), (row["installed_by_route"], row["arrivals_by_route"]))
                p = periods[s["period"]]
                limit = {r: 0 if r in p["unavailable_routes"] else cap["route_capacity"][r] + installed[r] for r in routes}
                report = row["service"]
                optimum = max((sum(min(n, p["minimum_service"][c]) for c, n in served.items()),
                               sum(served.values()), 80 * used["a"] + 90 * used["b"])
                              for used, served in assignments(p["demand"], cap["allowed_routes"])
                              if all(used[r] <= limit[r] for r in routes))
                self.assertEqual(optimum, (report["target_served"], report["allocation"]["served"],
                                           int(report["allocation"]["objective_total"])))
            self.assertEqual((funds, spent), (result["total_funded"], result["total_spent"]))
            self.assertEqual(originals, (cap, buy, periods, plan))

    def test_structural_errors_are_not_completed_financing_exceptions(self):
        study, cap, buy, periods, plan = example()
        for mutate in (lambda s: s.update(version="other"), lambda s: s["stages"].pop(),
                       lambda s: s["stages"][1].update(period="first"), lambda s: s["stages"][0].update(period="other"),
                       lambda s: s["lead_periods"].update(a=17), lambda s: s["lead_periods"].pop("b"),
                       lambda s: s["stages"][1].update(funds=-1), lambda s: s["stages"][0].update(funds=True),
                       lambda s: s["stages"][1]["order"].update(b=4097), lambda s: s["stages"][0]["order"].pop("b")):
            changed = deepcopy(plan)
            mutate(changed)
            with self.assertRaises(InputError):
                audit(study, cap, buy, periods, changed)

    def test_cli_ordered_schedule_and_create_only_relocation(self):
        study, cap, buy, periods, plan = example()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "origin"
            root.mkdir()
            for name, doc in {"study": study.document, "cap": cap, "buy": buy, "plan": plan, **periods}.items():
                (root / name).write_text(json.dumps(doc), encoding="utf-8")
            def args(names):
                base = ["study", "procurement", str(root / "study"), "--capacity", str(root / "cap"),
                        "--purchase", str(root / "buy"), "--schedule", str(root / "plan")]
                return base + [arg for name in names for arg in ("--period", name, str(root / name))]
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                cmd = args(("first", "second"))
                self.assertEqual(1, main([*cmd, "--output", str(root / "report")]))
                saved = (root / "report").read_bytes()
                self.assertEqual(2, main([*cmd, "--output", str(root / "report")]))
                root = root.rename(Path(tmp) / "moved")
                self.assertEqual(1, main([*args(("second", "first")), "--output", str(root / "replay")]))
                self.assertEqual(saved, (root / "replay").read_bytes())
                self.assertEqual(2, main([*args(("first", "first")), "--output", str(root / "invalid")]))
                self.assertFalse((root / "invalid").exists())
