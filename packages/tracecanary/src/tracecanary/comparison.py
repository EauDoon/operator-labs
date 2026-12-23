"""Baseline-to-candidate retained-field regression checks."""

from __future__ import annotations

from collections import Counter
from typing import Any

from tracecanary.contract import Contract, require_comparison_mode
from tracecanary.identity import compare_span_retention
from tracecanary.otlp import iter_attributes
from tracecanary.report import (
    Report,
    Status,
    Violation,
    ViolationDict,
    build_report,
    ensure_values_absent,
)


def diff_traces(contract: Contract, baseline: dict[str, Any], candidate: dict[str, Any]) -> Report:
    """Compare a candidate with a contract-satisfying baseline.

    The contract's ``comparison_mode`` selects how: field counts over the
    whole export (``aggregate``), or each span matched by its identifiers
    (``span_identity``).
    """
    require_comparison_mode(contract.comparison_mode, contract.required_retained_fields)
    baseline_report = _without_mode(contract, baseline)
    if baseline_report["status"] != "pass":
        canary_values = tuple(canary.value for canary in contract.canaries)
        report = build_report(
            contract.contract_version,
            "unresolved",
            [Violation("TC900", "", "baseline does not satisfy the contract")],
            mode="diff",
            redacted_values=canary_values,
        )
        ensure_values_absent(report, canary_values)
        return report
    candidate_report = _without_mode(contract, candidate)
    violations = [Violation(**_violation_kwargs(item)) for item in candidate_report["violations"]]
    comparison = None
    if contract.comparison_mode == "span_identity":
        findings, comparison = compare_span_retention(contract, baseline, candidate)
        violations.extend(findings)
    else:
        violations.extend(_count_losses(contract, baseline, candidate))
    status: Status = "pass" if not violations else "regression"
    if comparison is not None and not comparison["comparable"]:
        status = "unresolved"
    canary_values = tuple(canary.value for canary in contract.canaries)
    report = build_report(
        contract.contract_version,
        status,
        violations,
        mode="diff",
        redacted_values=canary_values,
    )
    if comparison is not None:
        report["comparison"] = comparison
    ensure_values_absent(report, canary_values)
    return report


def _count_losses(contract: Contract, baseline: dict[str, Any], candidate: dict[str, Any]) -> list[Violation]:
    baseline_counts = _retained_counts(contract, baseline)
    candidate_counts = _retained_counts(contract, candidate)
    return [
        Violation("TC005", "", "candidate retained fewer required operational fields than baseline", key=field.key, scope=field.scope)
        for field in contract.required_retained_fields
        if candidate_counts[(field.scope, field.key)] < baseline_counts[(field.scope, field.key)]
    ]


def _without_mode(contract: Contract, payload: dict[str, Any]) -> Report:
    from tracecanary.checker import check_trace

    return check_trace(contract, payload)


def _retained_counts(contract: Contract, payload: dict[str, Any]) -> Counter[tuple[str, str]]:
    wanted = {(field.scope, field.key) for field in contract.required_retained_fields}
    return Counter((attribute.scope, attribute.key) for attribute in iter_attributes(payload) if (attribute.scope, attribute.key) in wanted)


def _violation_kwargs(item: ViolationDict) -> dict[str, str | None]:
    return {
        "code": item["code"],
        "path": item["path"],
        "message": item["message"],
        "label": item.get("label"),
        "category": item.get("category"),
        "key": item.get("key"),
        "scope": item.get("scope"),
    }
