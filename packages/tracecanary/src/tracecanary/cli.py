"""Command-line interface for TraceCanary."""

from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from tracecanary import __version__, rehearsal, rehearsal_compare, rehearsal_verify
from tracecanary.canonical import InputError, canonical_json, load_json
from tracecanary.batching import _load_trace, run_batch
from tracecanary.checker import check_trace
from tracecanary.comparison import diff_traces
from tracecanary.contract import CONTRACT_MAX_BYTES, CONTRACT_MAX_DEPTH, Contract, ContractError, load_contract
from tracecanary.coverage import coverage_report
from tracecanary.directory import diff_directories
from tracecanary.findings import FINDINGS, explain, render_findings
from tracecanary.fixture import write_bundle
from tracecanary.inspection import (
    control_check,
    coverage_diff,
    coverage_gate,
    dropped_telemetry,
    inspect_contract,
    population_gate,
    population_gate_configured,
    retention_matrix,
)
from tracecanary.otlp import OtlpError
from tracecanary.output import protect_inputs, write_report
from tracecanary.project import (
    build_manifest,
    load_project,
    remove_created_paths,
    validate_project_settings,
    write_project,
)
from tracecanary.report import (
    BatchReport,
    Report,
    Status,
    UnsafeReportError,
    build_report,
    ensure_text_values_absent,
    ensure_values_absent,
    render_batch_human,
    render_human,
    render_json,
    render_junit,
    render_sarif,
)

EXIT_PASS = 0
EXIT_REGRESSION = 1
EXIT_UNRESOLVED = 2

_EXIT_STATUS_HELP = (
    "Exit status:\n"
    "  0  contract satisfied\n"
    "  1  privacy or retention regression detected\n"
    "  2  invalid input, unsupported version, or unresolved comparison\n"
    "  control-check: 0 means all canaries were exercised, not a privacy pass\n"
    "\n"
    "Reports never include matched canary values."
)


class _ArgumentParser(argparse.ArgumentParser):
    """Reject unknown flags closed and return usage errors through main()."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        kwargs.setdefault("allow_abbrev", False)
        super().__init__(*args, **kwargs)

    def error(self, message: str) -> None:
        self.print_usage(sys.stderr)
        raise InputError(message)


def _cli_path(value: str) -> Path:
    """Parse a CLI path without treating an empty string as the working directory."""
    if not value.strip():
        raise argparse.ArgumentTypeError("path must not be empty")
    return Path(value)


def _cli_integer(value: str) -> int:
    """Parse a CLI count without int()'s digit separators, whitespace or non-ASCII digits."""
    if re.fullmatch(r"[+-]?[0-9]+", value) is None:
        raise argparse.ArgumentTypeError("must be a whole number written in ASCII digits")
    return int(value)


def _add_format(parser: argparse.ArgumentParser, default: str, choices: tuple[str, ...] = ("human", "json", "html")) -> None:
    parser.add_argument("--format", choices=choices, default=None,
                        help=f"report format (default: {default}, or html when --output ends in .html)")
    parser.set_defaults(default_format=default)


def _resolve_format(args: argparse.Namespace) -> None:
    """Fill in the format of a command that was called without ``--format``."""
    if getattr(args, "format", None) is None and hasattr(args, "default_format"):
        output = getattr(args, "output", None)
        args.format = "html" if output is not None and output.suffix.lower() in {".html", ".htm"} else args.default_format


def build_parser() -> argparse.ArgumentParser:
    parser = _ArgumentParser(
        prog="tracecanary",
        description="Check synthetic canaries in OTLP/HTTP JSON traces.",
        epilog=_EXIT_STATUS_HELP,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = parser.add_subparsers(dest="command", required=True, parser_class=_ArgumentParser)
    validate = commands.add_parser("validate", help="validate a TraceCanary contract")
    validate.add_argument("contract", type=_cli_path, help="TraceCanary contract JSON file")
    _add_format(validate, "human")
    inspect = commands.add_parser("inspect-contract", help="inspect value-free check inventory and direct conflicts")
    inspect.add_argument("contract", type=_cli_path)
    _add_format(inspect, "human")
    check = commands.add_parser("check", help="check one OTLP trace export")
    check.add_argument("--contract", required=True, type=_cli_path, help="TraceCanary contract JSON file")
    check.add_argument("--input", required=True, type=_cli_path, help="OTLP/HTTP JSON trace export")
    _add_format(check, "human")
    control = commands.add_parser("control-check", help="verify every canary occurs in an unsanitized synthetic positive control")
    control.add_argument("--contract", required=True, type=_cli_path)
    control.add_argument("--input", required=True, type=_cli_path)
    _add_format(control, "human")
    population = commands.add_parser("population-gate", help="require an explicit minimum entity population")
    population.add_argument("--contract", required=True, type=_cli_path)
    population.add_argument("--input", required=True, type=_cli_path)
    population.add_argument("--scope", required=True, choices=("resource", "scope", "span", "event", "link"))
    population.add_argument("--minimum", required=True, type=_cli_integer)
    _add_format(population, "human")
    dropped = commands.add_parser("dropped-telemetry", help="inspect declared dropped counters and optionally require zero")
    dropped.add_argument("--contract", required=True, type=_cli_path)
    dropped.add_argument("--input", required=True, type=_cli_path)
    dropped.add_argument("--require-zero", action="store_true")
    _add_format(dropped, "human")
    coverage = commands.add_parser("coverage", help="show value-free entity and required-field coverage")
    coverage.add_argument("--contract", required=True, type=_cli_path)
    coverage.add_argument("--input", required=True, type=_cli_path)
    _add_format(coverage, "human")
    matrix = commands.add_parser("retention-matrix", help="locate missing retained fields by safe entity pointer")
    matrix.add_argument("--contract", required=True, type=_cli_path)
    matrix.add_argument("--input", required=True, type=_cli_path)
    _add_format(matrix, "human")
    gate = commands.add_parser("coverage-gate", help="require an explicit per-entity retained-field ratio")
    gate.add_argument("--contract", required=True, type=_cli_path)
    gate.add_argument("--input", required=True, type=_cli_path)
    gate.add_argument("--minimum-ratio", required=True)
    _add_format(gate, "human")
    rate_diff = commands.add_parser("coverage-diff", help="compare exact retained-field rates across populations")
    rate_diff.add_argument("--contract", required=True, type=_cli_path)
    rate_diff.add_argument("--baseline", required=True, type=_cli_path)
    rate_diff.add_argument("--candidate", required=True, type=_cli_path)
    _add_format(rate_diff, "human")
    diff = commands.add_parser("diff", help="compare a baseline and a candidate OTLP trace export")
    diff.add_argument("--contract", required=True, type=_cli_path, help="TraceCanary contract JSON file")
    diff.add_argument("--baseline", required=True, type=_cli_path, help="baseline OTLP/HTTP JSON trace export")
    diff.add_argument("--candidate", required=True, type=_cli_path, help="candidate OTLP/HTTP JSON trace export")
    _add_format(diff, "human")
    directory_diff = commands.add_parser("diff-dir", help="compare the files of a baseline and a candidate directory by name")
    directory_diff.add_argument("--contract", required=True, type=_cli_path, help="TraceCanary contract JSON file")
    directory_diff.add_argument("--baseline-dir", required=True, type=_cli_path, help="directory of baseline exports")
    directory_diff.add_argument("--candidate-dir", required=True, type=_cli_path, help="directory of candidate exports with the same file names")
    directory_diff.add_argument("--recursive", action="store_true", help="include *.json files in subdirectories, matched by relative path")
    directory_diff.add_argument("--include-paths", action="store_true", help="include relative POSIX paths in reports")
    _add_format(directory_diff, "json", ("human", "json", "html", "sarif", "junit"))
    batch = commands.add_parser("batch", help="check a bounded directory of OTLP trace exports")
    batch.add_argument("--contract", required=True, type=_cli_path, help="TraceCanary contract JSON file")
    batch.add_argument(
        "--input-dir",
        required=True,
        type=_cli_path,
        help="directory of OTLP/HTTP JSON trace exports (bounded by contract limits.max_batch_files, default 256)",
    )
    batch.add_argument("--baseline", type=_cli_path, help="compare every candidate with this passing synthetic baseline")
    batch.add_argument("--recursive", action="store_true", help="include *.json files in subdirectories")
    batch.add_argument("--include-paths", action="store_true", help="include input-relative POSIX paths in reports")
    batch.add_argument("--population-scope", choices=("resource", "scope", "span", "event", "link"), help="apply an explicit population gate to every valid file")
    batch.add_argument("--population-minimum", type=_cli_integer)
    _add_format(batch, "json", ("human", "json", "html", "sarif", "junit"))
    batch_coverage = commands.add_parser("coverage-batch", help="aggregate coverage counts across a bounded directory")
    batch_coverage.add_argument("--contract", required=True, type=_cli_path)
    batch_coverage.add_argument("--input-dir", required=True, type=_cli_path)
    batch_coverage.add_argument("--recursive", action="store_true")
    batch_coverage.add_argument("--include-paths", action="store_true")
    batch_coverage.add_argument("--minimum-ratio", help="require this exact retained-field ratio in every file")
    batch_coverage.add_argument("--population-scope", choices=("resource", "scope", "span", "event", "link"))
    batch_coverage.add_argument("--population-minimum", type=_cli_integer)
    _add_format(batch_coverage, "json")
    for command in (validate, check, diff, directory_diff, batch, coverage, inspect, gate, rate_diff, matrix, batch_coverage, control, population, dropped):
        command.add_argument("--output", type=_cli_path, help="write a UTF-8 report atomically; cannot replace inputs")
    study = commands.add_parser("rehearsal", help="design and replay a fictional retention experiment")
    study_commands = study.add_subparsers(dest="study_action", required=True)
    author = study_commands.add_parser("template", help="write an editable synthetic recipe to a new file")
    author.add_argument("--output", required=True, type=_cli_path)
    generate = study_commands.add_parser("generate", help="materialize repeatable OTLP fixtures in a new directory")
    generate.add_argument("recipe", type=_cli_path)
    generate.add_argument("--directory", required=True, type=_cli_path)
    review = study_commands.add_parser("review", help="test candidate expectations and the portfolio pass floor")
    review.add_argument("recipe", type=_cli_path)
    review.add_argument("--format", choices=("json", "markdown"), default="json")
    review.add_argument("--output", type=_cli_path)

    verification = study_commands.add_parser("verify", help="check delivered files against an independent saved recipe")
    verification.add_argument("reference", type=_cli_path)
    verification.add_argument("directory", type=_cli_path)
    verification.add_argument("--output", type=_cli_path, help="write JSON evidence outside the handoff")

    compare_designs = study_commands.add_parser("compare", help="replay two designs and match candidate identities")
    compare_designs.add_argument("before", type=_cli_path)
    compare_designs.add_argument("after", type=_cli_path)
    compare_designs.add_argument("--fail-on-loss", action="store_true",
                                 help="fail on a removed candidate or lower matched field retention rate")
    compare_designs.add_argument("--format", choices=("json", "markdown"), default="json")
    compare_designs.add_argument("--output", type=_cli_path)

    repair = study_commands.add_parser("repair", help="propose and replay minimum retention additions for one candidate")
    repair.add_argument("recipe", type=_cli_path)
    repair.add_argument("--candidate", required=True, help="local candidate name in the recipe")
    repair.add_argument("--output", required=True, type=_cli_path, help="new recipe file for the verified proposal")

    meaning = commands.add_parser("explain", help="explain finding codes and what to do next")
    meaning.add_argument("codes", nargs="*", metavar="CODE", help="finding codes such as TC001 (default: every code)")

    fixture = commands.add_parser("fixture", help="write synthetic fixtures")
    fixture_commands = fixture.add_subparsers(dest="fixture_command", required=True, parser_class=_ArgumentParser)
    create = fixture_commands.add_parser("create", help="write the synthetic fixture bundle")
    create.add_argument("--output", required=True, type=_cli_path, help="empty directory for the synthetic fixture bundle")

    project = commands.add_parser("project", help="manage a saved, portable local project")
    project_commands = project.add_subparsers(dest="project_command", required=True, parser_class=_ArgumentParser)
    project_create = project_commands.add_parser("create", help="create a project manifest from explicit synthetic inputs")
    project_create.add_argument("--directory", required=True, type=_cli_path, help="project directory that will contain the manifest")
    project_create.add_argument("--project-id", required=True, help="stable project identifier")
    project_create.add_argument("--description")
    project_create.add_argument("--contract", required=True, type=_cli_path, help="contract JSON inside the project directory")
    project_create.add_argument("--input", type=_cli_path, help="synthetic trace JSON inside the project directory")
    project_create.add_argument("--baseline", type=_cli_path)
    project_create.add_argument("--candidate", type=_cli_path)
    project_create.add_argument("--batch-dir", type=_cli_path, help="directory of synthetic exports")
    project_create.add_argument("--batch-recursive", action="store_true")
    project_create.add_argument("--batch-include-paths", action="store_true")
    project_create.add_argument("--batch-minimum-ratio", help="per-file coverage gate for the saved batch configuration")
    project_create.add_argument("--minimum-ratio", help="saved coverage threshold")
    project_create.add_argument("--population-scope", choices=("resource", "scope", "span", "event", "link"))
    project_create.add_argument("--population-minimum", type=_cli_integer)
    project_validate = project_commands.add_parser("validate", help="validate a project manifest and inputs")
    project_validate.add_argument("project", type=_cli_path)
    project_open = project_commands.add_parser("open", help="resolve a project and report missing or changed inputs")
    project_open.add_argument("project", type=_cli_path)
    refresh = project_commands.add_parser(
        "refresh",
        help="accept deliberately edited inputs after validating them (explicit save)",
        description=(
            "Validate each named input and record its new fingerprint in the manifest. The manifest is written "
            "only when every named input passes and the project then loads with no problems; otherwise it is "
            "left unchanged and every blocking problem is listed. Inputs are never rewritten, unnamed inputs are "
            "never touched, and no digest is printed."
        ),
    )
    refresh.add_argument("project", type=_cli_path, help="project directory or manifest path")
    refresh.add_argument("--input", action="append", required=True, dest="inputs", metavar="LABEL",
                         help="contract, input, baseline, candidate, or batch; repeat for several")
    promote = project_commands.add_parser("promote-baseline", help="explicitly promote a passing candidate to the project baseline")
    promote.add_argument("project", type=_cli_path)
    promote.add_argument("--candidate", required=True, type=_cli_path, help="candidate export that must satisfy the contract first")

    campaign = commands.add_parser("campaign", help="run a bounded synthetic regression campaign")
    campaign_commands = campaign.add_subparsers(dest="campaign_command", required=True, parser_class=_ArgumentParser)
    campaign_run = campaign_run_options(campaign_commands.add_parser("run", help="run a campaign from a saved project"))
    campaign_run.add_argument("project", type=_cli_path, help="project directory or manifest path")
    campaign_run.add_argument("--control", type=_cli_path, help="unsanitized synthetic positive control")
    campaign_run.add_argument("--save-summary", type=_cli_path, help="explicitly save the value-free summary to this JSON path")
    campaign_run.add_argument("--save-evidence", type=_cli_path,
                              help="explicitly save the value-free tracecanary.evidence/v1 document to this JSON path")
    _add_format(campaign_run, "json")
    campaign_run.add_argument("--output", type=_cli_path,
                              help="write the campaign report atomically to this path instead of stdout")
    campaign_compare = campaign_commands.add_parser("compare", help="compare two saved value-free campaign summaries")
    campaign_compare.add_argument("baseline_summary", type=_cli_path)
    campaign_compare.add_argument("candidate_summary", type=_cli_path)
    _add_format(campaign_compare, "human")
    campaign_compare.add_argument("--output", type=_cli_path)
    campaign_compare.add_argument(
        "--fail-on-regression",
        action="store_true",
        help=(
            "add a gate verdict with value-free reasons and exit 0 pass, 1 regression (a worse status, a phase "
            "that stopped running, a new finding code, or a higher count), 2 unresolved candidate"
        ),
    )

    contract_cmd = commands.add_parser("contract", help="authoring helpers for synthetic contracts")
    contract_commands = contract_cmd.add_subparsers(dest="contract_command", required=True, parser_class=_ArgumentParser)
    contract_review = contract_commands.add_parser("review", help="conservative value-free diagnostics for a contract draft")
    contract_review.add_argument("contract_path", type=_cli_path)
    _add_format(contract_review, "human")
    contract_review.add_argument("--output", type=_cli_path)
    contract_template = contract_commands.add_parser("template", help="write a minimal valid synthetic contract template")
    contract_template.add_argument("--output", required=True, type=_cli_path, help="new file, never overwritten")
    return parser


def campaign_run_options(parser: argparse.ArgumentParser) -> argparse.ArgumentParser:
    parser.add_argument("--contract", type=_cli_path, help="override the project contract")
    parser.add_argument("--baseline", type=_cli_path, help="override the project baseline")
    parser.add_argument("--candidate", type=_cli_path, help="additional named candidate")
    parser.add_argument("--input-dir", type=_cli_path, help="override the project batch directory")
    parser.add_argument("--recursive", action="store_true")
    parser.add_argument("--include-paths", action="store_true")
    parser.add_argument("--minimum-ratio", help="override saved coverage thresholds for named candidates and batch files")
    parser.add_argument("--population-scope", choices=("resource", "scope", "span", "event", "link"))
    parser.add_argument("--population-minimum", type=_cli_integer)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    try:
        args = build_parser().parse_args(argv)
        _resolve_format(args)
        if args.command == "explain":
            return _explain(args.codes)
        if args.command == "rehearsal":
            return _rehearsal(args)
        if args.command == "fixture":
            write_bundle(args.output)
            print(f"Synthetic fixture bundle created at {args.output}")
            return EXIT_PASS
        if args.command == "project":
            return _project(args)
        if args.command == "campaign":
            return _campaign(args)
        if args.command == "contract":
            return _contract_authoring(args)
        protect_inputs(args.output, [getattr(args, name) for name in ("contract", "input", "baseline", "candidate") if getattr(args, name, None) is not None], getattr(args, "input_dir", None))
        for directory in (getattr(args, "baseline_dir", None), getattr(args, "candidate_dir", None)):
            protect_inputs(args.output, [], directory)
        contract = load_contract(args.contract)
        canary_values = tuple(canary.value for canary in contract.canaries)
        if args.command == "validate":
            report = build_report(contract.contract_version, "pass", [], mode="validate")
            ensure_values_absent(report, canary_values)
            _print(report, args.format, args.output, canary_values)
            return EXIT_PASS
        if args.command == "inspect-contract":
            report = inspect_contract(contract)
        elif args.command == "control-check":
            report = control_check(contract, _load_trace(args.input, contract))
        elif args.command == "population-gate":
            report = population_gate(contract, _load_trace(args.input, contract), args.scope, args.minimum)
        elif args.command == "dropped-telemetry":
            report = dropped_telemetry(contract, _load_trace(args.input, contract), require_zero=args.require_zero)
        elif args.command == "coverage":
            report = coverage_report(contract, _load_trace(args.input, contract))
        elif args.command == "retention-matrix":
            report = retention_matrix(contract, _load_trace(args.input, contract))
        elif args.command == "coverage-gate":
            report = coverage_gate(contract, _load_trace(args.input, contract), args.minimum_ratio)
        elif args.command == "check":
            report = check_trace(contract, _load_trace(args.input, contract), mode="check")
        elif args.command == "coverage-diff":
            report = coverage_diff(contract, _load_trace(args.baseline, contract), _load_trace(args.candidate, contract))
        elif args.command == "diff":
            report = diff_traces(contract, _load_trace(args.baseline, contract), _load_trace(args.candidate, contract))
            _print(report, args.format, args.output, canary_values)
            return _status_exit(report["status"])
        elif args.command == "diff-dir":
            paired = diff_directories(contract, args.baseline_dir, args.candidate_dir,
                                      recursive=args.recursive, include_paths=args.include_paths)
            _print_batch(paired, args.format, canary_values, args.output)
            return _status_exit(paired["status"])
        else:
            baseline = _load_trace(args.baseline, contract) if getattr(args, "baseline", None) is not None else None
            population_scope = getattr(args, "population_scope", None)
            population_minimum = getattr(args, "population_minimum", None)
            population_gate_configured(population_scope, population_minimum)
            batch_report = _run_batch(contract, args.input_dir, args.recursive, args.include_paths, baseline,
                                      coverage=args.command == "coverage-batch", minimum_ratio=getattr(args, "minimum_ratio", None),
                                      population_scope=population_scope, population_minimum=population_minimum)
            _print_batch(
                batch_report,
                args.format,
                canary_values,
                args.output,
            )
            return _status_exit(batch_report["status"])
        _print(report, args.format, args.output, canary_values)
        return _status_exit(report["status"])
    except SystemExit as exc:
        return EXIT_PASS if exc.code in (0, None) else EXIT_UNRESOLVED
    except UnsafeReportError:
        return EXIT_UNRESOLVED
    except (ContractError, InputError, OtlpError, ValueError) as exc:
        print(f"TraceCanary: UNRESOLVED: {exc}", file=sys.stderr)
        return EXIT_UNRESOLVED
    except OSError:
        print("TraceCanary: UNRESOLVED: input or output could not be accessed", file=sys.stderr)
        return EXIT_UNRESOLVED


def _rehearsal(args: Any) -> int:
    if args.study_action == "template":
        rehearsal.write_new_recipe(rehearsal.template(), args.output)
        return EXIT_PASS
    if args.study_action == "verify":
        packet = rehearsal_verify.verify(args.reference, args.directory, args.output)
        _emit(canonical_json(packet), args.output)
        return _status_exit(packet["delivery_status"])
    if args.study_action == "compare":
        protect_inputs(args.output, [args.before, args.after])
        packet = rehearsal_compare.compare(rehearsal.load_recipe(args.before), rehearsal.load_recipe(args.after))
        _emit(rehearsal_compare.render(packet, args.format), args.output)
        if args.fail_on_loss or packet["retention_gate"] == "unresolved":
            return _status_exit(packet["retention_gate"])
        return EXIT_PASS
    recipe = rehearsal.load_recipe(args.recipe)
    if args.study_action == "generate":
        rehearsal.generate(recipe, args.directory)
        return EXIT_PASS
    protect_inputs(args.output, [args.recipe])
    if args.study_action == "repair":
        proposal, receipt = rehearsal.repair(recipe, args.candidate)
        rehearsal.write_new_recipe(proposal, args.output)
        _emit(canonical_json(receipt), None)
        return _status_exit(receipt["study_status"])
    packet = rehearsal.review(recipe)
    _emit(rehearsal.render_review(packet, args.format), args.output)
    return _status_exit(packet["status"])


def _project(args: Any) -> int:
    command = args.project_command
    try:
        if command == "create":
            directory = args.directory
            if not directory.is_dir():
                raise InputError(f"--directory must be an existing project directory: {directory}")
            # Validate every setting that needs no input before copying any.
            validate_project_settings(
                project_id=args.project_id,
                description=args.description or "",
                minimum_ratio=args.minimum_ratio,
                batch_minimum_ratio=args.batch_minimum_ratio,
                population_scope=args.population_scope,
                population_minimum=args.population_minimum,
            )
            created: list[Path] = []
            try:
                placed = _project_prepare(
                    directory,
                    contract=args.contract,
                    input=args.input,
                    baseline=args.baseline,
                    candidate=args.candidate,
                    batch=args.batch_dir,
                    batch_recursive=bool(args.batch_recursive),
                    created=created,
                )
                manifest = build_manifest(
                    directory,
                    project_id=args.project_id,
                    description=args.description or "",
                    contract=placed["contract"],
                    input=placed.get("input"),
                    baseline=placed.get("baseline"),
                    candidate=placed.get("candidate"),
                    batch=placed.get("batch directory"),
                    batch_recursive=bool(args.batch_recursive),
                    batch_include_paths=bool(args.batch_include_paths),
                    batch_minimum_ratio=args.batch_minimum_ratio,
                    minimum_ratio=args.minimum_ratio,
                    population_scope=args.population_scope,
                    population_minimum=args.population_minimum,
                )
                write_project(directory, manifest)
            except BaseException:
                # A failed create leaves the directory as it was, so a
                # corrected retry does not trip over this attempt's copies.
                remove_created_paths(created)
                raise
            print(f"Project created: {directory / 'tracecanary.project.json'}")
            return EXIT_PASS
        if command == "validate":
            loaded = load_project(args.project)
            if not loaded.ok:
                for problem in loaded.problems:
                    print(f"TraceCanary: UNRESOLVED: {problem}", file=sys.stderr)
                return EXIT_UNRESOLVED
            print("valid")
            return EXIT_PASS
        if command == "open":
            loaded = load_project(args.project)
            print(f"project: {loaded.manifest.project_id}")
            print(f"contract: {loaded.manifest.contract.path}")
            if loaded.manifest.input is not None:
                print(f"input: {loaded.manifest.input.path}")
            if loaded.manifest.baseline is not None:
                print(f"baseline: {loaded.manifest.baseline.path}")
            if loaded.manifest.candidate is not None:
                print(f"candidate: {loaded.manifest.candidate.path}")
            if loaded.manifest.batch is not None:
                print(f"batch directory: {loaded.manifest.batch.path} (recursive={loaded.manifest.batch.recursive}, include_paths={loaded.manifest.batch.include_paths}, minimum_ratio={loaded.manifest.batch.minimum_ratio})")
            if loaded.manifest.coverage.minimum_ratio is not None:
                print(f"coverage threshold: {loaded.manifest.coverage.minimum_ratio}")
            if loaded.manifest.coverage.population_scope is not None:
                print(f"population gate: {loaded.manifest.coverage.population_scope} >= {loaded.manifest.coverage.population_minimum}")
            for problem in loaded.problems:
                print(f"TraceCanary: UNRESOLVED: {problem}", file=sys.stderr)
            return EXIT_PASS if loaded.ok else EXIT_UNRESOLVED
        if command == "promote-baseline":
            return _project_promote_baseline(args.project, args.candidate)
        if command == "refresh":
            return _project_refresh(args.project, args.inputs)
        raise InputError(f"unsupported project command: {command}")
    except (InputError, ValueError) as exc:
        print(f"TraceCanary: UNRESOLVED: {exc}", file=sys.stderr)
        return EXIT_UNRESOLVED
    except OSError:
        print("TraceCanary: UNRESOLVED: input or output could not be accessed", file=sys.stderr)
        return EXIT_UNRESOLVED


def _project_prepare(directory: Path, *, contract: Path, input: Path | None, baseline: Path | None, candidate: Path | None, batch: Path | None, batch_recursive: bool = False, created: list[Path] | None = None) -> dict[str, Path]:
    """Make the chosen synthetic inputs self-contained inside the project directory."""
    from tracecanary.project import _copy_project_input

    project_dir = directory.resolve()
    if not project_dir.is_dir():
        raise InputError(f"--directory must be an existing project directory: {directory}")
    placed: dict[str, Path] = {}
    copied_sources: dict[Path, Path] = {}

    def place(source: Path | None, *, folder: bool = False, recursive: bool = False) -> Path | None:
        if source is None:
            return None
        resolved_source = source.resolve()
        if resolved_source in copied_sources:
            return copied_sources[resolved_source]
        target = _copy_project_input(project_dir, source, folder=folder, recursive=recursive, created=created)
        copied_sources[resolved_source] = target
        return target

    placed["contract"] = place(contract)
    for label, source in (("input", input), ("baseline", baseline), ("candidate", candidate)):
        target = place(source)
        if target is not None:
            placed[label] = target
    batch_target = place(batch, folder=True, recursive=batch_recursive)
    if batch_target is not None:
        placed["batch directory"] = batch_target
    return placed


def _project_refresh(project: Path, labels: list[str]) -> int:
    from tracecanary.project import refresh_project

    result = refresh_project(project, labels)
    for warning in result.warnings:
        print(f"TraceCanary: WARNING: {warning}", file=sys.stderr)
    if result.problems:
        for problem in result.problems:
            print(f"TraceCanary: UNRESOLVED: {problem}", file=sys.stderr)
        print("TraceCanary: UNRESOLVED: manifest left unchanged", file=sys.stderr)
        return EXIT_UNRESOLVED
    for outcome in result.outcomes:
        print(f"{outcome.label}: {outcome.path} {'refreshed' if outcome.changed else 'unchanged'}")
    if result.written:
        print(f"Manifest updated: {result.manifest_path}")
    return EXIT_PASS


def _project_promote_baseline(directory: Path, candidate: Path) -> int:
    """Explicitly promote a candidate to the project baseline after it passes."""
    from tracecanary.project import _copy_project_input, fingerprint_file, load_project, parse_manifest, write_report

    loaded = load_project(directory)
    if not loaded.ok:
        for problem in loaded.problems:
            print(f"TraceCanary: UNRESOLVED: {problem}", file=sys.stderr)
        return EXIT_UNRESOLVED
    contract = load_contract(loaded.resolved["contract"])
    payload = _load_trace(candidate, contract)
    if check_trace(contract, payload, mode="check")["status"] != "pass":
        raise InputError("baseline promotion requires a candidate that satisfies the contract; failing candidates are never blessed")
    project_dir = directory.resolve() if directory.is_dir() else directory.parent.resolve()
    target = _copy_project_input(project_dir, candidate)
    document = load_json(loaded.path, max_bytes=contract.max_input_bytes, max_depth=contract.max_nesting)
    from tracecanary.project import DEFAULT_MAX_INPUT_BYTES

    document["baseline"] = {"path": manifest_text_relative(project_dir, target),
                            "sha256": fingerprint_file(target, max_bytes=DEFAULT_MAX_INPUT_BYTES)}
    # Never replace a loadable manifest with one the loader would refuse.
    parse_manifest(document)
    write_report(loaded.path, canonical_json_text(document))
    print(f"Baseline promoted from {candidate.name}: the candidate satisfied the contract first.")
    return EXIT_PASS


def manifest_text_relative(project_dir: Path, target: Path) -> str:
    from tracecanary.project import _validate_relative_path

    return _validate_relative_path(target.relative_to(project_dir).as_posix(), "baseline.path")


def canonical_json_text(value: Any) -> str:
    from tracecanary.canonical import canonical_json

    return canonical_json(value)


def _campaign(args: Any) -> int:
    from tracecanary.campaign import (
        campaign_evidence,
        campaign_summary,
        compare_summaries,
        render_campaign_human,
        render_comparison_human,
        run_campaign,
    )
    from tracecanary.project import load_project
    from tracecanary.report import ensure_text_values_absent

    command = args.campaign_command
    try:
        if command == "run":
            loaded = load_project(args.project)
            if not loaded.ok:
                for problem in loaded.problems:
                    print(f"TraceCanary: UNRESOLVED: {problem}", file=sys.stderr)
                return EXIT_UNRESOLVED
            manifest = loaded.manifest
            contract_path = args.contract or loaded.resolved["contract"]
            control = args.control
            baseline = args.baseline or loaded.resolved.get("baseline")
            candidates: list[tuple[str, Path]] = []
            if args.candidate is not None:
                candidates.append((args.candidate.name, args.candidate))
            if manifest.input is not None:
                candidates.append((manifest.input.path, loaded.resolved["input"]))
            if manifest.candidate is not None:
                candidates.append((manifest.candidate.path, loaded.resolved["candidate"]))
            batch = args.input_dir or loaded.resolved.get("batch directory")
            minimum_ratio = args.minimum_ratio if args.minimum_ratio is not None else manifest.coverage.minimum_ratio
            population_scope = args.population_scope or manifest.coverage.population_scope
            population_minimum = args.population_minimum if args.population_minimum is not None else manifest.coverage.population_minimum
            # Checked after the overrides merge with the saved gate, so one
            # override over a saved full gate still works.
            population_gate_configured(population_scope, population_minimum)
            sources = [path for path in (contract_path, control, baseline, *(path for _, path in candidates))
                       if path is not None]
            _protect_campaign_destinations(
                (("--output", args.output), ("--save-summary", args.save_summary), ("--save-evidence", args.save_evidence)),
                sources, loaded.path.parent, batch,
            )
            contract = load_contract(contract_path)
            campaign = run_campaign(
                contract,
                control_payload=_load_trace(control, contract) if control is not None else None,
                baseline_payload=_load_trace(baseline, contract) if baseline is not None else None,
                candidates=candidates,
                batch=batch,
                batch_recursive=args.recursive or (manifest.batch.recursive if manifest.batch is not None else False),
                batch_include_paths=args.include_paths or (manifest.batch.include_paths if manifest.batch is not None else False),
                batch_minimum_ratio=args.minimum_ratio or (manifest.batch.minimum_ratio if manifest.batch is not None else None),
                minimum_ratio=minimum_ratio,
                population_scope=population_scope,
                population_minimum=population_minimum,
            )
            canary_values = tuple(canary.value for canary in contract.canaries)
            # Render and check every requested text before the first byte goes
            # out: any hit withholds the report, summary and evidence alike.
            output = _render(campaign, args.format, render_campaign_human, canary_values)
            summary_text = render_json(campaign_summary(campaign)) if args.save_summary is not None else ""
            ensure_text_values_absent(summary_text, canary_values)
            evidence_text = render_json(campaign_evidence(campaign)) if args.save_evidence is not None else ""
            ensure_text_values_absent(evidence_text, canary_values)
            _emit(output, args.output)
            if args.save_summary is not None:
                write_report(args.save_summary, summary_text)
                print(f"Value-free campaign summary saved to {args.save_summary}")
            if args.save_evidence is not None:
                write_report(args.save_evidence, evidence_text)
                print(f"Value-free evidence saved to {args.save_evidence}")
            return _status_exit(campaign["status"])
        if command == "compare":
            protect_inputs(args.output, [args.baseline_summary, args.candidate_summary])
            baseline_summary = load_json(args.baseline_summary, max_bytes=MAX_CAMPAIGN_SUMMARY_BYTES, max_depth=32)
            candidate_summary = load_json(args.candidate_summary, max_bytes=MAX_CAMPAIGN_SUMMARY_BYTES, max_depth=32)
            comparison = compare_summaries(baseline_summary, candidate_summary, gate=args.fail_on_regression)
            output = _render(comparison, args.format, render_comparison_human)
            _emit(output, args.output)
            if args.fail_on_regression:
                return _status_exit(comparison["gate"]["status"])
            return EXIT_PASS
        raise InputError(f"unsupported campaign command: {command}")
    except UnsafeReportError:
        # Withheld output stays silent: any explanation could contain the value.
        return EXIT_UNRESOLVED
    except (ContractError, InputError, OtlpError, ValueError) as exc:
        print(f"TraceCanary: UNRESOLVED: {exc}", file=sys.stderr)
        return EXIT_UNRESOLVED
    except OSError:
        print("TraceCanary: UNRESOLVED: input or output could not be accessed", file=sys.stderr)
        return EXIT_UNRESOLVED


MAX_CAMPAIGN_SUMMARY_BYTES = 1_000_000


def _protect_campaign_destinations(
    destinations: tuple[tuple[str, Path | None], ...],
    sources: list[Path],
    project_dir: Path,
    batch: Path | None,
) -> None:
    """Refuse campaign output destinations before the campaign runs.

    The report, summary, and evidence destinations must name different
    files, stay outside the project directory and the batch directory, and
    never replace a campaign input.
    """
    named = [(flag, path) for flag, path in destinations if path is not None]
    for index, (flag, path) in enumerate(named):
        for other_flag, other in named[index + 1:]:
            if path.resolve() == other.resolve() or (path.exists() and other.exists() and path.samefile(other)):
                raise InputError(f"{flag} and {other_flag} must name different files")
    for flag, path in named:
        try:
            protect_inputs(path, sources, project_dir)
            protect_inputs(path, [], batch)
        except InputError as exc:
            raise InputError(f"{flag}: {exc}") from exc


def _contract_authoring(args: Any) -> int:
    from tracecanary.authoring import draft_canary_values, empty_template, review_contract, validate_draft
    from tracecanary.canonical import canonical_json

    command = args.contract_command
    try:
        if command == "review":
            raw = load_json(args.contract_path, max_bytes=CONTRACT_MAX_BYTES, max_depth=CONTRACT_MAX_DEPTH)
            protect_inputs(args.output, [args.contract_path])
            report = review_contract(raw)
            output = _render(report, args.format, render_contract_review_human, draft_canary_values(raw))
            _emit(output, args.output)
            return _status_exit(report["status"])
        if command == "template":
            template = empty_template()
            text = canonical_json(validate_draft(template))
            if args.output.exists():
                raise InputError("template output must not replace an existing file")
            write_report(args.output, text)
            print(f"Synthetic contract template written to {args.output}; replace the placeholder canary value before use.")
            return EXIT_PASS
        raise InputError(f"unsupported contract command: {command}")
    except UnsafeReportError:
        return EXIT_UNRESOLVED
    except (ContractError, InputError, ValueError) as exc:
        print(f"TraceCanary: UNRESOLVED: {exc}", file=sys.stderr)
        return EXIT_UNRESOLVED
    except OSError:
        print("TraceCanary: UNRESOLVED: input or output could not be accessed", file=sys.stderr)
        return EXIT_UNRESOLVED



def render_contract_review_human(report: dict[str, Any]) -> str:
    from tracecanary.authoring import render_review_human

    return render_review_human(report)


def _run_batch(contract: Contract, input_dir: Path, recursive: bool, include_paths: bool, baseline: dict[str, Any] | None = None, *, coverage: bool = False, minimum_ratio: str | None = None, population_scope: str | None = None, population_minimum: int | None = None) -> BatchReport:
    """Compatibility wrapper; the shared engine lives in batching.run_batch."""
    return run_batch(contract, input_dir, recursive, include_paths, baseline, coverage=coverage, minimum_ratio=minimum_ratio,
                     population_scope=population_scope, population_minimum=population_minimum)


def _emit(text: str, output: Path | None) -> None:
    if output is None:
        print(text, end="")
    else:
        write_report(output, text)


def _render(report: Any, output_format: str, human: Callable[[Any], str], redacted_values: tuple[str, ...] = ()) -> str:
    """Render a report, or raise UnsafeReportError if a protected value is in its text."""
    if output_format == "html":
        from tracecanary.html_report import render_html

        # Checks the title, labels and text. Tags and styles hold no report data.
        return render_html(report, redacted_values)
    text = render_json(report) if output_format == "json" else human(report)
    ensure_text_values_absent(text, redacted_values)
    return text


def _print(report: Report, output_format: str, output: Path | None = None, redacted_values: tuple[str, ...] = ()) -> None:
    _emit(_render(report, output_format, render_human, redacted_values), output)


def _explain(codes: list[str]) -> int:
    """Print the meaning and next step of the named finding codes, or of all of them."""
    unknown = [code for code in codes if explain(code) is None]
    if unknown:
        raise InputError(f"unknown finding code; choose from {', '.join(FINDINGS)}")
    print(render_findings([item for code in codes if (item := explain(code))] or list(FINDINGS.values())), end="")
    return EXIT_PASS


def _print_batch(report: BatchReport, output_format: str, redacted_values: tuple[str, ...], output_path: Path | None = None) -> None:
    text = {"sarif": render_sarif, "junit": render_junit}.get(output_format, render_batch_human)
    _emit(_render(report, output_format, text, redacted_values), output_path)


def _status_exit(status: Status) -> int:
    return EXIT_PASS if status == "pass" else EXIT_REGRESSION if status == "regression" else EXIT_UNRESOLVED
