"""Headless-safe controller for the TraceCanary desktop interface."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import json
import re

from tracecanary.authoring import draft_canary_values, empty_template, render_review_human, review_contract, validate_draft
from tracecanary.batching import run_batch
from tracecanary.campaign import (
    campaign_evidence,
    campaign_summary,
    compare_summaries as compare_summaries_engine,
    render_campaign_human,
    render_comparison_human,
    run_campaign as run_campaign_engine,
)
from tracecanary.canonical import InputError, parse_json_text, canonical_json, load_json
from tracecanary.checker import check_trace
from tracecanary.comparison import diff_traces
from tracecanary.contract import (
    CONTRACT_MAX_BYTES,
    CONTRACT_MAX_DEPTH,
    Contract,
    ContractError,
    load_contract,
    parse_contract,
)
from tracecanary.coverage import coverage_report
from tracecanary.fixture import bundle, write_bundle
from tracecanary.html_report import render_html
from tracecanary.output import protect_inputs, write_report
from tracecanary.project import (
    _copy_project_input,
    build_manifest,
    load_project,
    remove_created_paths,
    validate_project_settings,
    write_project,
)
from tracecanary.inspection import (
    control_check,
    coverage_diff,
    coverage_gate,
    dropped_telemetry,
    inspect_contract,
    population_gate,
    retention_matrix,
)
from tracecanary.otlp import OtlpError, validate_trace
from tracecanary.report import (
    BatchReport,
    Report,
    Status,
    UnsafeReportError,
    Violation,
    build_report,
    ensure_text_values_absent,
    ensure_values_absent,
    render_batch_human,
    render_human,
    render_json,
)

EXIT_PASS = 0
EXIT_REGRESSION = 1
EXIT_UNRESOLVED = 2

GUI001 = "GUI001"
GUI002 = "GUI002"
GUI003 = "GUI003"
GUI004 = "GUI004"
GUI005 = "GUI005"
GUI006 = "GUI006"
GUI007 = "GUI007"
GUI008 = "GUI008"


@dataclass(frozen=True)
class GuiResult:
    """A rendered result that never carries input values or canary values."""

    status: str
    exit_code: int
    human: str
    json: str
    starter_paths: StarterPaths | None = None
    inputs: tuple[Path, ...] = ()
    input_dir: Path | None = None
    mode: str | None = None
    project_paths: ProjectPaths | None = None
    # The HTML page, or "" when there is no report to show or it was withheld.
    page: str = ""


@dataclass(frozen=True)
class StarterPaths:
    """Generated synthetic paths that the GUI may place into its selectors."""

    contract: Path
    input: Path
    baseline: Path
    candidate: Path
    sparse: Path
    invalid: Path
    batch_dir: Path
    control: Path


@dataclass(frozen=True)
class ProjectPaths:
    """Resolved project selections the GUI may place into its selectors."""

    contract: Path
    input: Path | None
    baseline: Path | None
    candidate: Path | None
    batch_dir: Path | None
    coverage: tuple[str, str, int | None]
    # The saved batch per-file threshold; None when the project saved none.
    batch_minimum_ratio: str | None = None


def result_report(result: GuiResult) -> dict[str, Any] | None:
    """The value-free report object behind a result, or None for plain messages."""
    try:
        report = json.loads(result.json)
    except ValueError:
        return None
    known = isinstance(report, dict) and ("violations" in report or {"batch_version", "campaign_version", "comparison_version"} & set(report))
    return report if known else None


def with_page(result: GuiResult, protected: tuple[str, ...] = ()) -> GuiResult:
    """Add the HTML page, unless a protected canary value occurs in its text."""
    report = result_report(result)
    if report is None:
        return result
    try:
        return replace(result, page=render_html(report, protected))
    except UnsafeReportError:
        return result


class TraceCanaryController:
    """Run TraceCanary library operations without subprocesses or Tk imports."""

    def review_contract(self, contract_path: str | Path) -> GuiResult:
        """Conservative value-free diagnostics for a contract draft."""
        guidance = self._require("contract-review", (contract_path, GUI001, "Select a contract JSON file before reviewing it."))
        if guidance is not None:
            return guidance
        try:
            # The contract loader's limits: a draft review never reads more than a run would.
            raw = load_json(Path(contract_path), max_bytes=CONTRACT_MAX_BYTES, max_depth=CONTRACT_MAX_DEPTH)
            report = review_contract(raw)
            human = render_review_human(report)
            json_text = render_json(report)
            ensure_text_values_absent(human + json_text, draft_canary_values(raw))
        except UnsafeReportError:
            return GuiResult("unresolved", EXIT_UNRESOLVED, "", "", mode="contract-review")
        except (ContractError, InputError, OSError, ValueError) as exc:
            return self._guidance("contract-review", GUI001, f"The contract could not be reviewed. ({exc})")
        status = report["status"]
        return with_page(GuiResult(status, _exit_code(status), human, json_text,
                                   None, (Path(contract_path),), None, "contract-review"), draft_canary_values(raw))

    def contract_template_text(self) -> str:
        """A minimal valid synthetic contract for the editor draft."""
        return canonical_json(validate_draft(empty_template()))

    def save_contract_draft(self, text: str, path: str | Path) -> GuiResult:
        """Explicitly save a contract draft, clearly separate from report exports.

        This is the one GUI action that writes canary configuration to disk;
        it is validated first and refuses to replace an existing file.
        """
        try:
            # Same limits as load_contract, so a saved draft is a file that loader accepts.
            raw = parse_json_text(text, max_bytes=CONTRACT_MAX_BYTES, max_depth=CONTRACT_MAX_DEPTH)
            validate_draft(raw)
        except InputError as exc:
            if "not valid JSON" in str(exc) or "UTF-8" in str(exc):
                return self._guidance("contract-save", GUI001, f"The contract draft is not valid JSON. ({exc})")
            return self._guidance("contract-save", GUI001, f"The contract draft failed validation. ({exc})")
        except (json.JSONDecodeError, TypeError) as exc:
            return self._guidance("contract-save", GUI001, f"The contract draft is not valid JSON. ({exc})")
        except (ContractError, ValueError) as exc:
            return self._guidance("contract-save", GUI001, f"The contract draft failed validation. ({exc})")
        try:
            target = Path(path)
            if target.exists():
                raise InputError("contract export must not replace an existing file; choose a new name")
            write_report(target, text)
        except (InputError, OSError) as exc:
            return self._guidance("contract-save", GUI001, f"The contract could not be saved. ({exc})")
        report = build_report("tracecanary/v1", "pass", [], mode="contract-save")
        human = f"Contract saved to {target}. This file contains canary configuration, unlike value-free report exports."
        return with_page(GuiResult("pass", EXIT_PASS, human, render_json(report), None, (), None, "contract-save"))

    def validate_draft_text(self, text: str) -> dict:
        """Validate a contract draft strictly; raises ContractError on failure."""
        raw = parse_json_text(text, max_bytes=CONTRACT_MAX_BYTES, max_depth=CONTRACT_MAX_DEPTH)
        return validate_draft(raw)

    def validate(self, contract_path: str | Path) -> GuiResult:
        guidance = self._require("validate", (contract_path, GUI001, "Select a contract JSON file before validating."))
        if guidance is not None:
            return guidance
        return self._run("validate", lambda: self._validate(Path(contract_path)), inputs=(Path(contract_path),))

    def check(self, contract_path: str | Path, input_path: str | Path) -> GuiResult:
        guidance = self._require(
            "check",
            (contract_path, GUI001, "Select a contract JSON file before checking."),
            (input_path, GUI002, "Select an OTLP trace JSON input before checking."),
        )
        if guidance is not None:
            return guidance
        return self._run(
            "check",
            lambda: self._check(Path(contract_path), Path(input_path)),
            inputs=(Path(contract_path), Path(input_path)),
        )

    def coverage(self, contract_path: str | Path, input_path: str | Path) -> GuiResult:
        guidance = self._require(
            "coverage",
            (contract_path, GUI001, "Select a contract JSON file before inspecting coverage."),
            (input_path, GUI002, "Select an OTLP trace JSON input before inspecting coverage."),
        )
        if guidance is not None:
            return guidance
        return self._run(
            "coverage",
            lambda: self._coverage(Path(contract_path), Path(input_path)),
            inputs=(Path(contract_path), Path(input_path)),
        )

    def _coverage(self, contract_path: Path, input_path: Path) -> Report:
        contract = load_contract(contract_path)
        return coverage_report(contract, self._load_trace(input_path, contract))

    def diff(self, contract_path: str | Path, baseline_path: str | Path, candidate_path: str | Path) -> GuiResult:
        guidance = self._require(
            "diff",
            (contract_path, GUI001, "Select a contract JSON file before comparing."),
            (baseline_path, GUI003, "Select a baseline OTLP trace JSON file before comparing."),
            (candidate_path, GUI004, "Select a candidate OTLP trace JSON file before comparing."),
        )
        if guidance is not None:
            return guidance
        return self._run(
            "diff",
            lambda: self._diff(Path(contract_path), Path(baseline_path), Path(candidate_path)),
            inputs=(Path(contract_path), Path(baseline_path), Path(candidate_path)),
        )

    def built_in_demo(self) -> GuiResult:
        """Check a safe synthetic trace entirely in memory, with no file writes."""
        return self._run("demo", self._demo)

    def create_starter_files(self, destination: str | Path) -> GuiResult:
        """Write the explicit synthetic starter bundle and return its useful paths."""
        guidance = self._require("starter", (destination, GUI006, "Select an empty destination directory for synthetic starter files."))
        if guidance is not None:
            return guidance
        directory = Path(destination)
        paths = StarterPaths(
            contract=directory / "contract.json",
            input=directory / "safe-export.json",
            baseline=directory / "safe-export.json",
            candidate=directory / "missing-operational-fields.json",
            sparse=directory / "sparse-retention.json",
            invalid=directory / "invalid-export.json",
            batch_dir=directory,
            control=directory / "positive-control.json",
        )
        return self._run(
            "starter",
            lambda: self._create_starter(directory),
            starter_paths=paths,
            failure_code=GUI006,
            failure_message="The selected destination must be an empty directory for synthetic starter files.",
        )

    def inspect(self, contract_path: str | Path) -> GuiResult:
        """Inventory the effective value-free checks declared by the contract."""
        guidance = self._require("inspect-contract", (contract_path, GUI001, "Select a contract JSON file before inspecting it."))
        if guidance is not None:
            return guidance
        return self._run("inspect-contract", lambda: inspect_contract(load_contract(Path(contract_path))), inputs=(Path(contract_path),))

    def control_check(self, contract_path: str | Path, input_path: str | Path) -> GuiResult:
        """Verify the unsanitized synthetic positive control exercises every canary.

        A pass here only confirms canary exercise; it is never a privacy pass.
        """
        guidance = self._require(
            "control-check",
            (contract_path, GUI001, "Select a contract JSON file before checking the positive control."),
            (input_path, GUI002, "Select an unsanitized synthetic positive control before checking it."),
        )
        if guidance is not None:
            return guidance
        return self._run(
            "control-check",
            self._trace_operation(contract_path, input_path, control_check),
            inputs=(Path(contract_path), Path(input_path)),
        )

    def population_gate(self, contract_path: str | Path, input_path: str | Path, scope: str, minimum_text: str) -> GuiResult:
        guidance = self._require(
            "population-gate",
            (contract_path, GUI001, "Select a contract JSON file before gating a population."),
            (input_path, GUI002, "Select an OTLP trace JSON input before gating a population."),
            (minimum_text, GUI007, "Enter an explicit minimum population before gating."),
        )
        if guidance is not None:
            return guidance
        minimum = whole_number(minimum_text)
        if minimum is None:
            return self._guidance("population-gate", GUI007, "The population minimum must be a whole number.")
        return self._run(
            "population-gate",
            lambda: population_gate(*self._contract_trace(contract_path, input_path), scope.strip(), minimum),
            inputs=(Path(contract_path), Path(input_path)),
        )

    def dropped_telemetry(self, contract_path: str | Path, input_path: str | Path, require_zero: bool) -> GuiResult:
        guidance = self._require(
            "dropped-telemetry",
            (contract_path, GUI001, "Select a contract JSON file before inspecting dropped telemetry."),
            (input_path, GUI002, "Select an OTLP trace JSON input before inspecting dropped telemetry."),
        )
        if guidance is not None:
            return guidance
        return self._run(
            "dropped-telemetry",
            lambda: dropped_telemetry(*self._contract_trace(contract_path, input_path), require_zero=require_zero),
            inputs=(Path(contract_path), Path(input_path)),
        )

    def retention_matrix(self, contract_path: str | Path, input_path: str | Path) -> GuiResult:
        """Locate missing retained fields by value-free structural pointer."""
        guidance = self._require(
            "retention-matrix",
            (contract_path, GUI001, "Select a contract JSON file before locating missing retention."),
            (input_path, GUI002, "Select an OTLP trace JSON input before locating missing retention."),
        )
        if guidance is not None:
            return guidance
        return self._run(
            "retention-matrix",
            self._trace_operation(contract_path, input_path, retention_matrix),
            inputs=(Path(contract_path), Path(input_path)),
        )

    def coverage_gate(self, contract_path: str | Path, input_path: str | Path, minimum_ratio: str) -> GuiResult:
        guidance = self._require(
            "coverage-gate",
            (contract_path, GUI001, "Select a contract JSON file before gating coverage."),
            (input_path, GUI002, "Select an OTLP trace JSON input before gating coverage."),
            (minimum_ratio, GUI008, "Enter an explicit minimum retained-field ratio before gating."),
        )
        if guidance is not None:
            return guidance
        return self._run(
            "coverage-gate",
            lambda: coverage_gate(*self._contract_trace(contract_path, input_path), minimum_ratio.strip()),
            inputs=(Path(contract_path), Path(input_path)),
        )

    def coverage_diff(self, contract_path: str | Path, baseline_path: str | Path, candidate_path: str | Path) -> GuiResult:
        guidance = self._require(
            "coverage-diff",
            (contract_path, GUI001, "Select a contract JSON file before comparing coverage."),
            (baseline_path, GUI003, "Select a baseline OTLP trace JSON file before comparing coverage."),
            (candidate_path, GUI004, "Select a candidate OTLP trace JSON file before comparing coverage."),
        )
        if guidance is not None:
            return guidance
        return self._run(
            "coverage-diff",
            self._pair_operation(contract_path, baseline_path, candidate_path, coverage_diff),
            inputs=(Path(contract_path), Path(baseline_path), Path(candidate_path)),
        )

    def batch(self, contract_path: str | Path, input_dir: str | Path, *, recursive: bool = False, include_paths: bool = False, baseline_path: str | Path | None = None, population_scope: str | None = None, population_minimum: int | None = None) -> GuiResult:
        """Check a bounded directory of exports, optionally against a baseline."""
        guidance = self._require(
            "batch",
            (contract_path, GUI001, "Select a contract JSON file before running a batch."),
            (input_dir, GUI008, "Select a directory of OTLP trace JSON exports before running a batch."),
        )
        if guidance is not None:
            return guidance
        return self._run_batch_op(
            "batch",
            lambda: self._batch(Path(contract_path), Path(input_dir), recursive, include_paths, baseline_path, population_scope, population_minimum),
            contract_path=Path(contract_path),
            input_dir=Path(input_dir),
            baseline_path=None if baseline_path is None else Path(baseline_path),
        )

    def coverage_batch(self, contract_path: str | Path, input_dir: str | Path, *, recursive: bool = False, include_paths: bool = False, minimum_ratio: str | None = None, population_scope: str | None = None, population_minimum: int | None = None) -> GuiResult:
        """Aggregate coverage counts across a bounded directory of exports."""
        guidance = self._require(
            "coverage-batch",
            (contract_path, GUI001, "Select a contract JSON file before aggregating coverage."),
            (input_dir, GUI008, "Select a directory of OTLP trace JSON exports before aggregating coverage."),
        )
        if guidance is not None:
            return guidance
        return self._run_batch_op(
            "coverage-batch",
            lambda: run_batch(load_contract(Path(contract_path)), Path(input_dir), recursive, include_paths, None, coverage=True, minimum_ratio=minimum_ratio,
                              population_scope=population_scope, population_minimum=population_minimum),
            contract_path=Path(contract_path),
            input_dir=Path(input_dir),
            baseline_path=None,
        )

    def _batch(self, contract_path: Path, input_dir: Path, recursive: bool, include_paths: bool, baseline_path: str | Path | None, population_scope: str | None = None, population_minimum: int | None = None) -> BatchReport:
        contract = load_contract(contract_path)
        baseline = self._load_trace(Path(baseline_path), contract) if baseline_path is not None and str(baseline_path).strip() else None
        return run_batch(contract, input_dir, recursive, include_paths, baseline,
                         population_scope=population_scope, population_minimum=population_minimum)

    def open_project(self, path: str | Path) -> GuiResult:
        """Load a saved project: report selection statuses without implying old results apply."""
        guidance = self._require("project-open", (path, GUI006, "Select a tracecanary project manifest or directory before opening."))
        if guidance is not None:
            return guidance
        try:
            loaded = load_project(Path(path))
        except (InputError, OSError, ValueError) as exc:
            return self._guidance("project-open", GUI006, f"The selected project could not be opened. ({exc})")
        if not loaded.ok:
            problems = "; ".join(loaded.problems)
            return self._guidance("project-open", GUI006, f"The project references missing or modified inputs. ({problems})")
        manifest = loaded.manifest
        lines = [
            f"TraceCanary project {manifest.project_id} opened.",
            f"Contract: {manifest.contract.path}",
        ]
        if manifest.input is not None:
            lines.append(f"Input: {manifest.input.path}")
        if manifest.baseline is not None:
            lines.append(f"Baseline: {manifest.baseline.path}")
        if manifest.candidate is not None:
            lines.append(f"Candidate: {manifest.candidate.path}")
        if manifest.batch is not None:
            options = f"recursive={manifest.batch.recursive}, include_paths={manifest.batch.include_paths}"
            if manifest.batch.minimum_ratio is not None:
                options += f", minimum_ratio={manifest.batch.minimum_ratio}"
            lines.append(f"Batch directory: {manifest.batch.path} ({options})")
        if manifest.coverage.minimum_ratio is not None:
            lines.append(f"Saved coverage threshold: {manifest.coverage.minimum_ratio}")
        if manifest.coverage.population_scope is not None:
            lines.append(f"Saved population gate: {manifest.coverage.population_scope} >= {manifest.coverage.population_minimum}")
        lines.append("Saved settings are applied to the selectors; previous results do not describe these inputs until you run them.")
        human = "\n".join(lines) + "\n"
        project_paths = ProjectPaths(
            contract=loaded.resolved["contract"],
            input=loaded.resolved.get("input"),
            baseline=loaded.resolved.get("baseline"),
            candidate=loaded.resolved.get("candidate"),
            batch_dir=loaded.resolved.get("batch directory"),
            coverage=(manifest.coverage.minimum_ratio or "",
                      manifest.coverage.population_scope or "",
                      manifest.coverage.population_minimum),
            batch_minimum_ratio=manifest.batch.minimum_ratio if manifest.batch is not None else None,
        )
        return GuiResult("pass", EXIT_PASS, human, human, None, (loaded.path,), None, "project-open", project_paths)

    def save_project(
        self,
        destination: str | Path,
        *,
        project_id: str,
        description: str,
        contract_path: str | Path,
        input_path: str | Path | None,
        baseline_path: str | Path | None,
        candidate_path: str | Path | None,
        batch_dir: str | Path | None,
        batch_recursive: bool,
        batch_include_paths: bool,
        batch_minimum_ratio: str | None,
        minimum_ratio: str | None,
        population_scope: str | None,
        population_minimum: int | None,
    ) -> GuiResult:
        """Explicitly save the current selections as a portable project."""
        guidance = self._require(
            "project-save",
            (destination, GUI006, "Select an existing project directory before saving."),
            (contract_path, GUI001, "Select a contract JSON file before saving a project."),
            (project_id, GUI006, "Provide a stable project identifier before saving."),
        )
        if guidance is not None:
            return guidance
        created: list[Path] = []
        try:
            project_dir = Path(destination).resolve()
            if not project_dir.is_dir():
                raise InputError(f"the project destination must be an existing directory: {destination}")
            validate_project_settings(
                project_id=project_id,
                description=description,
                minimum_ratio=minimum_ratio,
                batch_minimum_ratio=batch_minimum_ratio,
                population_scope=population_scope,
                population_minimum=population_minimum,
            )
            placed: dict[str, Path] = {}
            copied_sources: dict[Path, Path] = {}

            def place(source: Path | None, *, folder: bool = False, recursive: bool = False) -> Path | None:
                if source is None or not str(source).strip():
                    return None
                resolved_source = Path(source).resolve()
                if resolved_source in copied_sources:
                    return copied_sources[resolved_source]
                target = _copy_project_input(project_dir, Path(source), folder=folder, recursive=recursive,
                                             created=created)
                copied_sources[resolved_source] = target
                return target

            def selected(value: str | Path | None) -> Path | None:
                # A blank selector means "not selected". Path("") is the
                # working directory, so the blank test must come first.
                return Path(value) if value is not None and str(value).strip() else None

            placed["contract"] = place(Path(contract_path))
            for label, source in (("input", input_path), ("baseline", baseline_path), ("candidate", candidate_path)):
                target = place(selected(source))
                if target is not None:
                    placed[label] = target
            batch_target = place(selected(batch_dir), folder=True, recursive=bool(batch_recursive))
            if batch_target is not None:
                placed["batch directory"] = batch_target
            manifest = build_manifest(
                project_dir,
                project_id=project_id,
                description=description,
                contract=placed["contract"],
                input=placed.get("input"),
                baseline=placed.get("baseline"),
                candidate=placed.get("candidate"),
                batch=placed.get("batch directory"),
                batch_recursive=bool(batch_recursive),
                batch_include_paths=bool(batch_include_paths),
                batch_minimum_ratio=batch_minimum_ratio,
                minimum_ratio=minimum_ratio,
                population_scope=population_scope,
                population_minimum=population_minimum,
            )
            write_project(project_dir, manifest)
        except (InputError, OSError, ValueError) as exc:
            remove_created_paths(created)
            return self._guidance("project-save", GUI006, f"The project could not be saved. ({exc})")
        except BaseException:
            remove_created_paths(created)
            raise
        report = build_report("tracecanary/v1", "pass", [], mode="project-save")
        human = f"TraceCanary project {project_id} saved to {project_dir / 'tracecanary.project.json'}\n"
        return with_page(GuiResult("pass", EXIT_PASS, human, render_json(report), None, (), None, "project-save",
                                   ProjectPaths(project_dir / "inputs" / Path(contract_path).name, None, None, None, None,
                                                (minimum_ratio or "", population_scope or "", population_minimum))))

    def run_campaign_selections(
        self,
        *,
        contract_path: str | Path,
        input_path: str | Path | None,
        baseline_path: str | Path | None,
        batch_path: str | Path | None,
        control_path: str | Path | None = None,
        minimum_ratio: str | None = None,
        population_scope: str | None = None,
        population_minimum: int | None = None,
        batch_recursive: bool = False,
        batch_include_paths: bool = False,
        candidate_path: str | Path | None = None,
        batch_minimum_ratio: str | None = None,
    ) -> GuiResult:
        """Run the regression campaign from plain selector values in one bounded pass.

        The window captures all values on the main thread; this method never
        touches Tk. Input paths are recorded on the result so saved summaries
        and reports stay protected. The batch selectors apply exactly as they
        do for ``campaign run`` and saved projects. Like ``campaign run``, the
        selected input and the selected candidate are both checked.
        ``batch_minimum_ratio`` is the batch phase's per-file threshold, which
        the window passes for a campaign over an opened project's batch.
        """
        inputs: list[Path] = [Path(contract_path)]
        if baseline_path and str(baseline_path).strip():
            inputs.append(Path(baseline_path))
        if control_path and str(control_path).strip():
            inputs.append(Path(control_path))
        batch = Path(batch_path) if batch_path and str(batch_path).strip() else None
        input_dir = batch
        candidate_paths: list[Path] = []
        for selected in (input_path, candidate_path):
            if selected and str(selected).strip() and Path(selected) not in candidate_paths:
                candidate_paths.append(Path(selected))
        for path in candidate_paths:
            if path not in inputs:
                inputs.append(path)

        def operation() -> tuple[dict[str, Any], str, str]:
            contract = load_contract(Path(contract_path))
            control_payload = self._load_trace(Path(control_path), contract) if control_path and str(control_path).strip() else None
            baseline_payload = self._load_trace(Path(baseline_path), contract) if baseline_path and str(baseline_path).strip() else None
            candidates = [(path.name, path) for path in candidate_paths]
            campaign = run_campaign_engine(
                contract,
                control_payload=control_payload,
                baseline_payload=baseline_payload,
                candidates=candidates,
                batch=batch,
                batch_recursive=bool(batch_recursive),
                batch_include_paths=bool(batch_include_paths),
                batch_minimum_ratio=batch_minimum_ratio,
                minimum_ratio=minimum_ratio,
                population_scope=population_scope,
                population_minimum=population_minimum,
            )
            # The engine checks the campaign object; the rendered texts carry
            # fixed wording of their own, so they are checked as emitted.
            human = render_campaign_human(campaign)
            json_text = render_json(campaign)
            protected = tuple(canary.value for canary in contract.canaries)
            ensure_text_values_absent(human + json_text, protected)
            return campaign, human, json_text, protected

        try:
            campaign, human, json_text, protected = operation()
        except UnsafeReportError:
            return GuiResult("unresolved", EXIT_UNRESOLVED, "", "", None, tuple(inputs), input_dir, "campaign")
        except (ContractError, InputError, OtlpError, OSError, ValueError) as exc:
            return self._guidance("campaign", GUI005, f"The campaign could not run. ({exc})")
        status = campaign["status"]
        return with_page(GuiResult(status, _exit_code(status), human, json_text,
                                   None, tuple(inputs), input_dir, "campaign"), protected)

    def campaign_population_minimum(self, minimum_text: str, *, mode: str = "campaign") -> tuple[int | None, GuiResult | None]:
        """Parse the campaign's population minimum from the survival-tab entry.

        An empty entry runs the campaign without a population gate. Text that
        is not a whole number returns the same GUI007 guidance as the
        Population Gate action instead of being dropped silently. Project
        save reads the same entry and passes its own mode.
        """
        text = str(minimum_text).strip()
        if not text:
            return None, None
        minimum = whole_number(text)
        if minimum is None:
            return None, self._guidance(mode, GUI007, "The population minimum must be a whole number.")
        return minimum, None

    def batch_population_minimum(self, minimum_text: str, *, mode: str) -> tuple[int | None, GuiResult | None]:
        """Parse the minimum for a ticked batch population gate.

        The gate was asked for, so an empty entry or text that is not a whole
        number returns GUI007 guidance. The caller must not start the batch
        without the gate.
        """
        if not str(minimum_text).strip():
            return None, self._guidance(mode, GUI007, "Enter an explicit minimum population before gating.")
        return self.campaign_population_minimum(minimum_text, mode=mode)

    def save_campaign_evidence(self, evidence_path: str | Path, result: GuiResult) -> GuiResult:
        """Explicitly save a value-free evidence document for a finished campaign.

        Evidence bundles the campaign summary, the configured thresholds, the
        tool version, and the standing limitations. It never contains canary
        values, contracts, or trace inputs, and it is not a privacy guarantee.
        """
        try:
            text = render_json(campaign_evidence(json.loads(result.json)))
            ensure_text_values_absent(text, self._redacted_values(Path(result.inputs[0])))
            protect_inputs(Path(evidence_path), list(result.inputs), result.input_dir)
            write_report(Path(evidence_path), text)
            return GuiResult("pass", EXIT_PASS, f"Value-free evidence saved to {evidence_path}", text,
                             None, tuple(result.inputs), result.input_dir, "campaign-evidence")
        except UnsafeReportError:
            return self._guidance("campaign-evidence", GUI005, "The evidence failed the protected-value check and was not saved.")
        except (InputError, OSError, ValueError) as exc:
            return self._guidance("campaign-evidence", GUI005, f"The evidence could not be saved. ({exc})")

    def _validate(self, contract_path: Path) -> Report:
        contract = load_contract(contract_path)
        report = build_report(contract.contract_version, "pass", [], mode="validate")
        ensure_values_absent(report, tuple(canary.value for canary in contract.canaries))
        return report

    def _check(self, contract_path: Path, input_path: Path) -> Report:
        contract = load_contract(contract_path)
        return check_trace(contract, self._load_trace(input_path, contract), mode="check")

    def _diff(self, contract_path: Path, baseline_path: Path, candidate_path: Path) -> Report:
        contract = load_contract(contract_path)
        return diff_traces(contract, self._load_trace(baseline_path, contract), self._load_trace(candidate_path, contract))

    def _demo(self) -> Report:
        fixtures = bundle()
        contract = parse_contract(fixtures["contract.json"])
        payload = fixtures["safe-export.json"]
        validate_trace(payload)
        return check_trace(contract, payload, mode="demo")

    def save_campaign_summary(self, summary_path: str | Path, result: GuiResult) -> GuiResult:
        """Explicitly save the value-free campaign summary for a finished run.

        The destination cannot replace a campaign input or sit inside a
        scanned batch directory, and the summary text is re-checked against
        the contract's canary values before the bounded atomic write.
        """
        try:
            target = Path(summary_path)
            protect_inputs(target, list(result.inputs), result.input_dir)
            summary = campaign_summary(json.loads(result.json))
            text = render_json(summary)
            ensure_text_values_absent(text, self._redacted_values(Path(result.inputs[0])))
            write_report(target, text)
            return GuiResult("pass", EXIT_PASS, f"Value-free campaign summary saved to {target}", text,
                             None, tuple(result.inputs), result.input_dir, "campaign-summary")
        except UnsafeReportError:
            return self._guidance("campaign-summary", GUI005, "The summary failed the protected-value check and was not saved.")
        except (InputError, OSError, ValueError) as exc:
            return self._guidance("campaign-summary", GUI005, f"The summary could not be saved. ({exc})")

    def _redacted_values(self, contract_path: Path) -> tuple[str, ...]:
        contract = load_contract(contract_path)
        return tuple(canary.value for canary in contract.canaries)

    def compare_saved_summaries(self, baseline_path: str | Path, candidate_path: str | Path) -> GuiResult:
        """Compare two saved summaries with strict value-free compatibility checks."""
        try:
            baseline_summary = load_json(Path(baseline_path), max_bytes=1_000_000, max_depth=32)
            candidate_summary = load_json(Path(candidate_path), max_bytes=1_000_000, max_depth=32)
            comparison = compare_summaries_engine(baseline_summary, candidate_summary)
        except (InputError, OSError, ValueError) as exc:
            return self._guidance("campaign-compare", GUI005, f"The comparison could not run. ({exc})")
        return with_page(GuiResult("pass", EXIT_PASS, render_comparison_human(comparison), render_json(comparison), None,
                                   (Path(baseline_path), Path(candidate_path)), None, "campaign-compare"))

    @staticmethod
    def _create_starter(destination: Path) -> Report:
        write_bundle(destination)
        return build_report("tracecanary/v1", "pass", [], mode="starter")

    @staticmethod
    def _load_trace(path: Path, contract: Contract) -> dict[str, Any]:
        payload = load_json(path, max_bytes=contract.max_input_bytes, max_depth=contract.max_nesting)
        validate_trace(payload)
        return payload

    def _contract_trace(self, contract_path: str | Path, input_path: str | Path) -> tuple[Contract, dict[str, Any]]:
        contract = load_contract(Path(contract_path))
        return contract, self._load_trace(Path(input_path), contract)

    def _trace_operation(self, contract_path: str | Path, input_path: str | Path, analysis) -> Callable[[], Report]:
        def operation() -> Report:
            contract, trace = self._contract_trace(contract_path, input_path)
            return analysis(contract, trace)

        return operation

    def _pair_operation(self, contract_path: str | Path, baseline_path: str | Path, candidate_path: str | Path, analysis) -> Callable[[], Report]:
        def operation() -> Report:
            contract = load_contract(Path(contract_path))
            baseline = self._load_trace(Path(baseline_path), contract)
            candidate = self._load_trace(Path(candidate_path), contract)
            return analysis(contract, baseline, candidate)

        return operation

    def _require(self, mode: str, *selections: tuple[str | Path, str, str]) -> GuiResult | None:
        for value, code, message in selections:
            if not str(value).strip():
                return self._guidance(mode, code, message)
        return None

    def _run(
        self,
        mode: str,
        operation: Callable[[], Report],
        *,
        starter_paths: StarterPaths | None = None,
        inputs: tuple[Path, ...] = (),
        failure_code: str = GUI005,
        failure_message: str = "The selected files could not be analyzed. Check that they are readable supported JSON files.",
    ) -> GuiResult:
        try:
            report = operation()
            protected = self._redacted_values(inputs[0]) if inputs else ()
        except UnsafeReportError:
            return GuiResult("unresolved", EXIT_UNRESOLVED, "", "", mode=mode)
        except (ContractError, InputError, OtlpError, OSError, ValueError) as exc:
            return self._guidance(mode, failure_code, self._failure_text(failure_message, exc))
        status = report["status"]
        return with_page(GuiResult(
            status,
            _exit_code(status),
            render_human(report),
            render_json(report),
            starter_paths,
            inputs,
            None,
            mode,
        ), protected)

    def _run_batch_op(
        self,
        mode: str,
        operation: Callable[[], BatchReport],
        *,
        contract_path: Path,
        input_dir: Path,
        baseline_path: Path | None = None,
        failure_code: str = GUI005,
        failure_message: str = "The selected batch directory could not be analyzed. Check that it is a readable directory of supported JSON files.",
    ) -> GuiResult:
        inputs: tuple[Path, ...] = (contract_path,) + ((baseline_path,) if baseline_path is not None else ())
        try:
            report = operation()
            protected = self._redacted_values(contract_path)
        except UnsafeReportError:
            return GuiResult("unresolved", EXIT_UNRESOLVED, "", "", inputs=inputs, input_dir=input_dir, mode=mode)
        except (ContractError, InputError, OtlpError, OSError, ValueError) as exc:
            return self._guidance(mode, failure_code, self._failure_text(failure_message, exc))
        status = report["status"]
        return with_page(GuiResult(
            status,
            _exit_code(status),
            render_batch_human(report),
            render_json(report),
            None,
            inputs,
            input_dir,
            mode,
        ), protected)

    @staticmethod
    def _failure_text(default: str, exc: BaseException) -> str:
        """Keep the fixed guidance and the CLI-level diagnostic together."""
        detail = str(exc).strip()
        return f"{default} ({detail})" if detail and detail != default else default

    @staticmethod
    def _guidance(mode: str, code: str, message: str) -> GuiResult:
        report = build_report("tracecanary/v1", "unresolved", [Violation(code, "", message)], mode=mode)
        return with_page(GuiResult("unresolved", EXIT_UNRESOLVED, render_human(report), render_json(report)))


def whole_number(text: object, *, signed: bool = True) -> int | None:
    """Read entry text as a whole number the way the CLI reads a count.

    int() also accepts digit separators ("0_1" is 1) and non-ASCII digits, and
    str.isdigit() accepts characters that int() then refuses. Only ASCII digits
    count here. Surrounding space is allowed, since a typed entry often has it.
    """
    stripped = str(text).strip()
    pattern = r"[+-]?[0-9]+" if signed else r"[0-9]+"
    if re.fullmatch(pattern, stripped) is None:
        return None
    try:
        return int(stripped)
    except ValueError:
        # int() refuses a digit string past the interpreter's conversion limit.
        return None


def _exit_code(status: Status) -> int:
    if status == "pass":
        return EXIT_PASS
    if status == "regression":
        return EXIT_REGRESSION
    return EXIT_UNRESOLVED
