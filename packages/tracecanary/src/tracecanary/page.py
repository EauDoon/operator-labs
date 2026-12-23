"""Self-contained HTML page parts: style, escaping, inline SVG and the document shell.

A page has no script and no external reference, and its content security
policy refuses both, so it opens offline and can be mailed as one file.
"""

from __future__ import annotations

import html
from collections.abc import Iterable

from .charts import PALETTE
from .figure import Figure, Mark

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
th,td{min-width:10ch;padding:9px 14px;text-align:left;border-bottom:1px solid var(--rule);vertical-align:top}
td:first-child{white-space:nowrap}
thead th{color:var(--muted);font-weight:600;font-size:.86rem;vertical-align:bottom}
tbody tr:hover{background:var(--panel)}
.num{text-align:right}
td.num{white-space:nowrap}
.pass{color:var(--pass)}
.fail{color:var(--fail)}
.limit{color:var(--limit)}
td.pass,td.fail,td.limit{font-weight:600}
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
@media print{:root{color-scheme:light;--canvas:#fff;--panel:#fff;--raised:#eef0f1;--rule:#c9ced1;--grid:#e3e6e8;--ink:#15181a;--muted:#4c555b;--accent:%(accent_print)s;--pass:#17734a;--fail:#b3321f;--limit:#8a5a00;--series1:#1d5f9e;--series2:#b85c00;--series3:#17734a;--series4:#7b3fa0;--series5:#8a7000;--series6:#b3321f;--series7:#0f7480;--series8:#565f64}main{padding:0;max-width:none}figure{break-inside:avoid;border:1px solid var(--rule)}tr{break-inside:avoid}details{display:none}.figures{grid-template-columns:1fr 1fr}svg{min-width:0}}
""" % PALETTE


def escape(value: object) -> str:
    return html.escape(str(value), quote=True)


def _coordinate(value: float) -> str:
    text = f"{value:.2f}".rstrip("0").rstrip(".")
    return "0" if text == "-0" else text


def _mark_svg(mark: Mark) -> str:
    points = [_coordinate(value) for value in mark.points]
    color = f"var(--{mark.role})"
    title = f"<title>{escape(mark.title)}</title>" if mark.title else ""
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
    return f'<text x="{points[0]}" y="{points[1]}" fill="{color}" text-anchor="{mark.anchor}">{escape(mark.text)}</text>'


def _figure_html(figure: Figure) -> str:
    label = escape(f"{figure.title}. {figure.summary}")
    body = "".join(_mark_svg(mark) for mark in figure.marks)
    return (f"<figure><figcaption><strong>{escape(figure.title)}</strong><span>{escape(figure.summary)}</span></figcaption>"
            f'<div class="plot" tabindex="0" role="region" aria-label="{escape(figure.title)}">'
            f'<svg viewBox="0 0 {_coordinate(figure.width)} {_coordinate(figure.height)}" role="img" aria-label="{label}">{body}</svg></div></figure>')


def figures_html(figures: list[Figure]) -> str:
    if not figures:
        return ""
    return '<section class="figures" aria-label="Charts">' + "".join(_figure_html(figure) for figure in figures) + "</section>"


def header_html(kind: str, title: str, lede: str, facts: Iterable[tuple[str, str]], state: str = "") -> str:
    """The page header. ``state`` colours the headline: pass, fail, or limit."""
    colour = f' class="{escape(state)}"' if state else ""
    items = "".join(f"<div><dt>{escape(label)}</dt><dd>{escape(value)}</dd></div>" for label, value in facts)
    return (f'<header><p class="kind">{escape(kind)}</p><h1{colour}>{escape(title)}</h1><p class="lede">{escape(lede)}</p>'
            + (f'<dl class="facts">{items}</dl>' if items else "") + "</header>")


def data_html(data: str) -> str:
    """The report's JSON in a closed block, or nothing when it would dominate the file."""
    if len(data.encode("utf-8")) > MAX_EMBEDDED_JSON_BYTES:
        return ""
    return f"<details><summary>Report data as JSON</summary><pre>{escape(data)}</pre></details>"


def document(title: str, parts: Iterable[str]) -> str:
    return ('<!doctype html>\n<html lang="en"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'unsafe-inline'\">"
            f"<title>{escape(title)}</title><style>{_STYLE}</style></head>\n<body><main>\n" + "\n".join(part for part in parts if part) + "\n</main></body></html>\n")
