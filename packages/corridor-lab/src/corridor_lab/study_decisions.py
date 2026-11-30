"""Compare route policies across declared cases and seal reproducible decisions."""

from __future__ import annotations

import hashlib
from decimal import Decimal

from .canonical import (
    InputError, canonical_dumps, decimal_text, local_decimal_context, require_integer,
    require_keys, require_object,
)
from .comparison import _guardrail_status
from .model import evaluate_route
from .study import Study, _scenario_document, load_design

PACKET = "corridor-lab.study-decision/v1"


def compare(study: Study, *, policies=None):
    """Weight exact model outputs before formatting. Every case must pass its guardrails."""
    first = next(iter(study.cases.values()))
    maximize = first.objective.metric == "maximize_expected_recipient_amount"
    if policies is None:
        policies = study.document["policies"]
    rows = {policy: {} for policy in sorted(policies)}
    with local_decimal_context():
        for name, scenario in study.cases.items():
            routes = {route.route_id: route for route in scenario.routes}
            used = {assignments[name] for assignments in policies.values()}
            weight = study.weights[name]
            values = {}
            for route_id in sorted(used):
                result = evaluate_route(routes[route_id], scenario.transaction)
                eligible, failures = _guardrail_status(result, scenario.objective)
                value = result.expected_recipient_amount if maximize else result.expected_sender_cost
                values[route_id] = {
                    "route": route_id, "weight": decimal_text(weight), "eligible": eligible,
                    "failed_guardrails": failures, "objective_value": decimal_text(value),
                    "weighted_value": decimal_text(value * weight),
                }
            for policy, assignments in policies.items():
                rows[policy][name] = values[assignments[name]]
        summaries = {}
        for policy, cases in rows.items():
            failures = [name for name, row in cases.items() if not row["eligible"]]
            total = sum(Decimal(row["weighted_value"]) for row in cases.values())
            summaries[policy] = {
                "eligible": not failures, "failed_cases": failures,
                "weighted_objective": decimal_text(total), "cases": cases,
            }
        eligible = sorted(name for name in summaries if summaries[name]["eligible"])
        eligible.sort(key=lambda name: Decimal(summaries[name]["weighted_objective"]), reverse=maximize)
    return {
        "report_version": "corridor-lab.policy-comparison/v1",
        "objective": first.objective.metric,
        "currency": first.transaction.receive_currency if maximize else first.transaction.send_currency,
        "policies": summaries, "eligible_ranking": eligible,
    }


def switches(comparison, current, proposed, limit):
    """Choose at most N case reassignments. Repair failing cases first, then maximize gain."""
    policies = comparison["policies"]
    if current not in policies or proposed not in policies or current == proposed:
        raise InputError("select two distinct existing policies")
    before, after = policies[current]["cases"], policies[proposed]["cases"]
    limit = require_integer(limit, "switch limit", minimum=0, maximum=len(before))
    maximize = comparison["objective"] == "maximize_expected_recipient_amount"
    options = []
    with local_decimal_context():
        for name in sorted(before):
            left, right = before[name], after[name]
            gain = Decimal(right["weighted_value"]) - Decimal(left["weighted_value"])
            if not maximize:
                gain = -gain
            if right["eligible"] and (not left["eligible"] or gain > 0):
                options.append((left["eligible"], -gain, name))
        selected = [name for _, _, name in sorted(options)[:limit]]
        assignments = {name: (after if name in selected else before)[name] for name in sorted(before)}
        total = sum(Decimal(row["weighted_value"]) for row in assignments.values())
        failures = [name for name, row in assignments.items() if not row["eligible"]]
        delta = total - Decimal(policies[current]["weighted_objective"])
    return {
        "report_version": "corridor-lab.switch-plan/v1",
        "current": current, "proposed": proposed, "limit": limit,
        "selected_cases": selected, "eligible": not failures, "failed_cases": failures,
        "assignments": {name: row["route"] for name, row in assignments.items()},
        "weighted_objective": decimal_text(total), "signed_change": decimal_text(delta),
        "objective": comparison["objective"], "currency": comparison["currency"],
    }


def _digest(value):
    return hashlib.sha256(canonical_dumps(value).encode("utf-8")).hexdigest()


def seal(study, current, proposed, limit):
    comparison = compare(study)
    plan = switches(comparison, current, proposed, limit)
    return {
        "version": PACKET, "study": study.document, "study_sha256": _digest(study.document),
        "comparison_sha256": _digest(comparison), "plan": plan,
    }


def replay(raw):
    item = require_object(raw, "packet")
    require_keys(item, {"version", "study", "study_sha256", "comparison_sha256", "plan"}, set(), "packet")
    if item["version"] != PACKET:
        raise InputError("unsupported decision packet version")
    plan = require_object(item["plan"], "packet.plan")
    if not {"current", "proposed", "limit"} <= plan.keys():
        raise InputError("missing decision settings")
    if not isinstance(plan["current"], str) or not isinstance(plan["proposed"], str):
        raise InputError("invalid decision settings")
    study = load_design(item["study"])
    expected = seal(study, plan["current"], plan["proposed"], plan["limit"])
    # Compare typed outputs. Python's native comparison equates True and 1.
    supplied_plan = dict(plan)
    supplied_plan["limit"] = require_integer(plan["limit"], "limit", minimum=0, maximum=len(study.cases))
    recorded_hash = item["study_sha256"]
    if recorded_hash != expected["study_sha256"]:
        # 2.0.0 API callers could seal a native int as a numeric JSON token.
        # The bounded file reader returns Decimal for that token. Recover the
        # old representation only when its exact original digest agrees.
        legacy_baseline = _scenario_document(
            item["study"]["baseline"], next(iter(study.cases.values())), legacy_numbers=True
        )
        if recorded_hash != _digest({**study.document, "baseline": legacy_baseline}):
            raise InputError("decision packet does not match replay")
    if (item["comparison_sha256"] != expected["comparison_sha256"]
            or not isinstance(plan.get("eligible"), bool) or supplied_plan != expected["plan"]):
        raise InputError("decision packet does not match replay")
    return {"verified": True, "study_sha256": recorded_hash,
            "comparison_sha256": expected["comparison_sha256"], "plan": expected["plan"]}
