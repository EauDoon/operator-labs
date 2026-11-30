import contextlib
import io
import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from helpers import route
from test_study import baseline, sample
from corridor_lab.canonical import InputError, canonical_dumps, parse_json_text
from corridor_lab.cli import main
from corridor_lab.gui_controller import BUILTIN_DEMO_SCENARIO
from corridor_lab.study import load_design, starter
from corridor_lab.study_decisions import replay, seal
from corridor_lab.study_holdout import assess


def packet(metric="maximize_expected_recipient_amount"):
    return seal(load_design(sample(metric)), "current", "proposed", 1)


class HoldoutTests(unittest.TestCase):
    def test_frozen_assignments_reused_on_new_mapped_cases(self):
        decision = packet()
        test = starter(baseline())
        test["cases"] = {"day": {"weight": "0.25", "transfers": []}, "night": {"weight": "0.75", "transfers": []}}
        test["policies"] = {"locally-best": {"day": "b", "night": "b"}}
        mapping = {"day": "control", "night": "stress"}
        report = assess(decision, load_design(test), mapping)
        self.assertEqual("pass", report["status"])
        self.assertEqual("87.5", report["frozen"]["weighted_objective"])
        self.assertEqual("80", report["incumbent"]["weighted_objective"])
        self.assertEqual("7.5", report["signed_advantage"])
        self.assertEqual("a", report["frozen"]["cases"]["day"]["route"])
        self.assertEqual("b", report["frozen"]["cases"]["night"]["route"])
        self.assertEqual(mapping, report["mapping"])
        self.assertEqual(decision["study_sha256"], report["training_study_sha256"])

    def test_underperformance_and_minimize_direction(self):
        for metric in ("maximize_expected_recipient_amount", "minimize_expected_sender_cost"):
            design = starter(baseline(metric))
            row = design["baseline"]["routes"][1]
            row["outcomes"][0]["probability"] = "0.76"
            row["outcomes"][1]["probability"] = "0.24"
            report = assess(packet(metric), load_design(design))
            self.assertTrue(report["frozen"]["eligible"])
            self.assertEqual("regression", report["status"])
            self.assertEqual("-2", report["signed_advantage"])
            self.assertEqual(["below_eligible_incumbent"], report["reasons"])

    def test_frozen_choice_must_meet_guardrails(self):
        design = starter(baseline())
        row = design["baseline"]["routes"][1]
        row["fx_rate"] = "9"
        row["outcomes"][0]["probability"] = "0.60"
        row["outcomes"][1]["probability"] = "0.40"
        report = assess(packet(), load_design(design))
        self.assertEqual(["frozen_guardrail_failure"], report["reasons"])
        self.assertEqual(["stress"], report["frozen"]["failed_cases"])
        self.assertEqual("230", report["signed_advantage"])

    def test_incompatible_inputs(self):
        for update in (
            lambda design: design["baseline"]["transaction"].update(send_currency="OTHER"),
            lambda design: design["baseline"]["objective"].update(metric="minimize_expected_sender_cost"),
            lambda design: design["baseline"]["objective"]["guardrails"].update(minimum_probability_by_deadline="0.70"),
        ):
            design = starter(baseline())
            update(design)
            with self.assertRaises(InputError):
                assess(packet(), load_design(design))
        without_route = starter(baseline())
        without_route["baseline"]["routes"] = [route("c")]
        without_route["policies"] = {"all": {"control": "c", "stress": "c"}}
        with self.assertRaises(InputError):
            assess(packet(), load_design(without_route))
        for mapping in ([], {"control": "control"}, {"control": "control", "stress": "new"},
                        {"control": "control", "stress": []}, {"control": "control", "stress": "stress", "overflow": "stress"}):
            with self.subTest(mapping=mapping), self.assertRaises(InputError):
                assess(packet(), load_design(sample()), mapping)
        forged = packet()
        forged["plan"]["assignments"]["control"] = "b"
        with self.assertRaises(InputError):
            assess(forged, load_design(sample()))

    def test_archived_python_200_packet_recovers_its_exact_digest(self):
        source = deepcopy(BUILTIN_DEMO_SCENARIO)
        source["transaction"]["send_amount"] = 1000
        modern = seal(load_design(starter(source)), "current", "proposed", 1)
        self.assertTrue(replay(parse_json_text(canonical_dumps(modern)))["verified"])
        archived = deepcopy(modern)
        archived["study"]["baseline"]["transaction"]["send_amount"] = 1000
        # Both values below were produced by the published 2.0.0 source wheel.
        archived["study_sha256"] = "35f2ec4f74d9540c9a80b337dd13b96f1806e30be41d1d689c1d7e536a2ad732"
        self.assertEqual("cc12b3bbab105e37efd49d0b56898aa9e7871fd00bf1ca46e3f23ca37e21427a",
                         archived["comparison_sha256"])
        decoded = parse_json_text(canonical_dumps(archived))
        self.assertEqual(archived["study_sha256"], replay(decoded)["study_sha256"])
        self.assertEqual("pass", assess(decoded, load_design(starter(source)))["status"])
        decoded["study"]["baseline"]["description"] = "different"
        with self.assertRaises(InputError):
            replay(decoded)

    def test_cli_persists_regression_and_refuses_collisions_and_null_mapping(self):
        decision = packet()
        raw = sample()
        raw["cases"]["stress"]["transfers"] = [{"route": "b", "from": "success", "to": "failure", "mass": "0.3"}]
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            decision_file, design, report = (root / n for n in ("decision", "design", "report"))
            decision_file.write_text(json.dumps(decision), encoding="utf-8")
            design.write_text(json.dumps(raw), encoding="utf-8")
            args = ["study", "holdout", str(decision_file), "--design", str(design)]
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(1, main([*args, "--output", str(report)]))
                before = report.read_bytes()
                self.assertEqual("regression", json.loads(before)["status"])
                self.assertEqual(2, main([*args, "--output", str(report)]))
                self.assertEqual(before, report.read_bytes())
                mapping = root / "map"
                mapping.write_text("null", encoding="utf-8")
                self.assertEqual(2, main([*args, "--mapping", str(mapping)]))
