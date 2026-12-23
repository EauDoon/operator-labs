"""Bounded, deterministic comparisons of paired trace-export directories."""

from __future__ import annotations

from pathlib import Path

from tracecanary.batching import _load_trace, batch_files, combined_status
from tracecanary.canonical import InputError
from tracecanary.comparison import diff_traces
from tracecanary.contract import Contract
from tracecanary.otlp import OtlpError
from tracecanary.report import (
    BatchItem,
    BatchReport,
    UnsafeReportError,
    Violation,
    build_report,
    ensure_object_values_absent,
)


def diff_directories(
    contract: Contract,
    baseline_dir: Path,
    candidate_dir: Path,
    *,
    recursive: bool = False,
    include_paths: bool = False,
) -> BatchReport:
    """Compare files with the same relative name in two directories.

    A file without a counterpart is unresolved, because a pass would hide an
    export that was never compared.
    """
    baseline = batch_files(contract, baseline_dir, recursive, "--baseline-dir")
    candidate = batch_files(contract, candidate_dir, recursive, "--candidate-dir")
    names = sorted(baseline.keys() | candidate.keys(), key=lambda name: (name.casefold(), name))
    if not names:
        raise InputError("comparison directories contain no JSON files")
    if len(names) > contract.max_batch_files:
        raise InputError(f"comparison exceeds the {contract.max_batch_files}-file limit")
    protected = tuple(canary.value for canary in contract.canaries)
    items: list[BatchItem] = []
    for index, name in enumerate(names, start=1):
        problem = None
        if name not in baseline or name not in candidate:
            side = "baseline" if name not in baseline else "candidate"
            problem = Violation("TC007", "", f"the {side} directory has no file with this name")
        else:
            try:
                report = diff_traces(contract, _load_trace(baseline[name], contract), _load_trace(candidate[name], contract))
            except UnsafeReportError:
                raise
            except (InputError, OtlpError, ValueError):
                problem = Violation("TC006", "", "input could not be validated")
        if problem is not None:
            report = build_report(contract.contract_version, "unresolved", [problem], mode="diff", redacted_values=protected)
        item: BatchItem = {"id": f"item-{index:04d}", "status": report["status"], "report": report}
        if include_paths:
            item["path"] = name
        items.append(item)
    result: BatchReport = {"batch_version": "tracecanary.batch/v1", "contract_version": contract.contract_version,
                           "status": combined_status(items), "items": items}
    ensure_object_values_absent(result, protected)
    return result
