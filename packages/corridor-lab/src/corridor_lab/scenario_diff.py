"""Compare deterministic metric changes between two fictional scenarios."""
from dataclasses import replace
from decimal import Decimal

from .canonical import InputError, decimal_text, local_decimal_context, require_decimal, settled_change
from .comparison import evaluate_scenario
from .model import evaluate_route
from .scenario import Scenario

METRICS = ("expected_recipient_amount", "expected_sender_cost", "probability_by_deadline", "tail_completion_time_hours")


def _limits(specs: list[str]) -> dict[str, Decimal]:
    limits = {}
    for spec in specs:
        metric, separator, value = spec.partition("=")
        if not separator or metric not in METRICS or metric in limits:
            raise InputError("use each --max-regression METRIC=LIMIT once, from " + ", ".join(METRICS))
        maximum = Decimal(1) if metric == "probability_by_deadline" else None
        limits[metric] = require_decimal(value, metric, minimum=Decimal(0), maximum=maximum)
    return limits


def _transitions(left, right, pairs):
    def failures(report):
        if "ranking" not in report:
            return None
        return {row["route_id"]: row["failed_guardrails"] for row in report["ranking"]["guardrail_rejections"]}

    old, new = failures(left), failures(right)
    result = []
    for current, previous in sorted(pairs.items()):
        before = None if old is None else old.get(previous, [])
        after = None if new is None else new.get(current, [])
        if before is None or after is None:
            status = "unknown"
        elif before:
            status = "ineligible" if after else "gained"
        else:
            status = "lost" if after else "eligible"
        result.append({"baseline_route_id": previous, "route_id": current, "transition": status,
                       "baseline_failures": before, "candidate_failures": after})
    return result


def _exact(scenario: Scenario) -> dict[str, dict[str, Decimal]]:
    """The four metrics of each route before they are rounded for display."""
    evaluated = (evaluate_route(route, scenario.transaction) for route in scenario.routes)
    return {item.route.route_id: {metric: getattr(item, metric) for metric in METRICS} for item in evaluated}


def diff_scenarios(baseline: Scenario, candidate: Scenario, *, route_map: list[str] | None = None,
                   max_regression: list[str] | None = None, require_same_transaction: bool = False,
                   guardrail_transitions: bool = False, baseline_guardrails: bool = False) -> dict[str, object]:
    for field in ("send_currency", "receive_currency", "send_precision", "receive_precision", "rounding"):
        if getattr(baseline.transaction, field) != getattr(candidate.transaction, field):
            raise InputError("scenario diff requires matching currencies, precisions, and rounding")
    left = evaluate_scenario(baseline)
    right = evaluate_scenario(candidate)
    before = {r["route_id"]: r for r in left["routes"]}
    after = {r["route_id"]: r for r in right["routes"]}
    pairs = {name: name for name in before.keys() & after.keys()}
    removed = before.keys() - after.keys()
    added = after.keys() - before.keys()
    for spec in route_map or []:
        old, separator, new = spec.partition("=")
        if not separator or old not in removed or new not in added:
            raise InputError("map each removed route to one added route with --map-route OLD=NEW")
        pairs[new] = old
        removed.remove(old)
        added.remove(new)
    limits = _limits(max_regression or [])
    exact_before, exact_after = (_exact(baseline), _exact(candidate)) if limits else ({}, {})
    rows = []
    with local_decimal_context():
        for route_id in sorted(pairs):
            original = pairs[route_id]
            for metric in METRICS:
                a, b = before[original][metric], after[route_id][metric]
                delta = Decimal(b) - Decimal(a)
                row = {"route_id": route_id, "metric": metric, "baseline": a, "candidate": b,
                       "delta": decimal_text(delta)}
                if route_map:
                    row["baseline_route_id"] = original
                if metric in limits:
                    # Smaller is better for cost and completion time. Keep the signed delta in the report.
                    sign = -1 if metric in ("expected_recipient_amount", "probability_by_deadline") else 1
                    old, new = exact_before[original][metric], exact_after[route_id][metric]
                    change = settled_change(old, new)
                    within = sign * change <= limits[metric]
                    if (sign * delta <= limits[metric]) != within:
                        # Rounding hides the change that decides the gate, so show the exact numbers.
                        row.update(baseline=decimal_text(old), candidate=decimal_text(new),
                                   delta=decimal_text(change))
                    row.update(max_regression=decimal_text(limits[metric]), within_limit=within)
                rows.append(row)
    extra = {}
    if require_same_transaction:
        changed = {
            key: {"baseline": old, "candidate": right["transaction"][key]}
            for key, old in left["transaction"].items() if old != right["transaction"][key]
        }
        extra.update(transaction_changes=changed, transaction_gate_passed=not changed)
    if guardrail_transitions or baseline_guardrails:
        transitions = _transitions(left, right, pairs)
        extra["guardrail_transitions"] = transitions
        if baseline_guardrails:
            if baseline.objective is None:
                raise InputError("--baseline-guardrails requires a baseline objective")
            extra["baseline_guardrails"] = left["objective"]["guardrails"]
            fixed = evaluate_scenario(replace(candidate, objective=baseline.objective))
            for item, reference in zip(transitions, _transitions(left, fixed, pairs), strict=True):
                item.update(under_baseline=reference["transition"],
                            failures_under_baseline=reference["candidate_failures"])
    if route_map:
        extra["mapped_routes"] = {old: new for new, old in sorted(pairs.items()) if new != old}
    if limits:
        extra["regression_limits"] = {metric: decimal_text(value) for metric, value in limits.items()}
        extra["regression_gate_passed"] = bool(pairs) and not removed and all(r.get("within_limit", True) for r in rows)
    return {**extra, "report_version": "corridor-lab.scenario-diff/v1", "fictional": True,
            "scenario_id": candidate.scenario_id, "baseline_scenario_id": baseline.scenario_id,
            "transaction": right["transaction"], "baseline_transaction": left["transaction"],
            "added_routes": sorted(added), "removed_routes": sorted(removed),
            "rows": rows}
