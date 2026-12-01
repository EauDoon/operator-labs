"""Compare affordable fixed purchases by minimum commitment coverage and total service."""

from fractions import Fraction

from .allocation_flow import allocate_units
from .canonical import InputError, require_integer
from .study_decisions import _digest
from .study_expansion_holdout import surviving_capacity
from .study_provision import MAX_PORTFOLIOS, MAX_SEARCH_WORK, PURCHASE, prepare_purchase, useful_caps


def _affordable(routes, caps, prices, budget, limit):
    """Enumerate only quantities affordable together, including zero-priced purchases."""
    result = []
    vector = [0] * len(routes)

    def visit(i, spent, units):
        if i == len(routes):
            if len(result) >= limit:
                raise InputError("exact budget comparison exceeds the candidate or work limit")
            result.append((spent, units, tuple(vector)))
            return
        price = prices[routes[i]]
        maximum = min(caps[i], (budget - spent) // price) if price else caps[i]
        for quantity in range(maximum + 1):
            vector[i] = quantity
            visit(i + 1, spent + quantity * price, units + quantity)

    visit(0, 0, 0)
    return result


def _quotas(floors, ratio):
    # Integer service must reach the fraction, so every case rounds upward.
    return {case: (n * ratio.numerator + ratio.denominator - 1) // ratio.denominator for case, n in floors.items()}


def _score(periods, limits, additions, lanes, thresholds, total):
    periods_at_capacity = [(p["minimum_service"], surviving_capacity(limits, additions, p)) for p in periods.values()]
    served = sum(sum(allocate_units(floors, cap, lanes).values()) for floors, cap in periods_at_capacity)
    if served == total:
        return Fraction(1), served
    # An attainable minimum occurs at k/n for one positive promise n.
    # Reaching a candidate fraction is a monotone flow-feasibility question.
    lo, hi = 0, len(thresholds) - 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        for floors, cap in periods_at_capacity:
            quotas = _quotas(floors, thresholds[mid])
            if sum(allocate_units(quotas, cap, lanes).values()) != sum(quotas.values()):
                hi = mid
                break
        else:
            lo = mid
    return thresholds[lo], served


def _fraction(value):
    return {"numerator": value.numerator, "denominator": value.denominator}


def _report(choice, model, limits, periods, routes):
    ratio, served, spent, units, vector = choice
    additions = dict(zip(routes, vector))
    rows = {}
    for name, p in periods.items():
        floors = p["minimum_service"]
        cap = surviving_capacity(limits, additions, p)
        allocation, _ = model.solve(floors, cap, minimum=_quotas(floors, ratio))
        coverage = {case: _fraction(Fraction(allocation["cases"][case]["served"], n)) if n else None
                    for case, n in floors.items()}
        rows[name] = {"allocation": allocation, "coverage_by_case": coverage}
    return {"total_cost": spent, "total_added": units, "added_by_route": additions,
            "worst_coverage": _fraction(ratio), "total_served": served, "periods": rows}


def assess_budget(study, capacity, purchase, periods, budget):
    budget = require_integer(budget, "purchase budget", minimum=0, maximum=1_000_000_000_000_000)
    model, normalized, bounds, prices, periods = prepare_purchase(study, capacity, purchase, periods)
    limits = normalized["route_capacity"]
    routes, caps = useful_caps(limits, bounds, periods, model.costs)
    denominators = {n for p in periods.values() for n in p["minimum_service"].values() if n}
    thresholds = sorted({Fraction(0), Fraction(1)} |
                        {Fraction(k, n) for n in denominators for k in range(1, n)})
    lane_costs = dict.fromkeys(model.costs, 0)
    total = sum(sum(p["minimum_service"].values()) for p in periods.values())
    work = sum((1 + sum(p["minimum_service"].values())) * (1 + len(lane_costs)) for p in periods.values())
    # Full-volume flow plus the worst-case number of rational threshold probes.
    probes = 1 + (len(thresholds) - 2).bit_length()
    limit = min(MAX_PORTFOLIOS, MAX_SEARCH_WORK // (probes * work))
    candidates = _affordable(routes, caps, prices, budget, limit)
    results = []
    for spent, units, vector in candidates:
        ratio, served = _score(periods, limits, dict(zip(routes, vector)), lane_costs, thresholds, total)
        results.append((ratio, served, spent, units, vector))
    fair = min(results, key=lambda row: (-row[0], -row[1], *row[2:]))
    volume = min(results, key=lambda row: (-row[1], -row[0], *row[2:]))
    fair_report = _report(fair, model, limits, periods, routes)
    volume_report = _report(volume, model, limits, periods, routes)
    return {
        "report_version": "corridor-lab.budget/v1", "status": "met" if fair[1] == total else "shortfall",
        "budget": budget, "total_requested": total, "maximin": fair_report, "max_volume": volume_report,
        "volume_tradeoff": volume[1] - fair[1], "objective": model.objective, "currency": model.currency,
        "study_sha256": _digest(study.document), "capacity_sha256": _digest(normalized),
        "purchase_sha256": _digest({"version": PURCHASE, "max_additional": bounds, "cost_per_slot": prices}),
        "cost_per_slot": prices, "max_additional": bounds, "periods": periods,
    }
