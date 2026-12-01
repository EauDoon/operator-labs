import itertools
import random
import unittest
from copy import deepcopy
from unittest.mock import patch

from test_study_procurement import example, stage
from test_study_provision import period
from corridor_lab.canonical import InputError
from corridor_lab.study_procurement import audit
from corridor_lab.study_reschedule import WINDOWS, reschedule


def window(first, last):
    return {"earliest": first, "latest": last}


def swap_case():
    study, cap, buy, _, plan = example()
    plan.update(lead_periods={"a": 0, "b": 0}, stages=[stage("first", 1, b=1),
                stage("middle", 2, a=1), stage("last")])
    periods = {"first": period((1, 0)), "middle": period((0, 1)), "last": period((0, 1))}
    bounds = {"version": WINDOWS, "windows": {name: window("first", "middle") for name in ("first", "middle")}}
    return study, cap, buy, periods, plan, bounds


def reference(study, cap, buy, periods, plan, permissions):
    stages = plan["stages"]
    names = [s["period"] for s in stages]
    owned = [i for i, s in enumerate(stages) if any(s["order"].values())]
    outcomes = []
    for targets in itertools.permutations(range(len(stages)), len(owned)):
        windows = [permissions["windows"].get(names[i], window(names[i], names[i])) for i in owned]
        if any(not names.index(w["earliest"]) <= j <= names.index(w["latest"]) for w, j in zip(windows, targets)):
            continue
        copy = deepcopy(plan)
        for s in copy["stages"]:
            s["order"] = {"a": 0, "b": 0}
        for i, j in zip(owned, targets):
            copy["stages"][j]["order"] = stages[i]["order"]
        clear = audit(study, cap, buy, periods, copy)["status"] == "clear"
        rank = (sum(i != j for i, j in zip(owned, targets)), sum(abs(i-j) for i, j in zip(owned, targets)), targets)
        outcomes.append((rank, clear, copy))
    return sorted(outcomes, key=lambda result: result[0])


class RescheduleTests(unittest.TestCase):
    def test_occupied_swap_is_required_and_one_pinned_batch_prevents_it(self):
        study, cap, buy, periods, plan, allowed = swap_case()
        original = deepcopy((cap, buy, periods, plan, allowed))
        result = reschedule(study, cap, buy, periods, plan, allowed)
        self.assertEqual(("repaired", 2, 2), tuple(result[k] for k in ("status", "changed_batches", "stage_distance")))
        self.assertEqual([{"from_period": "first", "to_period": "middle"}, {"from_period": "middle", "to_period": "first"}],
                         result["moves"])
        proposal = result["proposed_schedule"]
        self.assertEqual([1, 2, 0], [s["funds"] for s in proposal["stages"]])
        self.assertEqual(3, audit(study, cap, buy, periods, proposal)["total_spent"])
        self.assertEqual("clear", result["proposed_audit"]["status"])
        self.assertEqual(original, (cap, buy, periods, plan, allowed))
        pinned = {**allowed, "windows": {"first": window("first", "middle")}}
        failed = reschedule(study, cap, buy, periods, plan, pinned)
        self.assertEqual(("infeasible", None, 1), (failed["status"], failed["proposed_schedule"], failed["placements_audited"]))
        self.assertEqual({"service_only": 0, "both": 1, "order_only": 0}, failed["failure_counts"])

    def test_ledgers_with_pending_orders_can_already_be_clear(self):
        study, cap, buy, _, plan = example()
        plan["stages"] = [stage("one", 2), stage("two", b=1)]
        cases = {n: period((0, 0)) for n in ("one", "two")}
        allowed = {"version": WINDOWS, "windows": {"two": window("one", "two")}}
        with patch("corridor_lab.study_reschedule.MAX_SEARCH_NODES", 1):
            result = reschedule(study, cap, buy, cases, plan, allowed)
        self.assertEqual(("unchanged", 0, 1), (result["status"], result["changed_batches"], result["placements_audited"]))
        self.assertEqual(plan, result["proposed_schedule"])

    def test_batch_remains_whole_and_cannot_borrow_future_cash(self):
        study, cap, buy, _, plan = example()
        plan["stages"] = [stage("one", 1), stage("two", 2, a=1, b=1)]
        cases = {"one": period((1, 0)), "two": period((0, 0))}
        allowed = {"version": WINDOWS, "windows": {"two": window("one", "two")}}
        result = reschedule(study, cap, buy, cases, plan, allowed)
        self.assertEqual(("infeasible", 2), (result["status"], result["placements_audited"]))
        self.assertEqual({"service_only": 1, "both": 1, "order_only": 0}, result["failure_counts"])

    def test_tie_uses_original_batch_chronology_even_when_period_ids_sort_differently(self):
        study, cap, buy, _, plan = example()
        labels = ["z", "m", "b", "c", "a"]
        buy["max_additional"] = {"a": 3, "b": 2}
        plan["stages"] = [stage(labels[0], 4), stage(labels[1], 2), stage(labels[2], 2, b=2),
                          stage(labels[3], 3, a=1), stage(labels[4], 3, a=2)]
        cases = {name: period(v) for name, v in zip(labels, [(0, 0), (1, 0), (0, 2), (2, 0), (0, 1)])}
        allowed = {"version": WINDOWS, "windows": {name: window(labels[0], labels[-1]) for name in labels[2:]}}
        ref = [row for row in reference(study, cap, buy, cases, plan, allowed) if row[1]]
        winners = [row[0][2] for row in ref if row[0][:2] == (2, 5)]
        self.assertEqual([(0, 3, 1), (1, 3, 0)], winners)
        result = reschedule(study, cap, buy, cases, plan, allowed)
        self.assertEqual(ref[0][2], result["proposed_schedule"])
        self.assertEqual((2, 5), (result["changed_batches"], result["stage_distance"]))

    def test_one_long_move_beats_two_shorter_moves(self):
        study, cap, buy, _, plan = example()
        buy["max_additional"]["a"] = 4
        names = ("one", "two", "three", "four", "five")
        plan["stages"] = [stage(n, 4 if i == 0 else 0, a=quantity)
                          for i, (n, quantity) in enumerate(zip(names, (0, 1, 1, 0, 2)))]
        cases = {n: period((demand, 0)) for n, demand in zip(names, (0, 2, 0, 3, 0))}
        allowed = {"version": WINDOWS, "windows": {"three": window("one", "three"), "five": window("one", "five")}}
        clearing = [rank[:2] for rank, clear, _ in reference(study, cap, buy, cases, plan, allowed) if clear]
        self.assertEqual([(1, 4), (2, 3), (2, 4)], clearing)
        report = reschedule(study, cap, buy, cases, plan, allowed)
        self.assertEqual([{"from_period": "five", "to_period": "one"}], report["moves"])
        self.assertEqual(4, report["stage_distance"])

    def test_seeded_native_oracle_over_all_legal_batch_permutations(self):
        rng = random.Random(908327)
        for _ in range(80):
            study, cap, buy, _, plan = example()
            labels = list("abcde")[:rng.randrange(3, 6)]
            plan["lead_periods"] = {"a": 0, "b": rng.randrange(2)}
            cases = {n: period((int(rng.randrange(3) == 0), int(rng.randrange(3) == 0)),
                               ["b"] if rng.randrange(8) == 0 else []) for n in labels}
            sources = rng.sample(range(len(labels)), 2)
            plan["stages"] = [stage(n, (3 if i == 0 else 0) if rng.randrange(3) else 1,
                                    a=int(i == sources[0]), b=int(i == sources[1])) for i, n in enumerate(labels)]
            allowed = {"version": WINDOWS, "windows": {labels[i]: window(labels[rng.randrange(i + 1)],
                         labels[rng.randrange(i, len(labels))]) for i in sources if rng.randrange(5)}}
            ranked = reference(study, cap, buy, cases, plan, allowed)
            result = reschedule(study, cap, buy, cases, plan, allowed)
            best = next((row for row in ranked if row[1]), None)
            if best is None:
                self.assertEqual(("infeasible", len(ranked), None), (result["status"], result["placements_audited"],
                                                                    result["proposed_schedule"]))
            else:
                self.assertEqual(best[0][:2], (result["changed_batches"], result["stage_distance"]))
                self.assertEqual(best[2], result["proposed_schedule"])
                self.assertEqual(ranked.index(best) + 1, result["placements_audited"])

    def test_invalid_permissions_and_resource_limits_are_never_infeasibility(self):
        study, cap, buy, cases, plan, _ = swap_case()
        for windows in (None, {"version": "bad", "windows": {}}, {"version": WINDOWS, "windows": {"last": window("first", "last")}},
                        {"version": WINDOWS, "windows": {"middle": window("first", "first")}},
                        {"version": WINDOWS, "windows": {"first": window("missing", "last")}},
                        {"version": WINDOWS, "windows": {"first": {"earliest": "first"}}}):
            with self.subTest(windows=windows), self.assertRaises(InputError):
                reschedule(study, cap, buy, cases, plan, windows)
        allowed = {"version": WINDOWS, "windows": {n: window("first", "last") for n in ("first", "middle")}}
        for name in ("MAX_SEARCH_NODES", "MAX_SEARCH_WORK", "MAX_PORTFOLIOS"):
            with patch("corridor_lab.study_reschedule." + name, 0), self.assertRaises(InputError):
                reschedule(study, cap, buy, cases, plan, allowed)
