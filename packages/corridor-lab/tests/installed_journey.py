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

    check_expansion_journey(root, run, study, request, first, second)
    check_shared_purchase(root, run, study, request, first, second)
    check_budget_journey(root, run, study, request, first, second)
    check_procurement_journey(root, run, study, request, first, second)


def check_procurement_journey(root, run, study, template, first, second):
    """Replay the same staged order with funds available before or after placement."""
    directory = root / "stage ledger"
    directory.mkdir()
    (directory / "study.json").write_bytes(study.read_bytes())
    capacity = json.loads(template.read_bytes())
    routes = list(capacity["route_capacity"])
    zero = dict.fromkeys(routes, 0)
    capacity["route_capacity"] = zero
    capacity["allowed_routes"] = {"control": [first], "stress": [second]}
    bounds = {r: int(r in (first, second)) for r in routes}
    terms = {"version": "corridor-lab.slot-purchase/v1", "max_additional": bounds,
             "cost_per_slot": {r: 2 if r == second else 1 for r in routes}}
    names = ("order", "maintenance", "service")
    for index, name in enumerate(names):
        promise = {"control": 0, "stress": int(index == 2)}
        period = {"version": "corridor-lab.expansion-holdout/v1", "demand": promise,
                  "minimum_service": promise, "unavailable_routes": [second] if index == 1 else []}
        (directory / (name + ".json")).write_text(json.dumps(period), encoding="utf-8")
    for name, value in (("capacity", capacity), ("terms", terms)):
        (directory / (name + ".json")).write_text(json.dumps(value), encoding="utf-8")
    schedule = {"version": "corridor-lab.procurement-schedule/v1",
                "lead_periods": {r: int(r == second) for r in routes},
                "stages": [{"period": name, "funds": 3 if i == 0 else 0, "order": bounds if i == 0 else zero}
                           for i, name in enumerate(names)]}
    (directory / "funded.json").write_text(json.dumps(schedule), encoding="utf-8")
    schedule["stages"][0]["funds"] = 1
    schedule["stages"][2]["funds"] = 2
    (directory / "late funds.json").write_text(json.dumps(schedule), encoding="utf-8")

    def replay(base, schedule_file, expected):
        args = []
        for name in reversed(names):
            args.extend(("--period", name, base / (name + ".json")))
        return json.loads(run("study", "procurement", base / "study.json", "--capacity", base / "capacity.json",
                              "--purchase", base / "terms.json", "--schedule", base / schedule_file, *args,
                              expected=expected))

    inputs = {p.name: p.read_bytes() for p in directory.iterdir()}
    funded = replay(directory, "funded.json", 0)
    assert (funded["status"], funded["total_spent"], funded["ending_cash"]) == ("clear", 3, 0)
    assert [stage["period"] for stage in funded["stages"]] == list(names)
    order, maintenance, service = funded["stages"]
    assert order["order_status"] == "accepted" and order["installed_by_route"][first] == 1
    assert order["installed_by_route"][second] == 0 and maintenance["arrivals_by_route"][second] == 1
    assert maintenance["installed_by_route"][second] == 1
    assert service["service"]["target_served"] == 1

    moved = root / "restored stage ledger"
    directory.rename(moved)
    assert replay(moved, "funded.json", 0) == funded
    late = replay(moved, "late funds.json", 1)
    assert late["status"] == "exception" and late["stages"][0]["order_status"] == "rejected"
    assert (late["total_spent"], late["ending_cash"]) == (0, 3)
    assert late["installed_by_route"] == zero and late["stages"][-1]["service"]["target_served"] == 0
    assert all((moved / name).read_bytes() == raw for name, raw in inputs.items())
    check_reschedule_journey(moved, names, run, replay)


def check_reschedule_journey(directory, names, run, replay):
    """Hand a repaired native schedule to a reviewer and run the original audit."""
    schedule = json.loads((directory / "funded.json").read_bytes())
    first, _, last = schedule["stages"]
    first["order"], last["order"] = last["order"], first["order"]
    (directory / "late order.json").write_text(json.dumps(schedule), encoding="utf-8")
    windows = {"version": "corridor-lab.order-windows/v1",
               "windows": {names[-1]: {"earliest": names[0], "latest": names[-1]}}}
    (directory / "windows.json").write_text(json.dumps(windows), encoding="utf-8")
    submitted = {p.name: p.read_bytes() for p in directory.iterdir()}

    def repair(base, window, *extra, expected=0):
        periods = [arg for name in reversed(names) for arg in ("--period", name, base / (name + ".json"))]
        return run("study", "reschedule", base / "study.json", "--capacity", base / "capacity.json",
                   "--purchase", base / "terms.json", "--schedule", base / "late order.json",
                   "--windows", base / window, *periods, *extra, expected=expected)

    assert replay(directory, "late order.json", 1)["missed_periods"] == [names[-1]]
    result = json.loads(repair(directory, "windows.json"))
    assert (result["status"], result["changed_batches"], result["stage_distance"]) == ("repaired", 1, 1)
    assert result["moves"] == [{"from_period": names[-1], "to_period": names[1]}]
    path = directory / "repaired.json"
    repair(directory, "windows.json", "--write-schedule", path)
    exported = path.read_bytes()
    assert json.loads(exported) == result["proposed_schedule"]
    repair(directory, "windows.json", "--write-schedule", path, expected=2)
    assert path.read_bytes() == exported
    handoff = directory.rename(directory.parent / "timing repair handoff")
    witnessed = replay(handoff, "repaired.json", 0)
    assert (witnessed["status"], witnessed["total_spent"], witnessed["missed_periods"]) == ("clear", 3, [])
    assert json.loads(repair(handoff, "windows.json")) == result

    (handoff / "pinned.json").write_text(json.dumps({**windows, "windows": {}}), encoding="utf-8")
    absent = handoff / "unauthorized.json"
    blocked = json.loads(repair(handoff, "pinned.json", "--write-schedule", absent, expected=1))
    assert blocked["status"] == "infeasible" and blocked["proposed_schedule"] is None
    assert not absent.exists()
    assert all((handoff / name).read_bytes() == saved for name, saved in submitted.items())
    check_receiving_journey(handoff, names, run)


def check_receiving_journey(directory, names, run):
    """Reconcile actual deliveries against the repaired native schedule after a handoff."""
    repaired = json.loads((directory / "repaired.json").read_bytes())
    order = repaired["stages"][1]
    assert order["period"] == names[1]
    instant, delayed = sorted((r for r, qty in order["order"].items() if qty),
                              key=lambda r: repaired["lead_periods"][r])
    same_day = {"id": "ticket-A", "order_period": names[1], "received_period": names[1],
                "route": instant, "quantity": 1}
    on_time = {**same_day, "id": "ticket-B", "received_period": names[2], "route": delayed}
    def save(base, name, through, receipts):
        doc = {"version": "corridor-lab.receipts/v1", "through_period": through, "receipts": receipts}
        (base / name).write_text(json.dumps(doc), encoding="utf-8")
    def receive(base, journal, *extra, expected=0):
        periods = [arg for name in reversed(names) for arg in ("--period", name, base / (name + ".json"))]
        return run("study", "receive", base / "study.json", "--capacity", base / "capacity.json",
                   "--purchase", base / "terms.json", "--schedule", base / "repaired.json",
                   "--receipts", base / journal, *periods, *extra, expected=expected)

    save(directory, "close.json", names[1], [same_day])
    receive(directory, "close.json", "--output", directory / "checkpoint.json")
    base = directory.rename(directory.parent / "receiving handoff")
    checkpoint = base / "checkpoint.json"
    preserved = checkpoint.read_bytes()
    prior = json.loads(preserved)
    assert len(prior["stages"]) == 2 and prior["open_orders"][0]["due"] is False
    save(base, "all.json", names[2], [on_time, same_day])
    resumed = json.loads(receive(base, "all.json", "--previous", checkpoint))
    assert resumed == json.loads(receive(base, "all.json"))
    assert resumed["status"] == "clear" and not resumed["open_orders"]
    assert resumed["stages"][-1]["observed_service"]["target_served"] == 1

    save(base, "missing.json", names[2], [same_day])
    miss = json.loads(receive(base, "missing.json", "--previous", checkpoint, expected=1))
    assert miss["stages"][-1]["planned_service"]["target_served"] == 1
    assert miss["stages"][-1]["observed_service"]["target_served"] == 0
    assert miss["open_orders"][0]["outstanding"] == 1 and miss["open_orders"][0]["due"]
    early = {**on_time, "received_period": names[1]}
    save(base, "backfill.json", names[2], [same_day, early])
    assert json.loads(receive(base, "backfill.json"))["status"] == "clear"
    bad = base / "invalid continuation.json"
    receive(base, "backfill.json", "--previous", checkpoint, "--output", bad, expected=2)
    assert not bad.exists() and checkpoint.read_bytes() == preserved
    receive(base, "close.json", "--previous", checkpoint, "--output", checkpoint, expected=2)
    assert checkpoint.read_bytes() == preserved
    check_inspection_journey(base, names, run, receive, save, same_day, early)


def check_inspection_journey(base, names, run, receive, save, instant, early):
    """Carry a held ticket through a closed stage and release it before service."""
    save(base, "physical-mid.json", names[1], [instant, early])
    receive(base, "physical-mid.json", "--output", base / "physical-mid.report")
    receive(base, "backfill.json", "--previous", base / "physical-mid.report", "--output", base / "physical-end.report")
    hold = {"id": "hold-b", "period": names[1], "receipt_id": early["id"], "action": "hold", "quantity": 1}
    release = {**hold, "id": "release-b", "period": names[2], "action": "release"}

    def inspect(folder, physical_file, through, actions, *extra, expected=0):
        journal = {"version": "corridor-lab.inspections/v1", "through_period": through, "actions": actions}
        (folder / "inspection.json").write_text(json.dumps(journal), encoding="utf-8")
        periods = [arg for name in reversed(names) for arg in ("--period", name, folder / (name + ".json"))]
        return run("study", "inspect", folder / "study.json", "--capacity", folder / "capacity.json",
                   "--purchase", folder / "terms.json", "--schedule", folder / "repaired.json", *periods,
                   "--receiving", folder / physical_file, "--inspections", folder / "inspection.json",
                   *extra, expected=expected)

    inspect(base, "physical-mid.report", names[1], [hold], "--output", base / "settled.json")
    moved = base.rename(base.parent / "restored inspection")
    settled = moved / "settled.json"
    saved = {p: p.read_bytes() for p in (settled, moved / "physical-mid.report", moved / "physical-end.report")}
    withheld = json.loads(inspect(moved, "physical-end.report", names[2], [hold], "--previous", settled, expected=1))
    assert withheld["held_by_receipt"] == {early["id"]: 1} and withheld["reduced_commitment_periods"] == [names[2]]
    result = json.loads(inspect(moved, "physical-end.report", names[2], [release, hold], "--previous", settled))
    assert result == json.loads(inspect(moved, "physical-end.report", names[2], [hold, release]))
    assert result["stages"][-1]["usable_service"]["target_served"] == 1 and result["held_by_receipt"] == {}
    bad = moved / "bad-inspection.json"
    inspect(moved, "physical-end.report", names[2], [], "--previous", settled, "--output", bad, expected=2)
    inspect(moved, "physical-end.report", names[2], [hold, {**release, "receipt_id": instant["id"]}],
            "--output", bad, expected=2)
    assert not bad.exists() and all(p.read_bytes() == v for p, v in saved.items())

    # Compare two prospective release policies from the earlier, settled observation.
    actual = {"version": "corridor-lab.inspections/v1", "through_period": names[1], "actions": [hold]}
    rules = {"version": "corridor-lab.clearance-rules/v1", "stage_limits": {names[2]: 1},
             "tickets": {early["id"]: {"earliest": names[2], "maximum": 1}}}
    left = {"version": "corridor-lab.clearance-plan/v1", "releases": {names[2]: {early["id"]: 1}}}
    right = {**left, "releases": {}}
    for file, doc in (("actual", actual), ("rules", rules), ("left", left), ("right", right)):
        (moved / file).write_text(json.dumps(doc), encoding="utf-8")

    def compare(folder, *extra, expected=0):
        periods = [arg for n in names for arg in ("--period", n, folder / (n + ".json"))]
        return run("study", "clearance", folder / "study.json", "--capacity", folder / "capacity.json",
                   "--purchase", folder / "terms.json", "--schedule", folder / "repaired.json", *periods,
                   "--receiving", folder / "physical-mid.report", "--inspections", folder / "actual",
                   "--checkpoint", folder / "settled.json", "--rules", folder / "rules",
                   "--left", folder / "left", "--right", folder / "right", *extra, expected=expected)

    compare(moved, "--output", moved / "decision")
    peer = moved.rename(moved.parent / "peer decision")
    decision = json.loads((peer / "decision").read_bytes())
    assert decision == json.loads(compare(peer))
    assert decision["relation"] == "left_dominates"
    assert [decision[a]["total_commitments_served"] for a in ("no_release", "left", "right")] == [0, 1, 0]
    rules["stage_limits"][names[2]] = 0
    (peer / "rules").write_text(json.dumps(rules), encoding="utf-8")
    compare(peer, "--output", peer / "invalid", expected=2)
    assert not (peer / "invalid").exists()
    assert (peer / "settled.json").read_bytes() == saved[settled]


def check_budget_journey(root, run, study, template, first, second):
    """Compare service to each promised group under a single spending limit."""
    inputs = root / "budget inputs"
    inputs.mkdir()
    (inputs / "study.json").write_bytes(study.read_bytes())
    capacity = json.loads(template.read_bytes())
    routes = capacity["route_capacity"]
    capacity["route_capacity"] = {route: 2 if route == first else 0 for route in routes}
    capacity["allowed_routes"] = {"control": [first], "stress": [second]}
    purchase = {"version": "corridor-lab.slot-purchase/v1",
                "cost_per_slot": {route: 2 if route == second else 1 for route in routes},
                "max_additional": {route: 2 if route in (first, second) else 0 for route in routes}}
    floors = {"control": 4, "stress": 2}
    period = {"version": "corridor-lab.expansion-holdout/v1", "demand": floors,
              "minimum_service": floors, "unavailable_routes": []}
    for name, data in (("capacity", capacity), ("terms", purchase), ("period", period)):
        (inputs / (name + ".json")).write_text(json.dumps(data), encoding="utf-8")

    def review(directory, budget, expected):
        return json.loads(run("study", "budget", directory / "study.json", "--capacity", directory / "capacity.json",
                              "--purchase", directory / "terms.json", "--period", "shift", directory / "period.json",
                              "--budget", str(budget), expected=expected))

    source = {p.name: p.read_bytes() for p in inputs.iterdir()}
    short = review(inputs, 2, 1)
    assert (short["status"], short["total_requested"]) == ("shortfall", 6)
    for label, expected_count, covered, added in (
        ("maximin", 3, (1, 2), second), ("max_volume", 4, (0, 1), first),
    ):
        arm = short[label]
        assert (arm["total_served"], arm["total_cost"]) == (expected_count, 2)
        assert (arm["worst_coverage"]["numerator"], arm["worst_coverage"]["denominator"]) == covered
        assert arm["added_by_route"][added] == (1 if label == "maximin" else 2)
        native = arm["periods"]["shift"]["allocation"]["cases"]
        assert (native["control"]["served"], native["stress"]["served"]) == (
            (2, 1) if label == "maximin" else (4, 0)
        )

    relocated = root / "reviewer budget copy"
    inputs.rename(relocated)
    assert review(relocated, 2, 1) == short
    full = review(relocated, 6, 0)
    assert full["status"] == "met"
    for label in ("maximin", "max_volume"):
        assert (full[label]["total_served"], full[label]["total_cost"]) == (6, 6)
    assert all((relocated / path).read_bytes() == raw for path, raw in source.items())


def check_shared_purchase(root, run, study, template, first, second):
    """Buy one reusable allocation, then replay it in two independent closures."""
    inputs = root / "shared purchase"
    inputs.mkdir()
    (inputs / "study.json").write_bytes(study.read_bytes())

    def write(name, value):
        (inputs / name).write_text(json.dumps(value), encoding="utf-8")

    capacity = json.loads(template.read_bytes())
    routes = capacity["route_capacity"]
    capacity["route_capacity"] = dict.fromkeys(routes, 0)
    capacity["allowed_routes"] = {"control": [first, second], "stress": [second]}
    write("capacity.json", capacity)
    prices = {route: 4 if route == second else 2 for route in routes}
    bounds = {route: int(route in (first, second)) for route in routes}
    purchase = {"version": "corridor-lab.slot-purchase/v1", "cost_per_slot": prices, "max_additional": bounds}
    write("purchase.json", purchase)
    for name, closed in (("morning", first), ("evening", second)):
        write(name + ".json", {"version": "corridor-lab.expansion-holdout/v1",
              "demand": {"control": 1, "stress": 0}, "minimum_service": {"control": 1, "stress": 0},
              "unavailable_routes": [closed]})

    def provision(directory, names, purchase_name="purchase.json", expected=0):
        args = []
        for name in names:
            args.extend(("--period", name, directory / (name + ".json")))
        return json.loads(run("study", "provision", directory / "study.json", "--capacity",
                              directory / "capacity.json", "--purchase", directory / purchase_name,
                              *args, expected=expected))

    originals = {path.name: path.read_bytes() for path in inputs.iterdir()}
    for name, price in (("morning", 4), ("evening", 2)):
        solo = provision(inputs, [name])
        assert (solo["total_cost"], solo["total_added"]) == (price, 1)
    joint = provision(inputs, ["morning", "evening"])
    assert (joint["status"], joint["total_cost"], joint["total_added"]) == ("feasible", 6, 2)
    assert joint["added_by_route"] == bounds
    for period in joint["periods"].values():
        assert period["baseline"]["target_served"] == 0 and period["with_purchase"]["target_served"] == 1
    moved = root / "transferred purchase"
    inputs.rename(moved)
    assert provision(moved, ["evening", "morning"]) == joint

    purchase["max_additional"] = dict(bounds, **{second: 0})
    (moved / "restricted purchase.json").write_text(json.dumps(purchase), encoding="utf-8")
    blocked = provision(moved, ["morning", "evening"], "restricted purchase.json", expected=1)
    assert blocked["status"] == "infeasible" and blocked["total_cost"] is None
    assert blocked["blocked_periods"] == ["morning"]
    assert blocked["periods"]["morning"]["at_bounds"]["target_shortfalls"]["control"] == 1
    assert all((moved / name).read_bytes() == data for name, data in originals.items())


def check_expansion_journey(root, run, study, request, flexible_route, restricted_route):
    """An idle slot on the flexible route cannot meet the restricted case's floor."""
    packet = root / "expansion inputs"
    packet.mkdir()
    (packet / "study.json").write_bytes(study.read_bytes())
    (packet / "capacity.json").write_bytes(request.read_bytes())
    routes = json.loads(request.read_bytes())["route_capacity"]
    targets = {"version": "corridor-lab.service-targets/v1", "minimum_service": {"control": 1, "stress": 4},
               "max_additional": {route: 2 if route in (flexible_route, restricted_route) else 0
                                  for route in routes}}
    (packet / "targets.json").write_text(json.dumps(targets), encoding="utf-8")
    shock = {"version": "corridor-lab.demand-shock/v1", "demand": {"control": 1, "stress": 4}}
    (packet / "shock.json").write_text(json.dumps(shock), encoding="utf-8")

    def expand(directory, *action, expected=0):
        return run("study", "expand", directory / "study.json", "--capacity", directory / "capacity.json",
                   "--shock", directory / "shock.json", "--targets", directory / "targets.json",
                   *action, expected=expected)

    expand(packet, "--output", packet / "feasible.json")
    receipt = json.loads((packet / "feasible.json").read_bytes())
    assert receipt["status"] == "feasible" and receipt["minimum_additional_slots"] == 2
    assert receipt["added_by_route"] == {route: 2 if route == restricted_route else 0 for route in routes}
    assert {case: row["served"] for case, row in receipt["with_expansion"]["cases"].items()} == shock["demand"]

    moved = root / "independent review"
    packet.rename(moved)
    assert json.loads(expand(moved, "--verify", moved / "feasible.json"))["verified"] is True
    check_fixed_expansion(moved, run, flexible_route, restricted_route)
    # Extra slots still exist on the flexible route, but one extra on the
    # restricted route cannot serve all four members of the restricted case.
    targets["max_additional"][restricted_route] = 1
    (moved / "targets.json").write_text(json.dumps(targets), encoding="utf-8")
    expand(moved, "--verify", moved / "feasible.json", expected=2)
    expand(moved, "--output", moved / "infeasible.json", expected=1)
    short = json.loads((moved / "infeasible.json").read_bytes())
    assert short["status"] == "infeasible" and short["minimum_additional_slots"] is None
    assert short["max_target_service"] == 4 and short["target_total"] == 5
    assert short["with_expansion"] is None
    assert json.loads(expand(moved, "--verify", moved / "infeasible.json"))["verified"] is True


def check_fixed_expansion(root, run, flexible_route, restricted_route):
    """A held-out closure removes purchased slots without permitting a new purchase."""
    def stress(holdout, expected):
        path = root / "held-out period.json"
        path.write_text(json.dumps(holdout), encoding="utf-8")
        return json.loads(run("study", "stress-expansion", root / "study.json",
                              "--capacity", root / "capacity.json", "--targets", root / "targets.json",
                              "--shock", root / "shock.json", "--receipt", root / "feasible.json",
                              "--holdout", path, expected=expected))

    originals = {name: (root / name).read_bytes() for name in
                 ("study.json", "capacity.json", "targets.json", "shock.json", "feasible.json")}
    fixed = json.loads(originals["feasible.json"])["added_by_route"]
    period = {"version": "corridor-lab.expansion-holdout/v1",
              "demand": {"control": 1, "stress": 4},
              "minimum_service": {"control": 1, "stress": 4}, "unavailable_routes": []}
    open_routes = stress(period, 0)
    assert open_routes["added_by_route"] == fixed
    assert open_routes["with_expansion"]["target_served"] == 5
    assert open_routes["baseline"]["target_served"] == 3

    period["demand"] = {"control": 4, "stress": 0}
    period["minimum_service"] = dict(period["demand"])
    period["unavailable_routes"] = [restricted_route]
    closed = stress(period, 1)
    assert closed["status"] == "shortfall" and closed["added_by_route"] == fixed
    held = closed["with_expansion"]
    assert (held["target_served"], held["target_total"]) == (2, 4)
    routes = held["allocation"]["routes"]
    assert routes[restricted_route]["capacity"] == 0 and routes[flexible_route]["capacity"] == 2
    assert held["target_shortfalls"]["control"] == 2

    # A new purchase on the surviving route would work. That purchase is a different decision.
    capacity = json.loads(originals["capacity.json"])
    capacity["demand"] = period["demand"]
    capacity["route_capacity"][restricted_route] = 0
    for case in capacity["allowed_routes"]:
        capacity["allowed_routes"][case] = [r for r in capacity["allowed_routes"][case] if r != restricted_route]
    targets = json.loads(originals["targets.json"])
    targets["minimum_service"] = period["minimum_service"]
    targets["max_additional"][restricted_route] = 0
    alternate = root / "different purchase.json"
    bounds = root / "different targets.json"
    alternate.write_text(json.dumps(capacity), encoding="utf-8")
    bounds.write_text(json.dumps(targets), encoding="utf-8")
    replanned = json.loads(run("study", "expand", root / "study.json", "--capacity", alternate, "--targets", bounds))
    assert replanned["minimum_additional_slots"] == 2 and replanned["added_by_route"][flexible_route] == 2
    assert all((root / name).read_bytes() == saved for name, saved in originals.items())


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
