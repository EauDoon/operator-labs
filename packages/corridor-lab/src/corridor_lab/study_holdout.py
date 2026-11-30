"""Re-evaluate frozen route choices on a separately authored synthetic cohort."""

from decimal import Decimal

from .canonical import InputError, decimal_text, local_decimal_context, require_identifier, require_object
from .scenario import parse_scenario
from .study_decisions import _digest, compare, replay


def assess(packet, test, mapping=None):
    verified = replay(packet)
    plan = verified["plan"]
    training = packet["study"]
    reference = parse_scenario(training["baseline"])
    first = next(iter(test.cases.values()))
    if (first.objective != reference.objective
            or first.transaction.send_currency != reference.transaction.send_currency
            or first.transaction.receive_currency != reference.transaction.receive_currency):
        raise InputError("holdout must preserve the objective, guardrails and currency pair")

    if mapping is None:
        mapping = {name: name for name in test.cases}
    else:
        require_object(mapping, "case mapping")
    if set(mapping) != set(test.cases):
        raise InputError("case mapping must cover exactly the test cases")
    training_current = training["policies"][plan["current"]]
    routes = {route.route_id for route in first.routes}
    assignments = {"incumbent": {}, "frozen": {}}
    for name, source in sorted(mapping.items()):
        require_identifier(source, "training case")
        if source not in plan["assignments"]:
            raise InputError("unknown training case; supply an explicit case mapping")
        incumbent = training_current[source]
        frozen = plan["assignments"][source]
        if incumbent not in routes or frozen not in routes:
            raise InputError("a frozen route assignment is absent from the held-out study")
        assignments["incumbent"][name] = incumbent
        assignments["frozen"][name] = frozen

    # The test study supplies assumptions and weights. Never fit to its own
    # policy table, and never call the route-switch optimizer on these results.
    scores = compare(test, policies=assignments)
    frozen, incumbent = scores["policies"]["frozen"], scores["policies"]["incumbent"]
    with local_decimal_context():
        advantage = Decimal(frozen["weighted_objective"]) - Decimal(incumbent["weighted_objective"])
        if scores["objective"] == "minimize_expected_sender_cost":
            advantage = -advantage
    reasons = []
    if not frozen["eligible"]:
        reasons.append("frozen_guardrail_failure")
    if incumbent["eligible"] and advantage < 0:
        reasons.append("below_eligible_incumbent")
    return {
        "report_version": "corridor-lab.holdout/v1", "status": "regression" if reasons else "pass",
        "reasons": reasons, "objective": scores["objective"], "currency": scores["currency"],
        "mapping": mapping, "frozen": frozen, "incumbent": incumbent,
        "signed_advantage": decimal_text(advantage), "training_study_sha256": verified["study_sha256"],
        "frozen_plan_sha256": _digest(plan), "heldout_study_sha256": _digest(test.document),
    }
