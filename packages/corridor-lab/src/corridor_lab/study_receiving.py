"""Reconcile recorded fictional deliveries against individually accepted order lines."""

from collections import defaultdict

from .canonical import InputError, require_identifier, require_integer, require_object
from .study_capacity import MAX_UNITS, _fields
from .study_decisions import _digest
from .study_expansion import _matches
from .study_expansion_holdout import service_report, surviving_capacity
from .study_procurement import read_schedule, replay_stages
from .study_provision import PURCHASE, prepare_purchase


RECEIPTS = "corridor-lab.receipts/v1"
MAX_RECEIPTS = 4096


def _period_name(value, indices):
    name = require_identifier(value, "receipt period")
    if name not in indices:
        raise InputError("receipt references an unknown scheduled period")
    return name


def _journal(raw, indices, limits):
    item = _fields(raw, {"version", "through_period", "receipts"}, "receiving journal")
    if item["version"] != RECEIPTS:
        raise InputError("unsupported receiving journal version")
    through = _period_name(item["through_period"], indices)
    if not isinstance(item["receipts"], list) or len(item["receipts"]) > MAX_RECEIPTS:
        raise InputError("receipts must be a list with at most 4096 entries")
    seen, events = set(), []
    for value in item["receipts"]:
        event = _fields(value, {"id", "order_period", "received_period", "route", "quantity"}, "receipt")
        name = require_identifier(event["id"], "receipt ID")
        if name in seen:
            raise InputError("duplicate receipt ID")
        seen.add(name)
        ordered = _period_name(event["order_period"], indices)
        received = _period_name(event["received_period"], indices)
        if not indices[ordered] <= indices[received] <= indices[through]:
            raise InputError("receipt falls before its order or beyond the journal cutoff")
        route = require_identifier(event["route"], "receipt route")
        if route not in limits:
            raise InputError("receipt references an unknown route")
        events.append({"id": name, "order_period": ordered, "received_period": received, "route": route,
                       "quantity": require_integer(event["quantity"], "receipt quantity", minimum=1, maximum=MAX_UNITS)})
    return through, sorted(events, key=lambda e: (indices[e["received_period"]], e["id"]))


def _report(model, limits, periods, schedule, planned, bindings, through, events):
    by_period = defaultdict(list)
    for event in events:
        by_period[event["received_period"]].append(event)
    leads = schedule["lead_periods"]
    installed = dict.fromkeys(limits, 0)
    lines, stages = {}, []
    missed, rejected, short = [], [], []
    for index, row in enumerate(planned, start=1):
        name = row["period"]
        if row["order_status"] == "accepted":
            for route, qty in row["order"].items():
                if qty:
                    lines[name, route] = {"order_period": name, "route": route, "ordered": qty, "received": 0,
                                          "due_stage": index + leads[route]}
        elif row["order_status"] == "rejected":
            rejected.append(name)

        arrivals = dict.fromkeys(limits, 0)
        credits = []
        for event in by_period[name]:
            route, qty = event["route"], event["quantity"]
            line = lines.get((event["order_period"], route))
            if line is None:
                raise InputError("receipt must reference an accepted positive order line")
            if line["received"] + qty > line["ordered"]:
                raise InputError("receipts exceed their specific order line quantity")
            line["received"] += qty
            installed[route] += qty
            arrivals[route] += qty
            credits.append({"id": event["id"], "order_period": event["order_period"], "route": route,
                            "quantity": qty, "stages_from_due": index - line["due_stage"]})

        shortages = dict.fromkeys(limits, 0)
        for line in lines.values():
            if line["due_stage"] <= index:
                shortages[line["route"]] += line["ordered"] - line["received"]
        if any(shortages.values()):
            short.append(name)
        expected = row["service"]
        observed = expected if installed == row["installed_by_route"] else service_report(
            model, periods[name], surviving_capacity(limits, installed, periods[name]))
        if observed["target_shortfalls"]:
            missed.append(name)
        stages.append({"stage": index, "period": name, "order_status": row["order_status"], "spent": row["spent"],
                       "closing_cash": row["closing_cash"], "credits": credits, "received_by_route": arrivals,
                       "installed_by_route": installed.copy(), "planned_installed_by_route": row["installed_by_route"],
                       "due_short_by_route": shortages, "planned_service": expected, "observed_service": observed})
        if name == through:
            break

    open_orders = [{**line, "outstanding": line["ordered"] - line["received"], "due": line["due_stage"] <= len(stages)}
                   for line in lines.values() if line["received"] < line["ordered"]]
    return {**bindings, "report_version": "corridor-lab.receiving/v1", "through_period": through,
            "journal": {"version": RECEIPTS, "through_period": through, "receipts": events},
            "status": "exception" if rejected or missed or short else "clear",
            "stages": stages, "open_orders": open_orders, "installed_by_route": installed,
            "missed_periods": missed, "rejected_periods": rejected, "due_short_periods": short,
            "total_spent": sum(row["spent"] for row in stages), "ending_cash": stages[-1]["closing_cash"],
            "objective": model.objective, "currency": model.currency}


def receive(study, capacity, purchase, periods, schedule, journal, previous=None):
    """Certify a declared receiving cutoff with optional recomputation of an earlier handoff."""
    prepared = prepare_purchase(study, capacity, purchase, periods)
    return receive_prepared(study, prepared, schedule, journal, previous)


def receive_prepared(study, prepared, schedule, journal, previous=None):
    """Reconcile using the same validated inputs as the downstream inspection ledger."""
    model, normalized, bounds, prices, periods = prepared
    limits = normalized["route_capacity"]
    schedule = read_schedule(schedule, limits, periods)
    indices = {s["period"]: i for i, s in enumerate(schedule["stages"])}
    through, events = _journal(journal, indices, limits)
    bindings = {"study_sha256": _digest(study.document), "capacity_sha256": _digest(normalized),
                "purchase_sha256": _digest({"version": PURCHASE, "max_additional": bounds, "cost_per_slot": prices}),
                "schedule_sha256": _digest(schedule), "period_sha256": {name: _digest(p) for name, p in periods.items()}}
    prefix = {**schedule, "stages": schedule["stages"][:indices[through] + 1]}
    planned = replay_stages(model, limits, bounds, prices, periods, prefix)["stages"]
    if previous is not None:
        prior = _period_name(require_object(previous, "previous receiving report").get("through_period"), indices)
        if indices[prior] > indices[through]:
            raise InputError("receiving cutoff precedes the previous report")
        history = [e for e in events if indices[e["received_period"]] <= indices[prior]]
        before = _report(model, limits, periods, schedule, planned, bindings, prior, history)
        if not _matches(before, previous):
            raise InputError("previous receiving report differs from the recomputed historical prefix")
        if prior == through:
            return before
    return _report(model, limits, periods, schedule, planned, bindings, through, events)
