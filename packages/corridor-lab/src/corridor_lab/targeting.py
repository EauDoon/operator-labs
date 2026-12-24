"""Bounded target-seeking and constraint review over declared candidate sets.

Everything here evaluates an explicit, bounded candidate set that the user
declared. Results identify the smallest tested feasible value — never a
mathematical optimum — and keep currencies, probabilities, and hours in
their own units with no composite score. Scenario sets are declared cases,
not forecasts.
"""

from __future__ import annotations

import re
from decimal import Decimal, DecimalException, localcontext
from typing import Any

from .canonical import (
    MAX_ROUTES,
    MAX_SENSITIVITY_ROWS,
    InputError,
    require_integer,
    decimal_text,
    require_decimal,
    settled,
)
from .model import RouteEvaluation, evaluate_route
from .route import Route
from .scenario import Scenario, _parse_transaction

CONSTRAINTS: dict[str, dict[str, str]] = {
    "expected_sender_cost_at_most": {"metric": "expected_sender_cost", "op": "at_most", "unit": "cost"},
    "expected_recipient_amount_at_least": {"metric": "expected_recipient_amount", "op": "at_least", "unit": "amount"},
    "probability_by_deadline_at_least": {"metric": "probability_by_deadline", "op": "at_least", "unit": "probability"},
    "tail_completion_time_hours_at_most": {"metric": "tail_completion_time_hours", "op": "at_most", "unit": "hours"},
}
MAX_CONSTRAINTS = 8
MAX_SCENARIOS = 64
_CONSTRAINT_PATTERN = re.compile(r"([a-z_]+)=(.+)")


def parse_constraint(text: str, send_currency: str | None = None, receive_currency: str | None = None,
                     *, allow_baseline: bool = False) -> dict[str, Any]:
    """Parse one ``NAME=THRESHOLD`` constraint with strict kind and op matching."""
    match = _CONSTRAINT_PATTERN.fullmatch(text.strip())
    if match is None:
        raise InputError(f"constraint must be NAME=THRESHOLD from {', '.join(CONSTRAINTS)}")
    name, threshold_text = match.group(1), match.group(2)
    if name not in CONSTRAINTS:
        base = name.rsplit("_at_", 1)[0]
        if any(candidate.startswith(base + "_") for candidate in CONSTRAINTS):
            raise InputError(f"constraint {name} does not support the declared direction; use {', '.join(CONSTRAINTS)}")
        raise InputError(f"constraint must be NAME=THRESHOLD from {', '.join(CONSTRAINTS)}: {name}")
    declaration = CONSTRAINTS[name]
    if name.endswith("_at_most") and declaration["op"] != "at_most":
        raise InputError(f"constraint {name} does not support an upper bound here; use the listed forms")
    if name.endswith("_at_least") and declaration["op"] != "at_least":
        raise InputError(f"constraint {name} does not support a lower bound")
    relative = allow_baseline and threshold_text.strip() == "baseline"
    threshold = None if relative else require_decimal(threshold_text, f"constraint {name}")
    unit = declaration["unit"]
    if unit == "cost" and send_currency:
        unit = f"cost {send_currency}"
    elif unit == "amount" and receive_currency:
        unit = f"amount {receive_currency}"
    return {"name": name, "metric": declaration["metric"], "op": declaration["op"],
            "threshold": threshold, "unit": unit, "threshold_text": "baseline" if threshold is None else decimal_text(threshold)}


def _satisfied(constraint: dict[str, Any], observed: Decimal, threshold: Decimal) -> bool:
    if constraint["op"] == "at_most":
        return observed <= threshold
    return observed >= threshold


def _check(constraint: dict[str, Any], evaluation: RouteEvaluation) -> tuple[bool, Decimal, Decimal]:
    """Decide on the exact value. Return the verdict with the observed value and threshold to show.

    The report shows amounts at the currency precision. When that rounding
    would contradict the verdict, it shows the exact numbers instead.
    """
    metric = constraint["metric"]
    exact, limit = settled(getattr(evaluation, metric)), constraint["threshold"]
    passed = _satisfied(constraint, exact, limit)
    shown, shown_limit = Decimal(str(evaluation.as_dict()[metric])), constraint.get("shown_threshold", limit)
    if _satisfied(constraint, shown, shown_limit) != passed:
        return passed, exact, limit
    return passed, shown, shown_limit


def _scenario_units(scenario: Scenario, constraints: list[str], *,
                    allow_baseline: bool = False) -> list[dict[str, Any]]:
    send_currency = scenario.transaction.send_currency
    receive_currency = scenario.transaction.receive_currency
    parsed: list[dict[str, Any]] = []
    for raw in constraints:
        text = raw if isinstance(raw, str) else str(raw)
        parsed.append(parse_constraint(text, send_currency, receive_currency, allow_baseline=allow_baseline))
    if not parsed:
        raise InputError("declare at least one constraint")
    if len(parsed) > MAX_CONSTRAINTS:
        raise InputError(f"declare at most {MAX_CONSTRAINTS} constraints")
    return parsed


def _route_limits(scenario: Scenario, route: Route, limits: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Resolve relative limits once against this route's original transaction."""
    if all(item["threshold"] is not None for item in limits):
        return limits
    try:
        original = evaluate_route(route, scenario.transaction)
    except (InputError, ValueError, DecimalException) as exc:
        raise InputError(f"cannot establish baseline for {route.route_id}: {exc}") from exc
    resolved = []
    for item in limits:
        if item["threshold"] is None:
            item = dict(item, threshold=settled(getattr(original, item["metric"])), baseline=True,
                        shown_threshold=Decimal(str(original.as_dict()[item["metric"]])))
        resolved.append(item)
    return resolved


def _guardrail_limits(scenario: Scenario) -> list[dict[str, Any]]:
    objective = scenario.objective
    limits = []
    if objective is not None:
        for key, name in (("minimum_probability_by_deadline", "probability_by_deadline_at_least"),
                          ("maximum_tail_hours", "tail_completion_time_hours_at_most")):
            value = getattr(objective, key)
            if value is not None:
                constraint = parse_constraint(f"{name}={decimal_text(value)}")
                limits.append(dict(constraint, name=f"guardrail_{key}"))
    if not limits:
        raise InputError("--respect-guardrails requires a scenario objective with guardrails")
    return limits


def _nearest_rows(parameter: str, current: Decimal, route_id: str,
                  candidates: list[Decimal]) -> list[dict[str, Any]]:
    """Return every closest feasible value with its exact signed adjustment."""
    if not candidates:
        return []
    changes = [(value, _margin(value, {"threshold": current, "op": "at_least"}))
               for value in sorted(candidates)]
    distance = min(delta.copy_abs() for _, delta in changes)
    return [{
        "parameter": parameter, "value": decimal_text(value), "route_id": route_id,
        "constraint": "nearest_tested_feasible_value", "observed": decimal_text(delta),
        "threshold": decimal_text(current), "satisfied": True, "status": "nearest",
        "status_detail": "signed change from current input", "unit": parameter,
    } for value, delta in changes if delta.copy_abs() == distance]


def target_search(scenario: Scenario, parameter: str, values: list[Decimal], constraints: list[str], *,
                  shared_routes: list[str] | None = None, respect_guardrails: bool = False,
                  nearest_current: bool = False) -> dict[str, Any]:
    """Evaluate every declared candidate against every declared constraint.

    One row per (candidate, route, constraint). The summary marks the smallest
    tested feasible candidate per route; nothing here searches beyond the
    declared values.
    """
    from .transaction_sweep import TRANSACTION_PARAMETERS

    if parameter not in TRANSACTION_PARAMETERS:
        raise InputError(f"target search parameter must be one of {', '.join(TRANSACTION_PARAMETERS)}")
    candidate_values = [require_decimal(value, "target search value") for value in values]
    if not candidate_values or len(candidate_values) > 64:
        raise InputError("target search requires 1 to 64 candidate values")
    if len(candidate_values) != len(set(candidate_values)):
        raise InputError("target search candidate values must be distinct")
    parsed_constraints = _scenario_units(scenario, constraints, allow_baseline=True)
    if respect_guardrails:
        parsed_constraints.extend(_guardrail_limits(scenario))
    routes = sorted(scenario.routes, key=lambda item: item.route_id)
    if not routes:
        raise InputError("target search requires embedded routes")
    if shared_routes is not None:
        if len(shared_routes) < 2 or len(set(shared_routes)) != len(shared_routes):
            raise InputError("select at least two distinct shared routes without repeats")
        unknown = set(shared_routes) - {route.route_id for route in routes}
        if unknown:
            raise InputError(f"unknown shared route: {min(unknown)}")
    # Include route summaries and the optional per-value intersection in the same budget.
    per_value = len(routes) * len(parsed_constraints) + int(bool(shared_routes))
    if len(candidate_values) * per_value + len(routes) > MAX_SENSITIVITY_ROWS:
        raise InputError("target search exceeds the row budget; reduce candidates, routes, or constraints")

    rows: list[dict[str, Any]] = []
    limits = {route.route_id: _route_limits(scenario, route, parsed_constraints) for route in routes}
    feasible_by_route: dict[str, list[Decimal]] = {route.route_id: [] for route in routes}
    invalid_by_route: dict[str, int] = {route.route_id: 0 for route in routes}
    for value in candidate_values:
        raw_transaction = _parse_transaction({
            "send_amount": decimal_text(scenario.transaction.send_amount),
            "send_currency": scenario.transaction.send_currency,
            "send_precision": scenario.transaction.send_precision,
            "receive_currency": scenario.transaction.receive_currency,
            "receive_precision": scenario.transaction.receive_precision,
            "rounding": scenario.transaction.rounding,
            "deadline_hours": decimal_text(scenario.transaction.deadline_hours),
            "volume_per_period": decimal_text(scenario.transaction.volume_per_period),
        } | {parameter: decimal_text(value)})
        for route in routes:
            try:
                evaluation = evaluate_route(route, raw_transaction)
            except (InputError, ValueError, DecimalException) as exc:
                invalid_by_route[route.route_id] += 1
                for constraint in parsed_constraints:
                    rows.append({
                        "parameter": parameter, "value": decimal_text(value), "route_id": route.route_id,
                        "constraint": constraint["name"], "observed": None, "threshold": None,
                        "satisfied": None, "status": "invalid", "status_detail": str(exc),
                        "unit": constraint["unit"],
                    })
                continue
            all_pass = True
            for constraint in limits[route.route_id]:
                passed, observed, threshold = _check(constraint, evaluation)
                all_pass = all_pass and passed
                rows.append({
                    "parameter": parameter, "value": decimal_text(value), "route_id": route.route_id,
                    "constraint": constraint["name"], "observed": decimal_text(observed),
                    "threshold": decimal_text(threshold), "satisfied": passed,
                    "status": "evaluated", "unit": constraint["unit"],
                    "status_detail": "threshold from original transaction" if constraint.get("baseline") else None,
                })
            if all_pass:
                feasible_by_route[route.route_id].append(value)
    for route in routes:
        candidates = feasible_by_route[route.route_id]
        if candidates:
            smallest = min(candidates)
            rows.append({
                "parameter": parameter, "value": decimal_text(smallest), "route_id": route.route_id,
                "constraint": "smallest_tested_feasible_value", "observed": None, "threshold": None,
                "satisfied": True, "status": "summary", "status_detail": None,
                "unit": "declared candidate",
            })
        else:
            rows.append({
                "parameter": parameter, "value": None, "route_id": route.route_id,
                "constraint": "unreachable_within_tested_set", "observed": None, "threshold": None,
                "satisfied": False, "status": "summary",
                "status_detail": "no tested candidate satisfied every declared constraint"
                + (f"; {invalid_by_route[route.route_id]} candidate(s) could not be evaluated" if invalid_by_route[route.route_id] else ""),
                "unit": "declared candidate",
            })
    shared: dict[str, Any] = {}
    if shared_routes:
        selected = sorted(shared_routes)
        matches = []
        for value in sorted(candidate_values):
            blocked = [route_id for route_id in selected if value not in feasible_by_route[route_id]]
            if not blocked:
                matches.append(decimal_text(value))
            rows.append({
                "parameter": parameter, "value": decimal_text(value), "route_id": ", ".join(selected),
                "constraint": "shared_feasibility", "observed": None, "threshold": None,
                "satisfied": not blocked, "status": "shared", "unit": "declared candidate",
                "status_detail": "failed or invalid on " + ", ".join(blocked) if blocked else "all selected routes pass",
            })
        shared = {"shared_routes": selected, "shared_values": matches, "shared_gate_passed": bool(matches)}
    if nearest_current:
        current = getattr(scenario.transaction, parameter)
        for route_id, feasible in feasible_by_route.items():
            rows.extend(_nearest_rows(parameter, current, route_id, feasible))
        if shared_routes:
            rows.extend(_nearest_rows(parameter, current, ", ".join(shared["shared_routes"]),
                                      [Decimal(value) for value in shared["shared_values"]]))
        if len(rows) > MAX_SENSITIVITY_ROWS:
            raise InputError("nearest adjustments exceed the row budget; reduce candidates, routes, or constraints")
    return {**shared, "report_version": "corridor-lab.analysis/v1", "analysis": "target-search",
            "scenario_id": scenario.scenario_id, "fictional": True,
            "columns": ["parameter", "value", "route_id", "constraint", "observed", "threshold", "satisfied", "status", "status_detail", "unit"],
            "rows": rows,
            "scope": "Exhaustive evaluation of the explicitly declared candidate set only. The smallest tested feasible value is not a mathematical optimum; invalid candidates are reported, not hidden."}


def _margin(observed: Decimal, constraint: dict[str, Any]) -> Decimal:
    """Return signed headroom in the constraint's unit, including fractional costs."""
    threshold = constraint["threshold"]
    with localcontext() as ctx:
        ctx.prec = max(observed.adjusted(), threshold.adjusted()) - min(
            observed.as_tuple().exponent, threshold.as_tuple().exponent
        ) + 2
        return threshold - observed if constraint["op"] == "at_most" else observed - threshold


def robustness_review(scenarios: list[Scenario], scenario_labels: list[str], constraints: list[str], *,
                      min_passing_routes: int | None = None, worst_margin: bool = False) -> dict[str, Any]:
    """Which declared routes satisfy the constraints across every supplied scenario.

    Scenarios are declared cases. For each route the first failing scenario is
    named; no forecast or completeness claim is implied.
    """
    if not scenarios:
        raise InputError("robustness review requires at least one scenario")
    if len(scenarios) > MAX_SCENARIOS:
        raise InputError(f"robustness review accepts at most {MAX_SCENARIOS} scenarios")
    if len(scenario_labels) != len(scenarios):
        raise InputError("robustness review requires one label per scenario")
    first = scenarios[0]
    for scenario in scenarios[1:]:
        for field in ("send_currency", "receive_currency", "send_precision", "receive_precision", "rounding"):
            if getattr(scenario.transaction, field) != getattr(first.transaction, field):
                raise InputError("robustness review requires matching currencies, precisions, and rounding across scenarios")
    parsed_constraints = _scenario_units(first, constraints)
    route_ids = {route.route_id for scenario in scenarios for route in scenario.routes}
    row_count = sum(len(scenario.routes) for scenario in scenarios) * len(parsed_constraints) + len(route_ids)
    if min_passing_routes is not None:
        min_passing_routes = require_integer(min_passing_routes, "minimum passing routes", minimum=1, maximum=MAX_ROUTES)
        row_count += len(scenarios)
    if row_count > MAX_SENSITIVITY_ROWS:
        raise InputError("robustness review exceeds the row budget; reduce scenarios, routes, or constraints")
    rows: list[dict[str, Any]] = []
    first_failure: dict[str, str] = {}
    first_missing: dict[str, str] = {}
    evaluated_count = dict.fromkeys(route_ids, 0)
    margins: dict[tuple[str, int], list[tuple[Decimal, dict[str, Any]]]] = {}
    coverage_passed = True
    # Derived variants keep the base scenario id. The caller label is the
    # only name that distinguishes those cases; unique ids stay as ids.
    ids_collide = len({scenario.scenario_id for scenario in scenarios}) != len(scenarios)
    for label, scenario in zip(scenario_labels, scenarios, strict=True):
        scenario_name = label if ids_collide else scenario.scenario_id
        passing: list[str] = []
        for absent in route_ids.difference(route.route_id for route in scenario.routes):
            first_missing.setdefault(absent, scenario_name)
        routes = sorted(scenario.routes, key=lambda item: item.route_id)
        for route in routes:
            evaluated_count[route.route_id] += 1
            evaluation = evaluate_route(route, scenario.transaction)
            all_pass = True
            for position, constraint in enumerate(parsed_constraints):
                passed, observed, threshold = _check(constraint, evaluation)
                all_pass = all_pass and passed
                rows.append({
                    "scenario": scenario_name,
                    "route_id": route.route_id,
                    "constraint": constraint["name"],
                    "observed": decimal_text(observed),
                    "threshold": decimal_text(threshold),
                    "satisfied": passed,
                    "unit": constraint["unit"],
                })
                if worst_margin:
                    # Repeated metrics can have different limits. Keep each declaration separate.
                    margins.setdefault((route.route_id, position), []).append((_margin(observed, constraint), rows[-1]))
            if all_pass:
                passing.append(route.route_id)
            elif route.route_id not in first_failure:
                first_failure[route.route_id] = scenario_name
        if min_passing_routes is not None:
            shortfall = max(0, min_passing_routes - len(passing))
            coverage_passed = coverage_passed and shortfall == 0
            rows.append({
                "scenario": scenario_name, "route_id": None, "constraint": "passing_routes",
                "observed": str(len(passing)), "threshold": str(min_passing_routes), "unit": "routes",
                "satisfied": shortfall == 0, "passing_routes": ", ".join(passing), "shortfall": shortfall,
            })
    for observations in margins.values():
        worst = min(value for value, _ in observations)
        for value, row in observations:
            row.update(margin=decimal_text(value), worst_margin=value == worst,
                       evaluated_scenarios=len(observations), supplied_scenarios=len(scenarios))
    for route_id in sorted(route_ids):
        complete = evaluated_count[route_id] == len(scenarios)
        rows.append({
            "scenario": first_failure.get(route_id, "none in the supplied order" if complete else "none among evaluated scenarios"),
            "route_id": route_id,
            "constraint": "first_failing_scenario",
            "observed": None, "threshold": None,
            "satisfied": False if route_id in first_failure else (True if complete else None),
            "evaluated_scenarios": evaluated_count[route_id], "supplied_scenarios": len(scenarios),
            "unit": "scenario order",
        })
        if not complete:
            rows[-1]["first_missing_scenario"] = first_missing[route_id]
    columns = ["scenario", "route_id", "constraint", "observed", "threshold", "satisfied", "unit",
               "evaluated_scenarios", "supplied_scenarios"]
    if first_missing:
        columns.append("first_missing_scenario")
    if worst_margin:
        columns.extend(["margin", "worst_margin"])
    if min_passing_routes is not None:
        columns.extend(["passing_routes", "shortfall"])
    return {"report_version": "corridor-lab.analysis/v1", "analysis": "robustness-review",
            **({"coverage_gate_passed": coverage_passed} if min_passing_routes is not None else {}),
            "scenario_id": first.scenario_id, "fictional": True,
            "columns": columns,
            "rows": rows,
            "scope": "Constraints are evaluated against each declared scenario separately. Scenarios are declared cases, not forecasts; an absent route is not evaluated. Summary satisfaction is null if no constraint failed but the route was absent from any supplied scenario."}
