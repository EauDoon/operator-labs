"""Compare deterministic metric changes between two fictional scenarios."""
from decimal import Decimal

from .canonical import InputError, decimal_text, local_decimal_context, require_decimal
from .comparison import evaluate_scenario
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


def diff_scenarios(baseline: Scenario, candidate: Scenario, *, route_map: list[str] | None = None,
                   max_regression: list[str] | None = None) -> dict[str, object]:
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
                    adverse = -delta if metric in ("expected_recipient_amount", "probability_by_deadline") else delta
                    row.update(max_regression=decimal_text(limits[metric]), within_limit=adverse <= limits[metric])
                rows.append(row)
    extra = {}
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
