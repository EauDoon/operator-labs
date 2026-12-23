"""Bounded batch execution shared by the CLI and the desktop controller."""
import json
from collections.abc import Iterator
from fractions import Fraction
from pathlib import Path
from typing import Any

from tracecanary.canonical import InputError, load_json
from tracecanary.checker import check_trace
from tracecanary.comparison import diff_traces
from tracecanary.contract import Contract
from tracecanary.coverage import coverage_report
from tracecanary.inspection import _parse_minimum_ratio, coverage_gate, population_gate, population_gate_configured
from tracecanary.otlp import OtlpError, validate_trace
from tracecanary.report import (
    BatchItem,
    BatchReport,
    Status,
    UnsafeReportError,
    Violation,
    build_report,
    ensure_object_values_absent,
    summarize,
)


def _iter_batch_files(root: Path, recursive: bool) -> Iterator[Path]:
    """Enumerate JSON exports with the same rule the project folder fingerprint uses.

    ``Path.glob("*.json")`` is case-insensitive on Windows and case-sensitive on
    POSIX, so the same directory produced a different batch on each platform and
    disagreed with ``project.fingerprint_tree``. Match the fingerprint rule
    explicitly so the batch is the same everywhere. Directory and symlink
    filtering stays with the caller.
    """
    entries = root.rglob("*") if recursive else root.iterdir()
    for item in entries:
        if item.name.lower().endswith(".json"):
            yield item


def batch_files(contract: Contract, input_dir: Path, recursive: bool, option: str = "--input-dir") -> dict[str, Path]:
    """The JSON exports of a directory by relative POSIX name, in report order.

    Symlinked files are left out, and more files than the contract allows is
    an error raised before any of them is read.
    """
    try:
        if not input_dir.is_dir():
            raise InputError(f"{option} must be a directory")
        root = input_dir.resolve()
        files: dict[str, Path] = {}
        for item in _iter_batch_files(root, recursive):
            if item.is_file() and not item.is_symlink() and item.resolve().is_relative_to(root):
                files[item.relative_to(root).as_posix()] = item
                if len(files) > contract.max_batch_files:
                    raise InputError(f"batch input exceeds the {contract.max_batch_files}-file limit")
    except InputError:
        raise
    except OSError as exc:
        raise InputError("batch input cannot be read") from exc
    return {name: files[name] for name in sorted(files, key=lambda name: (name.casefold(), name))}


def combined_status(items: list[BatchItem]) -> Status:
    """One unresolved item makes the whole batch unresolved; then a regression wins."""
    statuses = {item["status"] for item in items}
    return "unresolved" if "unresolved" in statuses else "regression" if "regression" in statuses else "pass"


def run_batch(
    contract: Contract,
    input_dir: Path,
    recursive: bool,
    include_paths: bool,
    baseline: dict[str, Any] | None = None,
    *,
    coverage: bool = False,
    minimum_ratio: str | None = None,
    population_scope: str | None = None,
    population_minimum: int | None = None,
) -> BatchReport:
    """Check or inspect a bounded directory of OTLP/HTTP JSON exports.

    An explicit population gate applies independently to every structurally
    valid file, keeping each per-file status and the unresolved precedence.
    """
    gate_enabled = population_gate_configured(population_scope, population_minimum)
    if minimum_ratio is not None:
        _parse_minimum_ratio(minimum_ratio)
        if not coverage:
            raise InputError("minimum ratio is only supported for coverage batches")
    if coverage and baseline is not None:
        raise InputError("batch coverage does not accept a baseline")
    if baseline is not None and check_trace(contract, baseline)["status"] != "pass":
        raise InputError("batch baseline does not satisfy the contract")
    files = batch_files(contract, input_dir, recursive)
    if not files:
        raise InputError("batch input contains no JSON files")
    items: list[BatchItem] = []
    for index, (relative, path) in enumerate(files.items(), start=1):
        item_id = f"item-{index:04d}"
        try:
            payload = _load_trace(path, contract)
            if minimum_ratio is not None:
                report = coverage_gate(contract, payload, minimum_ratio)
            else:
                report = coverage_report(contract, payload) if coverage else check_trace(contract, payload, mode="batch") if baseline is None else diff_traces(contract, baseline, payload)
            if gate_enabled:
                gated = population_gate(contract, payload, population_scope, population_minimum)
                combined = dict(report)
                existing = {json.dumps(violation, sort_keys=True) for violation in report["violations"]}
                merged = [Violation(**violation) for violation in report["violations"]] + [
                    Violation(**violation) for violation in gated["violations"]
                    if json.dumps(violation, sort_keys=True) not in existing
                ]
                pair = {report["status"], gated["status"]}
                combined["violations"] = [violation.as_dict() for violation in merged]
                combined["summary"] = summarize(merged)
                combined["status"] = "unresolved" if "unresolved" in pair else "regression" if "regression" in pair else "pass"
                combined["population_gate"] = gated["population_gate"]
                report = combined
        except UnsafeReportError:
            raise
        except (InputError, OtlpError, ValueError):
            report = build_report(
                contract.contract_version,
                "unresolved",
                [Violation("TC006", "", "input could not be validated")],
                mode="batch",
            )
        item: BatchItem = {"id": item_id, "status": report["status"], "report": report}
        if include_paths:
            item["path"] = relative
        items.append(item)
    batch_report: BatchReport = {"batch_version": "tracecanary.batch/v1", "contract_version": contract.contract_version,
                                 "status": combined_status(items), "items": items}
    if coverage:
        valid = [item["report"]["coverage"] for item in items if "coverage" in item["report"]]
        fields = []
        for index, field in enumerate(contract.required_retained_fields):
            present = sum(item["required_fields"][index]["present"] for item in valid)
            entities = sum(item["required_fields"][index]["entities"] for item in valid)
            fields.append({"id": f"required-{index + 1:04d}", "scope": field.scope,
                           "present": present, "entities": entities,
                           "ratio": str(Fraction(present, entities)) if entities else None})
        batch_report["coverage_summary"] = {"validated_items": len(valid),
                                            "unresolved_items": sum(item["status"] == "unresolved" for item in items),
                                            "excluded_items": len(items) - len(valid),
                                            "required_fields": fields}
        if minimum_ratio is not None:
            batch_report["coverage_summary"]["minimum_ratio_per_file"] = minimum_ratio
    ensure_object_values_absent(
        batch_report,
        tuple(canary.value for canary in contract.canaries),
    )
    return batch_report


def _load_trace(path: Path, contract: Contract) -> dict[str, Any]:
    payload = load_json(path, max_bytes=contract.max_input_bytes, max_depth=contract.max_nesting)
    validate_trace(payload)
    return payload
