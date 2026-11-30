"""Physical, bounded handoff acceptance using a separately retained synthetic design."""

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from support import run_cli, snapshot
from tracecanary import rehearsal_verify
from tracecanary.fixture import bundle


class VerifyRehearsalTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.reference = self.root / "private-design.json"
        self.tree = self.root / "received"
        original = self.root / "sent"
        self.assertEqual(run_cli("rehearsal", "template", "--output", self.reference)[0], 0)
        self.assertEqual(run_cli("rehearsal", "generate", self.reference, "--directory", original)[0], 0)
        original.rename(self.tree)

    def verify(self, expected, *extra):
        code, out, err = run_cli("rehearsal", "verify", self.reference, self.tree, *extra)
        self.assertEqual((code, err), (expected, ""))
        for forbidden in (self.reference.name, self.tree.name, "partial-events", "fictional-agent-service",
                          "private-test-value", "private-extra-name",
                          *[c["value"] for c in bundle()["contract.json"]["canaries"]]):
            self.assertNotIn(forbidden, out)
        return json.loads(out)

    def test_delivery_gate_distinct_from_candidate_and_study_outcomes(self):
        report = self.verify(0)
        self.assertEqual(report["delivery_status"], "pass")
        self.assertTrue(all(r["bytes_match"] for r in report["artifacts"]))
        self.assertEqual([(r["reference_gate"], r["actual_gate"]) for r in report["artifacts"][-2:]],
                         [("pass", "pass"), ("regression", "regression")])
        modified = json.loads(self.reference.read_bytes())
        modified["minimum_passing"] = 2
        self.reference.write_text(json.dumps(modified))
        self.tree = self.root / "new"
        self.assertEqual(run_cli("rehearsal", "generate", self.reference, "--directory", self.tree)[0], 0)
        report = self.verify(0)
        self.assertEqual(report["reference_study_status"], "regression")

    def test_swapped_disk_files_and_same_verdict_content_drift(self):
        left, right = [self.tree / f"candidate-{i:04}.json" for i in (1, 2)]
        a, b = left.read_bytes(), right.read_bytes()
        left.write_bytes(b)
        right.write_bytes(a)
        rows = self.verify(1)["artifacts"][-2:]
        self.assertEqual([r["actual_gate"] for r in rows], ["regression", "pass"])
        self.assertEqual(rows[0]["matches_reference_roles"], ["candidate-0002"])
        self.assertIn("candidate-0001", rows[1]["matches_reference_roles"])
        left.write_bytes(a + b" ")
        right.write_bytes(b)
        self.assertEqual(self.verify(1)["artifacts"][-2], {
            "role": "candidate-0001", "bytes_match": False, "status": "changed",
            "reference_gate": "pass", "actual_gate": "pass"})

    def test_missing_extra_weakened_contract_and_recovery(self):
        (self.tree / "candidate-0001.json").unlink()
        contract = self.tree / "contract.json"
        raw = json.loads(contract.read_bytes())
        raw["required_retained_fields"] = []
        contract.write_text(json.dumps(raw))
        (self.tree / "private-extra-name").write_text("private-test-value")
        report = self.verify(1)
        self.assertEqual(report["unexpected_entries"], 1)
        rows = {r["role"]: r for r in report["artifacts"]}
        self.assertEqual(rows["contract"]["status"], "changed")
        self.assertEqual(rows["candidate-0001"]["status"], "missing")
        self.assertEqual(rows["candidate-0002"]["actual_gate"], "regression")
        original = snapshot(self.tree)
        rebuilt = self.root / "rebuilt"
        self.assertEqual(run_cli("rehearsal", "generate", self.reference, "--directory", rebuilt)[0], 0)
        self.assertEqual(snapshot(self.tree), original)
        self.tree = rebuilt
        self.verify(0)

    def test_invalid_oversized_devices_and_untrusted_outputs(self):
        trace = self.tree / "candidate-0002.json"
        trace.write_text('{"private-test-value": true}')
        report = self.verify(2)
        self.assertFalse(report["artifacts"][-1]["bytes_match"])
        self.assertEqual(report["artifacts"][-1]["status"], "unresolved")
        trace.write_bytes(b"x" * (rehearsal_verify.MAX_BYTES + 1))
        self.assertEqual(self.verify(2)["artifacts"][-1]["status"], "unreadable")
        trace.unlink()
        if hasattr(os, "mkfifo"):
            os.mkfifo(trace)
            self.assertEqual(self.verify(2)["artifacts"][-1]["status"], "unreadable")
            trace.unlink()
        trace.mkdir()
        self.assertEqual(self.verify(2)["artifacts"][-1]["status"], "unreadable")

    def test_reference_and_output_independence(self):
        for path in [self.reference, self.tree / "packet", self.tree / "contract.json"]:
            self.assertEqual(run_cli("rehearsal", "verify", self.reference, self.tree, "--output", path)[0], 2)
        for role in ["recipe", "baseline"]:
            alias = self.root / role
            os.link(self.tree / (role + ".json"), alias)
            self.assertEqual(run_cli("rehearsal", "verify", self.reference, self.tree, "--output", alias)[0], 2)
            if role == "recipe":
                self.assertEqual(run_cli("rehearsal", "verify", alias, self.tree)[0], 2)
            alias.unlink()
        self.assertEqual(run_cli("rehearsal", "verify", self.tree / "recipe.json", self.tree)[0], 2)
        out = self.root / "evidence.json"
        self.assertEqual(run_cli("rehearsal", "verify", self.reference, self.tree, "--output", out), (0, "", ""))
        self.assertEqual(json.loads(out.read_bytes()), self.verify(0))
        self.reference.write_text("invalid")
        packet = out.read_bytes()
        self.assertEqual(run_cli("rehearsal", "verify", self.reference, self.tree, "--output", out)[0], 2)
        self.assertEqual(out.read_bytes(), packet)

    def test_file_links_directory_links_and_entry_bounds(self):
        real = self.root / "elsewhere"
        target = self.tree / "baseline.json"
        target.rename(real)
        try:
            target.symlink_to(real)
        except (OSError, NotImplementedError):
            self.skipTest("file symlinks unavailable")
        self.assertEqual(self.verify(2)["artifacts"][2]["status"], "unreadable")
        # A symlink inside the handoff cannot redirect explicit report writes.
        self.assertEqual(run_cli("rehearsal", "verify", self.reference, self.tree, "--output", target)[0], 2)
        self.assertTrue(target.is_symlink())
        link_dir = self.root / "linked"
        link_dir.symlink_to(self.tree, target_is_directory=True)
        self.assertEqual(run_cli("rehearsal", "verify", self.reference, link_dir)[0], 2)
        for i in range(rehearsal_verify.MAX_ENTRIES):
            (self.tree / str(i)).touch()
        code, out, err = run_cli("rehearsal", "verify", self.reference, self.tree)
        self.assertEqual((code, out), (2, ""))
        self.assertIn("entry limit", err)

    def test_mutation_during_verification_prevents_acceptance(self):
        original = rehearsal_verify._artifact
        def replace_before_read(*args):
            if args[4] == "candidate-0001":
                path = self.tree / "candidate-0001.json"
                other = self.root / "substitution"
                shutil.copyfile(path, other)
                os.replace(other, path)
            return original(*args)
        with patch.object(rehearsal_verify, "_artifact", side_effect=replace_before_read):
            code, out, err = run_cli("rehearsal", "verify", self.reference, self.tree)
        self.assertEqual((code, out), (2, ""))
        self.assertIn("changed during verification", err)

    def test_reference_replacement_before_read_and_after_replay(self):
        original_read = rehearsal_verify._read
        original_review = rehearsal_verify.review

        def replace_reference():
            changed = self.root / "replacement"
            shutil.copyfile(self.reference, changed)
            os.replace(changed, self.reference)

        def swap_before_read(*args, **kwargs):
            replace_reference()
            return original_read(*args, **kwargs)

        def swap_after_review(*args):
            packet = original_review(*args)
            replace_reference()
            return packet

        for name, fn in (("_read", swap_before_read), ("review", swap_after_review)):
            with patch.object(rehearsal_verify, name, side_effect=fn):
                code, out, _ = run_cli("rehearsal", "verify", self.reference, self.tree)
            self.assertEqual((code, out), (2, ""))

    def test_largest_design_fits_published_limits(self):
        recipe = json.loads(self.reference.read_bytes())
        recipe["population"] = 32
        recipe["candidates"] = [
            {"name": "design-" + str(i).zfill(33), "expect": "pass",
             "retain": {"resource": 32, "span": 32, "event": 32}}
            for i in range(16)
        ]
        self.reference.write_text(json.dumps(recipe))
        self.tree = self.root / "maximum"
        self.assertEqual(run_cli("rehearsal", "generate", self.reference, "--directory", self.tree)[0], 0)
        files = list(self.tree.iterdir())
        self.assertEqual(len(files), 19)
        self.assertLess(max(p.stat().st_size for p in files), rehearsal_verify.MAX_BYTES)
        self.assertEqual(len(self.verify(0)["artifacts"]), 19)

    def test_descriptor_and_path_snapshots_may_use_different_ctime_and_mode_bits(self):
        fstat = os.fstat

        def snapshot(fd, *, id_delta=0, time_delta=0):
            info = fstat(fd)
            return SimpleNamespace(
                st_dev=info.st_dev, st_ino=info.st_ino + id_delta, st_nlink=info.st_nlink,
                st_mode=info.st_mode ^ 0o111, st_size=info.st_size,
                st_mtime_ns=info.st_mtime_ns, st_ctime_ns=info.st_ctime_ns + 100 + time_delta,
                st_file_attributes=getattr(info, "st_file_attributes", 0),
            )

        with patch.object(rehearsal_verify.os, "fstat", side_effect=snapshot):
            self.verify(0)
        with patch.object(rehearsal_verify.os, "fstat", side_effect=lambda fd: snapshot(fd, id_delta=1)):
            self.assertEqual(run_cli("rehearsal", "verify", self.reference, self.tree)[0], 2)
        changes = iter((0, 1))
        with patch.object(rehearsal_verify.os, "fstat", side_effect=lambda fd: snapshot(fd, time_delta=next(changes))):
            self.assertEqual(run_cli("rehearsal", "verify", self.reference, self.tree)[0], 2)
