"""Inspect ticket-specific holds and releases against a verified receiving handoff."""

from collections import defaultdict

from .canonical import InputError, require_identifier, require_integer, require_object
from .study_capacity import MAX_UNITS, _fields
from .study_decisions import _digest
from .study_expansion import _matches
from .study_expansion_holdout import service_report, surviving_capacity
from .study_provision import prepare_purchase
from .study_receiving import MAX_RECEIPTS, receive_prepared


INSPECTIONS = "corridor-lab.inspections/v1"


def _actions(raw, dates, tickets):
    journal = _fields(raw, {"version", "through_period", "actions"}, "inspection journal")
    if journal["version"] != INSPECTIONS or journal["through_period"] != dates[-1]:
        raise InputError("inspection journal must use v1 and cover the receiving cutoff")
    actions = journal["actions"]
    if not isinstance(actions, list) or len(actions) > MAX_RECEIPTS:
        raise InputError("inspection actions must be a list with at most 4096 entries")
    seen, by_date = set(), defaultdict(list)
    for raw_action in actions:
        event = _fields(raw_action, {"id", "period", "receipt_id", "action", "quantity"}, "inspection action")
        name = require_identifier(event["id"], "inspection action ID")
        if name in seen:
            raise InputError("duplicate inspection action ID")
        seen.add(name)
        period = require_identifier(event["period"], "inspection period")
        ticket = require_identifier(event["receipt_id"], "receipt ID")
        if period not in dates or ticket not in tickets or dates.index(period) < dates.index(tickets[ticket]["received_period"]):
            raise InputError("inspection action requires a received ticket at its covered stage")
        if event["action"] not in ("hold", "release"):
            raise InputError("inspection action must be hold or release")
        quantity = require_integer(event["quantity"], "inspection quantity", minimum=1, maximum=MAX_UNITS)
        by_date[period].append({**event, "quantity": quantity})
    return by_date


def inspect_receipts(study, capacity, purchase, periods, schedule, receiving, journal, previous=None):
    """Replay the receiving record, then apply partial holds to individual receipt balances."""
    prepared = prepare_purchase(study, capacity, purchase, periods)
    return inspect_prepared(study, prepared, schedule, receiving, journal, previous)


def inspect_prepared(study, prepared, schedule, receiving, journal, previous=None):
    """Reconcile ticket balances using already validated study and period inputs."""
    model, normalized, _, _, periods = prepared
    limits = normalized["route_capacity"]
    receiving = require_object(receiving, "receiving handoff")
    received = receive_prepared(study, prepared, schedule, receiving.get("journal"), receiving)
    dates = [row["period"] for row in received["stages"]]
    tickets = {e["id"]: e for e in received["journal"]["receipts"]}
    actions = _actions(journal, dates, tickets)
    prior = None
    if previous is not None:
        prior = require_identifier(require_object(previous, "previous inspection report").get("through_period"), "previous cutoff")
        if prior not in dates:
            raise InputError("previous inspection cutoff is outside covered receipt history")

    primary = {k: received[k] for k in ("study_sha256", "capacity_sha256", "purchase_sha256", "schedule_sha256", "period_sha256")}
    held, held_by_route = {}, dict.fromkeys(limits, 0)
    stages, physical_exceptions, missed, reduced, known_tickets = [], [], [], [], []
    for row in received["stages"]:
        period = row["period"]
        known_tickets.extend(tickets[credit["id"]] for credit in row["credits"])
        movements = sorted(actions[period], key=lambda e: e["id"])
        directions = {}
        for event in movements:
            ticket, direction, qty = event["receipt_id"], event["action"], event["quantity"]
            if directions.setdefault(ticket, direction) != direction:
                raise InputError("a single receipt cannot be both held and released in one stage")
            delta = qty if direction == "hold" else -qty
            balance = held.get(ticket, 0) + delta
            if not 0 <= balance <= tickets[ticket]["quantity"]:
                raise InputError("inspection movement exceeds this receipt's available or held quantity")
            if balance:
                held[ticket] = balance
            else:
                held.pop(ticket)
            held_by_route[tickets[ticket]["route"]] += delta

        usable = {r: n - held_by_route[r] for r, n in row["installed_by_route"].items()}
        physical = row["observed_service"]
        available = physical
        if held:
            available = service_report(model, periods[period], surviving_capacity(limits, usable, periods[period]))
        if row["order_status"] == "rejected" or any(row["due_short_by_route"].values()) or physical["target_shortfalls"]:
            physical_exceptions.append(period)
        if available["target_shortfalls"]:
            missed.append(period)
        if available["target_served"] < physical["target_served"]:
            reduced.append(period)
        stages.append({"period": period, "actions": movements, "received_by_route": row["installed_by_route"],
                       "held_by_route": held_by_route.copy(), "usable_received_by_route": usable,
                       "receiving_target_served": physical["target_served"], "usable_service": available})
        if period == prior or period == dates[-1]:
            evidence = _digest({"primary": primary, "through_period": period, "receipts": known_tickets})
            report = {"report_version": "corridor-lab.inspection/v1", "through_period": period,
                      "receiving_evidence_sha256": evidence, "stages": stages, "held_by_receipt": dict(sorted(held.items())),
                      "receiving_exception_periods": physical_exceptions, "missed_periods": missed,
                      "reduced_commitment_periods": reduced, "objective": model.objective, "currency": model.currency,
                      "status": "exception" if physical_exceptions or missed else "clear"}
            if period == prior and not _matches(report, previous):
                raise InputError("previous inspection report differs from the recomputed historical prefix")
    return report
