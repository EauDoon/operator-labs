"""Synthetic recipe replay, decision semantics, output privacy and recovery."""

import hashlib
import json
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from support import run_cli, snapshot, write_json
from tracecanary import rehearsal
from tracecanary.fixture import bundle


class RehearsalTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.recipe = self.root / "case.json"
        self.assertEqual(run_cli("rehearsal", "template", "--output", self.recipe), (0, "", ""))
        self.data = json.loads(self.recipe.read_bytes())

    def review(self, *args):
        return run_cli("rehearsal", "review", self.recipe, *args)

    def test_replay_matches_checker_and_exact_published_bytes(self):
        work = self.root / "one"
        self.assertEqual(run_cli("rehearsal", "generate", self.recipe, "--directory", work)[0], 0)
        code, text, stderr = self.review()
        self.assertEqual((code, stderr), (0, ""))
        packet = json.loads(text)
        for key in ("recipe", "contract", "baseline"):
            blob = (work / (key + ".json")).read_bytes()
            self.assertEqual(hashlib.sha256(blob).hexdigest(), packet[key + "_sha256"])
        self.assertEqual(packet["matched_expectations"], 2)
        self.assertEqual(packet["passing_candidates"], 1)
        for row, code in zip(packet["candidates"], [0, 1], strict=True):
            fixture = work / (row["id"] + ".json")
            self.assertEqual(row["fixture_sha256"], hashlib.sha256(fixture.read_bytes()).hexdigest())
            result, output, _ = run_cli("coverage-gate", "--input", fixture, "--contract", work / "contract.json",
                                        "--minimum-ratio", "0.75", "--format", "json")
            self.assertEqual(result, code)
            gate = json.loads(output)
            self.assertEqual(row["observed"], gate["status"])
            self.assertEqual(row["fields"], gate["coverage_gate"]["fields"])
            self.assertEqual(row["finding_codes"], sorted({v["code"] for v in gate["violations"]}))
        self.assertEqual(self.review(), self.review("--format", "json"))
        for output in (text, self.review("--format", "markdown")[1]):
            for forbidden in ["partial-events", "fictional-agent-service", "telemetry.event.class",
                              str(work), *[c["value"] for c in bundle()["contract.json"]["canaries"]]]:
                self.assertNotIn(forbidden, output)

    def test_expectation_floor_and_exact_ratio_boundaries(self):
        self.data["candidates"][1]["retain"] = {"span": 3, "resource": 4, "event": 3}
        write_json(self.recipe, self.data)
        code, contents, _ = self.review()
        packet = json.loads(contents)
        self.assertEqual((code, packet["passing_candidates"], packet["matched_expectations"]), (1, 2, 1))
        self.data["candidates"][1]["expect"] = "pass"
        write_json(self.recipe, self.data)
        self.assertEqual(self.review()[0], 0)
        self.data["minimum_ratio"] = "0.750001"
        self.data["candidates"][1]["expect"] = "regression"
        self.data["minimum_passing"] = 2
        write_json(self.recipe, self.data)
        code, contents, _ = self.review()
        packet = json.loads(contents)
        self.assertEqual((code, packet["passing_candidates"], packet["matched_expectations"]), (1, 1, 2))
        self.data["minimum_ratio"] = "0"
        self.data["candidates"][1]["retain"]["resource"] = 0
        write_json(self.recipe, self.data)
        row = json.loads(self.review()[1])["candidates"][1]
        self.assertIn("TC004", row["finding_codes"])
        self.assertEqual(row["observed"], "regression")

    def test_rejects_external_inputs_unknowns_duplicates_and_budgets(self):
        for replacement in (
            {"endpoint": "https://example.invalid"},
            {"version": 12}, {"population": True}, {"population": 33}, {"minimum_passing": 0},
            {"minimum_passing": False}, {"minimum_passing": 3}, {"minimum_ratio": "0.0000001"},
            {"candidates": []}, {"candidates": self.data["candidates"] * 9},
            {"candidates": [self.data["candidates"][0]] * 2},
            {"candidates": [{"name": "../one", "retain": {}, "expect": "pass"}]},
            {"candidates": [{"name": "one", "retain": {"filename": 1}, "expect": "pass"}]},
            {"candidates": [{"name": "one", "retain": {"span": 5}, "expect": "pass"}]},
            {"candidates": [{"name": "one", "retain": {"span": True}, "expect": "pass"}]},
            {"candidates": [{"name": "one", "retain": {}, "expect": []}]},
        ):
            with self.subTest(replacement=replacement):
                write_json(self.recipe, {**self.data, **replacement})
                self.assertEqual(self.review()[0], 2)
        for raw in ('{"version":1,"version":2}', '[' * 12 + ']' * 12, " " * 16385):
            self.recipe.write_text(raw)
            self.assertEqual(self.review()[0], 2)

    def test_rollback_retry_and_concurrent_generation(self):
        dest = self.root / "tree"
        with patch.object(rehearsal.os, "rename", side_effect=OSError("injected")):
            self.assertEqual(run_cli("rehearsal", "generate", self.recipe, "--directory", dest)[0], 2)
        self.assertEqual(list(self.root.iterdir()), [self.recipe])
        def publish():
            try:
                rehearsal.generate(self.data, dest)
            except (OSError, ValueError):
                return False
            return True
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = [pool.submit(publish) for _ in range(2)]
            self.assertEqual(sorted(job.result() for job in jobs), [False, True])
        before = snapshot(dest)
        self.assertEqual(run_cli("rehearsal", "generate", self.recipe, "--directory", dest)[0], 2)
        self.assertEqual(before, snapshot(dest))
        other = self.root / "replay"
        self.assertEqual(run_cli("rehearsal", "generate", dest / "recipe.json", "--directory", other)[0], 0)
        self.assertEqual(before, snapshot(other))

    def test_external_empty_directory_created_during_generation_survives(self):
        target = self.root / "unexpected"
        make_fixtures = rehearsal._fixtures
        def concurrent_mkdir(recipe):
            target.mkdir()
            return make_fixtures(recipe)
        with patch.object(rehearsal, "_fixtures", side_effect=concurrent_mkdir):
            self.assertEqual(run_cli("rehearsal", "generate", self.recipe, "--directory", target)[0], 2)
        self.assertEqual(list(target.iterdir()), [])

    def test_protects_recipe_paths_and_explicit_output(self):
        original = self.recipe.read_bytes()
        hardlink = self.root / "alias"
        os.link(self.recipe, hardlink)
        for alias in (self.recipe, hardlink):
            self.assertEqual(self.review("--output", alias)[0], 2)
            self.assertEqual(self.recipe.read_bytes(), original)
        self.assertEqual(run_cli("rehearsal", "template", "--output", self.recipe)[0], 2)
        dest = self.root / "review.md"
        self.assertEqual(self.review("--format", "markdown", "--output", dest), (0, "", ""))
        text = dest.read_text()
        self.assertIn("event 2/4", text)
        self.assertIn("TC011", text)
        write_json(self.recipe, {"wrong": True})
        self.assertEqual(self.review("--format", "markdown", "--output", dest)[0], 2)
        self.assertEqual(dest.read_text(), text)

    def test_repair_minimal_additions_verified_by_existing_gate(self):
        self.data["minimum_ratio"] = "0.500001"
        self.data["candidates"][1]["retain"] = {"resource": 0, "span": 4, "event": 2}
        write_json(self.recipe, self.data)
        original = self.recipe.read_bytes()
        dest = self.root / "repaired.json"
        code, text, err = run_cli("rehearsal", "repair", self.recipe, "--candidate", "partial-events", "--output", dest)
        self.assertEqual((code, err), (0, ""))
        receipt = json.loads(text)
        self.assertEqual(receipt["changes"], [
            {"scope": "resource", "before": 0, "after": 3, "added": 3},
            {"scope": "event", "before": 2, "after": 3, "added": 1},
        ])
        self.assertEqual((receipt["previous_observed"], receipt["proposed_observed"]), ("regression", "pass"))
        self.assertNotIn("partial-events", text)
        self.assertEqual(self.recipe.read_bytes(), original)
        fixed = json.loads(dest.read_bytes())
        self.assertEqual(fixed["candidates"][0], self.data["candidates"][0])
        self.assertEqual(fixed["candidates"][1], {
            "name": "partial-events", "retain": {"resource": 3, "span": 4, "event": 3}, "expect": "pass"})
        self.assertEqual({k: v for k, v in fixed.items() if k != "candidates"},
                         {k: v for k, v in self.data.items() if k != "candidates"})
        replay = self.root / "after"
        self.assertEqual(run_cli("rehearsal", "generate", dest, "--directory", replay)[0], 0)
        self.assertEqual(run_cli("coverage-gate", "--contract", replay / "contract.json",
                                 "--input", replay / "candidate-0002.json", "--minimum-ratio", "0.500001")[0], 0)
        for change in receipt["changes"]:
            reduced = json.loads(dest.read_bytes())
            reduced["candidates"][1]["retain"][change["scope"]] -= 1
            write_json(self.root / "reduced.json", reduced)
            self.assertEqual(run_cli("rehearsal", "review", self.root / "reduced.json")[0], 1)

    def test_repair_zero_ratio_and_unrelated_regression(self):
        self.data["minimum_ratio"] = "0"
        self.data["candidates"][0]["expect"] = "regression"
        self.data["candidates"][1]["retain"] = {"event": 0}
        write_json(self.recipe, self.data)
        dest = self.root / "proposal"
        code, text, _ = run_cli("rehearsal", "repair", self.recipe, "--candidate", "partial-events", "--output", dest)
        self.assertEqual(code, 1)
        receipt = json.loads(text)
        self.assertEqual(receipt["changes"], [{"scope": "event", "before": 0, "after": 1, "added": 1}])
        self.assertEqual((receipt["proposed_observed"], receipt["study_status"]), ("pass", "regression"))
        self.assertEqual(run_cli("rehearsal", "review", dest)[0], 1)
        duplicate = self.root / "again"
        code, text, _ = run_cli("rehearsal", "repair", dest, "--candidate", "partial-events", "--output", duplicate)
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(text)["changes"], [])
        self.assertEqual(dest.read_bytes(), duplicate.read_bytes())

    def test_repair_rejects_unknown_candidate_and_output_collisions(self):
        dest = self.root / "proposal"
        self.assertEqual(run_cli("rehearsal", "repair", self.recipe, "--candidate", "missing", "--output", dest)[0], 2)
        self.assertFalse(dest.exists())
        original = self.recipe.read_bytes()
        alias = self.root / "hardlink"
        os.link(self.recipe, alias)
        dest.write_bytes(b"existing proposal")
        for output in (self.recipe, alias, dest):
            result = run_cli("rehearsal", "repair", self.recipe, "--candidate", "control", "--output", output)
            self.assertEqual(result[:2], (2, ""))
        self.assertEqual(dest.read_bytes(), b"existing proposal")
        self.assertEqual(self.recipe.read_bytes(), original)
