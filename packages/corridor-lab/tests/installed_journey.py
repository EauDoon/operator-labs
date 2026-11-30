"""Run with an installed wheel: python -I tests/installed_journey.py."""
import importlib.metadata
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import corridor_lab


def check_installed_version():
    """The distribution metadata and the installed console script agree with __version__."""
    assert importlib.metadata.version("corridor-lab") == corridor_lab.__version__
    script = Path(sys.executable).parent / ("corridorlab.exe" if os.name == "nt" else "corridorlab")
    assert script.is_file(), script
    result = subprocess.run([str(script), "--version"], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.strip() == f"corridorlab {corridor_lab.__version__}", result.stdout


def main():
    assert Path(corridor_lab.__file__).resolve().is_relative_to(Path(sys.prefix).resolve())
    check_installed_version()
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)

        def run(*args, expected=0):
            result = subprocess.run([sys.executable, "-I", "-m", "corridor_lab", *map(str, args)],
                                    cwd=root, capture_output=True, text=True, timeout=30)
            assert result.returncode == expected, result.stdout + result.stderr
            return result.stdout

        project = root / "project"
        project.mkdir()
        scenario = project / "scenario.json"
        run("init", "--output", scenario)
        run("project", "create", "--directory", project, "--project-id", "fictional-installed",
            "--scenario", scenario, "--experiment", "deadlines:transaction-sweep:parameter=deadline_hours;values=1,24")
        run("project", "add-variant", project, "--variant", "fast", "--changes", "transaction.deadline_hours=1")
        run("project", "add-variant", project, "--variant", "busy", "--base", "fast",
            "--changes", "transaction.volume_per_period=100")
        before = run("project", "run-variants", project, "--experiment", "deadlines", "--format", "json")
        moved = root / "moved"
        project.rename(moved)
        run("project", "validate", moved)
        run("project", "open", moved)
        assert run("project", "run-variants", moved, "--experiment", "deadlines", "--format", "json") == before
        scenario = moved / "scenario.json"
        original = scenario.read_bytes()
        evidence = root / "evidence.json"
        run("evaluate", scenario, "--evidence", evidence)
        assert json.loads(evidence.read_text(encoding="utf-8"))["tool"]["version"] == corridor_lab.__version__
        saved_evidence = evidence.read_bytes()
        run("evaluate", scenario, "--output", evidence, "--evidence", evidence, expected=2)
        assert evidence.read_bytes() == saved_evidence
        run("evaluate", scenario, "--output", scenario, expected=2)
        assert scenario.read_bytes() == original
        scenario.write_bytes(original + b"\n")
        run("project", "validate", moved, expected=2)
        assert "refreshed" in run("project", "refresh", moved, "--input", "scenario")
        run("project", "validate", moved)
        check_saved_routes_journey(root, run)
        check_study_journey(root, run)
    print("INSTALLED_CORRIDOR_JOURNEY_OK")


def check_study_journey(root, run):
    """Seal a fictional policy decision, move the packet and replay it after restart."""
    author = root / "study author"
    author.mkdir()
    scenario = author / "scenario.json"
    study = author / "study.json"
    packet = author / "decision.json"
    run("init", "--output", scenario)
    run("study", "init", scenario, "--output", study)
    comparison = json.loads(run("study", "compare", study))
    assert set(comparison['policies']) == {'current', 'proposed'}
    assert set(comparison['policies']['current']['cases']) == {'control', 'stress'}
    policies = ("--current", "current", "--proposed", "proposed")
    switch = json.loads(run("study", "switch", study, *policies, "--limit", "1"))
    assert switch['limit'] == 1 and len(switch['selected_cases']) <= 1
    assert set(switch['assignments']) == {'control', 'stress'}
    run("study", "seal", study, *policies, "--limit", "1", "--output", packet)
    transfer = root / "review copy.json"
    packet.rename(transfer)
    author.rename(root / "archived inputs")
    fresh = run("study", "replay", transfer)
    result = json.loads(fresh)
    assert result['verified'] is True and result['plan'] == switch
    assert fresh == run("study", "replay", transfer)
    forged = root / 'altered decision.json'
    changed = json.loads(transfer.read_bytes())
    changed['plan']['weighted_objective'] = '0.000001'
    forged.write_text(json.dumps(changed), encoding='utf-8')
    run('study', 'replay', forged, expected=2)
    broken = root / "truncated copy.json"
    broken.write_bytes(transfer.read_bytes()[:32])
    run("study", "replay", broken, expected=2)
    assert run("study", "replay", transfer) == fresh

    check_holdout_journey(root, run, transfer, switch)

    check_capacity_journey(root, run, root / "archived inputs" / "study.json")


def check_capacity_journey(root, run, study):
    """Serve a restricted cohort by routing flexible demand to its alternative."""
    request = root / "normal capacity.json"
    run("study", "capacity-template", study, "--output", request)
    capacity = json.loads(request.read_bytes())
    design = json.loads(study.read_bytes())
    first = design["policies"]["current"]["control"]
    second = design["policies"]["proposed"]["control"]
    capacity["demand"] = {"control": 2, "stress": 2}
    capacity["route_capacity"] = {route: 2 if route in (first, second) else 0
                                  for route in capacity["route_capacity"]}
    capacity["allowed_routes"] = {"control": [first, second], "stress": [second]}
    study_bytes = study.read_bytes()
    request.write_text(json.dumps(capacity), encoding="utf-8")
    normal = json.loads(run("study", "allocate", study, "--capacity", request))["baseline"]
    assert (normal["served"], normal["unserved"]) == (4, 0)
    assert normal["cases"]["control"]["allocation"] == {first: 2}
    assert normal["cases"]["stress"]["allocation"] == {second: 2}
    shock = root / "surge.json"
    shock.write_text(json.dumps({"version": "corridor-lab.demand-shock/v1",
                                 "demand": {"control": 4, "stress": 1}}), encoding="utf-8")
    output = root / "capacity result.json"
    run("study", "allocate", study, "--capacity", request, "--shock", shock, "--output", output, expected=1)
    result = json.loads(output.read_bytes())
    assert result["baseline"] == normal
    assert (result["shock"]["demand"], result["shock"]["served"], result["shock"]["unserved"]) == (5, 4, 1)
    assert sum(row["used"] for row in result["shock"]["routes"].values()) == 4
    assert study.read_bytes() == study_bytes
    result_bytes = output.read_bytes()
    run("study", "allocate", study, "--capacity", request, "--output", output, expected=2)
    assert output.read_bytes() == result_bytes


def check_holdout_journey(root, run, packet, frozen_plan):
    """An independently authored scenario can overturn an otherwise valid decision."""
    frozen_bytes = packet.read_bytes()
    design = json.loads(frozen_bytes)["study"]
    design["cases"]["control"]["weight"] = "0.6"
    design["cases"]["stress"]["weight"] = "0.4"
    test = root / "held out study.json"
    test.write_text(json.dumps(design), encoding="utf-8")
    positive = json.loads(run("study", "holdout", packet, "--design", test))
    assert positive["status"] == "pass"
    assert positive["frozen"]["eligible"] and positive["incumbent"]["eligible"]

    changed_route = frozen_plan["assignments"]["control"]
    for route in design["baseline"]["routes"]:
        if route["route_id"] == changed_route:
            route["fx_rate"] = "1.10"
    # These declarations intentionally prefer the incumbent. Holdout must
    # evaluate the previously sealed choices, even when new policies disagree.
    design["policies"]["proposed"] = dict(design["policies"]["current"])
    negative = root / "lower rate.json"
    negative.write_text(json.dumps(design), encoding="utf-8")
    report = json.loads(run("study", "holdout", packet, "--design", negative, expected=1))
    assert report["status"] == "regression" and report["signed_advantage"].startswith("-")
    assert packet.read_bytes() == frozen_bytes


def check_saved_routes_journey(root, run):
    """A project whose routes sit beside the scenario, as in examples/fictional-corridor."""
    layout = root / "layout"
    (layout / "routes").mkdir(parents=True)
    starter = root / "starter.json"
    run("init", "--output", starter)
    document = json.loads(starter.read_text(encoding="utf-8"))
    for item in document.pop("routes"):
        (layout / "routes" / f"{item['route_id']}.json").write_text(json.dumps(item), encoding="utf-8")
    scenario = layout / "scenario.json"
    scenario.write_text(json.dumps(document), encoding="utf-8")
    run("project", "create", "--directory", layout, "--project-id", "fictional-layout", "--scenario", scenario,
        "--routes", layout / "routes", "--experiment", "target:deadline-target:probability=0.5")
    evidence = root / "layout-evidence.json"
    report = json.loads(run("project", "run", layout, "--format", "json", "--evidence", evidence))
    assert report["status"] == "pass", report
    recorded = json.loads(evidence.read_text(encoding="utf-8"))
    assert recorded["inputs"]["routes"] == "routes", recorded["inputs"]
    assert [item["label"] for item in recorded["inputs"]["project_inputs"]] == ["routes", "scenario"]
    run("project", "compare-variants", layout, "--format", "json")
    run("project", "run", layout, "--evidence", layout / "inside.json", expected=2)
    assert not (layout / "inside.json").exists()


if __name__ == "__main__":
    main()
