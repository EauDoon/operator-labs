"""Self-contained HTML rendering of any Corridor Lab report.

Tables and wording come from the Markdown renderer, which keeps the two
formats from drifting apart; the page adds the headline, facts and charts.
"""

from __future__ import annotations

import html
import re

from .canonical import canonical_dumps
from .charts import report_figures, short_names
from .page import data_html, document, escape, figures_html, header_html

_ANALYSIS_TITLES = {
    "break-even-check": "Break-even check",
    "robustness-review": "Robustness across scenarios",
    "transaction-grid": "Two transaction inputs at once",
    "variant-assumption-diff": "Variant assumptions",
}


def _cells(line: str) -> list[str]:
    """Split a Markdown table row on the pipes that the renderer did not escape."""
    cells, current, escaped = [], "", False
    for character in line.strip()[1:-1]:
        if escaped:
            current += "\\" + character
            escaped = False
        elif character == "\\":
            escaped = True
        elif character == "|":
            cells.append(current.strip())
            current = ""
        else:
            current += character
    return [*cells, current.strip()]


_ESCAPED = re.compile(r"\\([\\\[\]()!|])")


def _inline(text: str) -> str:
    """Convert one Markdown run: undo the renderer's escapes, then escape once for HTML."""
    def plain(part: str) -> str:
        return escape(html.unescape(_ESCAPED.sub(r"\1", part)))

    pieces = text.split("`")
    if len(pieces) % 2 == 0:  # An unpaired backtick is ordinary text.
        return plain(text)
    return "".join(f"<code>{plain(part)}</code>" if index % 2 else plain(part) for index, part in enumerate(pieces))


_STATE_COLUMNS = {"Status", "status", "passes", "satisfied", "guardrails_pass", "Within limit", "current_amount_meets_bounds"}
_STATE = {"pass": "pass", "True": "pass", "unresolved": "fail", "fail": "fail", "False": "fail", "regression": "fail"}


def _table(lines: list[str]) -> str:
    header = _cells(lines[0])
    numeric = [cell.endswith(":") for cell in _cells(lines[1])]
    rows = [_cells(line) for line in lines[2:]]
    for index in range(len(header)):
        if not numeric[index]:  # Generic analysis tables declare no alignment.
            values = [row[index] for row in rows if index < len(row) and row[index]]
            numeric[index] = bool(values) and all(re.fullmatch(r"[+-]?\d[\d.]*", value) for value in values)

    def attributes(index: int, value: str = "") -> str:
        judged = index < len(header) and html.unescape(_ESCAPED.sub(r"\1", header[index])) in _STATE_COLUMNS
        state = _STATE.get(value, "") if judged else ""
        names = [name for name in ("num" if index < len(numeric) and numeric[index] else "", state) if name]
        return f' class="{" ".join(names)}"' if names else ""

    head = "".join(f'<th scope="col"{attributes(index)}>{_inline(cell)}</th>' for index, cell in enumerate(header))
    body = "".join("<tr>" + "".join(f"<td{attributes(index, cell)}>{_inline(cell)}</td>" for index, cell in enumerate(row)) + "</tr>"
                   for row in rows)
    label = escape(", ".join(html.unescape(_ESCAPED.sub(r"\1", cell)) for cell in header))
    return (f'<div class="wrap" tabindex="0" role="region" aria-label="Table: {label}"><table><thead><tr>{head}</tr></thead>'
            f"<tbody>{body}</tbody></table></div>")


_HEADING = re.compile(r"(#{1,6}) (.*)")


def _markdown_body(markdown: str, shown: tuple[str, ...] = ()) -> str:
    """Convert the renderer's own Markdown subset: headings, tables, lists and paragraphs.

    ``shown`` holds text the page header already carries, so it is not repeated.
    """
    repeated = {escape(text) for text in shown if text}
    output: list[str] = []
    lines = markdown.splitlines()
    index = 0
    while index < len(lines):
        line = lines[index]
        heading = _HEADING.match(line)
        if not line.strip() or line.startswith(("# ", "Synthetic scenario: ")):
            index += 1
        elif heading:
            level = len(heading[1])
            output.append(f"<h{level}>{_inline(heading[2])}</h{level}>")
            index += 1
        elif line.startswith("|"):
            end = index
            while end < len(lines) and lines[end].startswith("|"):
                end += 1
            output.append(_table(lines[index:end]))
            index = end
        elif line.lstrip().startswith("- "):
            items = []
            while index < len(lines) and lines[index].lstrip().startswith("- "):
                items.append(f"<li>{_inline(lines[index].lstrip()[2:])}</li>")
                index += 1
            output.append("<ul>" + "".join(items) + "</ul>")
        else:
            if (text := _inline(line)) not in repeated:
                output.append(f"<p>{text}</p>")
            index += 1
    return "\n".join(output)


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"


def headline(report: dict[str, object]) -> tuple[str, str, str]:
    """Return (kind, headline, supporting sentence) for a report."""
    version = str(report.get("report_version", ""))
    if version == "corridor-lab.report/v1":
        routes = [str(row["route_id"]) for row in report["routes"]]
        ranking = report.get("ranking")
        if not isinstance(ranking, dict):
            return ("Route comparison", _count(len(routes), "declared route") + " compared",
                    "The scenario declares no objective, so the routes are not ranked.")
        eligible = ranking["eligible_routes"]
        if not eligible:
            return ("Route comparison", "No route meets every guardrail",
                    f"All {len(routes)} declared routes fail at least one limit in the scenario." if len(routes) > 1
                    else "The declared route fails at least one limit in the scenario.")
        metric = {"maximize_expected_recipient_amount": "the highest expected recipient amount",
                  "minimize_expected_sender_cost": "the lowest expected sender cost"}.get(ranking["objective_metric"], str(ranking["objective_metric"]))
        name = short_names(routes, None)[str(eligible[0]["route_id"])]
        return ("Route comparison", f"{name} ranks first",
                f"{len(eligible)} of {_count(len(routes), 'declared route')} meet every guardrail. This one has {metric} among them. "
                "The order holds for these declared inputs only and is not a recommendation.")
    if version == "corridor-lab.pareto/v1":
        return ("Pareto frontier", _count(len(report["frontier"]), "route") + " on the frontier",
                "A route leaves the frontier when another one delivers at least as much for no more cost.")
    if version in {"corridor-lab.sensitivity/v1", "corridor-lab.transaction-sweep/v1"}:
        rows = report["rows"]
        name = str(rows[0]["parameter"]) if rows else "one input"
        return ("Sensitivity" if version.startswith("corridor-lab.sens") else "Transaction sweep", f"What {name} changes",
                "One declared input moves and every other assumption stays fixed.")
    if version == "corridor-lab.stress-grid/v1":
        return "Stress grid", f"{report['parameter_a']} against {report['parameter_b']}", "Two route inputs move together and every other assumption stays fixed."
    if version == "corridor-lab.scenario-diff/v1":
        return "Scenario diff", "What changed between two scenarios", "Each delta is the candidate value minus the baseline value."
    if version in {"corridor-lab.batch/v1", "corridor-lab.project-run/v1"}:
        items = report.get("items", [])
        passed = sum(item.get("status") == "pass" for item in items)
        noun = "scenario" if version == "corridor-lab.batch/v1" else "run"
        return ("Portfolio batch" if noun == "scenario" else "Project run", f"{passed} of {_count(len(items), noun)} evaluated",
                "Every input produced a report." if passed == len(items) else "Items marked unresolved have an input error and no result.")
    analysis = str(report.get("analysis", "report"))
    title = _ANALYSIS_TITLES.get(analysis, analysis.replace("-", " ").capitalize())
    return "Analysis", title, str(report.get("scope", ""))


def _facts(report: dict[str, object]) -> list[tuple[str, str]]:
    facts = [(label, str(report[key])) for label, key in (("Scenario", "scenario_id"), ("Project", "project_id")) if report.get(key)]
    transaction = report.get("transaction")
    if isinstance(transaction, dict):
        facts += [("Sends", f"{transaction['send_amount']} {transaction['send_currency']}"), ("Receives", str(transaction["receive_currency"])),
                  ("Deadline", f"{transaction['deadline_hours']} hours"), ("Volume", f"{transaction['volume_per_period']} per period")]
    return facts


def render_html(report: dict[str, object], markdown: str) -> str:
    """Render one report as a complete offline page, given its Markdown rendering."""
    kind, title, lede = headline(report)
    data = canonical_dumps(report)
    return document(f"{title} | Corridor Lab", (
        header_html(f"Corridor Lab: {kind.lower()}", title, lede, _facts(report)),
        figures_html(report_figures(report)),
        f'<section class="text" aria-label="Full results"><h2>Full results</h2>{_markdown_body(markdown, (lede, str(report.get("analysis", ""))))}</section>',
        data_html(data),
        "<footer>All routes, currencies, rates, fees and probabilities are fictional inputs declared by the author. "
        "This page is a deterministic calculation. It is not a forecast, a price or advice.</footer>",
    ))
