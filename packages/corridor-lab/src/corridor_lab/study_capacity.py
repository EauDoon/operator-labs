"""Allocate a finite synthetic transaction count against shared route capacities."""

from dataclasses import dataclass
from decimal import Decimal

from .allocation_flow import allocate_units
from .canonical import InputError, decimal_text, require_integer, require_keys, require_object
from .comparison import _guardrail_status
from .model import evaluate_route
from .study_decisions import _digest


PLAN = "corridor-lab.capacity/v1"
SHOCK = "corridor-lab.demand-shock/v1"
MAX_UNITS = 4096
MAX_UNIT_LANES = 2_000_000


def _fields(raw, names, label):
    item = require_object(raw, label)
    require_keys(item, set(names), set(), label)
    return item


def _counts(raw, names, label):
    item = _fields(raw, names, label)
    return {name: require_integer(item[name], label, minimum=0, maximum=MAX_UNITS) for name in sorted(names)}


def template(study):
    routes = sorted(route.route_id for route in next(iter(study.cases.values())).routes)
    return {
        "version": PLAN, "demand": dict.fromkeys(study.cases, 1),
        "route_capacity": dict.fromkeys(routes, 1),
        "allowed_routes": {name: list(routes) for name in study.cases},
    }


def _read_plan(study, raw):
    item = _fields(raw, {"version", "demand", "route_capacity", "allowed_routes"}, "capacity plan")
    if item["version"] != PLAN:
        raise InputError("unsupported capacity plan version")
    routes = {r.route_id for r in next(iter(study.cases.values())).routes}
    limits = _counts(item["route_capacity"], routes, "route capacity")
    demand = _counts(item["demand"], study.cases, "demand")
    declared = _fields(item["allowed_routes"], study.cases, "allowed routes")
    lanes = {}
    for name, choices in declared.items():
        if (not isinstance(choices, list) or len(choices) > len(routes)
                or any(not isinstance(r, str) or r not in routes for r in choices)
                or len(choices) != len(set(choices))):
            raise InputError("allowed routes must contain distinct routes from the study")
        lanes[name] = sorted(choices)
    return demand, limits, lanes


def _unit_values(study, lanes):
    values, rejected = {}, {case: {} for case in study.cases}
    for name, scenario in study.cases.items():
        routes = {r.route_id: r for r in scenario.routes}
        for route in lanes[name]:
            score = evaluate_route(routes[route], scenario.transaction)
            eligible, reasons = _guardrail_status(score, scenario.objective)
            if eligible:
                value = (score.expected_recipient_amount if scenario.objective.metric == "maximize_expected_recipient_amount"
                         else score.expected_sender_cost)
                values[name, route] = value
            else:
                rejected[name][route] = reasons
    # Preserve every digit of the existing per-transaction model output. The
    # flow solver and monetary summation operate on exact scaled integers.
    exponent = min([0] + [v.as_tuple().exponent for v in values.values() if v])
    integers = {}
    for lane, value in values.items():
        if not value:
            integers[lane] = 0
            continue
        numerator, denominator = value.as_integer_ratio()
        integers[lane] = numerator * (10 ** -exponent) // denominator
    return integers, exponent, rejected


def _money(units, exponent):
    return decimal_text(Decimal(f"{units}e{exponent}"))


@dataclass
class AllocationModel:
    lanes: dict
    costs: dict
    values: dict
    exponent: int
    rejected: dict
    objective: str
    currency: str

    def solve(self, demand, limits, *, minimum=None):
        amount = sum(demand.values())
        flow = allocate_units(demand, limits, self.costs, minimum=minimum)
        cases, used = {}, dict.fromkeys(limits, 0)
        objective = 0
        for name, requested in demand.items():
            allocation = {}
            for route in self.lanes[name]:
                units = flow.get((name, route), 0)
                if units:
                    allocation[route] = units
                    used[route] += units
                    objective += units * self.values[name, route]
            served = sum(allocation.values())
            reason = None
            if served < requested:
                reason = ("capacity_limited" if any((name, r) in self.costs for r in self.lanes[name]) else "no_eligible_route")
            cases[name] = {"demand": requested, "served": served, "unserved": requested - served,
                           "allocation": allocation, "reason": reason, "rejected_routes": self.rejected[name]}
        served = sum(used.values())
        return {
            "status": "served" if served == amount else "shortfall",
            "demand": amount, "served": served, "unserved": amount - served, "objective_total": _money(objective, self.exponent),
            "cases": cases, "routes": {
                r: {"capacity": limit, "used": used[r], "remaining": limit - used[r]} for r, limit in limits.items()
            },
        }, objective


def check_work_budget(size, lanes):
    if size > MAX_UNITS or size * sum(map(len, lanes.values())) > MAX_UNIT_LANES:
        raise InputError("transaction count or transaction/lane work budget exceeded")


def prepare(study, raw, shock=None):
    demand, limits, lanes = _read_plan(study, raw)
    shocked = None
    if shock is not None:
        item = _fields(shock, {"version", "demand"}, "demand shock")
        if item["version"] != SHOCK:
            raise InputError("unsupported demand shock version")
        shocked = _counts(item["demand"], study.cases, "shock demand")
    size = max(sum(demand.values()), sum(shocked.values()) if shocked is not None else 0)
    check_work_budget(size, lanes)
    values, exponent, rejected = _unit_values(study, lanes)
    first = next(iter(study.cases.values()))
    maximize = first.objective.metric == "maximize_expected_recipient_amount"
    # For any fixed service count, subtracting a common unit value leaves
    # the ordering unchanged and gives Dijkstra nonnegative initial costs.
    boundary = (max if maximize else min)(values.values(), default=0)
    costs = {lane: boundary - value if maximize else value - boundary for lane, value in values.items()}
    model = AllocationModel(lanes, costs, values, exponent, rejected, first.objective.metric,
                            first.transaction.receive_currency if maximize else first.transaction.send_currency)
    return model, demand, limits, shocked


def allocate(study, raw, shock=None):
    model, demand, limits, shocked = prepare(study, raw, shock)
    base, base_money = model.solve(demand, limits)
    later = delta = None
    if shocked is not None:
        later, later_money = model.solve(shocked, limits)
        delta = {field: later[field] - base[field] for field in ("demand", "served", "unserved")}
        delta["objective_total"] = _money(later_money - base_money, model.exponent)
    return {
        "report_version": "corridor-lab.allocation/v1", "study_sha256": _digest(study.document),
        "objective": model.objective, "currency": model.currency,
        "baseline": base, "shock": later, "delta": delta,
        "status": "shortfall" if base["unserved"] or (later and later["unserved"]) else "served",
    }
