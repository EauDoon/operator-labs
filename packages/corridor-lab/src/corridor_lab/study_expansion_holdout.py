"""Replay a fixed expansion decision against a separately declared fictional period."""

from .canonical import InputError
from .study_capacity import _counts, _fields, check_work_budget, prepare
from .study_decisions import _digest
from .study_expansion import expand_prepared, verify_receipt


HOLDOUT = "corridor-lab.expansion-holdout/v1"


def read_period(raw, lanes, limits):
    item = _fields(raw, {"version", "demand", "minimum_service", "unavailable_routes"}, "expansion holdout")
    if item["version"] != HOLDOUT:
        raise InputError("unsupported expansion holdout version")
    demand = _counts(item["demand"], lanes, "held-out demand")
    check_work_budget(sum(demand.values()), lanes)
    floors = _counts(item["minimum_service"], lanes, "held-out minimum service")
    if any(floors[case] > demand[case] for case in demand):
        raise InputError("held-out minimum service exceeds demand")
    unavailable = item["unavailable_routes"]
    if (not isinstance(unavailable, list) or len(unavailable) > len(limits)
            or any(not isinstance(route, str) or route not in limits for route in unavailable)
            or len(set(unavailable)) != len(unavailable)):
        raise InputError("unavailable routes must be distinct route IDs from the study")
    return {"version": HOLDOUT, "demand": demand, "minimum_service": floors,
            "unavailable_routes": sorted(unavailable)}


def surviving_capacity(limits, additions, period):
    closed = set(period["unavailable_routes"])
    return {route: 0 if route in closed else n + additions.get(route, 0) for route, n in limits.items()}


def service_report(model, period, limits):
    floors = period["minimum_service"]
    allocation, _ = model.solve(period["demand"], limits, minimum=floors)
    shortfalls = {}
    for case, floor in floors.items():
        gap = floor - allocation["cases"][case]["served"]
        if gap > 0:
            shortfalls[case] = gap
    total = sum(floors.values())
    return {"target_total": total, "target_served": total - sum(shortfalls.values()),
            "target_shortfalls": shortfalls, "allocation": allocation}


def assess(study, capacity, targets, receipt, holdout, shock=None):
    """Verify a training receipt, freeze its additions, then reassign held-out demand."""
    prepared = prepare(study, capacity, shock)
    model, _, base_limits, _ = prepared
    training = expand_prepared(study, targets, prepared)
    verified = verify_receipt(training, receipt)
    if training["status"] != "feasible":
        raise InputError("an infeasible training receipt has no expansion to stress-test")
    period = read_period(holdout, model.lanes, base_limits)
    additions = training["added_by_route"]
    baseline = service_report(model, period, surviving_capacity(base_limits, {}, period))
    expanded = service_report(model, period, surviving_capacity(base_limits, additions, period))
    return {
        "report_version": "corridor-lab.expansion-stress/v1",
        "status": "shortfall" if expanded["target_shortfalls"] else "pass",
        "receipt_sha256": verified["receipt_sha256"], "holdout_sha256": _digest(period),
        "holdout": period, "added_by_route": additions, "objective": model.objective,
        "currency": model.currency, "baseline": baseline, "with_expansion": expanded,
        "additional_targets_served": expanded["target_served"] - baseline["target_served"],
        "additional_demand_served": expanded["allocation"]["served"] - baseline["allocation"]["served"],
    }
