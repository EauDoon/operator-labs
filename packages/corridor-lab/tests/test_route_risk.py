"""Independent small-tree answers, including conditional and tail boundaries."""
import contextlib
import io
import json
import tempfile
import unittest
from decimal import localcontext
from pathlib import Path

from helpers import route, scenario
from corridor_lab.cli import main
from corridor_lab.route_risk import risk_report
from corridor_lab.scenario import parse_scenario


class RiskTests(unittest.TestCase):
    def setUp(self):
        self.raw = scenario([route()])
        self.s = parse_scenario(self.raw)

    def row(self, view, p=None):
        return risk_report(self.s, view, p)["rows"][0]

    def test_quantiles_and_partial_tail_mass(self):
        for view, expected in (("delivery-latency", "2"), ("failure-latency", "1"), ("recovery-lag", "4")):
            self.assertEqual(self.row(view, "0.5")["conditional_quantile_hours"], expected)
        self.assertEqual(self.row("loss-tail", "0.25")["worst_tail_mean"], "40")
        self.assertEqual(self.row("delay-tail", "0.25")["worst_tail_mean"], "4.4")
        self.assertEqual(self.row("loss-tail", "1")["worst_tail_mean"], "10")

    def test_spread_deadline_and_cash(self):
        self.assertEqual(self.row("resolution-spread")["variance_hours_squared"], "1.44")
        self.assertEqual(self.row("resolution-spread")["standard_deviation_hours"], "1.2")
        self.assertEqual(self.row("deadline-states")["recovery_pending"], "0.2")
        self.assertEqual(self.row("overrun")["mean_overrun_if_late_hours"], "2")
        self.assertEqual(self.row("recovery-cash")["received_after_deadline_send"], "10")
        self.assertEqual(self.row("loss-attribution")["loss_share"], "1")
        self.raw["transaction"]["deadline_hours"] = "5"
        self.s = parse_scenario(self.raw)
        self.assertEqual(self.row("deadline-states")["failure_resolved"], "0.2")
        self.assertEqual(self.row("recovery-cash")["received_by_deadline_send"], "10")
        self.assertIsNone(self.row("overrun")["mean_overrun_if_late_hours"])

    def test_pending_excludes_completed_delivery_but_keeps_recognized_failure(self):
        def view(time):
            return risk_report(self.s, "unresolved-outlook", at_hours=time)["rows"][0]
        row = view("1")
        self.assertEqual(row["conditional_mean_remaining_hours"], "1.6")
        self.assertEqual(row["conditional_recovery_pending"], "0.2")
        self.assertEqual(row["conditional_delivery_by_deadline"], "0.8")
        self.assertEqual(view("2")["unresolved_probability"], "0.2")
        self.assertEqual(view("2")["conditional_recovery_pending"], "1")
        self.assertEqual(view("2")["conditional_delivery_by_deadline"], "0")
        self.assertEqual(view("5")["unresolved_probability"], "0")
        self.assertIsNone(view("5")["conditional_mean_remaining_hours"])

    def test_cash_target_uses_recovery_completion_time_and_combines_tied_outcomes(self):
        states = self.raw["routes"][0]["outcomes"]
        states[1]["probability"] = "0.1"
        states.append(dict(states[1], outcome_id="second"))
        data = parse_scenario(self.raw)
        for amount, hours in (("0", "0"), ("10", "5"), ("10.01", None)):
            row = risk_report(data, "recovery-target", amount=amount)["rows"][0]
            self.assertEqual(row["maximum_expected_recovery_send"], "10")
            self.assertEqual(row["earliest_hours"], hours)
            self.assertEqual(row["status"], "reached" if hours else "unreachable")

    def test_absent_state_and_context(self):
        o = self.raw["routes"][0]["outcomes"][:1]
        o[0]["probability"] = "1"
        self.raw["routes"][0]["outcomes"] = o
        self.s = parse_scenario(self.raw)
        with localcontext() as ctx:
            ctx.prec = 2
            self.assertIsNone(self.row("failure-latency", "1")["conditional_quantile_hours"])
            self.assertIsNone(self.row("loss-attribution")["loss_share"])

    def test_entry_and_invalid_evidence_does_not_publish_report(self):
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            source, report = Path(d, "in.json"), Path(d, "out.csv")
            source.write_text(json.dumps(self.raw), encoding="utf-8")
            args = ["loss-tail", str(source), "--probability", "0.25", "--output", str(report)]
            self.assertNotEqual(main([*args, "--evidence", ""]), 0)
            self.assertFalse(report.exists())
            self.assertEqual(main(args), 0)
            self.assertIn("worst_tail_mean", report.read_text(encoding="utf-8"))
