import random
import unittest
from copy import deepcopy
from decimal import Decimal

from test_study_procurement import example, stage
from test_study_provision import assignments, period
from test_study_receiving import entry, journal, split_case
from corridor_lab.canonical import InputError, canonical_dumps
from corridor_lab.study_inspection import INSPECTIONS, inspect_receipts
from corridor_lab.study_receiving import receive


def move(name, when, receipt, kind, quantity=1):
    return {"id": name, "period": when, "receipt_id": receipt, "action": kind, "quantity": quantity}


def inspections(through, *actions):
    return {"version": INSPECTIONS, "through_period": through, "actions": list(actions)}


class InspectionTests(unittest.TestCase):
    def test_held_delivery_releases_later_without_losing_historical_shortfall(self):
        inputs = split_case()
        arriving = entry("shipment", "ordered", "due", 2)
        mid = receive(*inputs, journal("due", arriving))
        full = receive(*inputs, journal("later", arriving), mid)
        hold = move("damage", "due", "shipment", "hold")
        release = move("cleared", "later", "shipment", "release")
        earlier = inspect_receipts(*inputs, mid, inspections("due", hold))
        self.assertEqual({"shipment": 1}, earlier["held_by_receipt"])
        done = inspect_receipts(*inputs, full, inspections("later", release, hold), earlier)
        self.assertEqual(done, inspect_receipts(*inputs, full, inspections("later", hold, release)))
        self.assertEqual(done, inspect_receipts(*inputs, full, inspections("later", hold, release), done))
        self.assertEqual(["due"], done["reduced_commitment_periods"])
        self.assertEqual(({}, [], ["due"], "exception"), (done["held_by_receipt"], done["receiving_exception_periods"],
                                                           done["missed_periods"], done["status"]))
        self.assertEqual([0, 2, 2], [r["receiving_target_served"] for r in done["stages"]])
        self.assertEqual([0, 1, 2], [r["usable_service"]["target_served"] for r in done["stages"]])

    def test_loaded_whole_counts_round_trip_in_native_report(self):
        inputs = split_case()
        raw = receive(*inputs, journal("due", entry("x", "ordered", "due")))
        result = inspect_receipts(*inputs, raw, inspections("due", move("check", "due", "x", "hold", Decimal(1))))
        self.assertIn('"quantity":1', canonical_dumps(result))
        self.assertIs(type(result["stages"][-1]["actions"][0]["quantity"]), int)

    def test_reject_wrong_ticket_and_ambiguous_or_out_of_range_events(self):
        inputs = split_case()
        receipts = [entry("left", "ordered", "due"), entry("right", "ordered", "due")]
        received = receive(*inputs, journal("later", *receipts))
        held = move("hold-left", "due", "left", "hold")
        for bad in (move("release", "later", "right", "release"), move("too-soon", "ordered", "left", "hold"),
                    move("oversized", "later", "left", "release", 2), move("again", "later", "left", "hold"),
                    move("no", "later", "missing", "hold"), move("back", "due", "left", "release"),
                    move("m", "later", "right", "drop"), move("bool", "later", "right", "hold", True), held):
            with self.subTest(bad=bad), self.assertRaises(InputError):
                inspect_receipts(*inputs, received, inspections("later", held, bad))
        with self.assertRaises(InputError):
            inspect_receipts(*inputs, received, inspections("due"))

    def test_recompute_both_handoffs_and_reject_historical_changes(self):
        inputs = split_case()
        e = entry("paid", "ordered", "due", 2)
        mid = receive(*inputs, journal("due", e))
        full = receive(*inputs, journal("later", e))
        h = move("damage", "due", "paid", "hold")
        prior = inspect_receipts(*inputs, mid, inspections("due", h))
        for altered in ([], [dict(h, id="replacement")], [dict(h, period="later")]):
            with self.assertRaises(InputError):
                inspect_receipts(*inputs, full, inspections("later", *altered), prior)
        fabricated = deepcopy(full)
        fabricated["stages"][-1]["observed_service"]["target_served"] = 0
        with self.assertRaises(InputError):
            inspect_receipts(*inputs, fabricated, inspections("later"))
        # A receipt ID change matters even if quantities and service stay the same.
        before = inspect_receipts(*inputs, mid, inspections("due"))
        alt = receive(*inputs, journal("later", dict(e, id="other-ticket")))
        with self.assertRaises(InputError):
            inspect_receipts(*inputs, alt, inspections("later"), before)
        tampered = deepcopy(prior)
        tampered["held_by_receipt"]["paid"] = True
        with self.assertRaises(InputError):
            inspect_receipts(*inputs, full, inspections("later", h), tampered)

    def test_hold_does_not_remove_baseline_capacity_and_preserves_upstream_shortfall(self):
        inputs = split_case()
        inputs[1]["route_capacity"]["b"] = 1
        r = receive(*inputs, journal("due", entry("x", "ordered", "due")))
        report = inspect_receipts(*inputs, r, inspections("due", move("hold", "due", "x", "hold")))
        self.assertEqual((["due"], 1, {"x": 1}), (report["receiving_exception_periods"],
                         report["stages"][-1]["usable_service"]["target_served"], report["held_by_receipt"]))

    def test_maximum_action_count_and_quantity(self):
        inputs = split_case()
        inputs[2]["max_additional"]["b"] = 4096
        inputs[4]["stages"][0] = stage("ordered", 8192, b=4096)
        r = receive(*inputs, journal("due", entry("x", "ordered", "due", 4096)))
        actions = [move(f"h-{i}", "due", "x", "hold") for i in range(4096)]
        for events in (actions, [move("all", "due", "x", "hold", 4096)]):
            self.assertEqual({"x": 4096}, inspect_receipts(*inputs, r, inspections("due", *events))["held_by_receipt"])
        for events in (actions + [move("one-more", "due", "x", "hold")], [move("all", "due", "x", "hold", 4097)]):
            with self.assertRaises(InputError):
                inspect_receipts(*inputs, r, inspections("due", *events))

    def test_independent_ticket_inventories_and_enumerated_allocations(self):
        rng = random.Random(11029)
        names = ["setup", "inspect", "release", "close"]
        for _ in range(100):
            study, cap, buy, _, plan = example()
            routes = ("a", "b")
            cap["route_capacity"] = {r: rng.randrange(2) for r in routes}
            lanes = cap["allowed_routes"] = {c: [r for r in routes if rng.randrange(4)] for c in ("control", "stress")}
            buy["max_additional"] = dict.fromkeys(routes, 2)
            plan["stages"] = [stage(names[0], 6, a=2, b=2), *(stage(n) for n in names[1:])]
            lots = [entry(r + str(i), names[0], rng.choice(names[:2]), route=r) for r in routes for i in range(2)]
            # Each receipt is one identifiable unit. Toggle individual physical units to construct the reference.
            removed, actions, periods, expected = set(), [], {}, []
            for pos, name in enumerate(names):
                ready = [e for e in lots if names.index(e["received_period"]) <= pos]
                for e in ready:
                    if rng.randrange(3) == 0:
                        ticket = e["id"]
                        kind = "release" if ticket in removed else "hold"
                        removed.symmetric_difference_update([ticket])
                        actions.append(move(f"{pos}-{ticket}", name, ticket, kind))
                demand = [rng.randrange(3) for _ in range(2)]
                p = periods[name] = period([rng.randrange(n + 1) for n in demand], [r for r in routes if rng.randrange(4) == 0], demand)
                usable = {r: sum(e["route"] == r and e["id"] not in removed for e in ready) for r in routes}
                limit = {r: 0 if r in p["unavailable_routes"] else usable[r] + cap["route_capacity"][r] for r in routes}
                best = max((sum(min(n, p["minimum_service"][c]) for c, n in served.items()), sum(served.values()),
                            80 * used["a"] + 90 * used["b"]) for used, served in assignments(p["demand"], lanes)
                           if all(used[r] <= limit[r] for r in routes))
                expected.append((usable, best))
            inputs = study, cap, buy, periods, plan
            receiving = receive(*inputs, journal(names[-1], *lots))
            report = inspect_receipts(*inputs, receiving, inspections(names[-1], *reversed(actions)))
            for row, (usable, best) in zip(report["stages"], expected):
                service = row["usable_service"]
                self.assertEqual(usable, row["usable_received_by_route"])
                self.assertEqual(best, (service["target_served"], service["allocation"]["served"],
                                        int(service["allocation"]["objective_total"])))
