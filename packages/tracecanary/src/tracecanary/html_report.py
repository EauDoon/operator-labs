"""Self-contained HTML rendering of any TraceCanary report.

The page is built only from the value-free report object, so it can show no
more than the JSON format does. Callers that know the canary values also pass
them in, and rendering then fails closed if one of them appears.
"""

from __future__ import annotations

import html
import re
from collections import Counter
from typing import Any

from .canonical import canonical_json
from .charts import STATUS_ROLES, finding_counts, report_figures
from .findings import FINDINGS
from .page import data_html, document, escape, figures_html, header_html
from .report import ensure_object_values_absent, ensure_text_values_absent

_FOOTER = ("Reports never include matched canary values. A pass covers this export and this contract only. "
           "It is not a guarantee of privacy or of complete telemetry.")

NUMERIC = ' class="num"'

# mode: (name of the check, headline on a pass, sentence below the headline).
# An empty headline is written from the counts by _descriptive_title.
_MODES = {
    "validate": ("contract validation", "The contract is valid", "The contract parses under its pinned version. No export was checked."),
    "inspect-contract": ("contract inspection", "The contract has no direct conflicts", "What this contract checks. Canary values and field keys are not shown."),
    "check": ("privacy check", "No findings in this export", "One export checked for canaries, forbidden keys, forbidden paths and required fields."),
    "demo": ("built-in demo", "No findings in the demo export", "A safe synthetic export checked in memory."),
    "starter": ("starter files", "Starter files are ready", "A synthetic bundle to try each check on."),
    "diff": ("baseline comparison", "The candidate keeps what the baseline kept", "One candidate export compared with a baseline."),
    "control-check": ("positive control", "Every canary was exercised", "This only shows that the test data works. It is not a privacy pass, so check the sanitized export next."),
    "coverage": ("coverage", "", "Counts for this export only. They are descriptive and do not gate anything."),
    "retention-matrix": ("retention matrix", "", "Structural locations of the entities without a required field."),
    "coverage-gate": ("coverage gate", "Coverage meets the minimum", "Each required field is held to the ratio you set."),
    "coverage-diff": ("coverage comparison", "No coverage rate fell", "Exact rates for a baseline and a candidate, each with its own population."),
    "population-gate": ("population gate", "The export is large enough", "The export must hold a minimum number of entities, and pass every privacy check."),
    "project-save": ("saved project", "The project is saved", "Nothing was checked. Run a campaign to check the selected files."),
    "contract-save": ("saved contract", "The contract is saved", "Nothing was checked. The file contains canary configuration, so keep it apart from reports."),
    "dropped-telemetry": ("dropped telemetry", "", "An absent counter counts as zero. It is not proof of complete telemetry."),
}


# These results record an action. They say nothing about an export.
_ACTIONS = frozenset({"starter", "project-save", "contract-save"})


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"


def _finding_title(counts: Counter[str]) -> str:
    if len(counts) == 1:
        code, count = next(iter(counts.items()))
        title = FINDINGS[code].title if code in FINDINGS else code
        return title if count == 1 else f"{title}, {count} times"
    return f"{sum(counts.values())} findings across {len(counts)} codes"


def _descriptive_title(report: dict[str, Any]) -> str:
    """The headline of a check that describes the export and does not judge it."""
    if "retention_matrix" in report:
        missing = sum(len(field["missing_paths"]) for field in report["retention_matrix"]["fields"])
        return f"{_count(missing, 'required field')} missing" if missing else "Every entity keeps every required field"
    if "dropped_telemetry" in report:
        dropped = sum(item[kind] for item in report["dropped_telemetry"]["scopes"] for kind in ("attributes", "events", "links"))
        return f"{_count(dropped, 'dropped item')} declared" if dropped else "The export declares no drops"
    fields = report.get("coverage", {}).get("required_fields", [])
    complete = sum(field["present"] == field["entities"] and field["entities"] > 0 for field in fields)
    return f"{complete} of {_count(len(fields), 'required field')} complete" if fields else "The contract requires no fields"


def headline(report: dict[str, Any]) -> tuple[str, str, str, str]:
    """Return (kind, headline, supporting sentence, colour role) for a report."""
    if "comparison_version" in report:
        before, after = report["campaign_status_change"]
        gate = report.get("gate")
        role = STATUS_ROLES.get(gate["status"] if isinstance(gate, dict) else after, "ink")
        title = f"The campaign still reads {after}" if before == after else f"The campaign went from {before} to {after}"
        return "campaign comparison", title, "Findings are compared by code. A matching code is not proof of the same entity or cause.", role
    status = str(report.get("status", "unresolved"))
    role = STATUS_ROLES.get(status, "ink")
    counts = finding_counts(report)
    if "campaign_version" in report:
        title = {"pass": "Every phase of the campaign passed", "regression": "The campaign found a regression"}.get(status, "The campaign is unresolved")
        return "regression campaign", title, "Contract, control, baseline, candidates and batch in one pass. A failing baseline is never used.", role
    if "batch_version" in report:
        items = report["items"]
        passed = sum(item["status"] == "pass" for item in items)
        title = f"{passed} of {_count(len(items), 'file')} passed" if items else "No files were checked"
        return "batch", title, "Every file is checked on its own. One unresolved file makes the whole batch unresolved.", role
    mode = str(report.get("mode", "report"))
    if "review" in report:
        found = report["review"]["counts"]
        title = ", ".join(_count(count, severity) for severity, count in sorted(found.items())) or "The contract review found nothing to fix"
        return "contract review", title, "Structural diagnostics for malformed or ineffective rules. Validation is not a privacy guarantee.", role
    name = mode.replace("-", " ")
    kind, passed_title, lede = _MODES.get(mode, (name, f"{name.capitalize()}: {status}", ""))
    unknown = [issue for issue in report.get("violations", []) if issue["code"] not in FINDINGS]
    if unknown and len(unknown) == sum(counts.values()):
        # Desktop guidance: no check ran, so say what is missing instead.
        title, _, rest = str(unknown[0]["message"]).partition(". ")
        return kind, title.rstrip("."), rest, role
    if counts:
        return kind, _finding_title(counts), lede, role
    if status != "pass":
        return kind, "The result is unresolved", lede, role
    if not passed_title:
        return kind, _descriptive_title(report), lede, "ink"
    return kind, passed_title, lede, "ink" if mode in _ACTIONS else role


def _table(headers: tuple[str, ...], rows: list[tuple[object, ...]]) -> str:
    if not rows:
        return ""
    numeric = [all(isinstance(row[index], int) or re.fullmatch(r"-?\d+(/\d+)?", str(row[index])) for row in rows) for index in range(len(headers))]

    def cell(index: int, value: object) -> str:
        names = " ".join(name for name in ("num" if numeric[index] else "", STATUS_ROLES.get(str(value), "") if headers[index] in {"Status", "Before", "After"} else "") if name)
        return f'<td class="{names}">{escape(value)}</td>' if names else f"<td>{escape(value)}</td>"

    head = "".join(f'<th scope="col"{NUMERIC if numeric[index] else ""}>{escape(name)}</th>' for index, name in enumerate(headers))
    body = "".join("<tr>" + "".join(cell(index, value) for index, value in enumerate(row)) + "</tr>" for row in rows)
    label = escape("Table: " + ", ".join(headers))
    return f'<div class="wrap" tabindex="0" role="region" aria-label="{label}"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def _section(title: str, *parts: str) -> str:
    body = "".join(parts)
    return f'<section class="text"><h2>{escape(title)}</h2>{body}</section>' if body else ""


def _codes(counts: dict[str, int]) -> str:
    return ", ".join(f"{code} x{count}" for code, count in sorted(counts.items())) or "none"


def _phase_result(phase: dict[str, Any]) -> str:
    if "statuses" in phase:
        return ", ".join(f"{count} {name}" for name, count in phase["statuses"].items() if count)
    return _codes(phase["finding_counts"]) if "finding_counts" in phase else ""


def _located_findings(report: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    """Every finding with the file or candidate it belongs to, if there are several."""
    if "batch_version" in report:
        return [(str(item.get("path") or item["id"]), issue) for item in report["items"] for issue in item["report"].get("violations", [])]
    if "campaign_version" in report:
        phases = report["phases"]
        found = [("baseline", issue) for issue in phases.get("baseline", {}).get("violations", [])]
        return found + [(str(item.get("label") or item["id"]), issue) for item in phases.get("candidates", {}).get("items", [])
                        for issue in item.get("violations", [])]
    return [("", issue) for issue in report.get("violations", [])]


def _findings_html(report: dict[str, Any]) -> str:
    groups: dict[str, list[tuple[str, dict[str, Any]]]] = {}
    for source, issue in _located_findings(report):
        groups.setdefault(str(issue["code"]), []).append((source, issue))
    parts = []
    for code, found in sorted(groups.items()):
        known = FINDINGS.get(code)
        parts.append(f"<h3>{escape(code)}{': ' + escape(known.title) if known else ''}</h3>")
        if known:
            parts.append(f"<p>{escape(known.meaning)} <strong>Next step:</strong> {escape(known.next_step)}</p>")
        messages = [str(issue["message"]) for _, issue in found]
        columns = [("In", [source for source, _ in found]), ("Detail", messages if known is None or len(set(messages)) > 1 else []),
                   ("Location", [str(issue.get("path") or "") for _, issue in found])]
        columns += [(name.capitalize(), [str(issue.get(name) or "") for _, issue in found]) for name in ("label", "category", "key", "scope")]
        used = [(name, values) for name, values in columns if any(values)]
        if used:
            parts.append(_table(tuple(name for name, _ in used), list(zip(*(values for _, values in used)))))
    return _section("Findings", *parts)


def _coverage_html(coverage: dict[str, Any]) -> str:
    return _section("Coverage counts",
                    _table(("Required field", "Scope", "Present", "Entities"),
                           [(item["id"], item["scope"], item["present"], item["entities"]) for item in coverage.get("required_fields", [])]),
                    _table(("Scope", "Entities", "Attributes"),
                           [(scope, count, coverage["attributes"][scope]) for scope, count in coverage.get("entities", {}).items()]))


def _details_html(report: dict[str, Any]) -> list[str]:
    """Tables for the parts a report may carry besides its findings."""
    if "comparison_version" in report:
        rows = [(name, phase["baseline_status"], phase["candidate_status"], _codes(phase["new_findings"]), _codes(phase["resolved_findings"]), _codes(phase["persistent_findings"]))
                for name, phase in report["phases"].items()]
        gate = report.get("gate")
        reasons = "".join(f"<li>{escape(reason)}</li>" for reason in gate["reasons"]) if isinstance(gate, dict) else ""
        return [_section("Phases", _table(("Phase", "Before", "After", "New", "Resolved", "Persistent"), rows)),
                _section("Gate", f"<p>Gate result: {escape(gate['status'])}</p>" + (f"<ul>{reasons}</ul>" if reasons else "")) if isinstance(gate, dict) else ""]
    if "campaign_version" in report:
        phases = report["phases"]
        rows = [(name.replace("_", " "), phase["status"], _phase_result(phase), phase.get("meaning", "")) for name, phase in phases.items()]
        candidates = [(item.get("label") or item["id"], item["status"], _codes(item.get("finding_counts", {}))) for item in phases.get("candidates", {}).get("items", [])]
        return [_section("Phases", _table(("Phase", "Status", "Result", "Meaning"), rows)),
                _section("Candidates", _table(("Candidate", "Status", "Findings"), candidates))]
    if "batch_version" in report:
        rows = [(item.get("path") or item["id"], item["status"], _codes(Counter(str(issue["code"]) for issue in item["report"].get("violations", [])))) for item in report["items"]]
        summary = report.get("coverage_summary", {})
        return [_section("Files", _table(("File", "Status", "Findings"), rows)),
                _section("Coverage across valid files",
                         _table(("Required field", "Scope", "Present", "Entities", "Ratio"),
                                [(item["id"], item["scope"], item["present"], item["entities"], item["ratio"]) for item in summary.get("required_fields", [])]))]
    parts = []
    if "review" in report:
        parts.append(_section("Diagnostics", _table(("Severity", "Location", "Problem", "Suggestion"),
                                                    [(item["severity"], item["location"], item["message"], item["suggestion"]) for item in report["review"]["findings"]])))
    if "inspection" in report:
        item = report["inspection"]
        rows = [("Canaries", item["canary_count"]), ("Forbidden keys", item["forbidden_key_count"]), ("Forbidden key prefixes", item["forbidden_key_prefix_count"]),
                ("Forbidden path prefixes", item["forbidden_path_prefix_count"]), ("Required fields", len(item["required_fields"])),
                ("Direct conflicts", len(item["retention_conflicts"]))]
        if "comparison_mode" in item:
            rows.append(("Fields that must keep their value", sum("preserve_value" in field for field in item["required_fields"])))
        parts.append(_section("What the contract checks", _table(("Rule", "Count"), rows),
                              _table(("Limit", "Value"), [(name.replace("_", " "), value) for name, value in item["limits"].items()])))
    if "retention_matrix" in report:
        rows = [(field["id"], field["scope"], path) for field in report["retention_matrix"]["fields"] for path in field["missing_paths"]]
        parts.append(_section("Entities without a required field", _table(("Required field", "Scope", "Entity"), rows) or "<p>Every entity carries every required field.</p>"))
    if "coverage_diff" in report:
        rows = [(field["id"], field["scope"], f"{field['baseline_present']} of {field['baseline_entities']}", f"{field['candidate_present']} of {field['candidate_entities']}", field["rate_delta"])
                for field in report["coverage_diff"]["fields"]]
        parts.append(_section("Exact rates", _table(("Required field", "Scope", "Baseline", "Candidate", "Change in rate"), rows)))
    if "comparison" in report and report["comparison"]["comparable"]:
        item = report["comparison"]
        rows = [(name, item[key]) for name, key in (("In the baseline", "baseline_spans"), ("In the candidate", "candidate_spans"),
                                                    ("Matched", "matched_spans"), ("Removed", "removed_spans"), ("Added", "added_spans"))]
        parts.append(_section("Span matching", _table(("Spans", "Count"), rows)))
    if "dropped_telemetry" in report:
        parts.append(_section("Declared drop counters", _table(("Scope", "Attributes", "Events", "Links"),
                                                                [(item["scope"], item["attributes"], item["events"], item["links"]) for item in report["dropped_telemetry"]["scopes"]])))
    if "control" in report and "canaries" in report["control"]:
        parts.append(_section("Canaries in the control", _table(("Canary", "Occurrences"), [(item["id"], item["occurrences"]) for item in report["control"]["canaries"]])))
    if "coverage" in report:
        parts.append(_coverage_html(report["coverage"]))
    return parts


def _facts(report: dict[str, Any]) -> list[tuple[str, str]]:
    facts = [("Contract", str(report["contract_version"]))] if report.get("contract_version") else []
    if "status" in report:
        facts.append(("Status", str(report["status"])))
    if "comparison_version" not in report:
        facts.append(("Findings", str(sum(finding_counts(report).values()))))
    if "coverage_gate" in report:
        facts.append(("Minimum ratio", str(report["coverage_gate"]["minimum_ratio"])))
    if "population_gate" in report:
        facts.append(("Minimum population", f"{report['population_gate']['minimum']} ({report['population_gate']['scope']})"))
    return facts


def page_text(page: str) -> str:
    """Everything a page says, one fragment per line: its title, its labels and its text."""
    title, body = page[page.index("<title>"):page.index("</title>")], page[page.index("<body>"):]
    labels = re.findall(r'aria-label="([^"]*)"', body)
    return html.unescape("\n".join([re.sub(r"<[^>]*>", "\n", title + body), *labels]))


def fixed_wording() -> str:
    """Page and explanation wording that depends on the mode or the finding code."""
    parts = [text for texts in _MODES.values() for text in texts]
    parts.extend(text for item in FINDINGS.values() for text in (item.title, item.meaning, item.next_step))
    return "\n".join(parts)


def render_html(report: dict[str, Any], redacted_values: tuple[str, ...] = ()) -> str:
    """Render any value-free report as one offline page.

    Raises UnsafeReportError if a protected value is in the report or in the
    text of the page.
    """
    ensure_object_values_absent(report, redacted_values)
    kind, title, lede, role = headline(report)
    page = document(f"{title} | TraceCanary", (
        header_html(f"TraceCanary: {kind}", title, lede, _facts(report), role),
        figures_html(report_figures(report)),
        _findings_html(report),
        *_details_html(report),
        data_html(canonical_json(report)),
        f"<footer>{escape(_FOOTER)}</footer>",
    ))
    ensure_text_values_absent(page_text(page), redacted_values)
    return page
