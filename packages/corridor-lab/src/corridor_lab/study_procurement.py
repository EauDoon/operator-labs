"""Audit a fictional sequence of funding releases, authored slot orders and service periods."""

from collections import defaultdict

from .canonical import InputError, require_identifier, require_integer
from .study_capacity import _counts, _fields
from .study_decisions import _digest
from .study_expansion_holdout import service_report, surviving_capacity
from .study_provision import MAX_PERIODS, PURCHASE, prepare_purchase


SCHEDULE = "corridor-lab.procurement-schedule/v1"


def read_schedule(raw, limits, periods):
    item = _fields(raw, {"version", "lead_periods", "stages"}, "procurement schedule")
    if item["version"] != SCHEDULE:
        raise InputError("unsupported procurement schedule version")
    leads = _fields(item["lead_periods"], limits, "lead periods")
    leads = {r: require_integer(leads[r], "lead periods", minimum=0, maximum=MAX_PERIODS) for r in sorted(limits)}
    if not isinstance(item["stages"], list) or len(item["stages"]) != len(periods):
        raise InputError("schedule must contain one stage for every declared period")
    seen, stages = set(), []
    for raw_stage in item["stages"]:
        stage = _fields(raw_stage, {"period", "funds", "order"}, "procurement stage")
        name = require_identifier(stage["period"], "scheduled period")
        if name not in periods or name in seen:
            raise InputError("schedule must name each declared period exactly once")
        seen.add(name)
        stages.append({"period": name, "order": _counts(stage["order"], limits, "stage order"),
                       "funds": require_integer(stage["funds"], "released funding", minimum=0, maximum=10**15)})
    return {"version": SCHEDULE, "lead_periods": leads, "stages": stages}


def audit(study, capacity, purchase, periods, schedule):
    """Replay all-or-nothing orders using only the funds and slots available at each stage."""
    model, normalized, bounds, prices, periods = prepare_purchase(study, capacity, purchase, periods)
    limits = normalized["route_capacity"]
    schedule = read_schedule(schedule, limits, periods)
    return {
        "report_version": "corridor-lab.procurement/v1", "study_sha256": _digest(study.document),
        "capacity_sha256": _digest(normalized),
        "purchase_sha256": _digest({"version": PURCHASE, "max_additional": bounds, "cost_per_slot": prices}),
        "schedule_sha256": _digest(schedule), "lead_periods": schedule["lead_periods"],
        "cost_per_slot": prices, "max_additional": bounds, "periods": periods,
        "objective": model.objective, "currency": model.currency,
        **replay_stages(model, limits, bounds, prices, periods, schedule),
    }


def replay_stages(model, limits, bounds, prices, periods, schedule):
    """Replay a validated timeline using the same ledger for auditing and schedule repair."""
    leads = schedule["lead_periods"]
    committed = dict.fromkeys(limits, 0)
    installed = dict.fromkeys(limits, 0)
    deliveries = defaultdict(list)
    cash = total_spent = 0
    rows, rejected, missed = [], [], []
    for index, stage in enumerate(schedule["stages"], start=1):
        name, order = stage["period"], stage["order"]
        opening_cash = cash
        cash += stage["funds"]
        cost = sum(prices[route] * n for route, n in order.items())
        over_limit = [route for route, n in order.items() if committed[route] + n > bounds[route]]
        reasons = []
        if cost > cash:
            reasons.append("insufficient_funds")
        if over_limit:
            reasons.append("purchase_limit")

        spent = 0
        order_status = "none"
        if reasons:
            order_status = "rejected"
            rejected.append(name)
        elif any(order.values()):
            order_status = "accepted"
            spent = cost
            cash -= spent
            total_spent += spent
            for route, n in order.items():
                if n:
                    committed[route] += n
                    due = index + leads[route]
                    deliveries[due].append({"ordered_stage": index, "ordered_period": name, "due_stage": due,
                                            "route": route, "quantity": n})

        arrivals = dict.fromkeys(limits, 0)
        for delivery in deliveries.pop(index, []):
            route, quantity = delivery["route"], delivery["quantity"]
            arrivals[route] += quantity
            installed[route] += quantity
        period = periods[name]
        service = service_report(model, period, surviving_capacity(limits, installed, period))
        if service["target_shortfalls"]:
            missed.append(name)
        rows.append({
            "stage": index, "period": name, "period_sha256": _digest(period), "order": order,
            "order_status": order_status, "order_cost": cost, "reasons": reasons, "over_limit_routes": over_limit,
            "opening_cash": opening_cash, "funds": stage["funds"], "spent": spent, "closing_cash": cash,
            "committed_by_route": committed.copy(), "arrivals_by_route": arrivals,
            "installed_by_route": installed.copy(), "service": service,
        })

    return {
        "status": "exception" if rejected or missed else "clear",
        "stages": rows, "rejected_periods": rejected, "missed_periods": missed,
        "total_funded": total_spent + cash, "total_spent": total_spent, "ending_cash": cash,
        "committed_by_route": committed, "installed_by_route": installed,
        "pending_deliveries": [d for due in sorted(deliveries) for d in deliveries[due]],
    }
