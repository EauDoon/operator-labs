"""Find bounded minimum route-capacity additions for an explicit service promise."""

from decimal import Decimal

from .allocation_flow import allocate_units
from .canonical import InputError
from .study_capacity import MAX_UNITS, PLAN, SHOCK, _counts, _fields, prepare
from .study_decisions import _digest

TARGETS = "corridor-lab.service-targets/v1"


def _targets(raw, demand, limits):
    item = _fields(raw, {"version", "minimum_service", "max_additional"}, "service targets")
    if item["version"] != TARGETS:
        raise InputError("unsupported service-target version")
    floors = _counts(item["minimum_service"], demand, "minimum service")
    bounds = _counts(item["max_additional"], limits, "maximum additions")
    if any(floors[c] > demand[c] for c in floors):
        raise InputError("minimum service exceeds effective demand")
    if any(limits[r] + bounds[r] > MAX_UNITS for r in limits):
        raise InputError("expanded route capacity exceeds the route limit")
    return floors, bounds


def _bounded_targets(floors, limits, bounds, costs):
    # Treat current and available extra slots on each route as two capacity
    # bands. One extra slot costs more than the maximum economic spread of
    # all target transactions. This minimizes additions before breaking ties
    # using the existing economic objective.
    premium = 1 + sum(floors.values()) * max(costs.values(), default=0)
    bands = {(r, 0): n for r, n in limits.items()}
    bands.update({(r, 1): n for r, n in bounds.items()})
    band_costs = {}
    for (case, route), cost in costs.items():
        if limits[route]:
            band_costs[case, (route, 0)] = cost
        if bounds[route]:
            band_costs[case, (route, 1)] = cost + premium
    flow = allocate_units(floors, bands, band_costs)
    served = dict.fromkeys(floors, 0)
    additions = dict.fromkeys(limits, 0)
    for (case, (route, band)), n in flow.items():
        served[case] += n
        if band:
            additions[route] += n
    return additions, served


def expand(study, raw_capacity, raw_targets, shock=None):
    return expand_prepared(study, raw_targets, prepare(study, raw_capacity, shock))


def expand_prepared(study, raw_targets, prepared):
    """Recompute the training decision from the validated study and capacity model."""
    model, original, limits, shocked = prepared
    demand = original if shocked is None else shocked
    floors, bounds = _targets(raw_targets, demand, limits)
    baseline, _ = model.solve(demand, limits)
    target_total = sum(floors.values())
    base_service = sum(allocate_units(floors, limits, model.costs).values())
    additions, served = _bounded_targets(floors, limits, bounds, model.costs)
    deficits = {c: floors[c] - served[c] for c in floors if floors[c] > served[c]}
    expanded = None
    if not deficits:
        enlarged = {r: n + additions[r] for r, n in limits.items()}
        # Optimize full demand within the selected expansion while giving the
        # cases their guaranteed slots. Using an unrestricted allocation here
        # could discard a feasible promise in favor of a more profitable case.
        expanded, _ = model.solve(demand, enlarged, minimum=floors)
    capacity = {"version": PLAN, "demand": original, "route_capacity": limits, "allowed_routes": model.lanes}
    targets = {"version": TARGETS, "minimum_service": floors, "max_additional": bounds}
    return {
        "report_version": "corridor-lab.expansion/v1", "status": "infeasible" if deficits else "feasible",
        "study_sha256": _digest(study.document), "capacity_sha256": _digest(capacity),
        "targets_sha256": _digest(targets),
        "shock_sha256": None if shocked is None else _digest({"version": SHOCK, "demand": shocked}),
        "objective": model.objective, "currency": model.currency,
        "target_total": target_total, "base_target_service": base_service,
        "slot_lower_bound": target_total - base_service, "max_target_service": sum(served.values()),
        "target_shortfalls_at_bounds": deficits, "minimum_service": floors, "max_additional": bounds,
        "minimum_additional_slots": None if deficits else sum(additions.values()),
        "added_by_route": None if deficits else additions, "baseline": baseline, "with_expansion": expanded,
    }


def _matches(expected, supplied):
    if isinstance(expected, dict):
        return (isinstance(supplied, dict) and expected.keys() == supplied.keys()
                and all(_matches(v, supplied[k]) for k, v in expected.items()))
    if isinstance(expected, list):
        return (isinstance(supplied, list) and len(expected) == len(supplied)
                and all(_matches(a, b) for a, b in zip(expected, supplied)))
    if type(expected) is int:
        return type(supplied) in (int, Decimal) and supplied == expected
    return type(expected) is type(supplied) and supplied == expected


def verify_receipt(expected, supplied):
    if not _matches(expected, supplied):
        raise InputError("expansion receipt differs from recomputed plan")
    return {"verified": True, "plan_status": expected["status"], "receipt_sha256": _digest(expected)}
