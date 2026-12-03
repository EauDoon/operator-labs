import random
import unittest
from copy import deepcopy

from corridor_lab.canonical import InputError
from corridor_lab.study_clearance import PLAN, RULES, compare_clearance
from corridor_lab.study_inspection import inspect_receipts
from corridor_lab.study_receiving import receive
from test_study_inspection import inspections, move
from test_study_procurement import example, stage
from test_study_provision import assignments, period
from test_study_receiving import entry, journal


def proposal(**batches):
    return {"version": PLAN, "releases": batches}


def fixture(closed=(), lanes=None, targets=(1, 1), base=(0, 0)):
    study, cap, buy, _, schedule = example()
    if lanes is not None:
        cap["allowed_routes"] = lanes
    cap["route_capacity"] = dict(zip(("a", "b"), base))
    buy["max_additional"]["b"] = 2
    schedule["stages"] = [stage("received", 6, a=1, b=1), stage("review", 3, a=1, b=1), stage("next")]
    periods = {"received": period((0, 0)), "review": period(targets, closed), "next": period(targets, closed)}
    primary = (study, cap, buy, periods, schedule)
    r = receive(*primary, journal("received", entry("A", "received", "received", route="a"),
                                 entry("B", "received", "received", route="b")))
    actions = inspections("received", move("ha", "received", "A", "hold"), move("hb", "received", "B", "hold"))
    checkpoint = inspect_receipts(*primary, r, actions)
    rules = {"version": RULES, "stage_limits": {"review": 1, "next": 1},
             "tickets": {k: {"earliest": "review", "maximum": 1} for k in ("A", "B")}}
    return (*primary, r, actions, checkpoint, rules)


class ClearanceTests(unittest.TestCase):
    def test_crossed_promises_equal_volume_and_phantom_purchases(self):
        inputs = fixture()
        frozen = deepcopy(inputs[1:])
        a, b = proposal(review={"A": 1}), proposal(review={"B": 1})
        report = compare_clearance(*inputs, a, b)
        self.assertEqual("tradeoff", report["relation"])
        self.assertEqual([0, 2, 2], [report[arm]["total_commitments_served"] for arm in ("no_release", "left", "right")])
        self.assertEqual({"B": 1}, report["left"]["remaining_by_receipt"])
        self.assertEqual([{"period": p, "case": "control", "left": 1, "right": 0} for p in ("review","next")],
                         report["advantages"]["left"])
        self.assertEqual(frozen, inputs[1:])
        self.assertEqual("left_dominates", compare_clearance(*fixture(["b"]), a, b)["relation"])
        self.assertEqual("right_dominates", compare_clearance(*fixture(["b"]), b, a)["relation"])
        self.assertEqual("equivalent", compare_clearance(*inputs, a, a)["relation"])

    def test_protected_quantities_dates_stage_budgets_and_invalid_checkpoints(self):
        inputs = fixture()
        for illegal in (proposal(received={"A": 1}), proposal(review={"A": 1, "B": 1}),
                        proposal(review={"A": 1}, next={"A": 1}), proposal(next={"C": 1}),
                        proposal(review={"A": True}), proposal(next={"A": 0})):
            with self.subTest(plan=illegal), self.assertRaises(InputError):
                compare_clearance(*inputs, proposal(), illegal)
        rules = inputs[-1]
        rules["tickets"]["B"]["earliest"] = "next"
        with self.assertRaises(InputError):
            compare_clearance(*inputs, proposal(review={"B": 1}), proposal())
        del rules["tickets"]["A"]
        self.assertEqual({"A": 1}, compare_clearance(*inputs, proposal(next={"B": 1}), proposal())["left"]["remaining_by_receipt"])
        with self.assertRaises(InputError):
            compare_clearance(*inputs, proposal(next={"A": 1}), proposal())
        rules["tickets"]["B"]["maximum"] = 2
        with self.assertRaises(InputError):
            compare_clearance(*inputs, proposal(), proposal())
        rules["tickets"]["B"]["maximum"] = 1
        inputs[-2]["held_by_receipt"]["A"] = True
        with self.assertRaises(InputError):
            compare_clearance(*inputs, proposal(), proposal())

    def test_partial_permit_stays_on_its_ticket_across_a_closed_stage(self):
        study, cap, buy, periods, schedule, _, _, _, _ = fixture()
        buy["max_additional"]["b"] = 4
        schedule["stages"][0] = stage("received", 8, b=4)
        periods["review"] = period((0, 2), ["b"])
        periods["next"] = period((0, 3))
        primary = (study, cap, buy, periods, schedule)
        physical = receive(*primary, journal("received", entry("B1", "received", "received", 3),
                                             entry("B2", "received", "received")))
        observed = inspections("received", move("hi", "received", "B1", "hold", 3), move("hj", "received", "B2", "hold"))
        checkpoint = inspect_receipts(*primary, physical, observed)
        rules = {"version": RULES, "stage_limits": {"review": 1, "next": 1},
                 "tickets": {"B1": {"earliest": "review", "maximum": 2}}}
        inputs = (*primary, physical, observed, checkpoint, rules)
        result = compare_clearance(*inputs, proposal(review={"B1": 1}, next={"B1": 1}), proposal(next={"B1": 1}))
        self.assertEqual("left_dominates", result["relation"])
        self.assertEqual([0, 2], [r["target_served"] for r in result["left"]["stages"]])
        self.assertEqual({"B1": 1, "B2": 1}, result["left"]["remaining_by_receipt"])
        with self.assertRaises(InputError):
            compare_clearance(*inputs, proposal(review={"B2": 1}), proposal())

    def test_no_future_period_and_wrong_native_receiving(self):
        inputs = fixture()
        primary = inputs[:5]
        raw = dict(inputs[5]["journal"], through_period="next")
        received = receive(*primary, raw)
        actions = dict(inputs[6], through_period="next")
        settled = inspect_receipts(*primary, received, actions)
        with self.assertRaises(InputError):
            compare_clearance(*primary, received, actions, settled, inputs[-1], proposal(), proposal())
        inputs[5]["installed_by_route"]["a"] = 0
        with self.assertRaises(InputError):
            compare_clearance(*inputs, proposal(), proposal())

    def test_enumerated_allocations_for_both_plans_and_frozen_stock(self):
        rng = random.Random(120519)
        for _ in range(100):
            routes = ("a", "b")
            lanes = {c: [r for r in routes if rng.randrange(4)] for c in ("control", "stress")}
            closed = [r for r in routes if rng.randrange(3) == 0]
            floors = tuple(rng.randrange(3) for c in lanes)
            base = tuple(rng.randrange(2) for r in routes)
            inputs = fixture(closed, lanes, floors, base)
            schedules = [rng.sample(["review", "next", None], 2) for _ in range(2)]
            proposals = [proposal(**{p: {ticket: 1} for p, ticket in zip(when, ("A", "B")) if p}) for when in schedules]
            report = compare_clearance(*inputs, *proposals)
            for arm, when in zip(("no_release", "left", "right"), [[None, None], *schedules]):
                seen = set()
                for row in report[arm]["stages"]:
                    seen.add(row["period"])
                    limit = {r: (0 if r in closed else base[i] + int(when[i] in seen)) for i, r in enumerate(routes)}
                    demand = dict(zip(lanes, floors))
                    possible = [sum(served.values()) for used, served in assignments(demand, lanes)
                                if all(used[r] <= limit[r] for r in routes)]
                    self.assertEqual(max(possible), row["target_served"])
