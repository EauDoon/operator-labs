"""Retention comparisons anchored to stable OTLP trace and span identities.

Counts over a whole export miss a field that moves from one span to another.
This comparison matches spans by ``(traceId, spanId)`` and judges each matched
span on its own. Only numeric JSON locations and contract field metadata leave
this module: identifiers, names and attribute values are never report data.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Any

from tracecanary.canonical import canonical_json, json_pointer
from tracecanary.contract import Contract
from tracecanary.report import ComparisonSummary, Violation

_Field = tuple[str, str]


@dataclass(frozen=True)
class _Context:
    """The retained attributes that every span below one resource or scope shares."""

    path: tuple[str, ...]
    values: dict[str, str]


@dataclass(frozen=True)
class _Span:
    path: tuple[str, ...]
    values: dict[_Field, Counter[str]]
    contexts: dict[str, _Context]


def _values(attributes: list[dict[str, Any]], scope: str, wanted: set[_Field]) -> dict[str, str]:
    """Canonical attribute values, which stay inside this module."""
    return {item["key"]: canonical_json(item["value"]) for item in attributes if (scope, item["key"]) in wanted}


def _index(wanted: set[_Field], payload: dict[str, Any], side: str) -> tuple[dict[_Field, _Span], list[Violation]]:
    spans: dict[_Field, _Span] = {}
    problems: list[Violation] = []

    def unmatched(path: tuple[str, ...], message: str) -> None:
        problems.append(Violation("TC903", json_pointer(path), message))

    for resource_index, group in enumerate(payload["resourceSpans"]):
        group_path = (side, "resourceSpans", str(resource_index))
        resource = _Context(group_path + ("resource",),
                            _values(group["resource"].get("attributes", []), "resource", wanted))
        for scope_index, scope_group in enumerate(group["scopeSpans"]):
            scope_path = group_path + ("scopeSpans", str(scope_index))
            scope = _Context(scope_path + ("scope",),
                             _values(scope_group.get("scope", {}).get("attributes", []), "scope", wanted))
            if side == "baseline" and scope.values and not scope_group["spans"]:
                unmatched(scope.path, "baseline fields belong to no span, so they cannot be compared")
            for span_index, span in enumerate(scope_group["spans"]):
                path = scope_path + ("spans", str(span_index))
                trace_id, span_id = span.get("traceId", ""), span.get("spanId", "")
                # Structural validation checks the hexadecimal shape and rejects
                # duplicates. Matching also needs an identifier that is not zero.
                if not trace_id.strip("0") or not span_id.strip("0"):
                    unmatched(path, "span has no usable traceId and spanId, so it cannot be compared")
                    continue
                values: dict[_Field, Counter[str]] = {}
                holders = [("span", span), *(("event", event) for event in span.get("events", [])),
                           *(("link", link) for link in span.get("links", []))]
                for name, holder in holders:
                    for key, value in _values(holder.get("attributes", []), name, wanted).items():
                        values.setdefault((name, key), Counter())[value] += 1
                spans[(trace_id.casefold(), span_id.casefold())] = _Span(path, values, {"resource": resource, "scope": scope})
        if side == "baseline" and resource.values and not any(item["spans"] for item in group["scopeSpans"]):
            unmatched(resource.path, "baseline fields belong to no span, so they cannot be compared")
    if side == "baseline" and not spans and not problems:
        unmatched(("baseline", "resourceSpans"), "baseline has no spans to compare")
    return spans, problems


def compare_span_retention(
    contract: Contract, baseline: dict[str, Any], candidate: dict[str, Any],
) -> tuple[list[Violation], ComparisonSummary]:
    """Compare validated payloads without relying on their array ordering.

    Resource and instrumentation-scope fields are checked in each matched
    span's context. Event and link fields are counted within their owning
    span. New spans are permitted, but cannot compensate for a missing
    baseline span or for the fields it kept.
    """
    wanted = {(field.scope, field.key) for field in contract.required_retained_fields}
    before, before_problems = _index(wanted, baseline, "baseline")
    after, after_problems = _index(wanted, candidate, "candidate")
    if before_problems or after_problems:
        return before_problems + after_problems, {"mode": "span_identity", "comparable": False}
    matched = before.keys() & after.keys()
    findings: list[Violation] = []
    # Many spans share one context, so report each loss in it once.
    seen: set[tuple[str, tuple[str, ...], str, str]] = set()

    def add(code: str, path: tuple[str, ...], message: str, scope: str, key: str) -> None:
        if (code, path, scope, key) not in seen:
            seen.add((code, path, scope, key))
            findings.append(Violation(code, json_pointer(path), message, key=key, scope=scope))

    for identity, previous in before.items():
        current = after.get(identity)
        if current is None:
            findings.append(Violation("TC008", json_pointer(previous.path), "baseline span is absent from the candidate"))
            continue
        for field in contract.required_retained_fields:
            if field.scope in previous.contexts:
                context = current.contexts[field.scope]
                path = context.path
                expected = Counter([previous.contexts[field.scope].values[field.key]] if field.key in previous.contexts[field.scope].values else [])
                actual = Counter([context.values[field.key]] if field.key in context.values else [])
            else:
                path = current.path
                expected = previous.values.get((field.scope, field.key), Counter())
                actual = current.values.get((field.scope, field.key), Counter())
            if actual.total() < expected.total():
                add("TC005", path, "matched span kept fewer required operational fields than the baseline", field.scope, field.key)
            if field.preserve_value and expected - actual:
                add("TC009", path, "matched span lost or changed a required operational value", field.scope, field.key)
    return findings, {
        "mode": "span_identity", "comparable": True,
        "baseline_spans": len(before), "candidate_spans": len(after), "matched_spans": len(matched),
        "removed_spans": len(before) - len(matched), "added_spans": len(after) - len(matched),
    }
