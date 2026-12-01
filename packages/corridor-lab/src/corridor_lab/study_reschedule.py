"""Find the smallest authorized retiming of intact synthetic order batches."""

from heapq import heappop, heappush

from .canonical import InputError, require_identifier, require_object
from .study_capacity import _fields
from .study_decisions import _digest
from .study_procurement import read_schedule, replay_stages
from .study_provision import MAX_PORTFOLIOS, MAX_SEARCH_WORK, PURCHASE, prepare_purchase


WINDOWS = "corridor-lab.order-windows/v1"
MAX_SEARCH_NODES = 65_536


def _windows(raw, stages):
    item = _fields(raw, {"version", "windows"}, "order windows")
    if item["version"] != WINDOWS:
        raise InputError("unsupported order windows version")
    declared = require_object(item["windows"], "windows")
    indices = {s["period"]: i for i, s in enumerate(stages)}
    ranges = {}
    for name, raw_window in declared.items():
        if name not in indices or not any(stages[indices[name]]["order"].values()):
            raise InputError("an order window must refer to an original positive batch")
        window = _fields(raw_window, {"earliest", "latest"}, "order window")
        first = require_identifier(window["earliest"], "earliest period")
        last = require_identifier(window["latest"], "latest period")
        if first not in indices or last not in indices or not indices[first] <= indices[name] <= indices[last]:
            raise InputError("order window must contain the original stage between two named periods")
        ranges[indices[name]] = (indices[first], indices[last])
    return ranges


def _placements(stages, ranges):
    sources = sorted(i for i, (lo, hi) in ranges.items() if lo != hi)
    pinned = sum(1 << i for i, s in enumerate(stages) if i not in sources and any(s["order"].values()))
    # Every prefix's move count and distance are lower bounds for its descendants.
    # Its destination tuple also sorts before any extension. Thus popping a full
    # tuple yields a complete placement in the declared preference order.
    queue = [(0, 0, (), pinned)]
    nodes = 1
    while queue:
        moved, distance, destinations, occupied = heappop(queue)
        if len(destinations) == len(sources):
            if moved:
                yield dict(zip(sources, destinations)), moved, distance
            continue
        source = sources[len(destinations)]
        lo, hi = ranges[source]
        for dest in range(lo, hi + 1):
            if occupied & (1 << dest):
                continue
            nodes += 1
            if nodes > MAX_SEARCH_NODES:
                raise InputError("exact retiming search exceeds the placement-node limit")
            heappush(queue, (moved + int(dest != source), distance + abs(dest - source),
                             (*destinations, dest), occupied | (1 << dest)))


def _retime(original, destinations):
    stages = [dict(s) for s in original["stages"]]
    for i in destinations:
        stages[i]["order"] = dict.fromkeys(stages[i]["order"], 0)
    for source, dest in destinations.items():
        stages[dest]["order"] = original["stages"][source]["order"].copy()
    return {**original, "stages": stages}


def _summary(ledger):
    return {"status": ledger["status"], "rejected_periods": ledger["rejected_periods"],
            "missed_periods": ledger["missed_periods"], "total_spent": ledger["total_spent"],
            "target_total": sum(s["service"]["target_total"] for s in ledger["stages"]),
            "target_served": sum(s["service"]["target_served"] for s in ledger["stages"])}


def _failure(summary):
    if not summary["rejected_periods"]:
        return "service_only"
    return "both" if summary["missed_periods"] else "order_only"


def reschedule(study, capacity, purchase, periods, schedule, windows):
    model, normalized, bounds, prices, periods = prepare_purchase(study, capacity, purchase, periods)
    limits = normalized["route_capacity"]
    original = read_schedule(schedule, limits, periods)
    stages = original["stages"]
    ranges = _windows(windows, stages)

    def check(candidate):
        return _summary(replay_stages(model, limits, bounds, prices, periods, candidate))

    baseline = check(original)
    report = {
        "report_version": "corridor-lab.reschedule/v1", "status": "unchanged",
        "study_sha256": _digest(study.document), "capacity_sha256": _digest(normalized),
        "purchase_sha256": _digest({"version": PURCHASE, "max_additional": bounds, "cost_per_slot": prices}),
        "period_sha256": {name: _digest(p) for name, p in periods.items()},
        "schedule_sha256": _digest(original), "windows_sha256": _digest(windows),
        "baseline": baseline, "proposed_audit": baseline, "proposed_schedule": original,
        "moves": [], "changed_batches": 0, "stage_distance": 0, "placements_audited": 1,
        "failure_counts": {"order_only": 0, "service_only": 0, "both": 0},
    }
    if baseline["status"] == "clear":
        return report
    report["failure_counts"][_failure(baseline)] += 1
    work = sum((1 + sum(p["demand"].values())) * (1 + len(model.costs)) for p in periods.values())
    replay_limit = min(MAX_PORTFOLIOS, MAX_SEARCH_WORK // work)
    for destinations, changed, distance in _placements(stages, ranges):
        if report["placements_audited"] - 1 >= replay_limit:
            raise InputError("exact retiming search exceeds the candidate or replay work limit")
        candidate = _retime(original, destinations)
        outcome = check(candidate)
        report["placements_audited"] += 1
        if outcome["status"] == "clear":
            moves = [{"from_period": stages[i]["period"], "to_period": stages[j]["period"]}
                     for i, j in destinations.items() if i != j]
            return {**report, "status": "repaired", "proposed_audit": outcome, "proposed_schedule": candidate,
                    "changed_batches": changed, "stage_distance": distance, "moves": moves}
        report["failure_counts"][_failure(outcome)] += 1
    return {**report, "status": "infeasible", "changed_batches": None, "stage_distance": None,
            "proposed_audit": None, "proposed_schedule": None}
