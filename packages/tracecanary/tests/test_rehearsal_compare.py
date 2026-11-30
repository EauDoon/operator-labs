"""Cross-design identity, exact population rates, policy separation and safe handoff."""

import copy
import json
import os
import tempfile
import unittest
from pathlib import Path

from support import run_cli, write_json
from tracecanary.fixture import bundle
from tracecanary.rehearsal import template


class CompareRehearsalsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.before = self.root / "private-first-design.json"
        self.after = self.root / "private-next-design.json"
        self.first = template()
        self.first["candidates"][0]["name"] = "candidate-0002"
        self.first["candidates"][1]["name"] = "private-second-arm"
        write_json(self.before, self.first)
        self.next = copy.deepcopy(self.first)
        self.next["candidates"].reverse()
        write_json(self.after, self.next)

    def compare(self, *options):
        return run_cli("rehearsal", "compare", self.before, self.after, *options)

    def test_order_independent_identity_and_private_receipts(self):
        ret, out, err = self.compare("--fail-on-loss")
        self.assertEqual((ret, err), (0, ""))
        packet = json.loads(out)
        self.assertEqual(packet["decreased_field_rates"], 0)
        self.assertEqual(packet["retention_gate"], "pass")
        self.assertEqual([(p["before"]["ordinal"], p["after"]["ordinal"]) for p in packet["matched"]],
                         [(1, 2), (2, 1)])
        for p in packet["matched"]:
            self.assertEqual(set(p["rate_deltas"].values()), {"0"})
        self.assertEqual(packet["added"], [])
        self.assertEqual(packet["removed"], [])
        for text in (out, self.compare("--format", "markdown")[1]):
            for private in (self.before.name, self.after.name, "candidate-0002", "private-second-arm",
                            "service.name", "fictional-agent-service",
                            *[c["value"] for c in bundle()["contract.json"]["canaries"]]):
                self.assertNotIn(private, text)
        # Consistent private renaming in both documents cannot alter the output bytes.
        self.first["candidates"][0]["name"] = self.next["candidates"][1]["name"] = "other-id"
        write_json(self.before, self.first)
        write_json(self.after, self.next)
        self.assertEqual(self.compare()[1], out)

    def test_exact_rate_deltas_keep_both_denominators(self):
        self.next["population"] = 3
        self.next["candidates"][0]["retain"]["event"] = 1
        write_json(self.after, self.next)
        self.assertEqual(self.compare()[0], 0)
        ret, text, _ = self.compare("--fail-on-loss")
        self.assertEqual(ret, 1)
        packet = json.loads(text)
        self.assertEqual(packet["decreased_field_rates"], 1)
        arm = packet["matched"][1]
        self.assertEqual(arm["before"]["coverage"]["event"], {"present": 2, "entities": 4})
        self.assertEqual(arm["after"]["coverage"]["event"], {"present": 1, "entities": 3})
        self.assertEqual(arm["rate_deltas"]["event"], "-1/6")
        self.assertIn("-1/6", self.compare("--format", "markdown")[1])
        self.next["candidates"][0]["retain"]["event"] = 2
        write_json(self.after, self.next)
        result = self.compare("--fail-on-loss")
        self.assertEqual(result[0], 0)
        self.assertEqual(json.loads(result[1])["matched"][1]["rate_deltas"]["event"], "1/6")

    def test_study_verdict_can_change_without_a_retention_loss(self):
        self.next["minimum_ratio"] = "0.50"
        self.next["minimum_passing"] = 2
        write_json(self.after, self.next)
        ret, text, _ = self.compare("--fail-on-loss")
        self.assertEqual(ret, 0)
        packet = json.loads(text)
        self.assertFalse(packet["same_ratio_threshold"])
        self.assertFalse(packet["same_passing_floor"])
        self.assertEqual(packet["before"]["study_status"], "pass")
        self.assertEqual(packet["after"]["study_status"], "regression")
        zero_delta = packet["matched"][1]
        self.assertEqual(zero_delta["rate_deltas"]["event"], "0")
        self.assertEqual(zero_delta["before"]["observed"], "regression")
        self.assertEqual(zero_delta["after"]["observed"], "pass")
        self.assertIn("different candidate verdict thresholds", self.compare("--format", "markdown")[1])
        self.next["minimum_ratio"] = "0.750000"
        self.next["candidates"][0]["expect"] = "pass"
        write_json(self.after, self.next)
        packet = json.loads(self.compare("--fail-on-loss")[1])
        self.assertTrue(packet["same_ratio_threshold"])
        self.assertEqual(packet["after"]["study_status"], "regression")
        self.assertEqual(packet["retention_gate"], "pass")

    def test_roster_gate_and_no_overlap(self):
        self.next["candidates"].append({"name": "new-arm", "expect": "pass", "retain": {}})
        write_json(self.after, self.next)
        ret, text, _ = self.compare("--fail-on-loss")
        self.assertEqual(ret, 0)
        self.assertEqual(json.loads(text)["added"][0]["ordinal"], 3)
        self.next["candidates"].pop(0)
        write_json(self.after, self.next)
        ret, text, _ = self.compare("--fail-on-loss")
        self.assertEqual(ret, 1)
        packet = json.loads(text)
        self.assertEqual(packet["removed"][0]["ordinal"], 2)
        self.assertEqual(packet["added"][0]["ordinal"], 2)
        self.assertEqual(len(packet["matched"]), 1)
        self.next["candidates"].pop(0)
        write_json(self.after, self.next)
        for opts in ((), ("--fail-on-loss",)):
            ret, text, _ = self.compare(*opts)
            self.assertEqual(ret, 2)
            packet = json.loads(text)
            self.assertEqual(packet["unresolved_reason"], "no_shared_candidates")
            self.assertEqual(packet["matched"], [])

    def test_report_protects_both_inputs_and_survives_rejected_rerun(self):
        originals = [p.read_bytes() for p in (self.before, self.after)]
        for path in (self.before, self.after):
            alias = self.root / (path.name + ".link")
            os.link(path, alias)
            for dest in (path, alias):
                self.assertEqual(self.compare("--output", dest)[0], 2)
        self.assertEqual(originals, [p.read_bytes() for p in (self.before, self.after)])
        target = self.root / "packet.json"
        self.assertEqual(self.compare("--output", target), (0, "", ""))
        saved = target.read_bytes()
        self.assertEqual(saved.decode(), self.compare()[1])
        self.after.write_text("invalid")
        self.assertEqual(self.compare("--output", target)[0], 2)
        self.assertEqual(target.read_bytes(), saved)

    def test_cyclic_output_rejected_without_disclosing_path_or_traceback(self):
        link = self.root / "private-report-destination"
        try:
            link.symlink_to(link.name)
        except (OSError, NotImplementedError):
            self.skipTest("file symlinks unavailable")
        for command in (("review", self.before), ("compare", self.before, self.after)):
            for target in (link, self.root / "absent" / ".." / link.name):
                ret, stdout, stderr = run_cli("rehearsal", *command, "--output", target)
                self.assertEqual((ret, stdout), (2, ""))
                self.assertNotIn(link.name, stderr)
                self.assertNotIn("Traceback", stderr)
                self.assertTrue(link.is_symlink())
