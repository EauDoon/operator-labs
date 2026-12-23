"""Charts of value-free report counts for the HTML report and the desktop app.

Every figure is built from counts and structural identifiers that the report
already holds. Matched values never reach this module.
"""

from __future__ import annotations

from collections import Counter
from fractions import Fraction
from typing import Any

from .figure import CHARACTER_WIDTH, WIDTH, Figure

MAX_BARS = 24

# One dark palette for both surfaces. Keys are the roles marks use.
PALETTE = {
    "canvas": "#0f0f0f",
    "panel": "#171819",
    "raised": "#222426",
    "rule": "#34373a",
    "grid": "#2a2d2f",
    "ink": "#eef1f2",
    "muted": "#a9b1b6",
    "accent": "#80dfbf",
    "accent_hover": "#a4ecd3",
    "accent_press": "#63c4a4",
    "accent_print": "#17734a",
    "on_accent": "#06231a",
    "pass": "#5fcf9f",
    "fail": "#ff8a7a",
    "limit": "#f4c26b",
    "series1": "#8cc4ff",
    "series2": "#f4a259",
    "series3": "#5fcf9f",
    "series4": "#d79bf0",
    "series5": "#f0d264",
    "series6": "#ff8a7a",
    "series7": "#63d3dd",
    "series8": "#c3c9cd",
}

STATUS_ROLES = {"pass": "pass", "regression": "fail", "unresolved": "limit"}


def _share(value: object) -> float:
    """A ratio printed as ``9/10`` or ``0.9``, as a bar length."""
    try:
        return float(Fraction(str(value)))
    except (ValueError, ZeroDivisionError, OverflowError):
        return 0.0


def _bars(title: str, summary: str, rows: list[tuple[str, list[tuple[str, float]], str]], *, maximum: float | None = None,
          limit: tuple[float, str] | None = None, legend: tuple[tuple[str, str], ...] = ()) -> Figure | None:
    """Horizontal bars: (label, [(role, length), ...], printed value) per row."""
    rows = rows[:MAX_BARS]
    if not rows:
        return None
    top = (26 if legend else 0) + (24 if limit else 4)
    figure = Figure(title, summary, top + 30 * len(rows) + 4)
    left = max(len(label) for label, _, _ in rows) * CHARACTER_WIDTH + 18
    right = WIDTH - max(len(text) for _, _, text in rows) * CHARACTER_WIDTH - 12
    longest = maximum or max(sum(value for _, value in parts) for _, parts, _ in rows)
    if limit is not None:
        longest = max(longest, limit[0])
    scale = (right - left) / longest if longest > 0 else 0.0
    x = 0.0
    for role, text in legend:
        figure.rect(x, 3, 11, 11, role)
        figure.text(x + 17, 13, text, "ink")
        x += 17 + len(text) * CHARACTER_WIDTH + 20
    for index, (label, parts, text) in enumerate(rows):
        y = top + index * 30
        figure.text(left - 10, y + 17, label, "ink", "end")
        start = left
        for role, value in parts:
            if value > 0:
                figure.rect(start, y + 4, max(value * scale, 1.5), 17, role, title=f"{label}: {text}")
                start += value * scale
        figure.text(start + 8, y + 17, text, "ink")
    figure.line(left, top, left, top + 30 * len(rows) - 4, "rule")
    if limit is not None:
        at = left + limit[0] * scale
        figure.line(at, top - 2, at, top + 30 * len(rows) - 4, "limit", width=1.5, dashed=True)
        half = len(limit[1]) * CHARACTER_WIDTH / 2 + 6
        figure.text(min(max(at, half), WIDTH - half), top - 10, limit[1], "limit", "middle")
    return figure


def finding_counts(report: dict[str, Any]) -> Counter[str]:
    """Findings per code for a single report, a batch or a campaign."""
    if "campaign_version" in report:
        return Counter(report.get("summary", {}).get("finding_counts", {}))
    reports = [item.get("report", {}) for item in report["items"]] if "batch_version" in report else [report]
    return Counter(str(issue["code"]) for part in reports for issue in part.get("violations", []))


def _finding_figure(report: dict[str, Any]) -> Figure | None:
    counts = finding_counts(report)
    if len(counts) < 2:
        return None
    return _bars("Findings by code", "Each code is explained below, with a next step.",
                 [(code, [("limit" if code in {"TC006", "TC007", "TC900", "TC901", "TC902", "TC903"} else "fail", float(count))], str(count))
                  for code, count in sorted(counts.items())])


def _coverage_figure(fields: list[dict[str, Any]], minimum: object = None) -> Figure | None:
    rows = []
    for field in fields:
        present, entities = int(field["present"]), int(field["entities"])
        share = present / entities if entities else 0.0
        rows.append((f"{field['scope']} {field['id']}", [("pass", share), ("fail", 1 - share if entities else 0.0)], f"{present} of {entities}"))
    limit = (_share(minimum), f"Minimum {minimum}") if minimum is not None else None
    return _bars("Required fields that survived", "Share of entities that still carry each field the contract requires.", rows,
                 maximum=1.0, limit=limit, legend=(("pass", "Present"), ("fail", "Missing")))


def _coverage_diff_figure(fields: list[dict[str, Any]]) -> Figure | None:
    rows = []
    for field in fields:
        for side, role in (("baseline", "series8"), ("candidate", "accent")):
            present, entities = int(field[f"{side}_present"]), int(field[f"{side}_entities"])
            if side == "candidate" and str(field["rate_delta"]).startswith("-"):
                role = "fail"
            rows.append((f"{field['id']} {'before' if side == 'baseline' else 'after'}", [(role, present / entities if entities else 0.0)], f"{present} of {entities}"))
    return _bars("Coverage before and after", "Share of entities with each required field. A red bar is a rate that fell.", rows, maximum=1.0)


def report_figures(report: dict[str, Any]) -> list[Figure]:
    """The figures that suit this report. Empty when there is nothing to compare."""
    figures: list[Figure | None] = []
    if "batch_version" in report:
        states = Counter(str(item["status"]) for item in report["items"])
        figures.append(_bars("Files by result", "An unresolved file is never counted as a pass.",
                             [(name, [(STATUS_ROLES[name], float(states[name]))], str(states[name])) for name in STATUS_ROLES]))
    figures.append(_finding_figure(report))
    batch = report.get("phases", {}).get("batch", {}) if "campaign_version" in report else report
    if isinstance(batch, dict) and "coverage_summary" in batch:
        summary = batch["coverage_summary"]
        figures.append(_coverage_figure(summary["required_fields"], summary.get("minimum_ratio_per_file")))
    if "coverage_diff" in report:
        figures.append(_coverage_diff_figure(report["coverage_diff"]["fields"]))
    elif "coverage" in report and "required_fields" in report["coverage"]:
        figures.append(_coverage_figure(report["coverage"]["required_fields"], report.get("coverage_gate", {}).get("minimum_ratio")))
    if "control" in report and "canaries" in report["control"]:
        figures.append(_bars("Canaries found in the control", "Exact occurrences in the unsanitized control. Zero means the canary was never tested.",
                             [(str(item["id"]), [("accent", float(item["occurrences"]))], str(item["occurrences"])) for item in report["control"]["canaries"]]))
    if "population_gate" in report:
        gate = report["population_gate"]
        met = gate["observed"] >= gate["minimum"]
        figures.append(_bars("Entities in the export", "Observed entities of the gated scope against the minimum you set.",
                             [(str(gate["scope"]), [("pass" if met else "fail", float(gate["observed"]))], str(gate["observed"]))],
                             limit=(float(gate["minimum"]), f"Minimum {gate['minimum']}")))
    if "dropped_telemetry" in report:
        rows = [(f"{item['scope']} {kind}", [("fail", float(item[kind]))], str(item[kind]))
                for item in report["dropped_telemetry"]["scopes"] for kind in ("attributes", "events", "links") if item[kind]]
        figures.append(_bars("Declared drops", "Counters the export itself declares. An absent counter is not proof of complete telemetry.", rows))
    return [figure for figure in figures if figure is not None]
