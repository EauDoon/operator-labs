import itertools
import unittest
from copy import deepcopy

from test_study import baseline, sample
from corridor_lab.canonical import InputError
from corridor_lab.study import load_design, starter
from corridor_lab.study_capacity import PLAN, SHOCK
from corridor_lab.study_expansion import TARGETS, expand
from corridor_lab.study_expansion_holdout import HOLDOUT, assess


def training():
    study = load_design(starter(baseline()))
    capacity = {"version": PLAN, "demand": {"control": 1, "stress": 1},
                "route_capacity": {"a": 1, "b": 1}, "allowed_routes": {"control": ["a"], "stress": ["b"]}}
    targets = {"version": TARGETS, "minimum_service": {"control": 2, "stress": 1},
               "max_additional": {"a": 1, "b": 1}}
    shock = {"version": SHOCK, "demand": {"control": 2, "stress": 1}}
    return study, capacity, targets, shock


def period(demand, floors, closed=()):
    return {"version": HOLDOUT, "demand": dict(zip(("control", "stress"), demand)),
            "minimum_service": dict(zip(("control", "stress"), floors)), "unavailable_routes": list(closed)}


class ExpansionHoldoutTests(unittest.TestCase):
    def test_swap_exposes_frozen_investment_even_though_a_replan_would_pass(self):
        study, capacity, targets, shock = training()
        receipt = expand(study, capacity, targets, shock)
        held = period((1, 2), (1, 2))
        result = assess(study, capacity, targets, receipt, held, shock)
        self.assertEqual(("shortfall", {"a": 1, "b": 0}), (result["status"], result["added_by_route"]))
        self.assertEqual((3, 2, {"stress": 1}), tuple(result["with_expansion"][k] for k in
                                                     ("target_total", "target_served", "target_shortfalls")))
        self.assertEqual(0, result["additional_targets_served"])
        fresh = expand(study, capacity, {**targets, "minimum_service": held["minimum_service"]},
                       {**shock, "demand": held["demand"]})
        self.assertEqual(("feasible", {"a": 0, "b": 1}), (fresh["status"], fresh["added_by_route"]))
        # More demand than the commitments alone need not fail the assessment.
        kept = assess(study, capacity, targets, receipt, period((3, 1), (2, 1)), shock)
        self.assertEqual(("pass", 1, 1), (kept["status"], kept["additional_targets_served"],
                                         kept["with_expansion"]["allocation"]["unserved"]))

    def test_closure_strands_base_and_new_slots_and_reopening_recovers(self):
        study, capacity, targets, shock = training()
        receipt = expand(study, capacity, targets, shock)
        held = period((2, 1), (2, 1), ["a"])
        before = deepcopy((capacity, targets, receipt, held))
        closed = assess(study, capacity, targets, receipt, held, shock)
        for arm in ("baseline", "with_expansion"):
            self.assertEqual(0, closed[arm]["allocation"]["routes"]["a"]["capacity"])
            self.assertEqual({"control": 2}, closed[arm]["target_shortfalls"])
        self.assertEqual(before, (capacity, targets, receipt, held))
        opened = assess(study, capacity, targets, receipt, {**held, "unavailable_routes": []}, shock)
        self.assertEqual("pass", opened["status"])
        self.assertNotEqual(opened["holdout_sha256"], closed["holdout_sha256"])
        self.assertEqual(opened["receipt_sha256"], closed["receipt_sha256"])
        zero = assess(study, capacity, targets, receipt, period((0, 0), (0, 0), ["a", "b"]), shock)
        self.assertEqual(("pass", 0), (zero["status"], zero["with_expansion"]["target_total"]))
        reordered = assess(study, capacity, targets, receipt, period((0, 0), (0, 0), ["b", "a"]), shock)
        self.assertEqual(zero, reordered)

    def test_tampered_receipt_stale_bounds_and_infeasible_training_are_rejected(self):
        study, capacity, targets, shock = training()
        held = period((1, 2), (1, 2))
        original = expand(study, capacity, targets, shock)
        changed = deepcopy(original)
        changed["added_by_route"] = {"a": 0, "b": 1}
        for receipt, bounds in ((changed, targets), (original, {**targets, "max_additional": {"a": 1, "b": 2}})):
            with self.assertRaises(InputError):
                assess(study, capacity, bounds, receipt, held, shock)
        blocked = {**targets, "max_additional": {"a": 0, "b": 1}}
        with self.assertRaisesRegex(InputError, "infeasible"):
            assess(study, capacity, blocked, expand(study, capacity, blocked, shock), held, shock)

    def test_invalid_period_and_work_budget_refuse_ambiguous_assumptions(self):
        study, capacity, targets, shock = training()
        receipt = expand(study, capacity, targets, shock)
        held = period((2, 1), (2, 1))
        for changes in ({"version": "v2"}, {"demand": {"control": 1}}, {"unused": 1},
                        {"demand": {"control": 4096, "stress": 1}}, {"demand": {"control": False, "stress": 1}},
                        {"minimum_service": {"control": 3, "stress": 0}},
                        {"unavailable_routes": ["absent"]}, {"unavailable_routes": ["a", "a"]},
                        {"unavailable_routes": [1]}, {"unavailable_routes": "a"}):
            with self.subTest(changes=changes), self.assertRaises(InputError):
                assess(study, capacity, targets, receipt, {**held, **changes}, shock)

    def test_shared_slot_has_a_service_commitment_even_with_more_profitable_uncommitted_demand(self):
        # The stress case may use only b. For either economic direction,
        # allocating b to control would strand a feasible stress commitment.
        for metric in ("maximize_expected_recipient_amount", "minimize_expected_sender_cost"):
            _, capacity, targets, _ = training()
            study = load_design(sample(metric))
            capacity["allowed_routes"] = {"control": ["a", "b"], "stress": ["a", "b"]}
            targets["minimum_service"] = {"control": 0, "stress": 0}
            receipt = expand(study, capacity, targets)
            observed = assess(study, capacity, targets, receipt, period((2, 1), (0, 1), ["a"]))
            allocation = observed["with_expansion"]["allocation"]
            self.assertEqual("pass", observed["status"])
            self.assertEqual({"b": 1}, allocation["cases"]["stress"]["allocation"])
            self.assertIn("a", allocation["cases"]["stress"]["rejected_routes"])

    def test_fixed_allocations_match_exhaustive_integer_assignments(self):
        study, capacity, targets, shock = training()
        capacity["allowed_routes"]["control"] = ["a", "b"]
        # Force a route-specific investment at training time.
        targets["max_additional"]["b"] = 0
        receipt = expand(study, capacity, targets, shock)
        self.assertEqual({"a": 1, "b": 0}, receipt["added_by_route"])
        for dc, ds in itertools.product(range(3), repeat=2):
            for fc, fs in itertools.product(range(dc + 1), range(ds + 1)):
                for closed in ([], ["a"], ["b"], ["a", "b"]):
                    assessment = assess(study, capacity, targets, receipt, period((dc, ds), (fc, fs), closed), shock)
                    for arm, a in (("baseline", 1), ("with_expansion", 2)):
                        cap_a = 0 if "a" in closed else a
                        cap_b = 0 if "b" in closed else 1
                        expected = max((min(fc, ca + cb) + min(fs, sb), ca + cb + sb, 80 * ca + 90 * (cb + sb))
                                       for ca, cb, sb in itertools.product(range(cap_a + 1), range(cap_b + 1),
                                                                           range(cap_b + 1))
                                       if ca + cb <= dc and sb <= ds and cb + sb <= cap_b)
                        got = assessment[arm]
                        self.assertEqual(expected, (got["target_served"], got["allocation"]["served"],
                                                    int(got["allocation"]["objective_total"])))
