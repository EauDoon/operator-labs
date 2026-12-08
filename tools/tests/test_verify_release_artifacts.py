"""Replay the recipient CLI against synthetic copies of the two workflow outputs."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

COMMAND = Path(__file__).resolve().parents[1] / "verify_release_artifacts.py"


class ArtifactReceiptTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.portable, self.dist = self.root / "windows", self.root / "python"
        self.portable.mkdir()
        self.dist.mkdir()

    def make_files(self, package):
        launcher, dist_name = {"corridor-lab": ("CorridorLab", "corridor_lab"),
                               "tracecanary": ("TraceCanary", "tracecanary")}[package]
        archive = self.portable / f"{launcher}-2.9.0-windows-x64.zip"
        wheel = self.dist / f"{dist_name}-2.9.0-py3-none-any.whl"
        sdist = self.dist / f"{dist_name}-2.9.0.tar.gz"
        archive.write_bytes(b"synthetic portable bytes")
        wheel.write_bytes(b"wheel fixture" * 90000)
        sdist.write_bytes(b"source fixture")
        sums = {path: hashlib.sha256(path.read_bytes()).hexdigest() for path in (archive, wheel, sdist)}
        archive.with_suffix(".zip.sha256").write_text(sums[archive], encoding="ascii")
        (self.dist / "SHA256SUMS").write_bytes("".join(
            f"{sums[path]}  {path.name}\r\n" for path in (sdist, wheel)
        ).encode("ascii"))
        return [{"name": path.name, "bytes": path.stat().st_size, "sha256": digest} for path, digest in sums.items()]

    def call(self, package="corridor-lab", version="2.9.0", *extra):
        return subprocess.run([sys.executable, "-B", COMMAND, package, version, "--portable", self.portable,
                               "--dist", self.dist, *extra], capture_output=True, text=True)

    def assert_refused(self, result, message):
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertIn(message, result.stderr)

    def test_both_workflows_and_moved_delivery(self):
        for package in ("corridor-lab", "tracecanary"):
            with self.subTest(package=package):
                records = self.make_files(package)
                result = self.call(package)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(json.loads(result.stdout), {"format": "operator-labs-artifacts/v1",
                                 "package": package, "version": "2.9.0", "artifacts": records})
                receipt = self.root / "receipt.json"
                receipt.write_text(result.stdout, encoding="utf-8")
                self.portable = self.portable.rename(self.root / (package + "-received"))
                replay = self.call(package, "2.9.0", "--expect", receipt)
                self.assertEqual((replay.returncode, replay.stdout), (0, result.stdout), replay.stderr)

    def test_changed_bytes_and_regenerated_sidecar(self):
        records = self.make_files("corridor-lab")
        receipt = self.root / "independent.json"
        receipt.write_text(self.call().stdout, encoding="utf-8")
        wheel = self.dist / records[1]["name"]
        wheel.write_bytes(b"changed wheel")
        self.assert_refused(self.call(), wheel.name)
        sums = self.dist / "SHA256SUMS"
        sums.write_text(sums.read_text().replace(records[1]["sha256"], hashlib.sha256(wheel.read_bytes()).hexdigest()),
                        encoding="ascii")
        self.assertEqual(self.call().returncode, 0)
        self.assert_refused(self.call("corridor-lab", "2.9.0", "--expect", receipt), "saved receipt")

    def test_missing_file_version_and_ambiguous_sums(self):
        records = self.make_files("tracecanary")
        self.assert_refused(self.call("tracecanary", "2.9.1"), "2.9.1")
        sums = self.dist / "SHA256SUMS"
        text = sums.read_text()
        sums.write_text(text + text, encoding="ascii")
        self.assert_refused(self.call("tracecanary"), "exactly once")
        sums.write_text(text.splitlines()[0] + "\n", encoding="ascii")
        self.assert_refused(self.call("tracecanary"), "missing")
        sums.write_text(text, encoding="ascii")
        (self.dist / records[2]["name"]).unlink()
        self.assert_refused(self.call("tracecanary"), records[2]["name"])

    def test_compare_builds_attributes_only_the_replaced_payload(self):
        records = self.make_files("corridor-lab")
        previous = self.root / "previous.json"
        previous.write_text(self.call().stdout, encoding="utf-8")
        before = previous.read_bytes()
        same = self.call("corridor-lab", "2.9.0", "--compare", previous)
        self.assertEqual(same.returncode, 0, same.stderr)
        self.assertEqual([r["status"] for r in json.loads(same.stdout)["artifacts"]], ["unchanged"] * 3)

        wheel = self.dist / records[1]["name"]
        wheel.write_bytes(b"X" * records[1]["bytes"])
        self.assert_refused(self.call("corridor-lab", "2.9.0", "--compare", previous), wheel.name)
        changed_hash = hashlib.sha256(wheel.read_bytes()).hexdigest()
        sums = self.dist / "SHA256SUMS"
        sums.write_text(sums.read_text().replace(records[1]["sha256"], changed_hash), encoding="ascii")
        self.assert_refused(self.call("corridor-lab", "2.9.0", "--expect", previous), "saved receipt")
        comparison = self.call("corridor-lab", "2.9.0", "--compare", previous)
        self.assertEqual(comparison.returncode, 0, comparison.stderr)
        report = json.loads(comparison.stdout)
        self.assertEqual((report["format"], report["package"], report["version"]),
                         ("operator-labs-artifact-comparison/v1", "corridor-lab", "2.9.0"))
        for i, row in enumerate(report["artifacts"]):
            measured = {"bytes": records[i]["bytes"], "sha256": records[i]["sha256"]}
            self.assertEqual(row, {"name": records[i]["name"], "status": "changed" if i == 1 else "unchanged",
                                   "previous": measured, "current": {**measured, "sha256": changed_hash} if i == 1 else measured})
        self.assertEqual(previous.read_bytes(), before)

    def test_compare_requires_a_complete_matching_receipt(self):
        self.make_files("tracecanary")
        original = json.loads(self.call("tracecanary").stdout)
        previous = self.root / "previous.json"
        for field, replacement in (("package", "corridor-lab"), ("version", "2.8.0"), ("format", "unknown"),
                                   ("artifacts", original["artifacts"][:2]),
                                   ("artifacts", [original["artifacts"][0]] * 3),
                                   ("artifacts", [dict(row, bytes=True) for row in original["artifacts"]]),
                                   ("artifacts", [dict(row, sha256="invalid") for row in original["artifacts"]])):
            with self.subTest(field=field, replacement=replacement):
                previous.write_text(json.dumps({**original, field: replacement}), encoding="utf-8")
                self.assert_refused(self.call("tracecanary", "2.9.0", "--compare", previous), "receipt")
        previous.write_text(json.dumps({**original, "artifacts": original["artifacts"][::-1]}), encoding="utf-8")
        self.assertEqual(self.call("tracecanary", "2.9.0", "--compare", previous).returncode, 0)
        duplicate = self.call("tracecanary", "2.9.0", "--compare", self.root / "missing.json", "--compare", previous)
        self.assertEqual((duplicate.returncode, duplicate.stdout), (2, ""))
        self.assertIn("one saved receipt", duplicate.stderr)
