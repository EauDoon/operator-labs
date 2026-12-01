import contextlib
import io
import json
import random
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from test_study_procurement import example, stage
from test_study_provision import assignments, period
from corridor_lab.canonical import InputError, MAX_INPUT_BYTES, MAX_REPORT_BYTES
from corridor_lab.cli import main
from corridor_lab.study_receiving import RECEIPTS, receive


def entry(name, ordered, arrived, qty=1, route="b"):
    return {"id": name, "order_period": ordered, "received_period": arrived, "quantity": qty, "route": route}


def journal(through, *receipts):
    return {"version": RECEIPTS, "through_period": through, "receipts": list(receipts)}


def split_case():
    study, cap, buy, _, plan = example()
    buy["max_additional"]["b"] = 2
    plan["stages"] = [stage("ordered", 4, b=2), stage("due"), stage("later")]
    periods = {"ordered": period((0, 0)), "due": period((0, 2)), "later": period((0, 2))}
    return study, cap, buy, periods, plan


class ReceivingTests(unittest.TestCase):
    def test_partial_receipt_resume_closes_line_but_preserves_missed_commitment(self):
        inputs = split_case()
        first = entry("ticket-1", "ordered", "due")
        second = entry("ticket-2", "ordered", "later")
        start = receive(*inputs, journal("ordered"))
        self.assertFalse(start["open_orders"][0]["due"])
        self.assertEqual(("clear", 4, 1), (start["status"], start["total_spent"], len(start["stages"])))
        mid = receive(*inputs, journal("due", first), start)
        line = mid["open_orders"][0]
        self.assertEqual((2, 1, 1, True), tuple(line[k] for k in ("ordered", "received", "outstanding", "due")))
        done = receive(*inputs, journal("later", second, first), mid)
        self.assertEqual(([], ["due"], ["due"]), (done["open_orders"], done["missed_periods"], done["due_short_periods"]))
        self.assertEqual([0, 2, 2], [s["planned_service"]["target_served"] for s in done["stages"]])
        self.assertEqual([0, 1, 2], [s["observed_service"]["target_served"] for s in done["stages"]])
        self.assertEqual(1, done["stages"][-1]["credits"][0]["stages_from_due"])
        self.assertEqual(done, receive(*inputs, journal("later", first, second), done))
        self.assertEqual(done, receive(*inputs, journal("later", first, second)))

    def test_early_receipt_on_other_line_cannot_settle_due_shortage(self):
        study, cap, buy, _, plan = example()
        buy["max_additional"]["b"] = 3
        plan["lead_periods"]["b"] = 2
        plan["stages"] = [stage("first", 6, b=2), stage("closed", b=1), stage("due"), stage("catchup")]
        periods = {"first": period((0, 0)), "closed": period((0, 0), ["b"]),
                   "due": period((0, 2)), "catchup": period((0, 3))}
        inputs = (study, cap, buy, periods, plan)
        events = [entry("one", "first", "closed"), entry("two", "closed", "due")]
        mid = receive(*inputs, journal("due", *events))
        self.assertEqual(0, mid["stages"][1]["observed_service"]["allocation"]["routes"]["b"]["capacity"])
        self.assertEqual(-1, mid["stages"][1]["credits"][0]["stages_from_due"])
        due = mid["stages"][2]
        self.assertEqual((2, 2, 1), (due["observed_service"]["target_served"], due["planned_service"]["target_served"],
                                     due["due_short_by_route"]["b"]))
        self.assertEqual(["first"], [line["order_period"] for line in mid["open_orders"]])
        complete = receive(*inputs, journal("catchup", *events, entry("three", "first", "catchup")), mid)
        self.assertEqual(([], [], ["due"]), (complete["open_orders"], complete["missed_periods"], complete["due_short_periods"]))
        with self.assertRaises(InputError):
            receive(*inputs, journal("due", events[0], {**events[1], "order_period": "first"}), mid)

    def test_unfunded_or_excess_and_badly_dated_events_are_unresolved(self):
        inputs = split_case()
        for raw in (journal("due", entry("x", "due", "due")), journal("ordered", entry("x", "ordered", "due")),
                    journal("later", entry("x", "later", "due")), journal("due", entry("x", "ordered", "due", route="a")),
                    journal("due", entry("x", "ordered", "due", 3)), journal("due", entry("x", "ordered", "due", 0)),
                    journal("due", entry("x", "ordered", "due", True)), journal("outside"),
                    journal("due", entry("same", "ordered", "due"), entry("same", "ordered", "due")),
                    {"version": "wrong", "through_period": "due", "receipts": []}):
            with self.subTest(raw=raw), self.assertRaises(InputError):
                receive(*inputs, raw)
        inputs[4]["stages"][0]["funds"] = 0
        no_receipt = receive(*inputs, journal("ordered"))
        self.assertEqual(("exception", ["ordered"], []),
                         (no_receipt["status"], no_receipt["rejected_periods"], no_receipt["open_orders"]))
        with self.assertRaises(InputError):
            receive(*inputs, journal("due", entry("x", "ordered", "due")))

    def test_prior_requires_exact_recomputed_result_records_cutoff_and_bound_primaries(self):
        inputs = split_case()
        old = receive(*inputs, journal("due"))
        with self.assertRaises(InputError):
            receive(*inputs, journal("ordered"), old)
        with self.assertRaises(InputError):
            receive(*inputs, journal("later", entry("late-backfill", "ordered", "due")), old)
        for change in (lambda p: p.update(total_spent=False),
                       lambda p: p["open_orders"][0].update(received=2),
                       lambda p: p["stages"][1]["observed_service"].update(target_served=2)):
            fake = deepcopy(old)
            change(fake)
            with self.assertRaises(InputError):
                receive(*inputs, journal("later"), fake)
        inputs[2]["max_additional"]["a"] += 1
        with self.assertRaises(InputError):
            receive(*inputs, journal("later"), old)

    def test_seeded_lot_totals_and_exhaustive_observed_service(self):
        rng = random.Random(101984)
        for _ in range(85):
            study, cap, buy, _, plan = example()
            routes = ("a", "b")
            labels = list("wxyz")
            cap["route_capacity"] = {r: rng.randrange(2) for r in routes}
            cap["allowed_routes"] = {c: [r for r in routes if rng.randrange(4)] for c in ("control", "stress")}
            prices = buy["cost_per_slot"] = {r: rng.randrange(3) for r in routes}
            bounds = buy["max_additional"] = {r: rng.randrange(5) for r in routes}
            leads = plan["lead_periods"] = {r: rng.randrange(4) for r in routes}
            lots, events, periods, stages = {}, [], {}, []
            cash = 0
            for t, name in enumerate(labels):
                s = stage(name, rng.randrange(5), rng.randrange(3), rng.randrange(3))
                stages.append(s)
                cash += s["funds"]
                cost = sum(prices[r] * s["order"][r] for r in routes)
                if cost <= cash and all(sum(v for (_, rr), v in lots.items() if rr == r) + s["order"][r] <= bounds[r]
                                        for r in routes):
                    cash -= cost
                    for r, n in s["order"].items():
                        if n:
                            lots[t, r] = n
                            for unit in range(n):
                                receipt_date = rng.randrange(t, len(labels) + 1)
                                if receipt_date < len(labels):
                                    events.append(entry(f"ticket-{t}-{r}-{unit}", name, labels[receipt_date], route=r))
                d = tuple(rng.randrange(3) for _ in range(2))
                periods[name] = period(tuple(rng.randrange(n + 1) for n in d),
                                       [r for r in routes if rng.randrange(4) == 0], d)
            plan["stages"] = stages
            original = deepcopy((cap, buy, periods, plan, events))
            previous = None
            for i, cutoff in enumerate(labels):
                known = [e for e in events if labels.index(e["received_period"]) <= i]
                result = receive(study, cap, buy, periods, plan, journal(cutoff, *reversed(known)), previous)
                previous = result
                row = result["stages"][-1]
                actual = {r: sum(e["quantity"] for e in known if e["route"] == r) for r in routes}
                overdue = {r: sum(n - sum(e["quantity"] for e in known if e["route"] == rr and e["order_period"] == labels[t])
                                  for (t, rr), n in lots.items() if rr == r and t + leads[r] <= i) for r in routes}
                self.assertEqual((actual, overdue), (row["installed_by_route"], row["due_short_by_route"]))
                p = periods[cutoff]
                limits = {r: 0 if r in p["unavailable_routes"] else actual[r] + cap["route_capacity"][r] for r in routes}
                optimum = max((sum(min(n, p["minimum_service"][c]) for c, n in served.items()), sum(served.values()),
                               80 * used["a"] + 90 * used["b"]) for used, served in assignments(p["demand"], cap["allowed_routes"])
                              if all(used[r] <= limits[r] for r in routes))
                observed = row["observed_service"]
                self.assertEqual(optimum, (observed["target_served"], observed["allocation"]["served"],
                                           int(observed["allocation"]["objective_total"])))
            self.assertEqual(original, (cap, buy, periods, plan, events))

    def test_previous_report_accepts_its_own_output_size_and_primary_limit_stays_bounded(self):
        study, cap, buy, periods, plan = split_case()
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            for name, doc in {"study": study.document, "cap": cap, "buy": buy, "plan": plan,
                              "journal": journal("due"), **periods}.items():
                (d / name).write_text(json.dumps(doc), encoding="utf-8")
            args = ["study", "receive", str(d / "study"), "--capacity", str(d / "cap"), "--purchase", str(d / "buy"),
                    "--schedule", str(d / "plan"), "--receipts", str(d / "journal")]
            for name in periods:
                args.extend(["--period", name, str(d / name)])
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(1, main([*args, "--output", str(d / "report")]))
                report = (d / "report").read_bytes()
                (d / "report").write_bytes(report.ljust(MAX_INPUT_BYTES + 1, b" "))
                self.assertEqual(1, main([*args, "--previous", str(d / "report")]))
                (d / "report").write_bytes(report.ljust(MAX_REPORT_BYTES + 1, b" "))
                self.assertEqual(2, main([*args, "--previous", str(d / "report")]))
                (d / "journal").write_bytes((d / "journal").read_bytes().ljust(MAX_INPUT_BYTES + 1, b" "))
                self.assertEqual(2, main(args))
