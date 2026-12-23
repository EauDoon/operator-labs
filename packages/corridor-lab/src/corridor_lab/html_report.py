"""Self-contained HTML rendering of any Corridor Lab report.

The page has no script and no external reference, and its content security
policy refuses both, so it opens offline and can be mailed or attached as one
file. Tables and wording come from the Markdown renderer, which keeps the two
formats from drifting apart; the page adds the headline, facts and charts.
"""

from __future__ import annotations

import html
import re
from collections.abc import Iterable

from .canonical import canonical_dumps
from .charts import PALETTE, Figure, Mark, report_figures, short_names

MAX_EMBEDDED_JSON_BYTES = 400_000

_STYLE = """
:root{color-scheme:dark;--canvas:%(canvas)s;--panel:%(panel)s;--raised:%(raised)s;--rule:%(rule)s;--ink:%(ink)s;--muted:%(muted)s;--accent:%(accent)s;--pass:%(pass)s;--fail:%(fail)s;--limit:%(limit)s;--grid:%(grid)s;
--series1:%(series1)s;--series2:%(series2)s;--series3:%(series3)s;--series4:%(series4)s;--series5:%(series5)s;--series6:%(series6)s;--series7:%(series7)s;--series8:%(series8)s}
*{box-sizing:border-box}
body{margin:0;background:var(--canvas);color:var(--ink);font:16px/1.6 "Segoe UI Variable Text","Segoe UI",-apple-system,BlinkMacSystemFont,"Helvetica Neue","Noto Sans",sans-serif}
main{max-width:1160px;margin:0 auto;padding:40px clamp(16px,4vw,48px) 56px}
h1,h2,h3,h4,h5,h6,p{margin:0}
h1{font-size:clamp(1.75rem,4vw,2.6rem);line-height:1.15;letter-spacing:-.025em;font-weight:650;max-width:22ch;overflow-wrap:anywhere;text-wrap:balance}
h2{font-size:1.4rem;line-height:1.3;letter-spacing:-.012em;margin:44px 0 14px}
h3{font-size:1.08rem;line-height:1.4;margin:26px 0 10px}
h4,h5,h6{font-size:1rem;margin:20px 0 8px}
.kind{color:var(--accent);font-weight:600;margin-bottom:10px}
.lede{color:var(--muted);max-width:68ch;margin-top:14px;font-size:1.06rem}
.facts{display:flex;flex-wrap:wrap;gap:14px 36px;margin:26px 0 0;padding:18px 0;border-top:1px solid var(--rule);border-bottom:1px solid var(--rule)}
.facts div{min-width:0}
.facts dt{color:var(--muted);font-size:.86rem}
.facts dd{margin:2px 0 0;font-weight:600;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
.figures{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%%,460px),1fr));gap:18px;margin-top:28px}
figure{margin:0;padding:18px 20px 16px;background:var(--panel);border-radius:10px;min-width:0}
figcaption strong{display:block;font-size:1.06rem;line-height:1.35;overflow-wrap:anywhere}
figcaption span{display:block;color:var(--muted);font-size:.9rem;line-height:1.5;margin:4px 0 14px;max-width:62ch}
.plot{overflow-x:auto}
.figures figure:only-child{max-width:680px}
svg{display:block;width:100%%;min-width:330px;height:auto;font:14px "Segoe UI",-apple-system,BlinkMacSystemFont,"Helvetica Neue","Noto Sans",sans-serif;font-variant-numeric:tabular-nums}
.wrap{overflow-x:auto;margin:10px 0 18px}
table{border-collapse:collapse;width:100%%;font-size:.93rem;font-variant-numeric:tabular-nums}
th,td{padding:9px 14px;text-align:left;border-bottom:1px solid var(--rule);vertical-align:top}
td:first-child{white-space:nowrap}
thead th{color:var(--muted);font-weight:600;font-size:.86rem;vertical-align:bottom}
tbody tr:hover{background:var(--panel)}
.num{text-align:right}
td.num{white-space:nowrap}
td.pass{color:var(--pass);font-weight:600}
td.fail{color:var(--fail);font-weight:600}
.text p,.text li{overflow-wrap:anywhere}
.text p{max-width:78ch;margin:0 0 10px;color:var(--muted)}
.text ul{margin:0 0 14px;padding-left:20px;color:var(--muted);max-width:84ch}
.text li{margin:4px 0}
code{font:0.92em ui-monospace,"Cascadia Mono",Consolas,Menlo,monospace;color:var(--ink);overflow-wrap:anywhere}
details{margin-top:44px;border-top:1px solid var(--rule);padding-top:16px}
summary{cursor:pointer;font-weight:600}
summary:focus-visible,.wrap:focus-visible,.plot:focus-visible{outline:2px solid var(--limit);outline-offset:3px}
pre{white-space:pre-wrap;overflow-wrap:anywhere;font:.8rem/1.55 ui-monospace,"Cascadia Mono",Consolas,Menlo,monospace;color:var(--muted);background:var(--panel);padding:16px;border-radius:10px}
footer{margin-top:36px;color:var(--muted);font-size:.9rem;max-width:78ch}
@media (max-width:560px){figure{padding:16px 14px 12px}}
@media print{:root{color-scheme:light;--canvas:#fff;--panel:#fff;--raised:#eef0f1;--rule:#c9ced1;--grid:#e3e6e8;--ink:#15181a;--muted:#4c555b;--accent:#1d5f9e;--pass:#17734a;--fail:#b3321f;--limit:#8a5a00;--series1:#1d5f9e;--series2:#b85c00;--series3:#17734a;--series4:#7b3fa0;--series5:#8a7000;--series6:#b3321f;--series7:#0f7480;--series8:#565f64}main{padding:0;max-width:none}figure{break-inside:avoid;border:1px solid var(--rule)}tr{break-inside:avoid}details{display:none}.figures{grid-template-columns:1fr 1fr}svg{min-width:0}}
""" % PALETTE

_ANALYSIS_TITLES = {
    "break-even-check": "Break-even check",
    "robustness-review": "Robustness across scenarios",
    "transaction-grid": "Two transaction inputs at once",
    "variant-assumption-diff": "Variant assumptions",
}


def _escape(value: object) -> str:
    return html.escape(str(value), quote=True)


def _coordinate(value: float) -> str:
    text = f"{value:.2f}".rstrip("0").rstrip(".")
    return "0" if text == "-0" else text


def _mark_svg(mark: Mark) -> str:
    points = [_coordinate(value) for value in mark.points]
    color = f"var(--{mark.role})"
    title = f"<title>{_escape(mark.title)}</title>" if mark.title else ""
    if mark.kind == "line":
        dash = ' stroke-dasharray="5 4"' if mark.dashed else ""
        return (f'<line x1="{points[0]}" y1="{points[1]}" x2="{points[2]}" y2="{points[3]}" '
                f'stroke="{color}" stroke-width="{_coordinate(mark.width)}"{dash}/>')
    if mark.kind == "rect":
        return f'<rect x="{points[0]}" y="{points[1]}" width="{points[2]}" height="{points[3]}" fill="{color}">{title}</rect>'
    if mark.kind == "dot":
        return f'<circle cx="{points[0]}" cy="{points[1]}" r="{points[2]}" fill="{color}">{title}</circle>'
    if mark.kind == "path":
        pairs = " ".join(f"{x},{y}" for x, y in zip(points[::2], points[1::2]))
        return f'<polyline points="{pairs}" fill="none" stroke="{color}" stroke-width="{_coordinate(mark.width)}" stroke-linejoin="round"/>'
    return f'<text x="{points[0]}" y="{points[1]}" fill="{color}" text-anchor="{mark.anchor}">{_escape(mark.text)}</text>'


def _figure_html(figure: Figure) -> str:
    label = _escape(f"{figure.title}. {figure.summary}")
    body = "".join(_mark_svg(mark) for mark in figure.marks)
    return (f"<figure><figcaption><strong>{_escape(figure.title)}</strong><span>{_escape(figure.summary)}</span></figcaption>"
            f'<div class="plot" tabindex="0" role="region" aria-label="{_escape(figure.title)}">'
            f'<svg viewBox="0 0 {_coordinate(figure.width)} {_coordinate(figure.height)}" role="img" aria-label="{label}">{body}</svg></div></figure>')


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
        return _escape(html.unescape(_ESCAPED.sub(r"\1", part)))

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
    label = _escape(", ".join(html.unescape(_ESCAPED.sub(r"\1", cell)) for cell in header))
    return (f'<div class="wrap" tabindex="0" role="region" aria-label="Table: {label}"><table><thead><tr>{head}</tr></thead>'
            f"<tbody>{body}</tbody></table></div>")


_HEADING = re.compile(r"(#{1,6}) (.*)")


def _markdown_body(markdown: str, shown: tuple[str, ...] = ()) -> str:
    """Convert the renderer's own Markdown subset: headings, tables, lists and paragraphs.

    ``shown`` holds text the page header already carries, so it is not repeated.
    """
    repeated = {_escape(text) for text in shown if text}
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


def _document(title: str, parts: Iterable[str]) -> str:
    return ('<!doctype html>\n<html lang="en"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'unsafe-inline'\">"
            f"<title>{_escape(title)}</title><style>{_STYLE}</style></head>\n<body><main>\n" + "\n".join(parts) + "\n</main></body></html>\n")


def render_html(report: dict[str, object], markdown: str) -> str:
    """Render one report as a complete offline page, given its Markdown rendering."""
    kind, title, lede = headline(report)
    facts = "".join(f"<div><dt>{_escape(label)}</dt><dd>{_escape(value)}</dd></div>" for label, value in _facts(report))
    parts = [f'<header><p class="kind">Corridor Lab: {_escape(kind.lower())}</p><h1>{_escape(title)}</h1><p class="lede">{_escape(lede)}</p>'
             + (f'<dl class="facts">{facts}</dl>' if facts else "") + "</header>"]
    figures = report_figures(report)
    if figures:
        parts.append('<section class="figures" aria-label="Charts">' + "".join(_figure_html(figure) for figure in figures) + "</section>")
    parts.append(f'<section class="text" aria-label="Full results"><h2>Full results</h2>{_markdown_body(markdown, (lede, str(report.get("analysis", ""))))}</section>')
    data = canonical_dumps(report)
    if len(data.encode("utf-8")) <= MAX_EMBEDDED_JSON_BYTES:
        parts.append(f"<details><summary>Report data as JSON</summary><pre>{_escape(data)}</pre></details>")
    parts.append("<footer>All routes, currencies, rates, fees and probabilities are fictional inputs declared by the author. "
                 "This page is a deterministic calculation. It is not a forecast, a price or advice.</footer>")
    return _document(f"{title} | Corridor Lab", parts)
