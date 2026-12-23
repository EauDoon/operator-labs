"""What each finding code means and what to do about it.

Reports carry only the code and a short message. This one table feeds the
``explain`` command, the HTML report, the SARIF rules and the desktop app.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Finding:
    code: str
    title: str
    meaning: str
    next_step: str


FINDINGS = {item.code: item for item in (
    Finding("TC001", "Synthetic canary survived",
            "An exact synthetic canary from the contract is still in the export.",
            "Redact or drop the field at the reported path in the exporter or collector processor, then export again."),
    Finding("TC002", "Forbidden attribute key",
            "An attribute uses a key, or a key prefix, that the contract forbids.",
            "Remove the attribute before export. If the key is safe to keep, change the contract and record why."),
    Finding("TC003", "Forbidden path has a value",
            "A path prefix that the contract forbids reaches a value.",
            "Drop the whole branch at the reported path. Removing one leaf can leave its siblings behind."),
    Finding("TC004", "Required field missing",
            "An operational field that the contract requires is absent from an entity.",
            "Check whether a redaction rule is too broad. Keep the field, or remove the requirement from the contract."),
    Finding("TC005", "Fewer required fields than the baseline",
            "The candidate keeps fewer required fields than a baseline that passes.",
            "Compare the two pipeline configurations. Run retention-matrix to locate the entities that lost the field."),
    Finding("TC006", "Batch item not validated",
            "One file in the batch is not a trace export this contract can check, so its result is unresolved.",
            "Fix or remove the file. An unresolved item is never a pass."),
    Finding("TC007", "File has no counterpart",
            "A file is in only one of the two compared directories, so its result is unresolved.",
            "Export the missing file, or remove the extra one, so that both directories hold the same names."),
    Finding("TC008", "Baseline span is gone",
            "A span of the baseline, matched by traceId and spanId, is not in the candidate.",
            "Check sampling and filters. A new span never makes up for a lost one."),
    Finding("TC009", "Required value changed",
            "A field that the contract marks with preserve_value has another value, or none, in a matched span.",
            "Find the transform that rewrites the field. If the change is right, take a new baseline."),
    Finding("TC010", "Contract contradicts itself",
            "A field is both required and forbidden, by its key or a key prefix.",
            "Decide which rule is right and remove the other one from the contract."),
    Finding("TC011", "Coverage below the minimum",
            "The share of entities that carry a required field is below the ratio you set.",
            "Run retention-matrix to list the entities without the field, then fix the pipeline or the ratio."),
    Finding("TC012", "Coverage rate fell",
            "The candidate keeps a required field on a smaller share of entities than the baseline.",
            "Compare both denominators first. A larger population can lower the rate with no field removed."),
    Finding("TC013", "Too few entities",
            "The export holds fewer entities of this scope than the minimum you set.",
            "Check sampling and filters, and confirm that the export covers the workload you meant to test."),
    Finding("TC014", "Telemetry was dropped",
            "The export declares dropped attributes, events or links, and the check requires zero.",
            "Raise the SDK or collector limits that caused the drop, then export again."),
    Finding("TC900", "Baseline does not pass",
            "The baseline breaks the contract itself, so a comparison with it proves nothing.",
            "Run check on the baseline and fix its findings, then compare again."),
    Finding("TC901", "Coverage cannot be judged",
            "There are no required fields, no entities to count, or no valid baseline.",
            "Add required fields to the contract, or use an export that contains the required scopes."),
    Finding("TC902", "Canary not exercised",
            "The unsanitized control does not contain a canary, so a later pass would prove nothing about it.",
            "Put the canary into the synthetic workload, export it without redaction, and run control-check again."),
    Finding("TC903", "Spans cannot be matched",
            "A span has no usable traceId and spanId, or the baseline has no spans, so the comparison is unresolved.",
            "Export the same synthetic traces with their identifiers for both sides, or use comparison_mode aggregate."),
)}


def explain(code: str) -> Finding | None:
    return FINDINGS.get(code.strip().upper())


def render_findings(items: list[Finding]) -> str:
    """Render the meaning and next step of each code as plain text."""
    return "\n".join(f"{item.code}  {item.title}\n  Meaning: {item.meaning}\n  Next step: {item.next_step}\n" for item in items)
