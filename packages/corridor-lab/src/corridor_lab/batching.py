"""Bounded scenario-batch execution shared by the CLI and the desktop controller."""

from __future__ import annotations

import os
import stat as stat_module
from decimal import DecimalException
from pathlib import Path

from .canonical import (
    MAX_BATCH_SCENARIOS,
    MAX_INPUT_BYTES,
    MAX_REPORT_BYTES,
    load_json,
    InputError,
    parse_json_bytes,
)
from .scenario import parse_scenario
from .comparison import evaluate_scenario


def _require_text(value: str, flag: str) -> str:
    text = value.strip()
    if not text:
        raise InputError(f"{flag} must not be empty")
    return text


def read_scanned_scenario(path: Path, expected: os.stat_result):
    """Read the same regular scenario file observed during batch discovery."""
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    descriptor: int | None = None
    try:
        descriptor = os.open(path, flags)
        opened = os.fstat(descriptor)
        if not stat_module.S_ISREG(opened.st_mode) or not os.path.samestat(expected, opened):
            raise InputError("batch input changed while being read")
        with os.fdopen(descriptor, "rb") as scenario_file:
            descriptor = None
            raw = scenario_file.read(MAX_INPUT_BYTES + 1)
    except OSError as exc:
        raise InputError("batch input changed while being read") from exc
    finally:
        if descriptor is not None:
            os.close(descriptor)
    if len(raw) > MAX_INPUT_BYTES:
        raise InputError(f"input exceeds {MAX_INPUT_BYTES} bytes")
    return parse_scenario(parse_json_bytes(raw))


def _failure_text(exc: BaseException) -> str:
    """Render a diagnostic that keeps the exception type and chained cause."""
    message = str(exc).strip() or type(exc).__name__
    cause = exc.__cause__
    if cause is None:
        return message
    cause_text = str(cause).strip() or type(cause).__name__
    if cause_text in message:
        return message
    return f"{message}: {cause_text}"


def _previous_batch(source: str, root: Path) -> dict[str, dict]:
    path = Path(_require_text(source, "--baseline"))
    if path.resolve().is_relative_to(root):
        raise InputError("keep the baseline outside the batch input directory")
    document = load_json(path, max_bytes=MAX_REPORT_BYTES)
    if (not isinstance(document, dict) or document.get("report_version") != "corridor-lab.batch/v1"
            or "retry" in document or not isinstance(document.get("items"), list)
            or not 1 <= len(document["items"]) <= MAX_BATCH_SCENARIOS):
        raise InputError("expected a full batch JSON report for --baseline")
    previous = {}
    for index, item in enumerate(document["items"], start=1):
        if not isinstance(item, dict) or item.get("id") != f"scenario-{index:04d}":
            raise InputError("invalid baseline batch item")
        name = item.get("path")
        if (not isinstance(name, str) or not name.lower().endswith(".json") or name in previous
                or any(part in ("", ".", "..") for part in name.split("/"))):
            raise InputError("baseline requires unique relative paths from --include-paths")
        result = item.get("report")
        if not isinstance(result, dict):
            raise InputError("missing baseline item report")
        if item.get("status") == "unresolved":
            if result.get("status") != "unresolved" or not isinstance(result.get("error"), str):
                raise InputError("invalid unresolved baseline item")
        elif item.get("status") != "pass" or result.get("report_version") != "corridor-lab.report/v1":
            raise InputError("invalid passing baseline item")
        previous[name] = item
    status = "unresolved" if any(row["status"] == "unresolved" for row in previous.values()) else "pass"
    if document.get("status") != status:
        raise InputError("baseline status disagrees with its items")
    return previous


def _mapped_paths(mappings: list[str], previous: dict[str, dict], current: set[str]) -> dict[str, str]:
    """Match only a disappeared baseline path to a newly present path."""
    moves: dict[str, str] = {}
    destinations: set[str] = set()
    for spec in mappings:
        old, sep, new = spec.partition("=")
        if not sep or old not in previous or old in current or new not in current or new in previous:
            raise InputError("--map-path requires a removed baseline path and a new scanned path as OLD=NEW")
        if old in moves or new in destinations:
            raise InputError("--map-path requires unique sources and destinations")
        moves[old] = new
        destinations.add(new)
    return dict(sorted(moves.items()))


def _follow_moves(previous: dict[str, dict], moves: dict[str, str]) -> dict[str, dict]:
    """Rename moved baseline items, including the path that opens a saved error."""
    followed = {}
    for name, item in previous.items():
        new = moves.get(name, name)
        error = item["report"].get("error")
        if new != name and item["status"] == "unresolved" and error.startswith(f"{name}: "):
            report = {**item["report"], "error": new + error[len(name):]}
            item = {**item, "report": report}
        followed[new] = item
    return followed


def _batch_changes(previous: dict[str, dict], items: list[dict]) -> dict[str, list[str]]:
    current = {item["path"]: item for item in items}
    changes: dict[str, list[str]] = {
        "added": [], "removed": [], "recovered": [], "regressed": [], "changed": [], "unchanged": [],
    }
    for path in sorted(previous.keys() | current.keys(), key=lambda key: (key.casefold(), key)):
        old, new = previous.get(path), current.get(path)
        if old is None:
            group = "added"
        elif new is None:
            group = "removed"
        elif old["status"] != new["status"]:
            group = "recovered" if new["status"] == "pass" else "regressed"
        else:
            group = "unchanged" if old["report"] == new["report"] else "changed"
        changes[group].append(path)
    return changes


def run_scenario_batch(input_dir: str, recursive: bool, include_paths: bool, *,
                       baseline: str | None = None, retry_unresolved: bool = False,
                       map_paths: list[str] | None = None, require_baseline_coverage: bool = False) -> dict[str, object]:
    displayed = Path(_require_text(input_dir, "input_dir"))
    root = displayed.resolve()
    if not root.is_dir():
        raise InputError(f"batch input_dir must be a directory: {displayed}")
    if (map_paths or require_baseline_coverage) and baseline is None:
        raise InputError("--map-path and --require-baseline-coverage require --baseline")
    if require_baseline_coverage and retry_unresolved:
        raise InputError("a partial retry cannot establish full baseline coverage")
    if retry_unresolved and baseline is None:
        raise InputError("--retry-unresolved requires --baseline")
    if baseline is not None and not include_paths:
        raise InputError("use --include-paths for a batch with --baseline")
    previous = _previous_batch(baseline, root) if baseline is not None else {}
    iterator = root.rglob("*") if recursive else root.iterdir()
    paths: list[tuple[Path, os.stat_result]] = []
    over_limit = False
    for path in iterator:
        if len(paths) > MAX_BATCH_SCENARIOS:
            # Stop reading the directory as soon as the budget is exceeded.
            # The full enumeration in the previous implementation allocated
            # a Path, an os.stat_result, and a resolve() syscall per entry
            # before raising, which is hostile to large directories on
            # Windows. Mirror the TraceCanary bound pattern from PR #18.
            over_limit = True
            break
        if not path.name.lower().endswith(".json"):
            continue
        try:
            metadata = os.lstat(path)
        except OSError:
            continue
        if not stat_module.S_ISREG(metadata.st_mode):
            continue
        try:
            if not path.resolve().is_relative_to(root):
                continue
        except OSError:
            continue
        paths.append((path, metadata))
    paths.sort(
        key=lambda entry: (
            entry[0].relative_to(root).as_posix().casefold(),
            entry[0].relative_to(root).as_posix(),
        ),
    )
    if not paths:
        raise InputError(f"batch input_dir contains no JSON scenario files: {displayed}")
    if over_limit or len(paths) > MAX_BATCH_SCENARIOS:
        raise InputError(f"batch exceeds the {MAX_BATCH_SCENARIOS}-scenario budget")
    scanned = len(paths)
    moves = _mapped_paths(map_paths or [], previous, {path.relative_to(root).as_posix() for path, _ in paths})
    if moves:
        previous = _follow_moves(previous, moves)
    if retry_unresolved:
        retry = {name for name, row in previous.items() if row["status"] == "unresolved"}
        if not retry:
            raise InputError("baseline has no unresolved scenarios")
        paths = [(path, meta) for path, meta in paths if path.relative_to(root).as_posix() in retry]
        if len(paths) != len(retry):
            raise InputError("some unresolved scenarios are absent from this scan")
    items: list[dict[str, object]] = []
    for index, (path, metadata) in enumerate(paths, start=1):
        relative = path.relative_to(root).as_posix()
        try:
            report = evaluate_scenario(read_scanned_scenario(path, metadata))
            status = "pass"
        except (InputError, OSError, ValueError, DecimalException) as exc:
            report = {"status": "unresolved", "error": f"{relative}: {_failure_text(exc)}"}
            status = "unresolved"
        item: dict[str, object] = {"id": f"scenario-{index:04d}", "status": status, "report": report}
        if include_paths:
            item["path"] = relative
        items.append(item)
    batch: dict[str, object] = {
        "report_version": "corridor-lab.batch/v1",
        "status": "unresolved" if any(item["status"] == "unresolved" for item in items) else "pass",
        "items": items,
    }
    if moves:
        batch["path_map"] = moves
    if retry_unresolved:
        batch["retry"] = {"selected": len(items), "omitted": scanned - len(items)}
    elif previous:
        changes = _batch_changes(previous, items)
        batch["changes"] = changes
        if require_baseline_coverage:
            batch["coverage"] = {"complete": not changes["removed"], "missing": changes["removed"]}
    return batch
