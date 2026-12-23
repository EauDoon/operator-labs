"""Chart geometry shared by the HTML report and the desktop preview.

Floats appear here only as pixel positions; every printed number is the
report's own decimal text.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass

from .figure import CHARACTER_WIDTH, Figure

MAX_BAR_ROUTES = 12
MAX_LINE_ROUTES = 8
MAX_FIGURES = 12
MAX_GRID_CELLS = 400
SERIES_ROLES = tuple(f"series{index}" for index in range(1, MAX_LINE_ROUTES + 1))

# One validated dark palette for both surfaces. Keys are the roles marks use.
PALETTE = {
    "canvas": "#0f0f0f",
    "panel": "#171819",
    "raised": "#222426",
    "rule": "#34373a",
    "grid": "#2a2d2f",
    "ink": "#eef1f2",
    "muted": "#a9b1b6",
    "accent": "#8cc4ff",
    "accent_hover": "#a6d2ff",
    "accent_press": "#6facec",
    "accent_print": "#1d5f9e",
    "on_accent": "#0b1a28",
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


def short_names(identifiers: list[str], limit: int | None = 21) -> dict[str, str]:
    """Drop the dash-separated prefix every identifier shares, such as ``fictional-``.

    A label longer than ``limit`` loses its middle, since similar names usually
    differ at the end. Labels that still collide get their position as well.
    """
    unique = list(dict.fromkeys(identifiers))
    parts = [name.split("-") for name in unique]
    shared = 0
    if len(unique) > 1:
        while all(len(item) > shared + 1 for item in parts) and len({item[shared] for item in parts}) == 1:
            shared += 1
    names: dict[str, str] = {}
    for position, (name, item) in enumerate(zip(unique, parts), 1):
        label = "-".join(item[shared:])
        if limit is not None and len(label) > limit:
            half = (limit - 1) // 2
            label = f"{label[:limit - 1 - half]}…{label[-half:]}"
            if label in names.values():
                suffix = f"… {position}"
                label = label[:limit - len(suffix)] + suffix
        names[name] = label
    return names


# A chart position, with the report's own decimals for the hover text.
Point = tuple[float, float, str]


def _number(value: object) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(str(value))
    except ValueError:
        return None
    return number if math.isfinite(number) else None


def _ticks(low: float, high: float, count: int = 3) -> tuple[list[float], float]:
    """Round tick positions covering [low, high], and the step between them."""
    if high <= low:
        spread = abs(low) * 0.1 or 1.0
        low, high = low - spread, high + spread
    raw = (high - low) / count
    power = 10.0 ** math.floor(math.log10(raw))
    step = next((power * factor for factor in (1, 2, 2.5, 5) if raw <= power * factor), power * 10)
    first, last = math.floor(low / step), math.ceil(high / step)
    return [index * step for index in range(first, last + 1)], step


def _tick_texts(ticks: list[float], step: float) -> list[str]:
    """Label ticks with as many decimals as their step needs, so no two read alike."""
    decimals = next((places for places in range(12) if abs(round(step, places) - step) < step * 1e-6), 12)
    texts = [f"{value:,.{decimals}f}" for value in ticks]
    if max(map(len, texts)) > 14:  # Very large or very small values.
        digits = next((places for places in range(17) if all(abs(float(f"{value:.{places}e}") - value) < step * 1e-3 for value in ticks)), 17)
        texts = min(texts, [f"{value:.{digits}e}" for value in ticks], key=lambda items: max(map(len, items)))
    return ["0" if float(text.replace(",", "")) == 0 else text for text in texts]


def _row_labels(centres: list[float], texts: list[str], width: float) -> list[tuple[float, str]]:
    """Place centred labels inside the figure. Leave out inner ones that would overlap."""
    # Digits run wider than average text in most fonts, so allow 20% more.
    halves = [len(text) * CHARACTER_WIDTH * 0.6 for text in texts]
    placed = [(min(max(centre, half), width - half), half, text) for centre, half, text in zip(centres, halves, texts)]
    kept = [placed[0]]
    end = placed[-1]
    for label in placed[1:-1]:
        if kept[-1][0] + kept[-1][1] + 6 <= label[0] - label[1] and label[0] + label[1] + 6 <= end[0] - end[1]:
            kept.append(label)
    if kept[-1][0] + kept[-1][1] + 6 <= end[0] - end[1]:
        kept.append(end)
    return [(centre, text) for centre, _, text in kept]


def _wrap_legend(figure: Figure, entries: list[tuple[str, str]], y: float, left: float = 0) -> float:
    x = left
    for role, label in entries:
        needed = 17 + len(label) * CHARACTER_WIDTH + 16
        if x > left and x + needed > figure.width:
            x, y = left, y + 20
        figure.rect(x, y - 10, 11, 11, role)
        figure.text(x + 17, y, label, "ink")
        x += needed
    return y


@dataclass
class _Axes:
    left: float
    top: float
    right: float
    bottom: float
    x_ticks: list[float]
    y_ticks: list[float]

    def x(self, value: float) -> float:
        low, high = self.x_ticks[0], self.x_ticks[-1]
        return self.left + (value - low) / (high - low) * (self.right - self.left)

    def y(self, value: float) -> float:
        low, high = self.y_ticks[0], self.y_ticks[-1]
        return self.bottom - (value - low) / (high - low) * (self.bottom - self.top)


def _axes(figure: Figure, xs: list[float], ys: list[float], x_label: str, y_label: str, top: float) -> _Axes:
    (x_ticks, x_step), (y_ticks, y_step) = _ticks(min(xs), max(xs)), _ticks(min(ys), max(ys))
    y_texts = _tick_texts(y_ticks, y_step)
    gutter = max(map(len, y_texts)) * CHARACTER_WIDTH + 12
    axes = _Axes(gutter, top + 24, figure.width - 14, figure.height - 46, x_ticks, y_ticks)
    figure.text(0, top + 9, y_label)
    for value, text in zip(y_ticks, y_texts):
        figure.line(axes.left, axes.y(value), axes.right, axes.y(value))
        figure.text(axes.left - 8, axes.y(value) + 5, text, anchor="end")
    for centre, text in _row_labels([axes.x(value) for value in x_ticks], _tick_texts(x_ticks, x_step), figure.width):
        figure.text(centre, axes.bottom + 19, text, anchor="middle")
    figure.line(axes.left, axes.bottom, axes.right, axes.bottom, "rule")
    figure.text((axes.left + axes.right) / 2, figure.height - 4, x_label, anchor="middle")
    return axes


def _scatter(rows: list[dict[str, object]], send: str, receive: str, failing: set[str], judged: bool) -> Figure | None:
    points = []
    for row in rows:
        cost, amount = _number(row.get("expected_sender_cost")), _number(row.get("expected_recipient_amount"))
        if cost is not None and amount is not None:
            points.append((str(row["route_id"]), cost, amount, row))
    if len(points) < 2:
        return None
    names = short_names([str(row["route_id"]) for row in rows])
    figure = Figure("Cost against delivered amount",
                    "Up and to the left is better: the recipient expects more and the sender expects to pay less.", 320)
    legend = [("pass", "Passes every guardrail"), ("fail", "Fails a guardrail")] if judged else []
    top = _wrap_legend(figure, legend, 12) + 14 if legend else 0
    axes = _axes(figure, [item[1] for item in points], [item[2] for item in points],
                 f"Expected sender cost ({send})", f"Expected recipient amount ({receive})", top)
    placed: list[tuple[float, float, float]] = []
    for route_id, cost, amount, row in points:
        x, y = axes.x(cost), axes.y(amount)
        role = ("fail" if route_id in failing else "pass") if judged else "accent"
        figure.dot(x, y, 6, role, title=f"{route_id}: cost {row['expected_sender_cost']} {send}, recipient {row['expected_recipient_amount']} {receive}")
        if len(points) > MAX_BAR_ROUTES:
            continue
        label = names[route_id]
        width = len(label) * CHARACTER_WIDTH
        flip = x + 11 + width > axes.right
        start = x - 11 - width if flip else x + 11
        # Try nearby baselines until the label clears the ones already drawn.
        for offset in (5, -11, 21, -27, 37):
            baseline = y + offset
            if axes.top - 4 <= baseline <= axes.bottom - 2 and all(
                    abs(baseline - other) > 14 or start > end or start + width < begin for begin, end, other in placed):
                placed.append((start, start + width, baseline))
                figure.text(x - 11 if flip else x + 11, baseline, label, "ink", "end" if flip else "start")
                break
    return figure


def _bars(title: str, summary: str, rows: list[tuple[str, list[tuple[str, float]], str, str]], *,
          limit: tuple[float, str] | None = None, legend: list[tuple[str, str]] | None = None,
          ceiling: float | None = None) -> Figure | None:
    """Horizontal bars from a zero baseline: (name, [(role, value)], value text, hover title)."""
    shown = rows[:MAX_BAR_ROUTES]
    if not shown:
        return None
    if len(rows) > len(shown):
        summary += f" Showing {len(shown)} of {len(rows)} routes; the table lists all of them."
    figure = Figure(title, summary, 0)
    top = _wrap_legend(figure, legend, 12) + 16 if legend else 4
    if limit is not None:
        top += 18
    left = max(len(row[0]) for row in shown) * CHARACTER_WIDTH + 12
    right = figure.width - max(len(row[2]) for row in shown) * CHARACTER_WIDTH - 12
    totals = [sum(value for _, value in row[1]) for row in shown]
    largest = ceiling if ceiling is not None else max([*totals, limit[0] if limit else 0.0]) or 1.0
    scale = (right - left) / largest
    step = 34
    for index, (name, parts, value_text, hover) in enumerate(shown):
        y = top + index * step
        figure.text(left - 10, y + 19, name, "ink", "end")
        x = left
        for role, value in parts:
            figure.rect(x, y + 5, value * scale, 18, role, title=hover)
            x += value * scale
        figure.text(x + 8, y + 19, value_text, "ink")
    bottom = top + len(shown) * step
    figure.line(left, top - 2, left, bottom, "rule")
    if limit is not None and 0 <= limit[0] <= largest:
        x = left + limit[0] * scale
        figure.line(x, top - 6, x, bottom, "limit", width=1.5, dashed=True)
        width = len(limit[1]) * CHARACTER_WIDTH
        figure.text(min(max(x, left + width / 2), figure.width - width / 2), top - 11, limit[1], "limit", "middle")
    figure.height = bottom + 6
    return figure


def _route_figures(report: dict[str, object]) -> list[Figure]:
    routes = [row for row in report["routes"] if isinstance(row, dict)]
    names = short_names([str(row["route_id"]) for row in routes])
    currency = routes[0].get("currency", {}) if routes else {}
    send, receive = str(currency.get("send", "send")), str(currency.get("receive", "receive"))
    ranking = report.get("ranking")
    judged = isinstance(ranking, dict)
    failed = {str(item["route_id"]): item["failed_guardrails"] for item in ranking["guardrail_rejections"]} if judged else {}
    objective = report.get("objective")
    guardrails = objective.get("guardrails", {}) if isinstance(objective, dict) else {}
    figures: list[Figure | None] = [_scatter(routes, send, receive, set(failed), judged)]

    parts = (("series1", "explicit_fee_send", "Fees"), ("series2", "liquidity_carry_cost_send", "Liquidity carry"),
             ("series4", "expected_failure_recovery_cost_send", "Unreturned principal"))
    ordered = sorted(routes, key=lambda row: (_number(row["expected_sender_cost"]) or 0.0, str(row["route_id"])))
    figures.append(_bars(
        "What the sender pays for", f"Expected sender cost in {send}, lowest first.",
        [(names[str(row["route_id"])], [(role, _number(row.get(key)) or 0.0) for role, key, _ in parts], str(row["expected_sender_cost"]),
          f"{row['route_id']}: " + ", ".join(f"{label.lower()} {row.get(key)}" for _, key, label in parts)) for row in ordered],
        legend=[(role, label) for role, _, label in parts],
    ))

    def metric(title: str, summary: str, key: str, guardrail: str, limit_text: str, unit: str, *, highest_first: bool) -> Figure | None:
        threshold = _number(guardrails.get(guardrail))
        ranked = sorted(routes, key=lambda row: ((_number(row[key]) or 0.0) * (-1 if highest_first else 1), str(row["route_id"])))

        def role(row: dict[str, object]) -> str:
            if threshold is None:
                return "accent"
            return "fail" if guardrail in failed.get(str(row["route_id"]), ()) else "pass"

        return _bars(title, summary,
                     [(names[str(row["route_id"])], [(role(row), _number(row[key]) or 0.0)], f"{row[key]}{unit}", f"{row['route_id']}: {row[key]}{unit}") for row in ranked],
                     limit=None if threshold is None else (threshold, f"{limit_text} {guardrails[guardrail]}{unit}"),
                     ceiling=1.0 if highest_first else None)

    figures.append(metric("Chance of arriving on time", "Probability of successful completion by the declared deadline.",
                          "probability_by_deadline", "minimum_probability_by_deadline", "Minimum", "", highest_first=True))
    figures.append(metric("How long the slow cases take", "95th percentile of hours to a final state, shortest first.",
                          "tail_completion_time_hours", "maximum_tail_hours", "Maximum", " h", highest_first=False))
    return [figure for figure in figures if figure is not None]


SWEEP_METRICS = (
    ("expected_sender_cost", "Expected sender cost"),
    ("expected_recipient_amount", "Expected recipient amount"),
    ("probability_by_deadline", "Probability by deadline"),
)


def _line_figure(title: str, summary: str, x_label: str, y_label: str,
                 series: list[tuple[str, list[Point]]], *, stepped: bool = False) -> Figure | None:
    shown = [(name, sorted(points)) for name, points in series[:MAX_LINE_ROUTES] if points]
    if not shown or len({x for _, points in shown for x, _, _ in points}) < 2:
        return None
    if len(series) > MAX_LINE_ROUTES:
        summary += f" Showing {MAX_LINE_ROUTES} of {len(series)} routes; the table lists all of them."
    figure = Figure(title, summary, 0)
    top = _wrap_legend(figure, [(SERIES_ROLES[index], name) for index, (name, _) in enumerate(shown)], 12) + 14
    figure.height = top + 250
    axes = _axes(figure, [x for _, points in shown for x, _, _ in points], [y for _, points in shown for _, y, _ in points], x_label, y_label, top)
    for index, (name, points) in enumerate(shown):
        drawn = [(axes.x(x), axes.y(y)) for x, y, _ in points]
        if stepped:
            drawn = [point for index_, (x, y) in enumerate(drawn)
                     for point in ([(x, drawn[index_ - 1][1])] if index_ else []) + [(x, y)]]
        figure.path(drawn, SERIES_ROLES[index])
        for x, y, text in points:
            figure.dot(axes.x(x), axes.y(y), 3.5, SERIES_ROLES[index], title=f"{name}: {text}")
    return figure


def _grouped(rows: list[dict[str, object]], x_key: str, y_key: str) -> list[tuple[str, list[Point]]]:
    names = short_names([str(row["route_id"]) for row in rows])
    series: dict[str, list[Point]] = {}
    for row in rows:
        points = series.setdefault(names[str(row["route_id"])], [])
        x, y = _number(row.get(x_key)), _number(row.get(y_key))
        if x is not None and y is not None:
            points.append((x, y, f"{row[x_key]}, {row[y_key]}"))
    return list(series.items())


def _sweep_figures(report: dict[str, object]) -> list[Figure]:
    rows = report["rows"]
    if not rows:
        return []
    parameter = str(rows[0]["parameter"])
    figures = []
    for key, label in SWEEP_METRICS:
        series = _grouped(rows, "value", key)
        if key != "expected_sender_cost" and all(len({y for _, y, _ in points}) <= 1 for _, points in series):
            continue  # A metric the parameter never moves is a set of flat lines.
        figure = _line_figure(f"{label} as {parameter} changes", "Each point is one evaluated value. Nothing between points is modelled.",
                              parameter, label, series)
        if figure is not None:
            figures.append(figure)
    return figures


def _grid_figures(rows: list[dict[str, object]]) -> list[Figure]:
    """One heat table per route, of sender cost or, when these inputs never move cost, recipient amount."""
    figures = []
    routes: dict[str, list[dict[str, object]]] = {}
    for row in rows:
        routes.setdefault(str(row["route_id"]), []).append(row)
    def moves(name: str) -> bool:
        return any(len({_number(row.get(name)) for row in cells}) > 1 for cells in routes.values())

    key, label = next((metric for metric in SWEEP_METRICS[:2] if moves(metric[0])), SWEEP_METRICS[0])
    values = [value for row in rows if (value := _number(row.get(key))) is not None]
    if not values:
        return []
    low, high = min(values), max(values)
    for route_id, cells in list(routes.items())[:MAX_FIGURES]:
        columns = list(dict.fromkeys(str(row["value_b"]) for row in cells))
        lines = list(dict.fromkeys(str(row["value_a"]) for row in cells))
        if len(columns) > 6 or len(columns) * len(lines) > MAX_GRID_CELLS:
            continue
        judged = any(isinstance(row.get("guardrails_pass"), bool) for row in cells)
        summary = f"{label}. Bars run from the lowest to the highest value across every route."
        if judged:
            summary += " Red cells fail a declared guardrail."
        figure = Figure(route_id, summary, 58 + 42 * len(lines) + 4)
        first = cells[0]
        left = max(len(text) for text in lines) * CHARACTER_WIDTH + 14
        width = (figure.width - left) / len(columns)
        figure.text(left, 12, f"{first['parameter_b']} across, {first['parameter_a']} down")
        for index, text in enumerate(columns):
            figure.text(left + index * width + 8, 36, text, "muted")
        for index, text in enumerate(lines):
            figure.text(left - 10, 46 + index * 42 + 24, text, "muted", "end")
        for row in cells:
            value = _number(row.get(key))
            if value is None:
                continue
            x, y = left + columns.index(str(row["value_b"])) * width, 46 + lines.index(str(row["value_a"])) * 42
            role = "accent" if not judged else "pass" if row.get("guardrails_pass") else "fail"
            share = 0.15 + 0.85 * ((value - low) / (high - low)) if high > low else 1.0
            title = f"{first['parameter_a']} {row['value_a']}, {first['parameter_b']} {row['value_b']}: {label.lower()} {row[key]}"
            figure.rect(x + 1, y + 1, width - 3, 38, "raised", title=title)
            figure.rect(x + 1, y + 35, (width - 3) * share, 4, role, title=title)
            figure.text(x + 8, y + 23, str(row[key]), "ink")
        figures.append(figure)
    return figures


def _profile_figures(report: dict[str, object]) -> list[Figure]:
    figure = _line_figure("Probability of delivery over time", "Each step is a declared outcome. Failure recovery never counts as delivery.",
                          "Hours since sending", "Delivered probability", _grouped(report["rows"], "hours", "successful_by_time"), stepped=True)
    return [figure] if figure is not None else []




def _pareto_figures(report: dict[str, object]) -> list[Figure]:
    figure = _scatter(list(report.get("frontier", [])), "send currency", "receive currency", set(), False)
    if figure is None:
        return []
    figure.title = "The frontier"
    figure.summary = "No route here beats another on both measures. Moving right costs more and delivers more."
    return [figure]


def report_figures(report: dict[str, object]) -> list[Figure]:
    """Return the figures a report supports, or an empty list for table-only reports."""
    version = report.get("report_version")
    builder: Callable[[dict[str, object]], list[Figure]] | None = {
        "corridor-lab.report/v1": _route_figures,
        "corridor-lab.sensitivity/v1": _sweep_figures,
        "corridor-lab.transaction-sweep/v1": _sweep_figures,
        "corridor-lab.stress-grid/v1": lambda item: _grid_figures(item["rows"]),
        "corridor-lab.pareto/v1": _pareto_figures,
    }.get(version)
    if version == "corridor-lab.analysis/v1":
        builder = {
            "deadline-profile": _profile_figures,
            "transaction-grid": lambda item: _grid_figures(item["rows"]),
        }.get(str(report.get("analysis")))
    return builder(report)[:MAX_FIGURES] if builder is not None else []
