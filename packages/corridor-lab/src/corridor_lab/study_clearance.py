"""Compare two proposed clearance schedules against one settled inspection cutoff."""

from .canonical import InputError, require_integer, require_object
from .study_capacity import MAX_UNITS, _counts, _fields
from .study_decisions import _digest
from .study_expansion import _matches
from .study_expansion_holdout import service_report, surviving_capacity
from .study_inspection import inspect_prepared
from .study_provision import prepare_purchase


RULES = "corridor-lab.clearance-rules/v1"
PLAN = "corridor-lab.clearance-plan/v1"


def _rules(raw, future, held):
    item = _fields(raw, {"version", "stage_limits", "tickets"}, "clearance rules")
    if item["version"] != RULES:
        raise InputError("unsupported clearance rules version")
    limits = _counts(item["stage_limits"], future, "stage clearance limits")
    authorizations = {}
    for ticket, grant in require_object(item["tickets"], "ticket authorizations").items():
        if ticket not in held:
            raise InputError("only a ticket held at the cutoff can be authorized")
        terms = _fields(grant, {"earliest", "maximum"}, "ticket clearance terms")
        if terms["earliest"] not in future:
            raise InputError("clearance date must follow the cutoff within the horizon")
        maximum = require_integer(terms["maximum"], "authorized quantity", minimum=0, maximum=held[ticket])
        authorizations[ticket] = {"earliest": terms["earliest"], "maximum": maximum}
    return {"version": RULES, "stage_limits": limits, "tickets": authorizations}


def _plan(raw, future, rules):
    item = _fields(raw, {"version", "releases"}, "clearance proposal")
    if item["version"] != PLAN:
        raise InputError("unsupported clearance proposal version")
    stages = require_object(item["releases"], "proposed releases")
    if set(stages) - set(future):
        raise InputError("a proposed release is outside the future horizon")
    releases, totals = {}, {}
    for index, period in enumerate(future):
        batch = {}
        for ticket, amount in require_object(stages.get(period, {}), "stage releases").items():
            grant = rules["tickets"].get(ticket)
            if grant is None or index < future.index(grant["earliest"]):
                raise InputError("a release has no eligible ticket authorization at this stage")
            qty = require_integer(amount, "release quantity", minimum=1, maximum=MAX_UNITS)
            totals[ticket] = totals.get(ticket, 0) + qty
            if totals[ticket] > grant["maximum"]:
                raise InputError("proposed releases exceed the cumulative ticket authorization")
            batch[ticket] = qty
        if sum(batch.values()) > rules["stage_limits"][period]:
            raise InputError("proposed releases exceed the stage clearance limit")
        if batch:
            releases[period] = batch
    return releases


def _project(future, periods, model, base, cutoff, routes, releases):
    usable = cutoff["stages"][-1]["usable_received_by_route"].copy()
    remaining = cutoff["held_by_receipt"].copy()
    stages = []
    for name in future:
        batch = releases.get(name, {})
        for ticket, qty in batch.items():
            usable[routes[ticket]] += qty
            remaining[ticket] -= qty
        period = periods[name]
        result = service_report(model, period, surviving_capacity(base, usable, period))
        floors = period["minimum_service"]
        covered = {c: n - result["target_shortfalls"].get(c, 0) for c, n in floors.items()}
        stages.append({"period": name, "releases": batch, "usable_received_by_route": usable.copy(),
                       "minimum_service": floors, "covered_by_case": covered, "target_served": result["target_served"],
                       "target_total": result["target_total"], "demand_served": result["allocation"]["served"]})
    return {"stages": stages, "remaining_by_receipt": {t: n for t, n in remaining.items() if n},
            "total_commitments_served": sum(row["target_served"] for row in stages)}


def compare_clearance(study, capacity, purchase, periods, schedule, receiving, inspections, checkpoint, rules, left, right):
    """Evaluate hypothetical releases, without recording them as observed inspection actions."""
    prepared = prepare_purchase(study, capacity, purchase, periods)
    cutoff = inspect_prepared(study, prepared, schedule, receiving, inspections)
    if not _matches(cutoff, checkpoint):
        raise InputError("inspection checkpoint differs from the recomputed receiving and inspection evidence")
    future = [s["period"] for s in schedule["stages"][len(cutoff["stages"]):]]
    if not future:
        raise InputError("the checkpoint must leave at least one future scheduled period")
    rules = _rules(rules, future, cutoff["held_by_receipt"])
    routes = {e["id"]: e["route"] for e in receiving["journal"]["receipts"]}
    model, normalized, _, _, periods = prepared
    arms = {}
    for label, plan in (("no_release", {"version": PLAN, "releases": {}}), ("left", left), ("right", right)):
        releases = _plan(plan, future, rules)
        arms[label] = _project(future, periods, model, normalized["route_capacity"], cutoff, routes, releases)
    advantages = {"left": [], "right": []}
    for a, b in zip(arms["left"]["stages"], arms["right"]["stages"]):
        for case, lvalue in a["covered_by_case"].items():
            rvalue = b["covered_by_case"][case]
            if lvalue != rvalue:
                side = "left" if lvalue > rvalue else "right"
                advantages[side].append({"period": a["period"], "case": case, "left": lvalue, "right": rvalue})
    if advantages["left"] and advantages["right"]:
        relation = "tradeoff"
    elif advantages["left"]:
        relation = "left_dominates"
    elif advantages["right"]:
        relation = "right_dominates"
    else:
        relation = "equivalent"
    return {"report_version": "corridor-lab.clearance-comparison/v1", "through_period": cutoff["through_period"],
            "checkpoint_sha256": _digest(cutoff), "rules": rules, "relation": relation,
            "advantages": advantages, **arms}
