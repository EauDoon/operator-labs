"""Choose one bounded slot purchase that satisfies all declared fictional periods."""

from itertools import product
from math import prod

from .allocation_flow import allocate_units
from .canonical import InputError, require_identifier, require_integer
from .study_capacity import MAX_UNITS, PLAN, _counts, _fields, prepare
from .study_decisions import _digest
from .study_expansion_holdout import read_period, service_report, surviving_capacity


PURCHASE = "corridor-lab.slot-purchase/v1"
MAX_PERIODS = 16
MAX_PORTFOLIOS = 4096
MAX_SEARCH_WORK = 3_000_000


def _purchase(raw, limits):
    item = _fields(raw, {"version", "cost_per_slot", "max_additional"}, "slot purchase")
    if item["version"] != PURCHASE:
        raise InputError("unsupported slot purchase version")
    bounds = _counts(item["max_additional"], limits, "maximum additions")
    if any(limits[r] + bounds[r] > MAX_UNITS for r in limits):
        raise InputError("expanded route capacity exceeds the route limit")
    prices = _fields(item["cost_per_slot"], limits, "cost per slot")
    return bounds, {r: require_integer(prices[r], "cost per slot", minimum=0, maximum=1_000_000_000)
                    for r in sorted(limits)}


def useful_caps(limits, bounds, periods, costs):
    # No route needs capacity above the largest set of eligible commitments
    # it could serve in a single open period. Redundant slots can never win
    # the secondary minimum-quantity objective, including at a zero price.
    routes = sorted(limits)
    caps = []
    for route in routes:
        ceiling = max((sum(n for case, n in p["minimum_service"].items() if (case, route) in costs)
                       for p in periods.values() if route not in p["unavailable_routes"]), default=0)
        caps.append(min(bounds[route], max(0, ceiling - limits[route])))
    return routes, caps


def _choices(limits, bounds, prices, periods, costs):
    routes, caps = useful_caps(limits, bounds, periods, costs)
    count = prod(n + 1 for n in caps)
    work = sum((1 + sum(p["minimum_service"].values())) * (1 + len(costs)) for p in periods.values())
    if count > MAX_PORTFOLIOS or count * work > MAX_SEARCH_WORK:
        raise InputError("exact purchase search exceeds the candidate or work limit")
    ranked = []
    for vector in product(*(range(n + 1) for n in caps)):
        cost = sum(prices[r] * n for r, n in zip(routes, vector))
        ranked.append((cost, sum(vector), vector))
    return routes, sorted(ranked)


def prepare_purchase(study, capacity, purchase, periods):
    """Validate shared capacity, prices, bounds and independent named periods."""
    if not isinstance(periods, dict) or not 1 <= len(periods) <= MAX_PERIODS:
        raise InputError("provide between one and sixteen named periods")
    for name in periods:
        require_identifier(name, "period name")
    model, initial_demand, limits, _ = prepare(study, capacity)
    bounds, prices = _purchase(purchase, limits)
    periods = {k: read_period(periods[k], model.lanes, limits) for k in sorted(periods)}
    normalized = {"version": PLAN, "demand": initial_demand, "route_capacity": limits, "allowed_routes": model.lanes}
    return model, normalized, bounds, prices, periods


def provision(study, capacity, purchase, periods):
    """Minimize purchase cost, then quantity, with one reusable vector for every period."""
    model, normalized, bounds, prices, periods = prepare_purchase(study, capacity, purchase, periods)
    limits = normalized["route_capacity"]
    routes, choices = _choices(limits, bounds, prices, periods, model.costs)
    # Only service feasibility matters during purchase search. Native route
    # economics determine assignments once capacity for a period is fixed.
    lane_costs = dict.fromkeys(model.costs, 0)

    def meets(period, additions):
        floors = period["minimum_service"]
        capacities = surviving_capacity(limits, additions, period)
        flow = allocate_units(floors, capacities, lane_costs)
        return sum(flow.values()) == sum(floors.values())

    blocked = [name for name, period in periods.items() if not meets(period, bounds)]
    additions = total_cost = total_added = None
    if not blocked:
        for cost, quantity, vector in choices:
            candidate = dict(zip(routes, vector))
            if all(meets(period, candidate) for period in periods.values()):
                additions, total_cost, total_added = candidate, cost, quantity
                break
        if additions is None:
            raise RuntimeError("no purchase found despite feasible bounds")

    results = {}
    for name, period in periods.items():
        baseline = service_report(model, period, surviving_capacity(limits, {}, period))
        selected = bounds if blocked else additions
        replay = service_report(model, period, surviving_capacity(limits, selected, period))
        results[name] = {
            "period": period, "period_sha256": _digest(period), "baseline": baseline,
            "with_purchase": None if blocked else replay, "at_bounds": replay if blocked else None,
        }
    return {
        "report_version": "corridor-lab.provision/v1", "status": "infeasible" if blocked else "feasible",
        "study_sha256": _digest(study.document), "capacity_sha256": _digest(normalized),
        "purchase_sha256": _digest({"version": PURCHASE, "max_additional": bounds, "cost_per_slot": prices}),
        "cost_per_slot": prices, "max_additional": bounds, "added_by_route": additions,
        "total_cost": total_cost, "total_added": total_added, "blocked_periods": blocked, "periods": results,
        "objective": model.objective, "currency": model.currency,
    }
