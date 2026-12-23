"""Command-line interface for Corridor Lab."""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Mapping, Sequence
from dataclasses import replace
from decimal import Decimal, DecimalException
from pathlib import Path
from typing import Any

from . import __version__
from .analysis import (
    break_even_check,
    cost_ledger,
    deadline_profile,
    deadline_target,
    feasible_amount,
    guardrail_headroom,
    loss_profile,
    outcome_ledger,
    resolution_quantiles,
)
from .canonical import (
    InputError,
    atomic_write_text,
    protect_report_output,
    require_decimal_values,
    require_identifier,
)
from .batching import run_scenario_batch as _batch
from .route_risk import QUANTILES, TAILS, VIEWS, risk_report
from .comparison import compare_routes, evaluate_scenario, pareto_analysis
from .model import evaluate_route
from .projects import (
    MAX_EXPERIMENTS,
    ProjectManifest,
    ROW_LIMITED_ANALYSES,
    check_experiment_rows,
    create_project,
    execute_experiment,
    load_project,
    parse_experiment_argument,
    project_input_records,
    project_scenario_state,
    refresh_project,
    scenario_with_project_routes,
    write_project,
)
from .report import render_report
from .route import SENSITIVITY_PARAMETERS, Route, load_route, load_route_folder
from .scenario import Scenario, load_scenario, parse_scenario
from .scenario_diff import diff_scenarios
from .sensitivity import run_sensitivity
from .stress import run_stress_grid
from .targeting import MAX_SCENARIOS, robustness_review, target_search
from .variants import (
    SCENARIO_BASE,
    apply_variant_chain,
    base_case_label,
    parse_derived_variant,
    parse_variant_changes_argument,
    validate_variant_graph,
    variant_comparison,
    variant_diff_report,
)
from .transaction_sweep import (
    TRANSACTION_PARAMETERS,
    run_transaction_grid,
    run_transaction_sweep,
)

SCENARIO_HELP = "path to a fictional scenario JSON file"
TARGET_CONSTRAINT_HELP = (
    "NAME=THRESHOLD from expected_sender_cost_at_most, expected_recipient_amount_at_least, "
    "probability_by_deadline_at_least, tail_completion_time_hours_at_most"
)
PARAMETER_HELP = "one of " + ", ".join(SENSITIVITY_PARAMETERS)
VALUES_HELP = "comma-separated decimal values"
PROJECT_EVIDENCE_HELP = (
    "also write a self-explaining evidence document, with the verified SHA-256 of every project input, "
    "to this JSON path outside the project"
)
DEFAULT_REPORT_FORMAT = "json"
REPORT_FORMAT_ENV = "CORRIDOR_LAB_FORMAT"
TABULAR_REPORT_FORMATS = ("json", "csv", "markdown", "html")
FRONTIER_REPORT_FORMATS = ("json", "markdown", "html")
REPORT_FORMAT_BY_SUFFIX = {
    ".json": "json",
    ".md": "markdown",
    ".markdown": "markdown",
    ".csv": "csv",
    ".html": "html",
    ".htm": "html",
}


def resolve_report_format(
    explicit: str | None,
    output: str | None,
    allowed: tuple[str, ...],
    *,
    environ: Mapping[str, str] | None = None,
) -> str:
    """Choose a report format from --format, --output suffix, env, then JSON."""
    if explicit is not None:
        if explicit not in allowed:
            raise InputError(f"unsupported report format: {explicit}")
        return explicit
    suffix_format = _format_from_output_path(output)
    if suffix_format is not None:
        if suffix_format not in allowed:
            raise InputError(
                f"--output suffix implies {suffix_format}, which is not supported (choose {', '.join(allowed)})"
            )
        return suffix_format
    env_format = _format_from_env(environ)
    if env_format is not None:
        if env_format not in allowed:
            raise InputError(
                f"{REPORT_FORMAT_ENV}={env_format} is not supported (choose {', '.join(allowed)})"
            )
        return env_format
    if DEFAULT_REPORT_FORMAT in allowed:
        return DEFAULT_REPORT_FORMAT
    return allowed[0]


def _format_from_output_path(output: str | None) -> str | None:
    if output is None:
        return None
    text = output.strip()
    if not text:
        return None
    return REPORT_FORMAT_BY_SUFFIX.get(Path(text).suffix.lower())


def _format_from_env(environ: Mapping[str, str] | None) -> str | None:
    source = os.environ if environ is None else environ
    raw = source.get(REPORT_FORMAT_ENV)
    if raw is None:
        return None
    text = raw.strip().casefold()
    if not text:
        return None
    return text


def _command_formats(command: str) -> tuple[str, ...]:
    if command in {"pareto", "batch"}:
        return FRONTIER_REPORT_FORMATS
    return TABULAR_REPORT_FORMATS


def _add_output_options(
    parser: argparse.ArgumentParser,
    *,
    formats: tuple[str, ...] = TABULAR_REPORT_FORMATS,
) -> None:
    if "csv" in formats:
        format_help = (
            "json, csv, markdown, or html (default: json; inferred from --output or "
            f"{REPORT_FORMAT_ENV})"
        )
    else:
        format_help = (
            "json, markdown, or html (default: json; csv is not supported; inferred from "
            f"--output or {REPORT_FORMAT_ENV})"
        )
    parser.add_argument("--format", choices=formats, default=None, help=format_help)
    parser.add_argument("--output", help="write the report to this UTF-8 path")
    parser.add_argument("--evidence", help="also write a self-explaining evidence document to this JSON path")


def _declared_inputs(args: argparse.Namespace) -> tuple[list[Path], list[Path]]:
    """Return (input files, scanned directories) named on the command line."""
    inputs: list[Path] = []
    scanned: list[Path] = []
    for name in ("scenario", "baseline", "routes", "input_dir"):
        raw = getattr(args, name, None)
        if raw is None:
            continue
        sources = raw if isinstance(raw, (list, tuple)) else [raw]
        for source_text in sources:
            source = Path(source_text)
            (scanned if source.is_dir() else inputs).append(source)
    return inputs, scanned


def _write_evidence(args: argparse.Namespace, report: dict[str, object]) -> None:
    """Write the optional evidence bundle after a successful report emission.

    The evidence names the sources the command actually read. Command-line
    text is not copied in: it can carry host paths the report never used.
    """
    from .evidence import build_evidence, write_evidence

    if not getattr(args, "evidence", None):
        return
    inputs, scanned = _declared_inputs(args)
    scenario = getattr(args, "scenario", None)
    if isinstance(scenario, (list, tuple)):
        scenario_source = "; ".join(str(item) for item in scenario)
    else:
        scenario_source = str(scenario) if scenario else ""
    document = build_evidence(report, scenario_source=scenario_source,
                              routes_source=str(args.routes) if getattr(args, "routes", None) else "",
                              baseline_source=str(args.baseline) if getattr(args, "baseline", None) else "",
                              scenario_directory=str(args.input_dir) if getattr(args, "input_dir", None) else "",
                              notes="Generated by corridorlab " + (args.command or ""))
    write_evidence(args.evidence, document, inputs=tuple(inputs), scanned_dirs=tuple(scanned))


def _add_scenario_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("scenario", help=SCENARIO_HELP)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="corridorlab", description="Compare fictional payment route scenarios.")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

    from .study_cli import add_commands
    add_commands(commands)

    for name, description in VIEWS.items():
        risk = commands.add_parser(name, help=description)
        _add_scenario_argument(risk)
        if name in QUANTILES | TAILS:
            risk.add_argument("--probability", required=True,
                              help="conditional quantile or worst tail mass, greater than 0 and at most 1")
        if name == "unresolved-outlook":
            risk.add_argument("--at-hours", required=True, action="append", help="nonnegative time since initiation")
        if name == "recovery-target":
            risk.add_argument("--amount", required=True, action="append", help="expected cash in sender currency")
        _add_output_options(risk)
    starter = commands.add_parser("init", help="create a fictional scenario at a new file path")
    starter.add_argument("--output", required=True, help="new scenario JSON file, never overwritten")
    validate = commands.add_parser("validate", help="validate a synthetic scenario contract")
    _add_scenario_argument(validate)
    costs = commands.add_parser("cost-ledger", help="reconcile unrounded sender-cost components")
    _add_scenario_argument(costs)
    _add_output_options(costs)
    target = commands.add_parser("deadline-target", help="find the earliest time meeting a declared delivery probability")
    _add_scenario_argument(target)
    target.add_argument("--probability", required=True, help="unconditional delivery probability from 0 to 1")
    _add_output_options(target)
    quantiles = commands.add_parser("resolution-quantiles", help="inspect explicit quantiles of final-state time")
    _add_scenario_argument(quantiles)
    quantiles.add_argument("--probabilities", required=True, help="comma-separated probabilities greater than 0 and at most 1")
    _add_output_options(quantiles)
    losses = commands.add_parser("loss-profile", help="inspect declared principal-loss exceedance probabilities")
    _add_scenario_argument(losses)
    losses.add_argument("--thresholds", help="distinct nonnegative loss levels in send units, comma separated")
    losses.add_argument("--max-exceedance", help="solve for the smallest threshold meeting a probability cap in [0,1]")
    _add_output_options(losses)
    feasible = commands.add_parser("feasible-amount", help="inspect minimum amounts satisfying declared fee and recovery bounds")
    _add_scenario_argument(feasible)
    _add_output_options(feasible)
    headroom = commands.add_parser("guardrail-headroom", help="inspect margins against declared guardrails")
    _add_scenario_argument(headroom)
    _add_output_options(headroom)
    ledger = commands.add_parser("outcome-ledger", help="inspect probability-weighted outcome contributions")
    _add_scenario_argument(ledger)
    _add_output_options(ledger)
    profile = commands.add_parser("deadline-profile", help="show exact success and resolution probabilities over time")
    _add_scenario_argument(profile)
    _add_output_options(profile)
    crossing = commands.add_parser("break-even-check", help="verify whole-volume costs near declared break-even points")
    _add_scenario_argument(crossing)
    _add_output_options(crossing)
    target = commands.add_parser("target-search", help="find tested candidates satisfying declared constraints")
    _add_scenario_argument(target)
    target.add_argument("--parameter", required=True, choices=TRANSACTION_PARAMETERS)
    target.add_argument("--values", required=True, help=VALUES_HELP)
    target.add_argument("--constraint", action="append", required=True,
                        help="use a number or baseline for THRESHOLD in NAME=THRESHOLD. "
                             "Names include expected_sender_cost_at_most, expected_recipient_amount_at_least, "
                             "probability_by_deadline_at_least, tail_completion_time_hours_at_most")
    target.add_argument("--shared-route", action="append", metavar="ROUTE_ID",
                        help="repeat for two or more routes that must accept the same tested value")
    target.add_argument("--respect-guardrails", action="store_true",
                        help="also require the scenario's probability and tail guardrails")
    target.add_argument("--nearest-current", action="store_true",
                        help="show every smallest feasible change from the current transaction")
    _add_output_options(target)
    robustness = commands.add_parser("robustness-review", help="review constraint satisfaction across declared scenarios")
    robustness.add_argument("scenario", nargs="+", help="one or more fictional scenario JSON files")
    robustness.add_argument("--constraint", action="append", required=True, help=TARGET_CONSTRAINT_HELP)
    robustness.add_argument("--require-route", action="append", default=[], metavar="ID",
                            help="exit 1 unless this route meets every constraint in every scenario (repeatable)")
    robustness.add_argument("--min-passing-routes", type=int, metavar="N",
                            help="exit 1 if any scenario has fewer than N routes satisfying all constraints")
    robustness.add_argument("--worst-margin", action="store_true",
                            help="show signed headroom and mark every worst result per route and constraint")
    _add_output_options(robustness)

    diff = commands.add_parser("diff", help="compare two fictional scenario evaluations")
    _add_scenario_argument(diff)
    diff.add_argument("--require-same-transaction", action="store_true", help="fail on changed transaction inputs")
    diff.add_argument("--baseline-guardrails", action="store_true",
                      help="also compare matched routes with baseline thresholds held fixed")
    diff.add_argument("--guardrail-transitions", action="store_true", help="show matched route eligibility changes")
    diff.add_argument("--baseline", required=True, help="baseline fictional scenario JSON")
    diff.add_argument("--map-route", action="append", metavar="OLD=NEW",
                      help="pair a removed route with its renamed counterpart, once per route")
    diff.add_argument("--max-regression", action="append", metavar="METRIC=LIMIT",
                      help="allow this much worsening in a metric's own units, once per metric")
    _add_output_options(diff)
    evaluate = commands.add_parser("evaluate", help="evaluate routes embedded in a scenario")
    _add_scenario_argument(evaluate)
    _add_output_options(evaluate)

    compare = commands.add_parser("compare", help="compare route files against a scenario transaction")
    _add_scenario_argument(compare)
    compare.add_argument("--routes", required=True, help="a route JSON file or directory of route JSON files")
    compare.add_argument("--route-id", action="append", metavar="ID",
                         help="include this declared route ID (repeat to compare a subset)")
    _add_output_options(compare)

    sensitivity = commands.add_parser("sensitivity", help="vary one declared route parameter")
    _add_scenario_argument(sensitivity)
    sensitivity.add_argument("--parameter", required=True, help=PARAMETER_HELP)
    sensitivity.add_argument("--values", required=True, help=VALUES_HELP)
    _add_output_options(sensitivity)
    sweep = commands.add_parser("transaction-sweep", help="vary a declared amount, deadline, or volume")
    _add_scenario_argument(sweep)
    sweep.add_argument("--parameter", required=True, choices=TRANSACTION_PARAMETERS)
    sweep.add_argument("--values", required=True, help=VALUES_HELP)
    _add_output_options(sweep)
    transaction_grid = commands.add_parser("transaction-grid", help="vary two transaction parameters together")
    _add_scenario_argument(transaction_grid)
    for axis in ("a", "b"):
        transaction_grid.add_argument(f"--parameter-{axis}", required=True, choices=TRANSACTION_PARAMETERS)
        transaction_grid.add_argument(f"--values-{axis}", required=True, help=VALUES_HELP)
    _add_output_options(transaction_grid)
    stress = commands.add_parser("stress-grid", help="run an explicit bounded two-parameter stress grid")
    _add_scenario_argument(stress)
    stress.add_argument("--parameter-a", required=True, help=PARAMETER_HELP)
    stress.add_argument("--values-a", required=True, help=VALUES_HELP)
    stress.add_argument("--parameter-b", required=True, help=PARAMETER_HELP)
    stress.add_argument("--values-b", required=True, help=VALUES_HELP)
    _add_output_options(stress)
    pareto = commands.add_parser("pareto", help="show the explicit two-metric Pareto frontier")
    _add_scenario_argument(pareto)
    pareto.add_argument("--eligible-only", action="store_true", help="apply declared guardrails before dominance")
    pareto.add_argument("--explain-dominance", action="store_true", help="show frontier alternatives and metric differences")
    _add_output_options(pareto, formats=FRONTIER_REPORT_FORMATS)
    batch = commands.add_parser("batch", help="evaluate a bounded directory of fictional scenarios")
    batch.add_argument("input_dir", help="directory of fictional scenario JSON files")
    batch.add_argument("--recursive", action="store_true", help="include JSON files in subdirectories")
    batch.add_argument("--include-paths", action="store_true", help="add each scenario's relative path to the batch report")
    batch.add_argument("--baseline", help="compare by relative path against a full batch JSON report with paths")
    batch.add_argument("--retry-unresolved", action="store_true", help="only evaluate unresolved baseline paths")
    batch.add_argument("--map-path", action="append", metavar="OLD=NEW",
                       help="match a removed baseline path to a new relative path, repeat for more moves")
    batch.add_argument("--require-baseline-coverage", action="store_true",
                       help="exit 1 if the full scan loses any baseline path and evaluation otherwise succeeds")
    _add_output_options(batch, formats=FRONTIER_REPORT_FORMATS)

    project = commands.add_parser("project", help="manage a saved, portable local project")
    project_commands = project.add_subparsers(dest="project_command", required=True)
    create = project_commands.add_parser("create", help="create a project manifest from explicit inputs")
    create.add_argument("--directory", required=True, help="project directory that will contain the manifest")
    create.add_argument("--project-id", required=True, help="stable project identifier")
    create.add_argument("--description", help="optional human-readable description")
    create.add_argument("--scenario", required=True, help="scenario JSON inside the project directory")
    create.add_argument("--routes", help="route JSON file or folder inside the project directory")
    create.add_argument("--baseline", help="baseline scenario JSON inside the project directory")
    create.add_argument("--variant", action="append", help="NAME=PATH named scenario reference")
    create.add_argument("--experiment", action="append", help="NAME:ANALYSIS:KEY=VALUE;... saved experiment")
    validate_project = project_commands.add_parser("validate", help="validate a project manifest and inputs")
    validate_project.add_argument("project", help="project directory or manifest JSON path")
    open_project = project_commands.add_parser("open", help="resolve a project and report missing or changed inputs")
    open_project.add_argument("project")
    add_experiment = project_commands.add_parser("add-experiment", help="add saved experiments (explicit save)")
    add_experiment.add_argument("project")
    add_experiment.add_argument("--experiment", action="append", required=True)
    replace_experiment = project_commands.add_parser("replace-experiment", help="replace saved experiments by name")
    replace_experiment.add_argument("project")
    replace_experiment.add_argument("--experiment", action="append", required=True)
    for action, help_text in (("add-variant", "save a new derived variant"),
                              ("replace-variant", "replace the changes of an existing derived variant")):
        variant_command = project_commands.add_parser(action, help=help_text)
        variant_command.add_argument("project")
        variant_command.add_argument("--variant", required=True, help="variant name")
        variant_command.add_argument("--base", help="scenario or saved variant name (default: keep the existing "
                                     "base when replacing, scenario when adding)")
        variant_command.add_argument("--changes", required=True,
                                     help="transaction.FIELD=VALUE;route.ROUTE_ID.FIELD=VALUE;...")
    show_variant = project_commands.add_parser("show-variant", help="show the assumption diff of a derived variant")
    show_variant.add_argument("project")
    show_variant.add_argument("--variant", required=True)
    show_variant.add_argument("--format", choices=("json", "markdown", "html"), default=None,
                              help="json, markdown, or html (default: markdown, or the format named by a .json or .html --output; "
                                   f"{REPORT_FORMAT_ENV} is not consulted)")
    show_variant.add_argument("--output", help="write the diff to this UTF-8 path outside the project")
    show_variant.add_argument("--evidence", help=PROJECT_EVIDENCE_HELP)
    compare_variants = project_commands.add_parser("compare-variants", help="compare route performance across named variants")
    compare_variants.add_argument("project")
    compare_variants.add_argument("--variant", action="append", help="include only these derived variants")
    compare_variants.add_argument("--format", choices=("json", "csv", "markdown", "html"), default=None)
    compare_variants.add_argument("--output", help="write the comparison to this UTF-8 path outside the project")
    compare_variants.add_argument("--evidence", help=PROJECT_EVIDENCE_HELP)
    run_variants = project_commands.add_parser("run-variants", help="run saved experiments across named variants")
    run_variants.add_argument("project")
    run_variants.add_argument("--experiment", action="append", required=True,
                              help="repeat to run distinct names in saved experiment order")
    run_variants.add_argument("--include-base", action="store_true",
                              help="run the original project scenario first as a control")
    run_variants.add_argument("--variant", action="append", help="run each selected derived variant once, in first selection order")
    run_variants.add_argument("--format", choices=("json", "markdown", "html"), default=None)
    run_variants.add_argument("--output", help="write the combined report to this UTF-8 path outside the project")
    run_variants.add_argument("--evidence", help=PROJECT_EVIDENCE_HELP)
    refresh = project_commands.add_parser(
        "refresh",
        help="accept deliberately edited inputs after validating them (explicit save)",
        description=(
            "Validate each named input and record its new SHA-256 in the manifest. The manifest is written only "
            "when every named input passes its validator and the project then loads with no problems; otherwise "
            "it is left unchanged and every blocking problem is listed. Inputs themselves are never rewritten, "
            "and unnamed inputs are never touched."
        ),
    )
    refresh.add_argument("project", help="project directory or manifest JSON path")
    refresh.add_argument("--input", action="append", required=True, dest="inputs", metavar="LABEL",
                         help="scenario, routes, baseline, or variant:NAME for a file variant; repeat for several")
    run_project = project_commands.add_parser("run", help="run saved experiments against the project inputs")
    run_project.add_argument("project", help="project directory or manifest JSON path")
    run_project.add_argument("--experiment", action="append", help="run only these named experiments")
    run_project.add_argument("--format", choices=("json", "markdown", "html"), default=None,
                             help="combined project-run report format (default: json)")
    run_project.add_argument("--output", help="write the combined report to this UTF-8 path outside the project")
    run_project.add_argument("--evidence", help=PROJECT_EVIDENCE_HELP)
    return parser


def _require_cli_text(value: str, flag: str) -> str:
    text = value.strip()
    if not text:
        raise InputError(f"{flag} must not be empty")
    return text


def _failure_text(exc: BaseException) -> str:
    """Render a CLI diagnostic that keeps the exception type and chained cause."""
    message = str(exc).strip() or type(exc).__name__
    cause = exc.__cause__
    if cause is None:
        return message
    cause_text = str(cause).strip() or type(cause).__name__
    if cause_text in message:
        return message
    return f"{message}: {cause_text}"


def _write_error(message: str) -> None:
    sys.stderr.write(f"error: {message}\n")


def _load_routes_argument(value: str) -> list[Route]:
    path = Path(_require_cli_text(value, "--routes"))
    if path.is_file():
        return [load_route(path)]
    if not path.is_dir():
        raise InputError(f"--routes is not a file or directory: {path}")
    return load_route_folder(path)


def _parse_values(raw: str, flag: str = "--values") -> list[Decimal]:
    chunks = raw.split(",")
    if not all(chunk.strip() for chunk in chunks):
        raise InputError(f"{flag} must be a comma-separated list of decimals")
    return require_decimal_values([chunk.strip() for chunk in chunks], flag)


def _variants_from_cli(pairs: list[str] | None) -> dict[str, Path]:
    variants: dict[str, Path] = {}
    for pair in pairs or []:
        name, separator, value = pair.partition("=")
        if not separator or not name.strip() or not value.strip():
            raise InputError("--variant must be NAME=PATH")
        if name.strip() in variants:
            raise InputError(f"--variant name repeated: {name.strip()}")
        variants[name.strip()] = Path(value.strip())
    return variants


def _project_experiment_args(raws: list[str] | None, scenario: Path, routes: Path | None) -> tuple:
    if raws is None:
        return ()
    experiments = [parse_experiment_argument(raw) for raw in raws]
    names = [experiment.name for experiment in experiments]
    if len(names) != len(set(names)):
        raise InputError("experiment names must be unique")
    if any(item.analysis in ROW_LIMITED_ANALYSES for item in experiments):
        raw, _ = scenario_with_project_routes(scenario, routes)
        route_count = len(parse_scenario(raw).routes)
        for item in experiments:
            check_experiment_rows(item, route_count)
    return tuple(experiments)


def _project_inputs_for_protection(loaded) -> tuple[list[Path], list[Path]]:
    inputs: list[Path] = []
    scanned: list[Path] = [loaded.path.parent]
    manifest = loaded.manifest
    if manifest.scenario.folder:
        scanned.append(loaded.path.parent / manifest.scenario.path)
    else:
        inputs.append(loaded.path.parent / manifest.scenario.path)
    for ref in (manifest.routes, manifest.baseline):
        if ref is not None:
            target = loaded.path.parent / ref.path
            (scanned if ref.folder else inputs).append(target)
    for ref in manifest.variants.values():
        target = loaded.path.parent / ref.path
        (scanned if ref.folder else inputs).append(target)
    return inputs, scanned


def _load_valid_project(args: argparse.Namespace):
    """Load the project, or report every problem and return None."""
    loaded = load_project(_require_cli_text(args.project, "project"))
    if loaded.problems:
        for problem in loaded.problems:
            _write_error(problem)
        return None
    return loaded


def _protect_project_destinations(args: argparse.Namespace, loaded) -> tuple[Path | None, Path | None]:
    """Refuse --output and --evidence destinations before anything is computed.

    Both are checked against every project input, the project directory,
    and each other, so a refused evidence path never follows a written report.
    """
    inputs, scanned = _project_inputs_for_protection(loaded)
    return _protect_report_inputs(args, inputs, scanned)


def _project_report_text(report: dict[str, object], output_format: str) -> str:
    if output_format == "json" and report.get("report_version") == "corridor-lab.project-run/v1":
        return json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    return render_report(report, output_format)


def _emit_project_report(
    args: argparse.Namespace,
    loaded,
    report: dict[str, object],
    text: str,
    destinations: tuple[Path | None, Path | None],
    saved_routes: bool,
) -> None:
    """Write the report, then the optional evidence, to already-checked destinations."""
    output_path, evidence_path = destinations
    if output_path is None:
        sys.stdout.write(text)
    else:
        atomic_write_text(output_path, text)
    if evidence_path is None:
        return
    from .evidence import build_evidence, write_evidence

    manifest = loaded.manifest
    document = build_evidence(
        report,
        scenario_source=manifest.scenario.path,
        routes_source=manifest.routes.path if saved_routes and manifest.routes is not None else "",
        project_source=str(loaded.path),
        notes=f"Generated by corridorlab project {args.project_command}",
        project_inputs=project_input_records(manifest),
    )
    inputs, scanned = _project_inputs_for_protection(loaded)
    write_evidence(evidence_path, document, inputs=tuple(inputs), scanned_dirs=tuple(scanned))


def _project_compare_variants(args: argparse.Namespace) -> int:
    loaded = _load_valid_project(args)
    if loaded is None:
        return 2
    destinations = _protect_project_destinations(args, loaded)
    base_raw, derived, saved_routes = _project_variant_state(loaded)
    parse_scenario(base_raw)
    chosen = _project_variant_arguments(args, derived)
    report = variant_comparison(base_raw, derived, loaded.manifest.project_id, only=chosen)
    output_format = resolve_report_format(args.format, args.output, ("json", "csv", "markdown", "html"))
    _emit_project_report(args, loaded, report, render_report(report, output_format), destinations, saved_routes)
    return 0


def _selected_experiments(manifest: ProjectManifest, names: list[str] | None):
    chosen = set(names) if names else {item.name for item in manifest.experiments}
    if not chosen:
        raise InputError("no saved experiments to run, use project add-experiment first")
    selected = [experiment for experiment in manifest.experiments if experiment.name in chosen]
    if len(selected) != len(chosen):
        missing = sorted(chosen - {experiment.name for experiment in selected})
        raise InputError(f"no saved experiment named {', '.join(missing)}")
    return selected


def _project_run_variants(args: argparse.Namespace) -> int:
    loaded = _load_valid_project(args)
    if loaded is None:
        return 2
    destinations = _protect_project_destinations(args, loaded)
    base_raw, derived, saved_routes = _project_variant_state(loaded)
    base_scenario = parse_scenario(base_raw)
    selected = _selected_experiments(loaded.manifest, args.experiment)
    chosen = _project_variant_arguments(args, derived)
    if not chosen:
        raise InputError("no derived variants to run, use project add-variant first")
    # Keep the same aggregate bound as a run of all saved experiments.
    cases: list[str | None] = [None, *chosen] if args.include_base else list(chosen)
    count = len(cases) * len(selected)
    if count > MAX_EXPERIMENTS:
        raise InputError(f"{count} experiment results exceed the limit of {MAX_EXPERIMENTS}. "
                         "Select fewer variants or experiments.")
    items: list[dict[str, object]] = []
    for name in cases:
        label = base_case_label(SCENARIO_BASE, chosen) if name is None else name
        try:
            scenario = base_scenario if name is None else parse_scenario(apply_variant_chain(derived, name, base_raw))
        except (InputError, OSError, ValueError, DecimalException) as exc:
            scenario = None
            problem = _failure_text(exc)
        for experiment in selected:
            try:
                if scenario is None:
                    raise InputError(problem)
                report = execute_experiment(experiment, scenario)
                status = "pass"
            except (InputError, OSError, ValueError, DecimalException) as exc:
                report = {"status": "unresolved", "error": _failure_text(exc)}
                status = "unresolved"
            items.append({"id": f"variant-{len(items) + 1:04d}", "variant": label, "experiment": experiment.name,
                          "status": status, "report": report})
    combined = {"report_version": "corridor-lab.project-run/v1", "project_id": loaded.manifest.project_id,
                "fictional": True,
                "status": "unresolved" if any(item["status"] == "unresolved" for item in items) else "pass",
                "items": items}
    output_format = resolve_report_format(args.format, args.output, ("json", "markdown", "html"))
    _emit_project_report(args, loaded, combined, _project_report_text(combined, output_format), destinations,
                         saved_routes)
    return 0 if combined["status"] == "pass" else 2


def _project_run(args: argparse.Namespace) -> int:
    loaded = _load_valid_project(args)
    if loaded is None:
        return 2
    destinations = _protect_project_destinations(args, loaded)
    raw, saved_routes = project_scenario_state(loaded)
    scenario = parse_scenario(raw)
    selected = _selected_experiments(loaded.manifest, args.experiment)
    items: list[dict[str, object]] = []
    for index, experiment in enumerate(selected, start=1):
        try:
            report = execute_experiment(experiment, scenario)
            status = "pass"
        except (InputError, OSError, ValueError, DecimalException) as exc:
            report = {"status": "unresolved", "error": _failure_text(exc)}
            status = "unresolved"
        items.append({"id": f"experiment-{index:04d}", "name": experiment.name, "analysis": experiment.analysis,
                      "status": status, "report": report})
    combined = {"report_version": "corridor-lab.project-run/v1", "project_id": loaded.manifest.project_id,
                "fictional": True,
                "status": "unresolved" if any(item["status"] == "unresolved" for item in items) else "pass",
                "items": items}
    output_format = resolve_report_format(args.format, args.output, ("json", "markdown", "html"))
    _emit_project_report(args, loaded, combined, _project_report_text(combined, output_format), destinations,
                         saved_routes)
    return 0 if combined["status"] == "pass" else 2


def _project_refresh(args: argparse.Namespace) -> int:
    result = refresh_project(_require_cli_text(args.project, "project"), list(args.inputs))
    for warning in result.warnings:
        sys.stderr.write(f"warning: {warning}\n")
    if result.problems:
        for problem in result.problems:
            _write_error(problem)
        _write_error("manifest left unchanged")
        return 2
    for outcome in result.outcomes:
        if outcome.changed:
            sys.stdout.write(f"{outcome.label}: {outcome.path} refreshed "
                             f"({outcome.old_sha256[:12]} -> {outcome.new_sha256[:12]})\n")
        else:
            sys.stdout.write(f"{outcome.label}: {outcome.path} unchanged\n")
    if result.written:
        sys.stdout.write(f"manifest updated: {result.manifest_path}\n")
    return 0


def _manifest_with_variants(loaded, derived_variants) -> ProjectManifest:
    return ProjectManifest(
        project_id=loaded.manifest.project_id,
        description=loaded.manifest.description,
        scenario=loaded.manifest.scenario,
        routes=loaded.manifest.routes,
        baseline=loaded.manifest.baseline,
        variants=loaded.manifest.variants,
        derived_variants=derived_variants,
        experiments=loaded.manifest.experiments,
    )


def _project_variant_state(loaded) -> tuple[Any, dict[str, Any], bool]:
    """Return (base raw scenario, derived variants, saved routes used) for variant actions.

    The base is the project scenario, with the saved route selection standing
    in when the scenario embeds no routes.
    """
    base_raw, saved_routes = project_scenario_state(loaded)
    derived = dict(loaded.manifest.derived_variants or {})
    return base_raw, derived, saved_routes


def _variant_problems(derived, base_raw) -> dict[str, str]:
    """Check each effective case separately, including changes inherited through a chain."""
    problems = {}
    for name in sorted(derived):
        try:
            parse_scenario(apply_variant_chain(derived, name, base_raw))
        except (InputError, ValueError, DecimalException) as exc:
            problems[name] = _failure_text(exc)
    return problems


def _show_variant_format(explicit: str | None, output: str | None) -> str:
    """An explicit --format wins; otherwise .json and .html name their format and anything else means Markdown.

    show-variant has always defaulted to Markdown, so the environment default
    is deliberately not consulted here.
    """
    if explicit is not None:
        return explicit
    suffix_format = _format_from_output_path(output)
    return suffix_format if suffix_format in {"json", "html"} else "markdown"


def _project_variant_arguments(args: argparse.Namespace, derived: dict[str, Any]) -> list[str]:
    # A repeated selection still names one case. Keep the first requested run order.
    chosen = list(dict.fromkeys(args.variant)) if args.variant else sorted(derived)
    unknown = sorted(set(chosen) - set(derived))
    if unknown:
        raise InputError(f"no derived variant named {', '.join(unknown)}")
    return chosen


def _project(args: argparse.Namespace) -> int:
    command = args.project_command
    if command == "create":
        directory = Path(_require_cli_text(args.directory, "--directory"))
        if not directory.is_dir():
            raise InputError(f"--directory must be an existing project directory: {directory}")
        scenario_path = Path(_require_cli_text(args.scenario, "--scenario"))
        routes_path = Path(args.routes) if args.routes else None
        baseline_path = Path(args.baseline) if args.baseline else None
        variants = _variants_from_cli(args.variant)
        # Validate everything that needs no input file before copying any.
        project_id = require_identifier(_require_cli_text(args.project_id, "--project-id"), "--project-id")
        experiments = _project_experiment_args(args.experiment, scenario_path, routes_path)
        create_project(
            directory, project_id=project_id, description=args.description or "", scenario=scenario_path,
            routes=routes_path, baseline=baseline_path, variants=variants, experiments=experiments,
        )
        sys.stdout.write(f"project created: {directory / 'corridor-lab.project.json'}\n")
        return 0
    if command == "validate":
        loaded = load_project(_require_cli_text(args.project, "project"))
        if loaded.problems:
            for problem in loaded.problems:
                _write_error(problem)
            return 2
        sys.stdout.write("valid\n")
        return 0
    if command == "open":
        loaded = load_project(_require_cli_text(args.project, "project"))
        sys.stdout.write(f"project: {loaded.manifest.project_id}\n")
        sys.stdout.write(f"scenario: {loaded.manifest.scenario.path}\n")
        if loaded.manifest.routes is not None:
            sys.stdout.write(f"routes: {loaded.manifest.routes.path}\n")
        if loaded.manifest.baseline is not None:
            sys.stdout.write(f"baseline: {loaded.manifest.baseline.path}\n")
        for name, ref in loaded.manifest.variants.items():
            sys.stdout.write(f"variant {name}: {ref.path}\n")
        for experiment in loaded.manifest.experiments:
            sys.stdout.write(f"experiment {experiment.name}: {experiment.analysis}\n")
        if loaded.problems:
            for problem in loaded.problems:
                _write_error(problem)
            return 2
        if loaded.manifest.derived_variants:
            base_raw, derived, _ = _project_variant_state(loaded)
            parse_scenario(base_raw)
            problems = _variant_problems(derived, base_raw)
            for name in sorted(derived):
                state = f"unresolved: {problems[name]}" if name in problems else "ready"
                sys.stdout.write(f"derived {name} (base {derived[name].base}): {state}\n")
        return 0
    if command in ("add-experiment", "replace-experiment"):
        loaded = _load_valid_project(args)
        if loaded is None:
            return 2
        requested = _project_experiment_args(args.experiment, loaded.resolved["scenario"], loaded.resolved.get("routes"))
        saved = loaded.manifest.experiments
        existing = {item.name for item in saved}
        if command == "add-experiment":
            if any(item.name in existing for item in requested):
                raise InputError("add-experiment must not replace an existing saved experiment name")
            experiments = saved + requested
        else:
            changes = {item.name: item for item in requested}
            unknown = sorted(changes.keys() - existing)
            if unknown:
                raise InputError(f"unknown saved experiment names: {', '.join(unknown)}")
            experiments = tuple(changes.get(item.name, item) for item in saved)
        write_project(loaded.path, replace(loaded.manifest, experiments=experiments), replace=True)
        sys.stdout.write(f"experiments saved: {', '.join(item.name for item in requested)}\n")
        return 0
    if command in ("add-variant", "replace-variant"):
        loaded = _load_valid_project(args)
        if loaded is None:
            return 2
        base_raw, derived, _ = _project_variant_state(loaded)
        parse_scenario(base_raw)
        name = args.variant.strip()
        replacing = command == "replace-variant"
        if replacing and name not in derived:
            raise InputError(f"no derived variant named {name}")
        if not replacing and name in loaded.manifest.all_variants:
            raise InputError(f"add-variant must not replace an existing variant: {name}")
        base = derived[name].base if replacing else "scenario"
        if args.base is not None:
            base = _require_cli_text(args.base, "base").strip()
        transaction, routes = parse_variant_changes_argument(args.changes)
        variant = parse_derived_variant(name, {"base": base, "changes": {"transaction": transaction, "routes": routes}})
        updated = {**derived, name: variant}
        validate_variant_graph(updated)
        parse_scenario(apply_variant_chain(updated, name, base_raw))
        if replacing:
            # Permit one repair at a time, but never break a previously usable case.
            before = _variant_problems(derived, base_raw)
            after = _variant_problems(updated, base_raw)
            for other, problem in after.items():
                if other not in before:
                    raise InputError(f"replacement would invalidate variant {other}: {problem}")
        write_project(loaded.path, _manifest_with_variants(loaded, updated), replace=True)
        sys.stdout.write(f"variant saved: {name}\n")
        if replacing and after:
            sys.stderr.write(f"warning: still unresolved: {', '.join(after)}\n")
        return 0
    if command == "show-variant":
        loaded = _load_valid_project(args)
        if loaded is None:
            return 2
        destinations = _protect_project_destinations(args, loaded)
        base_raw, derived, saved_routes = _project_variant_state(loaded)
        # Validate the base before deriving: a scenario that is not an object
        # used to crash here with a traceback.
        scenario_id = parse_scenario(base_raw).scenario_id
        variant = derived.get(args.variant.strip())
        if variant is None:
            raise InputError(f"no derived variant named {args.variant.strip()}")
        report = variant_diff_report(derived, args.variant.strip(), base_raw, scenario_id)
        output_format = _show_variant_format(args.format, args.output)
        _emit_project_report(args, loaded, report, render_report(report, output_format), destinations, saved_routes)
        return 0
    if command == "refresh":
        return _project_refresh(args)
    if command == "compare-variants":
        return _project_compare_variants(args)
    if command == "run-variants":
        return _project_run_variants(args)
    if command == "run":
        return _project_run(args)
    raise InputError(f"unsupported project command: {command}")


def _protect_report_inputs(
    args: argparse.Namespace,
    inputs: list[Path] | None = None,
    scanned: list[Path] | None = None,
) -> tuple[Path | None, Path | None]:
    """Refuse report and evidence destinations before anything is computed or written.

    Both destinations are checked against every declared input and against
    each other, so a collision on the evidence path can no longer leave a
    freshly written report behind. Project commands pass the project inputs
    and directory; other commands use the inputs named on the command line.
    """
    if inputs is None or scanned is None:
        inputs, scanned = _declared_inputs(args)
    output = getattr(args, "output", None)
    evidence = getattr(args, "evidence", None)
    output_path = Path(_require_cli_text(output, "--output")) if output is not None else None
    evidence_path = Path(_require_cli_text(evidence, "--evidence")) if evidence is not None else None
    if output_path is not None:
        protect_report_output(output_path, inputs + ([evidence_path] if evidence_path else []), scanned)
    if evidence_path is not None:
        protect_report_output(evidence_path, inputs + ([output_path] if output_path else []), scanned)
    return output_path, evidence_path


def _emit(text: str, output: str | None) -> None:
    if output is None:
        sys.stdout.write(text)
        return
    atomic_write_text(Path(_require_cli_text(output, "--output")), text)


def _emit_unresolved_batch_errors(batch_report: dict[str, object]) -> None:
    for item in batch_report.get("items", []):
        if not isinstance(item, dict) or item.get("status") != "unresolved":
            continue
        nested = item.get("report")
        detail = nested.get("error") if isinstance(nested, dict) else None
        if not isinstance(detail, str) or not detail.strip():
            detail = "scenario could not be evaluated"
        _write_error(f"{item.get('id', 'scenario')}: {detail}")


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "study":
            from .study_cli import run
            return run(args)
        if args.command == "init":
            from .starter import write_starter
            write_starter(Path(_require_cli_text(args.output, "--output")))
            sys.stdout.write("fictional scenario created\n")
            return 0
        if args.command == "validate":
            load_scenario(_require_cli_text(args.scenario, "scenario"))
            sys.stdout.write("valid\n")
            return 0
        if args.command == "project":
            # Project subcommands resolve their own formats and protect their
            # own outputs; several emit no report at all.
            return _project(args)
        # The list itself is available after argument parsing. Refuse an
        # oversized job before resolving output collisions or loading inputs.
        if args.command == "robustness-review" and len(args.scenario) > MAX_SCENARIOS:
            raise InputError(f"robustness review accepts at most {MAX_SCENARIOS} scenarios")
        _protect_report_inputs(args)
        output_format = resolve_report_format(
            getattr(args, "format", None),
            getattr(args, "output", None),
            _command_formats(args.command),
        )
        if args.command == "batch":
            batch_report = _batch(args.input_dir, args.recursive, args.include_paths,
                                  baseline=args.baseline, retry_unresolved=args.retry_unresolved,
                                  map_paths=args.map_path, require_baseline_coverage=args.require_baseline_coverage)
            _emit(render_report(batch_report, output_format), args.output)
            _write_evidence(args, batch_report)
            if args.require_baseline_coverage and not batch_report["coverage"]["complete"]:
                print("Missing baseline paths: " + ", ".join(batch_report["coverage"]["missing"]), file=sys.stderr)
                if batch_report["status"] == "pass":
                    return 1
            if batch_report["status"] == "pass":
                return 0
            _emit_unresolved_batch_errors(batch_report)
            return 2
        if args.command == "robustness-review":
            labels: list[str] = []
            scenarios: list[Scenario] = []
            for raw in args.scenario:
                path = _require_cli_text(raw, "scenario")
                labels.append(path)
                scenarios.append(load_scenario(path))
            report = robustness_review(scenarios, labels, list(args.constraint),
                                       min_passing_routes=args.min_passing_routes, worst_margin=args.worst_margin)
            required = args.require_route
            summaries = {row["route_id"]: row for row in report["rows"] if row["constraint"] == "first_failing_scenario"}
            if len(set(required)) != len(required) or any(route not in summaries for route in required):
                raise InputError("--require-route needs distinct route IDs present in the supplied scenarios")
            failed = [route for route in required if summaries[route]["satisfied"] is not True]
            if required:
                report["columns"].append("required_route_result")
                report["route_gate_passed"] = not failed
                result_by_satisfaction = {True: "pass", False: "fail", None: "incomplete"}
                for route in required:
                    summary = summaries[route]
                    summary["required_route_result"] = result_by_satisfaction[summary["satisfied"]]
            output_format = resolve_report_format(args.format, args.output, TABULAR_REPORT_FORMATS)
            _emit(render_report(report, output_format), args.output)
            _write_evidence(args, report)
            for route in failed:
                row = summaries[route]
                if row["satisfied"] is False:
                    _write_error(f"required route {route} failed a constraint in {row['scenario']}")
                else:
                    _write_error(f"required route {route} was evaluated in {row['evaluated_scenarios']} "
                                 f"of {row['supplied_scenarios']} scenarios, first absent from {row['first_missing_scenario']}")
            if report.get("coverage_gate_passed") is False:
                for row in report["rows"]:
                    if row.get("shortfall"):
                        _write_error(f"{row['scenario']} needs {row['shortfall']} more passing routes")
                return 1
            return int(bool(failed))
        scenario = load_scenario(_require_cli_text(args.scenario, "scenario"))
        report: dict[str, object]
        if args.command in VIEWS:
            parameters = {}
            for field in ("at_hours", "amount"):
                values = getattr(args, field, None)
                if values is not None:
                    if len(values) != 1:
                        raise InputError(f"provide --{field.replace('_', '-')} only once")
                    parameters[field] = values[0]
            report = risk_report(scenario, args.command, getattr(args, "probability", None), **parameters)
        elif args.command == "cost-ledger":
            report = cost_ledger(scenario)
        elif args.command == "deadline-target":
            report = deadline_target(scenario, args.probability)
        elif args.command == "resolution-quantiles":
            report = resolution_quantiles(scenario, _parse_values(args.probabilities, "--probabilities"))
        elif args.command == "loss-profile":
            levels = None if args.thresholds is None else _parse_values(args.thresholds, "--thresholds")
            report = loss_profile(scenario, thresholds=levels, max_exceedance=args.max_exceedance)
        elif args.command == "feasible-amount":
            report = feasible_amount(scenario)
        elif args.command == "guardrail-headroom":
            report = guardrail_headroom(scenario)
        elif args.command == "outcome-ledger":
            report = outcome_ledger(scenario)
        elif args.command == "deadline-profile":
            report = deadline_profile(scenario)
        elif args.command == "break-even-check":
            report = break_even_check(scenario)
        elif args.command == "target-search":
            report = target_search(scenario, args.parameter, _parse_values(args.values), list(args.constraint),
                                   shared_routes=args.shared_route, respect_guardrails=args.respect_guardrails,
                                   nearest_current=args.nearest_current)
        elif args.command == "diff":
            report = diff_scenarios(load_scenario(_require_cli_text(args.baseline, "--baseline")), scenario,
                                    route_map=args.map_route, max_regression=args.max_regression,
                                    require_same_transaction=args.require_same_transaction,
                                    guardrail_transitions=args.guardrail_transitions,
                                    baseline_guardrails=args.baseline_guardrails)
        elif args.command == "evaluate":
            report = evaluate_scenario(scenario)
        elif args.command == "compare":
            report = compare_routes(scenario.transaction, _load_routes_argument(args.routes),
                                    scenario.objective, scenario.scenario_id, selected_ids=args.route_id)
        elif args.command == "sensitivity":
            report = run_sensitivity(
                scenario,
                _require_cli_text(args.parameter, "--parameter"),
                _parse_values(args.values, "--values"),
            )
        elif args.command == "transaction-sweep":
            report = run_transaction_sweep(scenario, args.parameter, _parse_values(args.values))
        elif args.command == "transaction-grid":
            report = run_transaction_grid(scenario, args.parameter_a, _parse_values(args.values_a),
                                          args.parameter_b, _parse_values(args.values_b))
        elif args.command == "stress-grid":
            report = run_stress_grid(
                scenario,
                _require_cli_text(args.parameter_a, "--parameter-a"),
                _parse_values(args.values_a, "--values-a"),
                _require_cli_text(args.parameter_b, "--parameter-b"),
                _parse_values(args.values_b, "--values-b"),
            )
        elif args.command == "pareto":
            if not scenario.routes:
                raise InputError("pareto requires routes embedded in the scenario")
            evaluations = [evaluate_route(route, scenario.transaction) for route in sorted(scenario.routes, key=lambda item: item.route_id)]
            if args.eligible_only and scenario.objective is None:
                raise InputError("--eligible-only requires a scenario objective")
            report = {"report_version": "corridor-lab.pareto/v1", "scenario_id": scenario.scenario_id, "fictional": True}
            report.update(pareto_analysis(
                evaluations, scenario.objective if args.eligible_only else None, explain=args.explain_dominance
            ))
        else:
            raise InputError(f"unsupported command: {args.command}")
        _emit(render_report(report, output_format), args.output)
        _write_evidence(args, report)
        return int(report.get("shared_gate_passed") is False or report.get("regression_gate_passed") is False
                   or report.get("transaction_gate_passed") is False)
    except (InputError, OSError, ValueError, DecimalException) as exc:
        _write_error(_failure_text(exc))
        return 2
