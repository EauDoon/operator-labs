"""Portable cohort designs for fictional payment-route research."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from decimal import Decimal

from .canonical import (
    InputError, decimal_text, local_decimal_context, require_decimal, require_identifier,
    require_keys, require_object,
)
from .scenario import Scenario, parse_scenario


VERSION = "corridor-lab.study/v1"
MAX_CASES = 32
MAX_POLICIES = 24
MAX_TRANSFERS = 16
MAX_CASE_OUTCOMES = 8192


def _object(value, fields, path):
    obj = require_object(value, path)
    require_keys(obj, set(fields), set(), path)
    return obj


def _directory(value, maximum, path):
    obj = require_object(value, path)
    if not 1 <= len(obj) <= maximum:
        raise InputError(f"{path} must contain 1 to {maximum} entries")
    for key in obj:
        require_identifier(key, path)
    return obj


def _scenario_document(raw, scenario, *, legacy_numbers=False):
    # Validate before converting any external Decimal. Keep exponent notation
    # accepted by v1's significant-digit limits, including a value like 1e18.
    def portable(item):
        if isinstance(item, (int, Decimal)) and not isinstance(item, bool):
            if legacy_numbers and item == int(item):
                return int(item)
            return str(item)
        if isinstance(item, dict):
            return {key: portable(value) for key, value in item.items()}
        if isinstance(item, list):
            return [portable(value) for value in item]
        return item

    result = portable(raw)
    result["transaction"]["send_precision"] = scenario.transaction.send_precision
    result["transaction"]["receive_precision"] = scenario.transaction.receive_precision
    return result


def _baseline(raw):
    scenario = parse_scenario(raw)
    if not scenario.routes or scenario.objective is None:
        raise InputError("study needs embedded routes and an objective with guardrails")
    return scenario


def starter(raw):
    scenario = _baseline(raw)
    route_ids = [route.route_id for route in scenario.routes]
    return {
        "version": VERSION,
        "baseline": _scenario_document(raw, scenario),
        "cases": {
            "control": {"weight": "0.5", "transfers": []},
            "stress": {"weight": "0.5", "transfers": []},
        },
        "policies": {
            "current": dict.fromkeys(("control", "stress"), route_ids[0]),
            "proposed": dict.fromkeys(("control", "stress"), route_ids[-1]),
        },
    }


def _apply_transfer(routes, value):
    fields = ("route", "from", "to", "mass")
    item = _object(value, fields, "transfer")
    for key in fields[:3]:
        require_identifier(item[key], f"transfer.{key}")
    mass = require_decimal(item["mass"], "transfer.mass", positive=True, maximum=Decimal(1))
    if item["route"] not in routes:
        raise InputError("transfer route does not exist")
    outcomes = {row["outcome_id"]: row for row in routes[item["route"]]["outcomes"]}
    source, target = item["from"], item["to"]
    if source == target or source not in outcomes or target not in outcomes:
        raise InputError("transfer requires two distinct existing outcomes")
    available = Decimal(outcomes[source]["probability"])
    if mass >= available:
        raise InputError("transfer must leave positive probability at its source")
    with local_decimal_context():
        outcomes[source]["probability"] = decimal_text(available - mass)
        outcomes[target]["probability"] = decimal_text(Decimal(outcomes[target]["probability"]) + mass)
    return {**item, "mass": decimal_text(mass)}


@dataclass
class Study:
    document: dict
    cases: dict[str, Scenario]
    weights: dict[str, Decimal]


def load_design(raw) -> Study:
    item = _object(raw, ("version", "baseline", "cases", "policies"), "study")
    if item["version"] != VERSION:
        raise InputError("unsupported study version")
    baseline = _baseline(item["baseline"])
    template = _scenario_document(item["baseline"], baseline)
    cases = _directory(item["cases"], MAX_CASES, "study.cases")
    policies = _directory(item["policies"], MAX_POLICIES, "study.policies")
    if len(cases) * sum(len(route.outcomes) for route in baseline.routes) > MAX_CASE_OUTCOMES:
        raise InputError("study exceeds case/outcome budget")
    scenarios = {}
    weights = {}
    definitions = {}
    for name, case in sorted(cases.items()):
        _object(case, ("weight", "transfers"), f"case {name}")
        weights[name] = require_decimal(case["weight"], "case.weight", positive=True, maximum=Decimal(1))
        if not isinstance(case["transfers"], list) or len(case["transfers"]) > MAX_TRANSFERS:
            raise InputError(f"case transfers must be a list of at most {MAX_TRANSFERS}")
        document = deepcopy(template)
        routes = {row["route_id"]: row for row in document["routes"]}
        transfers = [_apply_transfer(routes, transfer) for transfer in case["transfers"]]
        scenarios[name] = parse_scenario(document)
        definitions[name] = {"weight": decimal_text(weights[name]), "transfers": transfers}
    with local_decimal_context():
        if sum(weights.values()) != 1:
            raise InputError("case weights must sum exactly to one")
    route_ids = {route.route_id for route in baseline.routes}
    for policy, assignments in policies.items():
        _object(assignments, cases, f"policy {policy}")
        for route_id in assignments.values():
            require_identifier(route_id, "assigned route")
            if route_id not in route_ids:
                raise InputError(f"unknown route in policy {policy}")
    design = {"version": VERSION, "baseline": template, "cases": definitions, "policies": deepcopy(policies)}
    return Study(design, scenarios, weights)


def materialize(study, case):
    if case not in study.cases:
        raise InputError("unknown case")
    document = deepcopy(study.document["baseline"])
    routes = {row["route_id"]: row for row in document["routes"]}
    for transfer in study.document["cases"][case]["transfers"]:
        _apply_transfer(routes, transfer)
    return document


def revise(study, args):
    """Return an independently valid revision. Never modify the prior design."""
    design = deepcopy(study.document)
    if args.case not in study.cases:
        raise InputError("unknown case")
    case = design["cases"][args.case]
    if args.action == "split":
        require_identifier(args.new_case, "new case")
        if args.new_case in study.cases:
            raise InputError("new case already exists")
        weight = require_decimal(args.weight, "split weight", positive=True)
        if weight >= study.weights[args.case]:
            raise InputError("split must leave positive weight in the source case")
        with local_decimal_context():
            case["weight"] = decimal_text(study.weights[args.case] - weight)
        design["cases"][args.new_case] = {**deepcopy(case), "weight": decimal_text(weight)}
        for assignments in design["policies"].values():
            assignments[args.new_case] = assignments[args.case]
    elif args.action == "transfer":
        case["transfers"].append({"route": args.route, "from": args.source,
                                  "to": args.target, "mass": args.mass})
    else:
        if args.policy not in design["policies"]:
            raise InputError("unknown policy")
        design["policies"][args.policy][args.case] = args.route
    return load_design(design).document
