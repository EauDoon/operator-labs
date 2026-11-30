"""Run with an installed wheel: python -I tests/installed_journey.py."""
import importlib.metadata
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import tracecanary
from tracecanary.fixture import bundle
from tracecanary.gui_controller import TraceCanaryController


def check_installed_version():
    """The distribution metadata and the installed console script agree with __version__."""
    assert importlib.metadata.version("tracecanary") == tracecanary.__version__
    script = Path(sys.executable).parent / ("tracecanary.exe" if os.name == "nt" else "tracecanary")
    assert script.is_file(), script
    result = subprocess.run([str(script), "--version"], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.strip() == f"tracecanary {tracecanary.__version__}", result.stdout


def main():
    assert Path(tracecanary.__file__).resolve().is_relative_to(Path(sys.prefix).resolve())
    check_installed_version()
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        fixtures = root / "fixtures"
        fixtures.mkdir()
        files = bundle()
        protected = [item["value"] for item in files["contract.json"]["canaries"]]
        for name, payload in files.items():
            (fixtures / name).write_text(json.dumps(payload), encoding="utf-8")

        def run(*args, expected=0):
            result = subprocess.run([sys.executable, "-I", "-m", "tracecanary", *map(str, args)],
                                    cwd=root, capture_output=True, text=True, timeout=30)
            assert result.returncode == expected, result.stdout + result.stderr
            assert all(value not in result.stdout + result.stderr for value in protected)
            return result.stdout

        summaries = []
        for index, (candidate, status) in enumerate((("safe-export.json", 0), ("leaked-prompt.json", 1), ("invalid-export.json", 2))):
            project = root / f"project-{index}"
            project.mkdir()
            run("project", "create", "--directory", project, "--project-id", f"fictional-{index}",
                "--contract", fixtures / "contract.json", "--baseline", fixtures / "safe-export.json",
                "--candidate", fixtures / candidate)
            summary = root / f"summary-{index}.json"
            run("campaign", "run", project, "--save-summary", summary, expected=status)
            original = summary.read_text(encoding="utf-8")
            assert all(value not in original for value in protected)
            moved = root / f"moved-{index}"
            project.rename(moved)
            run("project", "validate", moved)
            run("project", "open", moved)
            run("campaign", "run", moved, "--save-summary", summary, expected=status)
            assert summary.read_text(encoding="utf-8") == original
            summaries.append(summary)
        comparison = json.loads(run("campaign", "compare", *summaries[:2], "--format", "json"))
        assert comparison["campaign_status_change"] == ["pass", "regression"]
        assert "Gate: REGRESSION" in run("campaign", "compare", *summaries[:2], "--fail-on-regression", expected=1)
        run("campaign", "compare", summaries[0], summaries[0], "--fail-on-regression")
        run("campaign", "compare", summaries[0], summaries[2], "--fail-on-regression", expected=2)
        for summary in summaries[:2]:
            original = summary.read_bytes()
            run("campaign", "compare", *summaries[:2], "--output", summary, expected=2)
            assert summary.read_bytes() == original
        batch = root / "batch"
        batch.mkdir()
        (batch / "safe.json").write_bytes((fixtures / "safe-export.json").read_bytes())
        run("campaign", "run", root / "moved-0", "--input-dir", batch,
            "--save-summary", batch / "summary.json", expected=2)
        assert not (batch / "summary.json").exists()
        human = root / "campaign.txt"
        cli_evidence = root / "cli-evidence.json"
        confirmation = run("campaign", "run", root / "moved-1", "--format", "human", "--output", human,
                           "--save-evidence", cli_evidence, expected=1)
        assert confirmation == f"Value-free evidence saved to {cli_evidence}\n", confirmation
        assert human.read_text(encoding="utf-8").startswith("TraceCanary campaign: REGRESSION")
        assert json.loads(cli_evidence.read_text(encoding="utf-8"))["evidence_version"] == "tracecanary.evidence/v1"
        assert all(value not in cli_evidence.read_text(encoding="utf-8") for value in protected)
        run("campaign", "run", root / "moved-1", "--save-evidence", root / "moved-1" / "evidence.json", expected=2)
        assert not (root / "moved-1" / "evidence.json").exists()
        controller = TraceCanaryController()
        campaign = controller.run_campaign_selections(contract_path=fixtures / "contract.json",
            input_path=fixtures / "leaked-prompt.json", baseline_path=fixtures / "safe-export.json", batch_path=None)
        evidence = root / "evidence.json"
        assert controller.save_campaign_evidence(evidence, campaign).status == "pass"
        assert all(value not in evidence.read_text(encoding="utf-8") for value in protected)
        contract = fixtures / "contract.json"
        original = contract.read_bytes()
        assert controller.save_campaign_evidence(contract, campaign).status == "unresolved"
        assert contract.read_bytes() == original
        edited = root / "moved-0" / "inputs" / "safe-export.json"
        edited.write_text("{}", encoding="utf-8")
        run("project", "validate", root / "moved-0", expected=2)
        manifest = (root / "moved-0" / "tracecanary.project.json").read_bytes()
        run("project", "refresh", root / "moved-0", "--input", "baseline", "--input", "candidate", expected=2)
        assert (root / "moved-0" / "tracecanary.project.json").read_bytes() == manifest
        edited.write_text(json.dumps(files["safe-export.json"], indent=2), encoding="utf-8")
        refreshed = run("project", "refresh", root / "moved-0", "--input", "baseline", "--input", "candidate")
        assert "baseline: inputs/safe-export.json refreshed" in refreshed, refreshed
        run("project", "validate", root / "moved-0")
        check_rehearsal_journey(root, run, protected)
    print("INSTALLED_TRACECANARY_JOURNEY_OK")


def check_rehearsal_journey(root, run, protected):
    """Independently regenerate a rehearsal and carry its value-free review to disk."""
    recipe = root / "starter recipe.json"
    run("rehearsal", "template", "--output", recipe)
    first = root / "first generation"
    second = root / "second generation"
    run("rehearsal", "generate", recipe, "--directory", first)
    moved = root / "copied recipe.json"
    recipe.rename(moved)
    run("rehearsal", "generate", moved, "--directory", second)

    def material(directory):
        return {path.relative_to(directory): path.read_bytes()
                for path in directory.rglob("*") if path.is_file()}

    generated = material(first)
    assert generated and generated == material(second)

    check_fixture_handoff(root, run, moved, first)
    report = json.loads(run("rehearsal", "review", moved, "--format", "json"))
    assert report['status'] == 'pass' and report['matched_expectations'] == 2
    assert [row['observed'] for row in report['candidates']] == ['pass', 'regression']
    originals = moved.read_bytes()
    recipe_data = json.loads(originals)
    fixed = root / 'repaired recipe.json'
    run('rehearsal', 'repair', moved, '--candidate', 'partial-events', '--output', fixed)
    assert moved.read_bytes() == originals
    candidate = json.loads(fixed.read_bytes())
    assert candidate['candidates'][0] == recipe_data['candidates'][0]
    assert candidate['candidates'][1]['retain']['event'] == 3
    assert candidate['candidates'][1]['expect'] == 'pass'
    observed = json.loads(run('rehearsal', 'review', fixed, '--format', 'json'))
    assert observed['passing_candidates'] == 2 and observed['status'] == 'pass'
    preserved = fixed.read_bytes()
    run('rehearsal', 'repair', moved, '--candidate', 'partial-events', '--output', fixed, expected=2)
    assert fixed.read_bytes() == preserved

    # Compare the same arms after reversing their order in a second recipe.
    candidate["candidates"].reverse()
    reordered = root / "reordered repaired recipe.json"
    reordered.write_text(json.dumps(candidate), encoding="utf-8")
    improvement = json.loads(run("rehearsal", "compare", moved, reordered, "--fail-on-loss"))
    assert improvement["retention_gate"] == "pass" and improvement["decreased_field_rates"] == 0
    repaired_arm = next(pair for pair in improvement["matched"] if pair["before"]["ordinal"] == 2)
    assert repaired_arm["after"]["ordinal"] == 1 and repaired_arm["rate_deltas"]["event"] == "1/4"
    regression = json.loads(run("rehearsal", "compare", reordered, moved, "--fail-on-loss", expected=1))
    assert regression["retention_gate"] == "regression" and regression["decreased_field_rates"] == 1
    private_report = root / "change review.md"
    run("rehearsal", "compare", moved, reordered, "--format", "markdown", "--output", private_report)
    handoff_text = private_report.read_text(encoding="utf-8")
    assert "partial-events" not in handoff_text and all(v not in handoff_text for v in protected)
    for index, arm in enumerate(candidate["candidates"]):
        arm["name"] = f"different-{index}"
    disjoint = root / "different candidates.json"
    disjoint.write_text(json.dumps(candidate), encoding="utf-8")
    run("rehearsal", "compare", moved, disjoint, expected=2)
    assert moved.read_bytes() == originals and fixed.read_bytes() == preserved
    recipe_data['candidates'][1]['expect'] = 'pass'
    mismatch = root / 'mismatched expectation.json'
    mismatch.write_text(json.dumps(recipe_data), encoding='utf-8')
    rejected = json.loads(run('rehearsal', 'review', mismatch, '--format', 'json', expected=1))
    assert rejected['status'] == 'regression' and rejected['matched_expectations'] == 1
    handoff = root / "review.md"
    run("rehearsal", "review", moved, "--format", "markdown", "--output", handoff)
    review = handoff.read_text(encoding="utf-8")
    assert review.strip() and all(value not in review for value in protected)
    run("rehearsal", "generate", moved, "--directory", first, expected=2)
    assert material(first) == generated


def check_fixture_handoff(root, run, recipe, generated):
    """A recipient can verify transferred fixture bytes with their separate recipe."""
    handoff = root / "moved synthetic handoff"
    generated.rename(handoff)
    try:
        verified = json.loads(run("rehearsal", "verify", recipe, handoff))
        assert verified["delivery_status"] == "pass"
        negative = next(row for row in verified["artifacts"] if row["role"] == "candidate-0002")
        assert negative["actual_gate"] == negative["reference_gate"] == "regression"
        candidate = handoff / "candidate-0002.json"
        original = candidate.read_bytes()
        candidate.write_bytes((handoff / "candidate-0001.json").read_bytes())
        mismatch = json.loads(run("rehearsal", "verify", recipe, handoff, expected=1))
        assert mismatch["delivery_status"] == "regression"
        changed = next(row for row in mismatch["artifacts"] if row["role"] == "candidate-0002")
        assert changed["bytes_match"] is False and changed["actual_gate"] == "pass"
        assert changed["reference_gate"] == "regression"
        candidate.write_bytes(original)
        assert json.loads(run("rehearsal", "verify", recipe, handoff)) == verified
    finally:
        handoff.rename(generated)


if __name__ == "__main__":
    main()
