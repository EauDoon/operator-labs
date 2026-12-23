"""Deterministic JSON, CSV, Markdown, and HTML report renderers."""

from __future__ import annotations

import csv
import html
import io
import re

from .canonical import MAX_REPORT_BYTES, canonical_dumps

# A leading sign only starts a formula when digits follow it; a bare negative
# number such as -0.04 is a declared metric value and must round-trip as one.
_PLAIN_NUMBER = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)$")


def _safe_csv_cell(value: object) -> object:
    """Prefix text that spreadsheet software can treat as a formula."""
    if not isinstance(value, str) or _PLAIN_NUMBER.match(value):
        return value
    for character in value:
        # A leading C0 control or DEL is skipped by some spreadsheets, which
        # then treat the following "=+-@" as a formula. Quote those cells too.
        if character in "=+-@\t\r" or ord(character) < 32 or ord(character) == 127:
            return "'" + value
        if character.isspace():
            continue
        break
    return value


def _csv_text(rows: list[dict[str, object]], fields: list[str]) -> str:
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore", lineterminator="\n")
    writer.writeheader()
    writer.writerows([{key: _safe_csv_cell(value) for key, value in row.items()} for row in rows])
    return stream.getvalue()


def render_csv(report: dict[str, object]) -> str:
    if report.get("report_version") == "corridor-lab.batch/v1":
        raise ValueError("Portfolio batches do not support CSV. Choose Markdown or JSON.")
    if report.get("report_version") == "corridor-lab.analysis/v1":
        return _csv_text(report["rows"], report["columns"])
    if report.get("report_version") == "corridor-lab.scenario-diff/v1":
        fields = ["route_id", "metric", "baseline", "candidate", "delta"]
        if "mapped_routes" in report:
            fields.insert(0, "baseline_route_id")
        rows = list(report["rows"])
        if "regression_gate_passed" in report:
            fields.extend(["max_regression", "within_limit", "regression_gate_passed"])
            rows = [dict(row, regression_gate_passed=report["regression_gate_passed"]) for row in rows]
            rows.extend({"route_id": old, "metric": "removed_route", "regression_gate_passed": False}
                        for old in report["removed_routes"])
        if "transaction_changes" in report:
            fields.append("transaction_gate_passed")
            rows.extend({"metric": name, **values} for name, values in report["transaction_changes"].items())
            rows = [dict(row, transaction_gate_passed=report["transaction_gate_passed"]) for row in rows]
        if "guardrail_transitions" in report:
            fields.extend(["transition", "baseline_failures", "candidate_failures"])
            if "baseline_guardrails" in report:
                fields.extend(["under_baseline", "failures_under_baseline"])
            for item in report["guardrail_transitions"]:
                row = dict(item, metric="guardrail_transition")
                if "failures_under_baseline" in row:
                    row["failures_under_baseline"] = ", ".join(row["failures_under_baseline"])
                for key in ("baseline_failures", "candidate_failures"):
                    row[key] = "unknown" if row[key] is None else ", ".join(row[key])
                rows.append(row)
        return _csv_text(rows, fields)
    if report.get("report_version") == "corridor-lab.pareto/v1":
        frontier = report.get("frontier")
        if not isinstance(frontier, list):
            raise ValueError("Pareto report has no frontier rows")
        return _csv_text(
            [dict(item) for item in frontier],
            ["route_id", "expected_recipient_amount", "expected_sender_cost"],
        )
    if "rows" in report:
        rows = report["rows"]
        assert isinstance(rows, list)
        if report.get("report_version") == "corridor-lab.stress-grid/v1":
            return _csv_text(
                [dict(row) for row in rows],
                [
                    "route_id",
                    "parameter_a",
                    "value_a",
                    "parameter_b",
                    "value_b",
                    "guardrails_pass",
                    "failed_guardrails",
                    "expected_recipient_amount",
                    "expected_sender_cost",
                    "probability_by_deadline",
                ],
            )
        return _csv_text(
            [dict(row) for row in rows],
            [
                "route_id",
                "parameter",
                "value",
                "expected_recipient_amount",
                "expected_sender_cost",
                "probability_by_deadline",
                "probability_by_deadline_definition",
                "tail_completion_time_hours",
            ] + (["guardrails_pass", "failed_guardrails"] if report.get("report_version") == "corridor-lab.transaction-sweep/v1" else []),
        )
    routes = report.get("routes")
    if not isinstance(routes, list):
        raise TypeError("report has no tabular rows")
    rows: list[dict[str, object]] = []
    for route in routes:
        item = dict(route)
        currency = item.pop("currency")
        declared_inputs = item.pop("declared_inputs")
        declared_transaction = declared_inputs["transaction"]
        declared_route = declared_inputs["route"]
        item["send_currency"] = currency["send"]
        item["receive_currency"] = currency["receive"]
        item["send_precision"] = declared_transaction["send_precision"]
        item["receive_precision"] = declared_transaction["receive_precision"]
        item["fx_rate"] = declared_route["fx_rate"]
        item["fixed_fee_send_declared"] = declared_route["fixed_fee_send"]
        item["percent_fee_bps"] = declared_route["percent_fee_bps"]
        item["fx_spread_bps"] = declared_route["fx_spread_bps"]
        item["prefunding_amount_send"] = declared_route["liquidity"]["prefunding_amount_send"]
        item["annual_cost_of_capital_bps"] = declared_route["liquidity"]["annual_cost_of_capital_bps"]
        item["holding_days"] = declared_route["liquidity"]["holding_days"]
        item["volume_per_period"] = declared_transaction["volume_per_period"]
        rows.append(item)
    return _csv_text(
        rows,
        [
            "route_id",
            "label",
            "send_currency",
            "receive_currency",
            "send_precision",
            "receive_precision",
            "recipient_amount",
            "expected_recipient_amount",
            "explicit_fee_send",
            "fx_spread_cost_receive",
            "liquidity_carry_cost_send",
            "expected_failure_recovery_cost_send",
            "expected_sender_cost",
            "probability_by_deadline",
            "probability_by_deadline_definition",
            "expected_completion_time_hours",
            "median_completion_time_hours",
            "tail_completion_time_hours",
            "fx_rate",
            "fixed_fee_send_declared",
            "percent_fee_bps",
            "fx_spread_bps",
            "prefunding_amount_send",
            "annual_cost_of_capital_bps",
            "holding_days",
            "volume_per_period",
        ],
    )


def _cell(value: object) -> str:
    text = html.escape(str(value).replace("\n", " ").replace("\r", " "), quote=True)
    for character in "\\[]()!":
        text = text.replace(character, "\\" + character)
    return text.replace("|", "\\|").replace("`", "&#96;")


def _currency(report: dict[str, object], key: str, fallback: str) -> str:
    transaction = report.get("transaction")
    if isinstance(transaction, dict) and isinstance(transaction.get(key), str):
        return transaction[key]
    return fallback


def _batch_item_error(item: dict[str, object]) -> str:
    nested = item.get("report")
    if isinstance(nested, dict):
        error = nested.get("error")
        if isinstance(error, str):
            return error
    return ""


def _objective_summary(report: dict[str, object]) -> str:
    objective = report.get("objective")
    if not isinstance(objective, dict):
        return ""
    metric = objective.get("metric")
    metric_text = {
        "maximize_expected_recipient_amount": "maximize expected recipient amount",
        "minimize_expected_sender_cost": "minimize expected sender cost",
    }.get(metric, _cell(metric))
    guardrails = objective.get("guardrails")
    if not isinstance(guardrails, dict) or not guardrails:
        return f"The explicit objective is to {metric_text}."
    conditions: list[str] = []
    if "minimum_probability_by_deadline" in guardrails:
        conditions.append(f"minimum successful-by-deadline probability `{_cell(guardrails['minimum_probability_by_deadline'])}`")
    if "maximum_tail_hours" in guardrails:
        conditions.append(f"maximum tail time `{_cell(guardrails['maximum_tail_hours'])}` hours")
    return f"The explicit objective is to {metric_text}, with guardrails: {'; '.join(conditions)}."


def _comparison_explanation(report: dict[str, object]) -> list[str]:
    send_currency = _currency(report, "send_currency", "send currency")
    receive_currency = _currency(report, "receive_currency", "receive currency")
    lines = [
        "",
        "## How to read this report",
        "",
        f"Recipient figures are in `{receive_currency}` and sender-cost figures are in `{send_currency}`.",
        "`Recipient` is conditional on success; `Expected recipient` assigns zero recipient value to failure outcomes.",
        "`Expected sender cost` combines declared explicit fees, liquidity carrying cost, and expected unreturned principal after failure and recovery.",
        "`Successful by deadline probability` counts success states only when their declared delay is no greater than the stated deadline.",
        "Completion-time metrics are discrete outcome percentiles: median is the 50th percentile and tail time is the 95th percentile of time to a final state.",
    ]
    ranking = report.get("ranking")
    if isinstance(ranking, dict):
        lines.append(f"{_objective_summary(report)} The displayed ranking is an ordering under those declared conditions, not a recommendation.")
    else:
        lines.append("No ranking is displayed because this scenario has no explicit objective and guardrails; this report does not recommend a route.")
    break_even = report.get("break_even_volumes")
    if isinstance(break_even, list) and break_even:
        lines.extend(["", "### Break-even volume", ""])
        for item in break_even:
            left = _cell(item.get("left_route_id", "left route"))
            right = _cell(item.get("right_route_id", "right route"))
            status = item.get("status")
            if status == "computed":
                volume = _cell(item.get("volume_transactions_per_period", ""))
                lines.append(f"- `{left}` and `{right}` break even at `{volume}` transactions per period under the declared expected sender costs.")
            elif status == "no_finite_break_even":
                lines.append(f"- `{left}` and `{right}` have no finite break-even volume under the declared sender-cost model.")
            else:
                lines.append(f"- `{left}` and `{right}` have no positive break-even volume under the declared sender-cost model.")
    return lines


def _sensitivity_explanation() -> list[str]:
    return [
        "",
        "## How to read this sensitivity report",
        "",
        "Each row changes exactly one declared route parameter while holding the remaining scenario assumptions fixed.",
        "Expected recipient assigns zero recipient value to failure outcomes. Expected sender cost combines declared fees, liquidity carry, and expected unreturned principal.",
        "Successful by deadline probability counts only success states with delay no greater than the declared deadline. This is a deterministic what-if calculation, not a forecast or recommendation.",
    ]


_MARKDOWN_HEADING = re.compile(r"(#{1,6}) ")


def _nested_markdown(report: dict[str, object]) -> list[str]:
    """Render a sub-report two heading levels deeper so it nests under its item."""
    lines: list[str] = []
    for line in render_markdown(report).splitlines():
        match = _MARKDOWN_HEADING.match(line)
        if match:
            level = min(len(match.group(1)) + 2, 6)
            line = "#" * level + line[match.end(1):]
        lines.append(line)
    return lines


def _project_run_markdown(report: dict[str, object]) -> str:
    items = [item for item in report.get("items", []) if isinstance(item, dict)]
    variant_run = any("variant" in item for item in items)
    headers = ["Item", "Variant", "Experiment", "Status"] if variant_run else ["Item", "Experiment", "Analysis", "Status"]
    include_errors = any(_batch_item_error(item) for item in items)
    if include_errors:
        headers.append("Error")
    lines = [
        "# Corridor Lab project run",
        "",
        f"Project: `{_cell(report.get('project_id', ''))}`",
        "",
        f"Status: `{_cell(report.get('status', 'unresolved'))}`",
        "",
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    for item in items:
        if variant_run:
            values = [item.get("id", ""), item.get("variant", ""), item.get("experiment", "")]
        else:
            values = [item.get("id", ""), item.get("name", ""), item.get("analysis", "")]
        values.append(item.get("status", "unresolved"))
        if include_errors:
            values.append(_batch_item_error(item))
        lines.append("| " + " | ".join(_cell(value) for value in values) + " |")
    for item in items:
        nested = item.get("report")
        if item.get("status") != "pass" or not isinstance(nested, dict):
            continue
        label = item.get("variant") if variant_run else item.get("name")
        lines.extend(["", f"## {_cell(item.get('id', ''))}: {_cell(label or '')}", ""])
        lines.extend(_nested_markdown(nested))
    return "\n".join(lines) + "\n"


def render_markdown(report: dict[str, object]) -> str:
    if report.get("report_version") == "corridor-lab.project-run/v1":
        return _project_run_markdown(report)
    scenario_id = _cell(report.get("scenario_id", "ad-hoc"))
    lines = ["# Corridor Lab report", "", f"Synthetic scenario: `{scenario_id}`", ""]
    if report.get("report_version") == "corridor-lab.analysis/v1":
        columns = report["columns"]
        lines.extend([_cell(report["analysis"]), "", _cell(report["scope"]), "",
                      "| " + " | ".join(_cell(column) for column in columns) + " |",
                      "| " + " | ".join("---" for _ in columns) + " |"])
        for row in report["rows"]:
            cells = []
            for column in columns:
                value = row.get(column, "")
                if column == "failed_guardrails" and isinstance(value, list):
                    value = ", ".join(value) or "none"
                cells.append(_cell("unknown" if value is None and column in ("failed_guardrails", "guardrails_pass") else value))
            lines.append("| " + " | ".join(cells) + " |")
        if report.get("guardrail_summary"):
            lines.extend(["", "### Passing cells per route", ""])
            for item in report["guardrail_summary"]:
                lines.append(f"- {_cell(item['route_id'])} passed {item['passing_cells']} of {item['total_cells']} sampled cells.")
        return "\n".join(lines) + "\n"
    if report.get("report_version") == "corridor-lab.scenario-diff/v1":
        fields = ["route_id", "metric", "baseline", "candidate", "delta"]
        labels = ["Route", "Metric", "Baseline", "Candidate", "Delta"]
        align = ["---", "---", "---:", "---:", "---:"]
        if "mapped_routes" in report:
            fields.insert(0, "baseline_route_id")
            labels.insert(0, "Baseline route")
            align.insert(0, "---")
        if "regression_gate_passed" in report:
            fields.extend(["max_regression", "within_limit"])
            labels.extend(["Max regression", "Within limit"])
            align.extend(["---:", "---"])
            lines.append("Regression gate: " + ("pass" if report["regression_gate_passed"] else "fail"))
        if "transaction_changes" in report:
            lines.append("Transaction gate " + ("passed" if report["transaction_gate_passed"] else "failed"))
            for name, values in report["transaction_changes"].items():
                lines.append(f"- {_cell(name)} changed from {_cell(values['baseline'])} to {_cell(values['candidate'])}")
        if "guardrail_transitions" in report:
            lines.extend(["", "### Guardrail transitions", ""])
            for item in report["guardrail_transitions"]:
                lines.append(f"- {_cell(item['baseline_route_id'])} to {_cell(item['route_id'])} ({item['transition']})")
                if "under_baseline" in item:
                    lines.append(f"  - Under baseline guardrails ({item['under_baseline']})")
                for key in ("baseline_failures", "candidate_failures", "failures_under_baseline"):
                    if item.get(key):
                        lines.append(f"  - {key} {' '.join(item[key])}")
            lines.append("")
        lines.extend(["Deltas are candidate minus baseline, in the declared metric units. Changes may combine multiple assumptions.",
                      "", "| " + " | ".join(labels) + " |", "| " + " | ".join(align) + " |"])
        for row in report["rows"]:
            lines.append("| " + " | ".join(_cell(row.get(key, "")) for key in fields) + " |")
        for key in ("added_routes", "removed_routes"):
            lines.extend(["", _cell(key) + ": " + (", ".join(_cell(v) for v in report[key]) or "none")])
        return "\n".join(lines) + "\n"
    if report.get("report_version") == "corridor-lab.batch/v1":
        items = report.get("items", [])
        include_paths = any("path" in item for item in items)
        include_errors = any(_batch_item_error(item) for item in items)
        headers = ["Item", "Status"]
        if include_paths:
            headers.append("Path")
        if include_errors:
            headers.append("Error")
        lines = [
            "# Corridor Lab batch report",
            "",
            f"Status: `{_cell(report.get('status', 'unresolved'))}`",
            "",
            "| " + " | ".join(headers) + " |",
            "| " + " | ".join("---" for _ in headers) + " |",
        ]
        for item in items:
            values = [item.get("id", ""), item.get("status", "unresolved")]
            if include_paths:
                values.append(item.get("path", ""))
            if include_errors:
                values.append(_batch_item_error(item))
            lines.append("| " + " | ".join(_cell(value) for value in values) + " |")
        if "path_map" in report:
            lines.extend(["", "## Matched paths", ""])
            for old, new in report["path_map"].items():
                lines.append(f"- {_cell(old)} → {_cell(new)}")
        if "coverage" in report:
            state = "complete" if report["coverage"]["complete"] else "incomplete"
            lines.extend(["", f"Baseline coverage: {state}"])
        if "changes" in report:
            lines.extend(["", "## Changes since baseline", ""])
            for group, names in report["changes"].items():
                lines.append(f"- {group} ({len(names)})" + (" " + ", ".join(map(_cell, names)) if names else ""))
        if "retry" in report:
            retry = report["retry"]
            lines.extend(["", f"Retry only. Evaluated {retry['selected']}, omitted {retry['omitted']} from this scan."])
        return "\n".join(lines) + "\n"
    if report.get("report_version") == "corridor-lab.pareto/v1":
        lines = ["# Corridor Lab Pareto frontier", "", f"Synthetic scenario: `{scenario_id}`", "", "| Route | Expected recipient | Expected sender cost |", "| --- | ---: | ---: |"]
        for item in report.get("frontier", []):
            lines.append(f"| {_cell(item.get('route_id', ''))} | {_cell(item.get('expected_recipient_amount', ''))} | {_cell(item.get('expected_sender_cost', ''))} |")
        if "excluded" in report:
            lines.extend(["", "## Declared guardrails", ""])
            for name, value in report["objective"]["guardrails"].items():
                lines.append(f"- {_cell(name)} = {_cell(value)}")
            if not report["frontier"]:
                lines.append("- No eligible routes.")
            for row in report["excluded"]:
                lines.append(f"- {_cell(row['route_id'])} excluded for {_cell(', '.join(row['failed_guardrails']))}")
        if "dominated" in report:
            lines.extend(["", "## Dominated routes", ""])
            if not report["dominated"]:
                lines.append("None.")
            for row in report["dominated"]:
                for alt in row["by"]:
                    lines.append(
                        f"- {_cell(alt['route_id'])} over {_cell(row['route_id'])} "
                        f"with sender saving {_cell(alt['sender_saving'])} and recipient gain {_cell(alt['recipient_gain'])}"
                    )
        lines.extend(["", "Both explicit metrics remain visible. No composite score is calculated."])
        return "\n".join(lines) + "\n"
    if "rows" in report:
        if report.get("report_version") == "corridor-lab.stress-grid/v1":
            lines.extend(
                [
                    f"| Route | {_cell(report.get('parameter_a', 'Parameter A'))} | {_cell(report.get('parameter_b', 'Parameter B'))} | Expected recipient | Expected sender cost | Successful by deadline probability |",
                    "| --- | ---: | ---: | ---: | ---: | ---: |",
                ]
            )
            for row in report["rows"]:
                lines.append(
                    "| " + " | ".join(_cell(row[name]) for name in ("route_id", "value_a", "value_b", "expected_recipient_amount", "expected_sender_cost", "probability_by_deadline")) + " |"
                )
            if "guardrail_summary" in report:
                lines.extend(["", "### Declared guardrails across sampled cells", "", "| Route | Passing cells | Total cells |", "| --- | ---: | ---: |"])
                for item in report["guardrail_summary"]:
                    lines.append("| " + " | ".join(_cell(item[key]) for key in ("route_id", "passing_cells", "total_cells")) + " |")
                lines.extend(["", "Counts describe only the explicit grid, not a probability of robustness. JSON and CSV retain cell-level failures."])
            lines.extend(["", "This is an explicit two-parameter stress grid. No composite score is calculated."])
            return "\n".join(lines) + "\n"
        transaction_sweep = report.get("report_version") == "corridor-lab.transaction-sweep/v1"
        lines.extend(
            [
                "| Route | Parameter | Value | Expected recipient | Expected sender cost | Successful by deadline probability | Tail hours |" + (" guardrails_pass | failed_guardrails |" if transaction_sweep else ""),
                "| --- | --- | ---: | ---: | ---: | ---: | ---: |" + (" --- | --- |" if transaction_sweep else ""),
            ]
        )
        for row in report["rows"]:
            lines.append(
                "| "
                + " | ".join(
                    _cell(row[name])
                    for name in (
                        "route_id",
                        "parameter",
                        "value",
                        "expected_recipient_amount",
                        "expected_sender_cost",
                        "probability_by_deadline",
                        "tail_completion_time_hours",
                    )
                )
                + (" | " + " | ".join(_cell(row.get(name) if row.get(name) is not None else "unknown") for name in ("guardrails_pass", "failed_guardrails")) if transaction_sweep else "")
                + " |"
            )
        if report.get("report_version") == "corridor-lab.transaction-sweep/v1":
            lines.extend(["", "Unknown guardrail state means no objective was declared or this is an older report without guardrail results; passing guardrails does not rank or recommend a route."])
            lines.extend(["", "Each row changes one declared transaction assumption. Route fees and recovery amounts remain fixed; invalid combinations fail closed. No forecast or recommendation is implied."])
        else:
            lines.extend(_sensitivity_explanation())
        return "\n".join(lines) + "\n"
    if not isinstance(report.get("routes"), list):
        raise ValueError(f"no Markdown renderer for {report.get('report_version')}")
    send_currency = _currency(report, "send_currency", "send currency")
    receive_currency = _currency(report, "receive_currency", "receive currency")
    lines.extend(
        [
            f"| Route | Recipient ({_cell(receive_currency)}) | Expected recipient ({_cell(receive_currency)}) | Expected sender cost ({_cell(send_currency)}) | Successful by deadline probability | Tail hours |",
            "| --- | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for route in report["routes"]:
        lines.append(
            "| "
            + " | ".join(
                _cell(route[name])
                for name in (
                    "route_id",
                    "recipient_amount",
                    "expected_recipient_amount",
                    "expected_sender_cost",
                    "probability_by_deadline",
                    "tail_completion_time_hours",
                )
            )
            + " |"
        )
    if "ranking" in report:
        ranking = report["ranking"]
        lines.extend(["", "## Explicit objective ranking", ""])
        lines.append(f"Metric: `{_cell(ranking['objective_metric'])}`")
        lines.append("")
        lines.append("| Rank | Route | Objective value |")
        lines.append("| ---: | --- | ---: |")
        for item in ranking["eligible_routes"]:
            lines.append(f"| {_cell(item['rank'])} | {_cell(item['route_id'])} | {_cell(item['objective_value'])} |")
        rejections = ranking.get("guardrail_rejections", [])
        if rejections:
            if not ranking["eligible_routes"]:
                lines.extend(["", "No routes met every declared guardrail."])
            guardrail_labels = {
                "minimum_probability_by_deadline": "Minimum successful-by-deadline probability",
                "maximum_tail_hours": "Maximum tail time",
            }
            lines.extend(["", "### Guardrail rejections", "", "| Route | Failed guardrails |", "| --- | --- |"])
            for item in rejections:
                failures = "; ".join(
                    guardrail_labels.get(name, _cell(name)) for name in item["failed_guardrails"]
                )
                lines.append(f"| {_cell(item['route_id'])} | {failures} |")
    frontier = report.get("pareto_frontier")
    if isinstance(frontier, list):
        lines.extend(["", "## Pareto frontier", "", "The frontier keeps both explicit metrics visible: expected recipient amount is maximized and expected sender cost is minimized.", "", "| Route | Expected recipient | Expected sender cost |", "| --- | ---: | ---: |"])
        for item in frontier:
            lines.append(f"| {_cell(item.get('route_id', ''))} | {_cell(item.get('expected_recipient_amount', ''))} | {_cell(item.get('expected_sender_cost', ''))} |")
    lines.extend(_comparison_explanation(report))
    return "\n".join(lines) + "\n"


def render_report(report: dict[str, object], output_format: str) -> str:
    if output_format == "json":
        text = canonical_dumps(report)
    elif output_format == "csv":
        text = render_csv(report)
    elif output_format == "markdown":
        text = render_markdown(report)
    elif output_format == "html":
        from .html_report import render_html

        text = render_html(report, render_markdown(report))
    else:
        raise ValueError(f"unsupported report format: {output_format}")
    if len(text.encode("utf-8")) > MAX_REPORT_BYTES:
        raise ValueError(f"report exceeds the {MAX_REPORT_BYTES}-byte budget")
    return text
