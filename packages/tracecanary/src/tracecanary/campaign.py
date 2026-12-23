"""Synthetic regression campaigns over declared projects and selections.

A campaign runs the existing checkers and batch logic in one bounded pass
and reports each phase with its separate meaning: contract validity, canary
exercise in the positive control, baseline validity, candidate privacy and
retention findings, a bounded batch phase, and configured coverage gates.
Canary values never enter any campaign output; every phase reuses the
value-free report builders, and the combined document is checked again
before it is returned.

Baseline safeguards: a baseline that does not pass the contract is never
used, and promotion is an explicit, validated action. Nothing here blesses
a failing candidate or implies entity identity.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any

from tracecanary import __version__
from tracecanary.batching import run_batch
from tracecanary.canonical import InputError, load_json
from tracecanary.checker import check_trace
from tracecanary.comparison import diff_traces
from tracecanary.contract import Contract
from tracecanary.inspection import (
    control_check,
    coverage_gate,
    population_gate,
    population_gate_configured,
    require_population_gate,
)
from tracecanary.otlp import OtlpError, validate_trace
from tracecanary.report import Report, Status, ensure_object_values_absent

CAMPAIGN_VERSION = "tracecanary.campaign/v1"
EVIDENCE_VERSION = "tracecanary.evidence/v1"
EVIDENCE_MEANING = (
    "Deterministic value-free evidence for a synthetic regression campaign. "
    "Canary values, contracts, and trace inputs are not bundled; hashes of "
    "protected values are not treated as anonymization. Detection is bounded "
    "by the declared contract and does not claim absence of all sensitive data."
)
STATUS_RANK: dict[str, int] = {"pass": 0, "regression": 1, "unresolved": 2, "skipped": -1}


def _combined(statuses: list[str]) -> Status:
    worst = max(statuses, key=lambda status: STATUS_RANK.get(status, 2)) if statuses else "pass"
    return "unresolved" if worst == "unresolved" else "regression" if worst == "regression" else "pass"


def _phase(status: Status, report: Report | None = None, *, detail: dict[str, Any] | None = None) -> dict[str, Any]:
    phase: dict[str, Any] = {"status": status}
    if report is not None:
        phase["violations"] = list(report["violations"])
        phase["finding_counts"] = dict(sorted(Counter(item["code"] for item in report["violations"]).items()))
    if detail:
        phase.update(detail)
    return phase


def _load_payload(path: Path, contract: Contract) -> dict[str, Any]:
    payload = load_json(path, max_bytes=contract.max_input_bytes, max_depth=contract.max_nesting)
    validate_trace(payload)
    return payload


def baseline_is_valid(contract: Contract, payload: dict[str, Any]) -> bool:
    try:
        return check_trace(contract, payload, mode="check")["status"] == "pass"
    except (InputError, ValueError, OtlpError):
        return False


def run_campaign(
    contract: Contract,
    *,
    control_payload: dict[str, Any] | None = None,
    baseline_payload: dict[str, Any] | None = None,
    candidates: list[tuple[str, Path]] | None = None,
    batch: Path | None = None,
    batch_recursive: bool = False,
    batch_include_paths: bool = False,
    batch_minimum_ratio: str | None = None,
    minimum_ratio: str | None = None,
    population_scope: str | None = None,
    population_minimum: int | None = None,
) -> dict[str, Any]:
    """Run one bounded campaign from loaded inputs and return a value-free report.

    ``candidates`` pairs stable labels (names or opt-in relative paths) with
    candidate file paths; each is loaded with the contract bounds. The batch
    phase reuses the bounded batch engine directly.
    """
    phases: dict[str, Any] = {}
    statuses: list[str] = []

    phases["contract"] = _phase("pass", detail={"contract_version": contract.contract_version})
    statuses.append("pass")

    if control_payload is not None:
        control_report = control_check(contract, control_payload)
        phases["control"] = _phase(control_report["status"], control_report, detail={
            "meaning": "PASS confirms the unsanitized synthetic control exercised every declared canary; it is not a privacy pass",
        })
        statuses.append(control_report["status"])
    else:
        phases["control"] = {"status": "skipped", "meaning": "no positive control was configured"}

    baseline_usable = False
    if baseline_payload is not None:
        baseline_report = check_trace(contract, baseline_payload, mode="check")
        if baseline_report["status"] != "pass":
            phases["baseline"] = _phase("unresolved", baseline_report, detail={
                "meaning": "a baseline that does not satisfy the contract is never used and never silently replaced",
            })
            statuses.append("unresolved")
        else:
            phases["baseline"] = _phase("pass", baseline_report)
            statuses.append("pass")
            baseline_usable = True
    else:
        phases["baseline"] = {"status": "skipped", "meaning": "no baseline was configured; candidates run standalone checks"}

    gate_enabled = population_gate_configured(population_scope, population_minimum)
    if gate_enabled:
        require_population_gate(population_scope, population_minimum)
    candidate_items: list[dict[str, Any]] = []
    gate_items: list[dict[str, Any]] = []
    gate_violations: list[dict[str, Any]] = []
    for index, (label, path) in enumerate(candidates or [], start=1):
        identifier = f"candidate-{index:04d}"
        try:
            payload = _load_payload(path, contract)
            if minimum_ratio is not None:
                report = coverage_gate(contract, payload, minimum_ratio)
            elif baseline_usable:
                report = diff_traces(contract, baseline_payload, payload)
            else:
                report = check_trace(contract, payload, mode="campaign")
        except (InputError, ValueError, OtlpError):
            candidate_items.append({
                "id": identifier, "label": label, "status": "unresolved",
                "violations": [], "finding_counts": {},
            })
            statuses.append("unresolved")
            if gate_enabled:
                # The candidate phase records this file as unresolved, and the
                # gate cannot be evaluated on it either.
                gate_items.append({"id": identifier, "label": label, "status": "unresolved"})
            continue
        candidate_items.append({
            "id": identifier, "label": label, "status": report["status"],
            "violations": list(report["violations"]),
            "finding_counts": dict(sorted(Counter(item["code"] for item in report["violations"]).items())),
        })
        statuses.append(report["status"])
        if gate_enabled:
            # population_gate repeats the privacy checks. Those findings
            # already belong to this candidate, so only TC013 is kept here;
            # copying the rest used to count every privacy finding twice.
            try:
                gate = population_gate(contract, payload, population_scope, population_minimum)
            except (InputError, ValueError, OtlpError):
                gate_items.append({"id": identifier, "label": label, "status": "unresolved"})
                continue
            population = [item for item in gate["violations"] if item["code"] == "TC013"]
            gate_violations.extend(population)
            gate_items.append({"id": identifier, "label": label, "status": "regression" if population else "pass"})
    candidate_status = _combined([item["status"] for item in candidate_items]) if candidate_items else "skipped"
    candidate_counts: Counter = Counter()
    for item in candidate_items:
        for code, count in item["finding_counts"].items():
            candidate_counts[code] += count
    phases["candidates"] = {
        "status": candidate_status,
        "items": candidate_items,
        "count": len(candidate_items),
        "finding_counts": dict(sorted(candidate_counts.items())),
        "meaning": "each candidate keeps its own privacy, retention, and coverage findings",
        "mode": "coverage-gate" if minimum_ratio is not None else "baseline-diff" if baseline_usable else "standalone-check",
    }
    if candidate_status != "skipped":
        statuses.append(candidate_status)

    if gate_items:
        gate_status = _combined([item["status"] for item in gate_items])
        phases["population_gate"] = {
            "status": gate_status,
            "items": gate_items,
            "violations": gate_violations,
            "finding_counts": dict(sorted(Counter(item["code"] for item in gate_violations).items())),
            "scope": population_scope,
            "minimum": population_minimum,
            "meaning": (
                "population requirement on every named candidate; privacy findings stay in the candidates phase; "
                "batch files are gated in the batch phase"
            ),
        }
        statuses.append(gate_status)

    if batch is not None:
        batch_report = run_batch(contract, batch, batch_recursive, batch_include_paths, None,
                                 coverage=True, minimum_ratio=batch_minimum_ratio,
                                 population_scope=population_scope if gate_enabled else None,
                                 population_minimum=population_minimum if gate_enabled else None)
        phases["batch"] = {
            "status": batch_report["status"],
            "item_count": len(batch_report["items"]),
            "statuses": dict(sorted(Counter(item["status"] for item in batch_report["items"]).items())),
            "batch_version": batch_report["batch_version"],
            "meaning": "bounded directory enumeration with per-file results and unresolved precedence",
        }
        if "coverage_summary" in batch_report:
            phases["batch"]["coverage_summary"] = batch_report["coverage_summary"]
        statuses.append(batch_report["status"])

    status = _combined(statuses)
    totals: Counter = Counter()
    for phase in phases.values():
        for code, count in phase.get("finding_counts", {}).items():
            totals[code] += count
    campaign: dict[str, Any] = {
        "campaign_version": CAMPAIGN_VERSION,
        "contract_version": contract.contract_version,
        "status": status,
        "phases": phases,
        "summary": {"finding_counts": dict(sorted(totals.items()))},
        "required_fields": [
            {"scope": field.scope, "key": field.key} | ({"preserve_value": True} if field.preserve_value else {})
            for field in contract.required_retained_fields
        ],
        "coverage": {
            "minimum_ratio": minimum_ratio,
            "population_scope": population_scope,
            "population_minimum": population_minimum,
            # The batch phase's own per-file threshold; null without a batch phase.
            "batch_minimum_ratio": batch_minimum_ratio if batch is not None else None,
        },
    }
    if contract.comparison_mode != "aggregate":
        campaign["comparison_mode"] = contract.comparison_mode
    ensure_object_values_absent(campaign, tuple(canary.value for canary in contract.canaries))
    return campaign


def campaign_summary(campaign: dict[str, Any]) -> dict[str, Any]:
    """A deterministic, value-free digest safe to save explicitly.

    The digest records the compatibility identity a later comparison needs:
    contract version, required-field identity (scope and key pairs — contract
    keys are not protected values), and the configured thresholds. Canary
    values never appear.
    """
    return {
        "summary_version": "tracecanary.campaign-summary/v1",
        "contract_version": campaign["contract_version"],
        "campaign_status": campaign["status"],
        "phases": {
            name: {"status": phase["status"], "finding_counts": phase.get("finding_counts", {})}
            for name, phase in campaign["phases"].items()
            if isinstance(phase, dict)
        },
        "candidate_count": campaign["phases"]["candidates"].get("count", 0),
        "compatibility": _compatibility_identity(campaign),
    }


def campaign_evidence(campaign: dict[str, Any]) -> dict[str, Any]:
    """The value-free tracecanary.evidence/v1 document for a finished campaign.

    It bundles the campaign summary, the configured thresholds it records,
    the tool version, and the standing meaning. It never contains canary
    values, contracts, or trace inputs, and it is not a privacy guarantee.
    The CLI (``campaign run --save-evidence``) and the desktop share it.
    """
    return {
        "evidence_version": EVIDENCE_VERSION,
        "tool": {"name": "tracecanary", "version": __version__},
        "summary": campaign_summary(campaign),
        "meaning": EVIDENCE_MEANING,
    }


def _compatibility_identity(campaign: dict[str, Any]) -> dict[str, Any]:
    fields = []
    for field in campaign.get("required_fields", []):
        if isinstance(field, dict):
            entry = {"scope": field.get("scope", ""), "key": field.get("key", "")}
            if field.get("preserve_value"):
                entry["preserve_value"] = True
            fields.append(entry)
        else:
            fields.append({"scope": getattr(field, "scope", ""), "key": getattr(field, "key", "")})
    identity = {
        "required_fields": fields,
        "coverage": dict(campaign.get("coverage", {})),
    }
    # Recorded only when it is set, so other summaries keep their exact bytes.
    if "comparison_mode" in campaign:
        identity["comparison_mode"] = campaign["comparison_mode"]
    return identity


def render_campaign_human(campaign: dict[str, Any]) -> str:
    """Value-free campaign rendering shared by the CLI and the desktop."""
    lines = [f"TraceCanary campaign: {campaign['status'].upper()} (contract {campaign['contract_version']})"]
    meanings = {
        "control": "control pass confirms canary exercise, not a privacy pass",
        "baseline": "a failing baseline is never used",
        "candidates": "per-candidate findings with separate privacy and retention meanings",
        "batch": "bounded directory enumeration with per-file results",
        "population_gate": "explicit population requirement",
    }
    for name, phase in campaign["phases"].items():
        counts = phase.get("finding_counts", {})
        counts_text = f"; findings {dict(sorted(counts.items()))}" if counts else ""
        meaning = meanings.get(name)
        lines.append(f"- {name}: {phase['status']}{counts_text}" + (f" ({meaning})" if meaning else ""))
    totals = campaign.get("summary", {}).get("finding_counts", {})
    if totals:
        lines.append(f"Total finding counts by value-free code: {dict(sorted(totals.items()))}")
    lines.append("Canary values never appear in this report.")
    return "\n".join(lines) + "\n"


def render_comparison_human(comparison: dict[str, Any]) -> str:
    lines = [
        f"TraceCanary campaign comparison: {comparison['campaign_status_change'][0]} -> {comparison['campaign_status_change'][1]}",
        f"Contract version: {comparison['contract_version']}",
    ]
    for name, phase in comparison["phases"].items():
        lines.append(f"{name}: {phase['baseline_status']} -> {phase['candidate_status']}")
        for label in ("persistent_findings", "resolved_findings", "new_findings"):
            counts = phase[label]
            if counts:
                rendered = ", ".join(f"{code} x{count}" for code, count in counts.items())
                lines.append(f"  {label.replace('_', ' ')}: {rendered}")
    lines.append("Finding codes are aggregated by value-free code; no entity identity or causal attribution is implied.")
    gate = comparison.get("gate")
    if isinstance(gate, dict):
        lines.append(f"Gate: {gate['status'].upper()}")
        lines.extend(f"  - {reason}" for reason in gate["reasons"])
    return "\n".join(lines) + "\n"


def _require_summary_shape(summary: dict[str, Any], label: str) -> None:
    """Reject a damaged summary as unresolved instead of failing mid-comparison.

    Absent optional parts keep their defaults; present parts must have the
    shape ``campaign_summary`` writes. Messages name the part, never a value.
    """

    def fail(part: str) -> None:
        raise InputError(f"campaign comparison requires well-formed saved summaries: the {label} summary has a malformed {part}")

    for key in ("contract_version", "campaign_status"):
        if key in summary and not isinstance(summary[key], str):
            fail(key)
    phases = summary.get("phases", {})
    if not isinstance(phases, dict):
        fail("phases object")
    for phase in phases.values():
        if not isinstance(phase, dict) or not isinstance(phase.get("status", ""), str):
            fail("phase")
        counts = phase.get("finding_counts", {})
        if not isinstance(counts, dict) or not all(
            isinstance(code, str) and type(count) is int for code, count in counts.items()
        ):
            fail("finding_counts")
    identity = summary.get("compatibility") or {}
    if not isinstance(identity, dict):
        fail("compatibility object")
    fields = identity.get("required_fields") or []
    if not isinstance(fields, list) or not all(isinstance(field, dict) for field in fields):
        fail("required_fields list")
    if not isinstance(identity.get("coverage") or {}, dict):
        fail("coverage object")


def _coverage_identity(identity: dict[str, Any]) -> dict[str, Any]:
    """The coverage settings a comparison must match.

    Summaries saved before 0.4.0 did not record the batch per-file
    threshold; a missing key counts as null, so they still compare with a
    summary whose campaign had no batch threshold.
    """
    coverage = dict(identity.get("coverage") or {})
    coverage.setdefault("batch_minimum_ratio", None)
    return coverage


GATE_RANK = {"pass": 0, "regression": 1, "unresolved": 2}


def _gate(baseline_summary: dict[str, Any], candidate_summary: dict[str, Any]) -> dict[str, Any]:
    """Decide the CI gate for a comparison, with value-free reasons.

    A reason names a phase and a status or finding code, never a value:
    the campaign or a phase status worsened (pass < regression <
    unresolved); a phase that ran in the baseline is absent or skipped in
    the candidate, because fewer checks is not a pass; a finding code is
    new in a phase; or a persistent code's count increased. A phase that
    was absent or skipped in the baseline is judged by its own status and
    findings. An unresolved candidate campaign is unresolved even when the
    baseline was unresolved too: an unknown outcome is never a pass.
    """
    reasons: list[str] = []
    before_status = baseline_summary.get("campaign_status", "absent")
    after_status = candidate_summary.get("campaign_status", "absent")
    if GATE_RANK.get(after_status, 2) > GATE_RANK.get(before_status, 2):
        reasons.append(f"campaign: {before_status} -> {after_status}")
    before_phases = baseline_summary.get("phases", {})
    after_phases = candidate_summary.get("phases", {})
    for name in sorted(set(before_phases) | set(after_phases)):
        before = before_phases.get(name, {})
        after = after_phases.get(name, {})
        old_status = before.get("status", "absent")
        new_status = after.get("status", "absent")
        old_ran = old_status in GATE_RANK
        new_ran = new_status in GATE_RANK
        if old_ran and not new_ran:
            reasons.append(f"{name}: {old_status} -> {new_status}")
        elif new_ran and GATE_RANK[new_status] > (GATE_RANK[old_status] if old_ran else 0):
            reasons.append(f"{name}: {old_status} -> {new_status}")
        old_counts = before.get("finding_counts", {}) if old_ran else {}
        new_counts = after.get("finding_counts", {}) if new_ran else {}
        for code in sorted(new_counts):
            if code not in old_counts:
                reasons.append(f"{name}: new {code} x{new_counts[code]}")
            elif new_counts[code] > old_counts[code]:
                reasons.append(f"{name}: {code} {old_counts[code]} -> {new_counts[code]}")
    if after_status == "unresolved":
        status = "unresolved"
    else:
        status = "regression" if reasons else "pass"
    return {"status": status, "reasons": reasons}


def compare_summaries(
    baseline_summary: dict[str, Any],
    candidate_summary: dict[str, Any],
    *,
    gate: bool = False,
) -> dict[str, Any]:
    """Compare two saved campaign summaries with strict compatibility checks.

    Findings are aggregated by value-free code. A code present in both is
    persistent, one only in the baseline is resolved, and one only in the
    candidate is new. Nothing implies matched entity identity or causal
    attribution, and incompatible summaries are unsupported rather than
    compared loosely. ``gate`` adds a ``gate`` verdict (see ``_gate``) for
    ``campaign compare --fail-on-regression``; without it the comparison is
    exactly as before.
    """
    for summary in (baseline_summary, candidate_summary):
        if not isinstance(summary, dict) or summary.get("summary_version") != "tracecanary.campaign-summary/v1":
            raise InputError("campaign comparison requires two saved tracecanary.campaign-summary/v1 documents")
    _require_summary_shape(baseline_summary, "baseline")
    _require_summary_shape(candidate_summary, "candidate")
    if baseline_summary.get("contract_version") != candidate_summary.get("contract_version"):
        raise InputError("campaign comparison requires the same contract version in both summaries")
    baseline_identity = baseline_summary.get("compatibility") or {}
    candidate_identity = candidate_summary.get("compatibility") or {}
    baseline_fields = baseline_identity.get("required_fields") or []
    candidate_fields = candidate_identity.get("required_fields") or []
    if [dict(field) for field in baseline_fields] != [dict(field) for field in candidate_fields]:
        raise InputError(
            "campaign comparison is unsupported: the summaries declare different required retained fields "
            "(identity is scope plus key); run both campaigns with the same contract"
        )
    if baseline_identity.get("comparison_mode", "aggregate") != candidate_identity.get("comparison_mode", "aggregate"):
        raise InputError(
            "campaign comparison is unsupported: the summaries used different comparison modes; "
            "run both campaigns with the same contract"
        )
    if _coverage_identity(baseline_identity) != _coverage_identity(candidate_identity):
        raise InputError(
            "campaign comparison is unsupported: the summaries were run with different coverage thresholds "
            "(including the batch per-file threshold) or population definitions; rerun one of the campaigns "
            "with matching configuration"
        )
    phases: dict[str, Any] = {}
    for name in sorted(set(baseline_summary.get("phases", {})) | set(candidate_summary.get("phases", {}))):
        before = baseline_summary.get("phases", {}).get(name, {})
        after = candidate_summary.get("phases", {}).get(name, {})
        old_counts = dict(before.get("finding_counts", {}))
        new_counts = dict(after.get("finding_counts", {}))
        phases[name] = {
            "baseline_status": before.get("status", "absent"),
            "candidate_status": after.get("status", "absent"),
            "persistent_findings": {code: new_counts[code] for code in sorted(set(old_counts) & set(new_counts))},
            "resolved_findings": {code: old_counts[code] for code in sorted(set(old_counts) - set(new_counts))},
            "new_findings": {code: new_counts[code] for code in sorted(set(new_counts) - set(old_counts))},
        }
    comparison = {
        "comparison_version": "tracecanary.campaign-comparison/v1",
        "contract_version": baseline_summary.get("contract_version", ""),
        "campaign_status_change": [baseline_summary.get("campaign_status", "absent"), candidate_summary.get("campaign_status", "absent")],
        "compatibility": {
            "required_fields": baseline_identity.get("required_fields", []),
            "coverage": baseline_identity.get("coverage", {}),
        } | ({"comparison_mode": baseline_identity["comparison_mode"]} if "comparison_mode" in baseline_identity else {}),
        "phases": phases,
        "meaning": "finding codes are aggregated by value-free code; no entity identity or causal attribution is implied",
    }
    if gate:
        comparison["gate"] = _gate(baseline_summary, candidate_summary)
    return comparison
