"""Explicit, portable local project manifests for saved investigations.

A project is a manifest plus explicitly referenced fictional inputs. The
manifest stores only user-chosen settings: scenario, routes, baseline, named
variant references, and saved experiment configurations. Result evidence is
deliberately excluded; reopening a project never implies that a previous
report describes inputs that have since changed.

Relative paths resolve against the project directory so a self-contained
directory stays valid when it moves. Every referenced input records a
SHA-256 fingerprint at save time; opening reports missing or modified
inputs instead of silently accepting them.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat as stat_module
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from decimal import Decimal, DecimalException
from pathlib import Path, PurePosixPath, PureWindowsPath
from uuid import uuid4

from .analysis import (
    deadline_target,
    resolution_quantiles,
    validate_deadline_probability,
    validate_resolution_probabilities,
)
from .variants import (
    DerivedVariant,
    apply_variant_chain,
    parse_derived_variant,
    validate_variant_graph,
)
from .canonical import (
    MAX_SENSITIVITY_ROWS,
    MAX_SENSITIVITY_VALUES,
    InputError,
    atomic_write_text,
    decimal_text,
    parse_json_bytes,
    publish_new_file,
    read_bounded_bytes,
    require_decimal,
    require_decimal_values,
    require_identifier,
    require_keys,
    require_object,
    require_string,
)
from .route import SENSITIVITY_PARAMETERS, load_route_documents
from .sensitivity import run_sensitivity
from .stress import run_stress_grid
from .transaction_sweep import TRANSACTION_PARAMETERS, run_transaction_grid, run_transaction_sweep

PROJECT_MANIFEST_VERSION = "corridor-lab.project/v1"
PROJECT_MANIFEST_NAME = "corridor-lab.project.json"
MAX_PROJECT_INPUTS = 64
MAX_VARIANTS = 32
MAX_EXPERIMENTS = 64
MAX_DESCRIPTION_CHARS = 200
MAX_FOLDER_FILES = 64
ANALYSES = ("sensitivity", "transaction-sweep", "transaction-grid", "stress-grid",
            "deadline-target", "resolution-quantiles")
VARIABLE_ANALYSES = ("sensitivity", "transaction-sweep", "transaction-grid", "stress-grid")
ROW_LIMITED_ANALYSES = (*VARIABLE_ANALYSES, "resolution-quantiles")


@dataclass(frozen=True)
class InputRef:
    """A user-chosen input stored as a portable relative path and fingerprint."""

    path: str
    sha256: str
    folder: bool


@dataclass(frozen=True)
class Experiment:
    """A saved, bounded analysis configuration with explicit values."""

    name: str
    analysis: str
    fields: dict[str, str]


@dataclass(frozen=True)
class ProjectManifest:
    project_id: str
    description: str
    scenario: InputRef
    routes: InputRef | None
    baseline: InputRef | None
    variants: dict[str, InputRef]
    experiments: tuple[Experiment, ...]
    derived_variants: dict[str, DerivedVariant] | None = None

    @property
    def all_variants(self) -> dict[str, object]:
        combined: dict[str, object] = dict(self.variants)
        combined.update(self.derived_variants or {})
        return combined


@dataclass(frozen=True)
class LoadedProject:
    """A parsed manifest with resolved paths and honest input statuses."""

    path: Path
    manifest: ProjectManifest
    resolved: dict[str, Path]
    problems: tuple[str, ...]

    @property
    def ok(self) -> bool:
        return not self.problems


def fingerprint_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def fingerprint_file(path: Path) -> str:
    """Hash a bounded fictional input file without following links."""
    return fingerprint_bytes(read_bounded_bytes(path))


def _relative_ref_path(project_dir: Path, source: Path) -> str:
    try:
        relative = source.resolve().relative_to(project_dir.resolve())
    except ValueError as exc:
        raise InputError(
            f"project inputs must live inside the project directory so the project stays portable: {source}"
        ) from exc
    if any(part == ".." for part in relative.parts):
        raise InputError(f"project input paths must not traverse upwards: {source}")
    return relative.as_posix()


def fingerprint_tree(path: Path) -> str:
    """Deterministically hash a bounded folder of JSON route files."""
    files: list[tuple[str, str]] = []
    for item in sorted(path.iterdir(), key=lambda child: child.name):
        try:
            metadata = item.lstat()
        except OSError as exc:
            raise InputError(f"project input folder could not be read: {path}") from exc
        if not stat_module.S_ISREG(metadata.st_mode) or not item.name.lower().endswith(".json"):
            continue
        files.append((item.name, fingerprint_file(item)))
        if len(files) > MAX_FOLDER_FILES:
            raise InputError(f"project input folder exceeds the {MAX_FOLDER_FILES}-file fingerprint budget: {path}")
    if not files:
        raise InputError(f"project input folder contains no JSON route files: {path}")
    digest = hashlib.sha256()
    for name, content_hash in files:
        digest.update(name.encode("utf-8"))
        digest.update(content_hash.encode("utf-8"))
    return digest.hexdigest()


def make_input_ref(project_dir: Path, source: Path) -> InputRef:
    """Fingerprint one explicit input and store it as a portable relative path."""
    resolved = Path(source).resolve()
    if resolved.is_dir():
        digest = fingerprint_tree(resolved)
        folder = True
    elif resolved.is_file():
        digest = fingerprint_file(resolved)
        folder = False
    else:
        raise InputError(f"project input is not a readable file or folder: {source}")
    return InputRef(path=_relative_ref_path(project_dir, resolved), sha256=digest, folder=folder)


def _parse_input_ref(value: object, path: str) -> InputRef:
    ref = require_object(value, path)
    require_keys(ref, {"path", "sha256", "folder"}, set(), path)
    text = require_string(ref["path"], f"{path}.path")
    posix = PurePosixPath(text)
    if Path(text).is_absolute() or posix.is_absolute() or text.startswith("~"):
        raise InputError(f"{path}.path must be a relative project path: {text}")
    if "\\" in text or any(part == ".." for part in posix.parts) or not posix.parts:
        raise InputError(f"{path}.path must use forward slashes and stay inside the project: {text}")
    digest = require_string(ref["sha256"], f"{path}.sha256")
    if len(digest) != 64 or any(character not in "0123456789abcdef" for character in digest):
        raise InputError(f"{path}.sha256 must be a 64-character lowercase SHA-256 digest")
    if type(ref["folder"]) is not bool:
        raise InputError(f"{path}.folder must be a boolean")
    return InputRef(path=text, sha256=digest, folder=ref["folder"])


def _parse_experiment(value: object, index: int) -> Experiment:
    path = f"experiments[{index}]"
    item = require_object(value, path)
    require_keys(item, {"name", "analysis", "fields"}, set(), path)
    name = require_identifier(item["name"], f"{path}.name")
    analysis = require_identifier(item["analysis"], f"{path}.analysis")
    if analysis not in ANALYSES:
        raise InputError(f"{path}.analysis must be one of {', '.join(ANALYSES)}")
    fields = require_object(item["fields"], f"{path}.fields")
    if analysis in VARIABLE_ANALYSES:
        if analysis in ("transaction-grid", "stress-grid"):
            required = {"parameter_a", "values_a", "parameter_b", "values_b"}
        else:
            required = {"parameter", "values"}
    elif analysis == "deadline-target":
        required = {"probability"}
    else:
        required = {"probabilities"}
    require_keys(fields, required, set(), f"{path}.fields")
    parsed: dict[str, str] = {}
    for field in required:
        text = require_string(fields[field], f"{path}.fields.{field}")
        if field.startswith("values") or field == "probabilities":
            chunks = [chunk.strip() for chunk in text.split(",")]
            if not all(chunks):
                raise InputError(f"{path}.fields.{field} must be comma-separated decimals")
            values = require_decimal_values(chunks, f"{path}.fields.{field}")
            parsed[field] = ",".join(decimal_text(value) for value in values)
        elif field == "probability":
            require_decimal(text, f"{path}.fields.{field}")
            parsed[field] = text
        else:
            parsed[field] = text
    return Experiment(name=name, analysis=analysis, fields=parsed)


def _project_description(value: object) -> str:
    description = require_string(value, "project manifest.description")
    if len(description) > MAX_DESCRIPTION_CHARS:
        raise InputError(f"project manifest.description must be at most {MAX_DESCRIPTION_CHARS} characters")
    return description


def parse_manifest(value: object) -> ProjectManifest:
    """Parse and validate a strict corridor-lab project manifest."""
    manifest = require_object(value, "project manifest")
    require_keys(
        manifest,
        {"project_version", "project_id", "scenario", "experiments"},
        {"description", "routes", "baseline", "variants"},
        "project manifest",
    )
    if manifest["project_version"] != PROJECT_MANIFEST_VERSION:
        raise InputError(f"unsupported project manifest version: {manifest['project_version']}")
    project_id = require_identifier(manifest["project_id"], "project manifest.project_id")
    description = ""
    if "description" in manifest:
        description = _project_description(manifest["description"])
    scenario = _parse_input_ref(manifest["scenario"], "scenario")
    routes = _parse_input_ref(manifest["routes"], "routes") if "routes" in manifest else None
    baseline = _parse_input_ref(manifest["baseline"], "baseline") if "baseline" in manifest else None
    variants: dict[str, InputRef] = {}
    derived_variants: dict[str, DerivedVariant] = {}
    if "variants" in manifest:
        variant_value = require_object(manifest["variants"], "variants")
        if len(variant_value) > MAX_VARIANTS:
            raise InputError(f"variants exceed the {MAX_VARIANTS}-variant budget")
        for name, ref in variant_value.items():
            variant_name = require_identifier(name, "variants name")
            if isinstance(ref, dict) and "base" in ref:
                derived_variants[variant_name] = parse_derived_variant(variant_name, ref)
            else:
                variants[variant_name] = _parse_input_ref(ref, f"variants[{name}]")
        if len(variants) + len(derived_variants) > MAX_VARIANTS:
            raise InputError(f"variants exceed the {MAX_VARIANTS}-variant budget")
        validate_variant_graph(derived_variants)
    experiment_values = require_object(manifest, "project manifest").get("experiments")
    if not isinstance(experiment_values, list):
        raise InputError("project manifest.experiments must be a list")
    if len(experiment_values) > MAX_EXPERIMENTS:
        raise InputError(f"experiments exceed the {MAX_EXPERIMENTS}-experiment budget")
    experiments = tuple(_parse_experiment(item, index) for index, item in enumerate(experiment_values))
    names = [experiment.name for experiment in experiments]
    if len(names) != len(set(names)):
        raise InputError("experiment names must be unique")
    return ProjectManifest(
        project_id=project_id,
        description=description,
        scenario=scenario,
        routes=routes,
        baseline=baseline,
        variants=variants,
        derived_variants=derived_variants,
        experiments=experiments,
    )


def containment_problem(project_dir: Path, ref_path: str) -> str | None:
    """Explain why a manifest path would leave the project, or return None.

    ``project create`` refuses inputs outside the project directory, and a
    loaded project holds the same line. On Windows a drive-relative path
    such as ``C:outside/scenario.json`` replaces the project directory when
    joined, so it resolves against the working directory instead. A
    junction or a symlinked directory inside the project can also lead out
    of it. Neither input is fingerprinted or resolved.
    """
    if os.name == "nt":
        windows = PureWindowsPath(ref_path)
        if windows.drive or windows.root:
            return "is not a portable relative project path"
    try:
        (project_dir / ref_path).resolve().relative_to(project_dir.resolve())
    except (OSError, RuntimeError, ValueError):
        return "resolves outside the project directory"
    return None


def _manifest_location(path: str | Path) -> Path:
    location = Path(path)
    return location / PROJECT_MANIFEST_NAME if location.is_dir() else location


def load_project(path: str | Path) -> LoadedProject:
    """Read, resolve, and status a project from its manifest file or directory."""
    manifest_path = _manifest_location(path)
    value = parse_json_bytes(read_bounded_bytes(manifest_path))
    manifest = parse_manifest(value)
    resolved, problems = _resolve_inputs(manifest_path.parent, manifest)
    return LoadedProject(path=manifest_path, manifest=manifest, resolved=resolved, problems=problems)


def _resolve_inputs(project_dir: Path, manifest: ProjectManifest) -> tuple[dict[str, Path], tuple[str, ...]]:
    """Fingerprint every manifest input; return the verified paths and every problem."""
    resolved: dict[str, Path] = {}
    problems: list[str] = []

    def resolve(ref: InputRef, label: str) -> None:
        problem = containment_problem(project_dir, ref.path)
        if problem is not None:
            problems.append(f"{label}: {ref.path} {problem}")
            return
        target = project_dir / ref.path
        try:
            metadata = target.lstat()
        except OSError:
            problems.append(f"{label}: missing input {ref.path}")
            return
        if ref.folder:
            if not stat_module.S_ISDIR(metadata.st_mode):
                problems.append(f"{label}: {ref.path} is no longer a folder")
                return
            try:
                current = fingerprint_tree(target)
            except InputError as exc:
                problems.append(f"{label}: {exc}")
                return
        else:
            if not stat_module.S_ISREG(metadata.st_mode):
                problems.append(f"{label}: {ref.path} is no longer a regular file")
                return
            current = fingerprint_file(target)
        if current != ref.sha256:
            problems.append(f"{label}: {ref.path} changed since the project was saved")
            return
        resolved[label] = target

    resolve(manifest.scenario, "scenario")
    if manifest.routes is not None:
        resolve(manifest.routes, "routes")
    if manifest.baseline is not None:
        resolve(manifest.baseline, "baseline")
    for name, ref in manifest.variants.items():
        resolve(ref, f"variant {name}")
    return resolved, tuple(problems)


@dataclass(frozen=True)
class RefreshOutcome:
    """One named input of a refresh: its path and its old and new fingerprints."""

    label: str
    path: str
    old_sha256: str
    new_sha256: str

    @property
    def changed(self) -> bool:
        return self.old_sha256 != self.new_sha256


@dataclass(frozen=True)
class RefreshResult:
    """What ``refresh_project`` found; the manifest is written only when ``problems`` is empty."""

    manifest_path: Path
    outcomes: tuple[RefreshOutcome, ...]
    problems: tuple[str, ...]
    warnings: tuple[str, ...]
    written: bool


def _refresh_labels(manifest: ProjectManifest, labels: list[str] | tuple[str, ...]) -> list[tuple[str, InputRef]]:
    """Map refresh labels to declared manifest inputs, refusing unknown or undeclared ones."""
    if not labels:
        raise InputError("project refresh needs at least one --input label")
    chosen: list[tuple[str, InputRef]] = []
    seen: set[str] = set()
    for raw in labels:
        label = raw.strip()
        if label in seen:
            raise InputError(f"refresh input label repeated: {label}")
        seen.add(label)
        if label == "scenario":
            ref: InputRef | None = manifest.scenario
        elif label in ("routes", "baseline"):
            ref = getattr(manifest, label)
        elif label.startswith("variant:") and label[len("variant:"):]:
            name = label[len("variant:"):]
            if manifest.derived_variants and name in manifest.derived_variants:
                raise InputError(
                    f"{label} is a derived variant; only file variants have a fingerprinted input to refresh"
                )
            ref = manifest.variants.get(name)
        else:
            raise InputError(f"unknown refresh input label: {label} (use scenario, routes, baseline, or variant:NAME)")
        if ref is None:
            raise InputError(f"{label}: the project manifest declares no such input")
        chosen.append((label, ref))
    return chosen


def _validate_refreshed_input(label: str, target: Path, ref: InputRef) -> None:
    """Run the input's own validator; refresh accepts only content that loads."""
    from .route import load_route, load_route_folder
    from .scenario import load_scenario

    if label == "routes":
        if ref.folder:
            load_route_folder(target)
        else:
            load_route(target)
    else:
        load_scenario(target)


def refresh_project(path: str | Path, labels: list[str] | tuple[str, ...]) -> RefreshResult:
    """Explicitly accept deliberately edited inputs after validating them.

    Each named input must be declared, present with its saved kind (file or
    folder), resolve inside the project directory, and pass its own
    validator. The new fingerprints are written, atomically, only when every
    named input passes and the project would then load with no problems;
    otherwise the manifest is left byte-identical and every blocking
    problem is returned, including unnamed inputs that are still modified
    or missing. Inputs are never rewritten, moved, or deleted, and unnamed
    inputs are never touched. A manifest whose named inputs are all
    unchanged is not rewritten either.
    """
    from .scenario import parse_scenario

    manifest_path = _manifest_location(path)
    manifest = parse_manifest(parse_json_bytes(read_bounded_bytes(manifest_path)))
    project_dir = manifest_path.parent
    chosen = _refresh_labels(manifest, labels)
    problems: list[str] = []
    outcomes: list[RefreshOutcome] = []
    replacements: dict[str, InputRef] = {}
    for label, ref in chosen:
        problem = containment_problem(project_dir, ref.path)
        if problem is not None:
            problems.append(f"{label}: {ref.path} {problem}")
            continue
        target = project_dir / ref.path
        try:
            metadata = target.lstat()
        except OSError:
            problems.append(f"{label}: missing input {ref.path}")
            continue
        try:
            if ref.folder:
                if not stat_module.S_ISDIR(metadata.st_mode):
                    problems.append(f"{label}: {ref.path} is no longer a folder")
                    continue
                digest = fingerprint_tree(target)
            else:
                if not stat_module.S_ISREG(metadata.st_mode):
                    problems.append(f"{label}: {ref.path} is no longer a regular file")
                    continue
                digest = fingerprint_file(target)
            _validate_refreshed_input(label, target, ref)
        except (InputError, OSError, ValueError, DecimalException) as exc:
            problems.append(f"{label}: {ref.path} does not validate: {exc}")
            continue
        outcomes.append(RefreshOutcome(label, ref.path, ref.sha256, digest))
        replacements[label] = InputRef(path=ref.path, sha256=digest, folder=ref.folder)

    refreshed = ProjectManifest(
        project_id=manifest.project_id,
        description=manifest.description,
        scenario=replacements.get("scenario", manifest.scenario),
        routes=replacements.get("routes", manifest.routes),
        baseline=replacements.get("baseline", manifest.baseline),
        variants={name: replacements.get(f"variant:{name}", ref) for name, ref in manifest.variants.items()},
        derived_variants=manifest.derived_variants,
        experiments=manifest.experiments,
    )
    resolved, remaining = _resolve_inputs(project_dir, refreshed)
    # Named inputs that failed above already carry a more precise problem;
    # load_project labels file variants "variant NAME".
    failed = {label.replace("variant:", "variant ", 1) for label, _ in chosen if label not in replacements}
    problems.extend(problem for problem in remaining
                    if not any(problem.startswith(f"{label}: ") for label in failed))

    warnings: list[str] = []
    base_changed = any(label in ("scenario", "routes") for label, _ in chosen)
    if not problems and base_changed:
        loaded = LoadedProject(path=manifest_path, manifest=refreshed, resolved=resolved, problems=())
        try:
            merged = project_scenario_raw(loaded)
            scenario = parse_scenario(merged)
        except (InputError, OSError, ValueError, DecimalException) as exc:
            problems.append(f"project scenario with its saved routes does not validate: {exc}")
        else:
            for experiment in refreshed.experiments:
                try:
                    check_experiment_rows(experiment, len(scenario.routes))
                except InputError as exc:
                    warnings.append(f"{exc}. Use project replace-experiment to revise the saved definition.")
            for name in sorted(refreshed.derived_variants or {}):
                try:
                    parse_scenario(apply_variant_chain(dict(refreshed.derived_variants or {}), name, merged))
                except (InputError, ValueError, DecimalException) as exc:
                    warnings.append(f"variant {name} no longer applies to the refreshed scenario: {exc}")

    written = False
    if not problems and any(outcome.changed for outcome in outcomes):
        write_project(manifest_path, refreshed, replace=True)
        written = True
    return RefreshResult(
        manifest_path=manifest_path,
        outcomes=tuple(outcomes),
        problems=tuple(problems),
        warnings=tuple(warnings),
        written=written,
    )


def project_input_records(manifest: ProjectManifest) -> list[dict[str, object]]:
    """Every fingerprinted manifest input as {label, path, sha256, folder}, sorted by label.

    Labels are the ones ``project refresh --input`` accepts: scenario,
    routes, baseline, and variant:NAME for file variants.
    """
    refs: list[tuple[str, InputRef]] = [("scenario", manifest.scenario)]
    if manifest.routes is not None:
        refs.append(("routes", manifest.routes))
    if manifest.baseline is not None:
        refs.append(("baseline", manifest.baseline))
    refs.extend((f"variant:{name}", ref) for name, ref in manifest.variants.items())
    return [
        {"label": label, "path": ref.path, "sha256": ref.sha256, "folder": ref.folder}
        for label, ref in sorted(refs, key=lambda item: item[0])
    ]


def project_scenario_state(loaded: LoadedProject) -> tuple[object, bool]:
    """Return the raw project scenario and whether saved routes stand in.

    A scenario that embeds no routes (the key is absent or an empty list)
    takes the project's saved route selection, when the manifest declares
    one: the copy gets those route documents in name order, so the ordinary
    scenario rules (duplicate route ids, the route budget) apply to the
    result. A scenario that embeds routes is returned unchanged, and
    nothing on disk is rewritten.
    """
    return scenario_with_project_routes(loaded.resolved["scenario"], loaded.resolved.get("routes"))


def scenario_with_project_routes(scenario: Path, routes: Path | None) -> tuple[object, bool]:
    """Resolve the same route selection for experiment authoring and execution."""
    raw = parse_json_bytes(read_bounded_bytes(scenario))
    if isinstance(raw, dict) and routes is not None and ("routes" not in raw or raw["routes"] == []):
        merged = dict(raw)
        merged["routes"] = load_route_documents(routes)
        return merged, True
    return raw, False


def project_scenario_raw(loaded: LoadedProject) -> object:
    """The raw scenario every project command analyses; see ``project_scenario_state``."""
    return project_scenario_state(loaded)[0]


def _retained_paths_message(paths: list[Path]) -> str:
    entries = "\n".join(f"  {path}" for path in paths)
    return (
        f"Project paths left in place:\n{entries}\n"
        "After correcting the error, retry in a new empty project directory."
    )


def remove_created_paths(created: list[Path]) -> None:
    """Tell legacy rollback callers which published paths must be retained."""
    if created:
        raise InputError(_retained_paths_message(created))


@contextmanager
def _record_project_paths(created: list[Path] | None = None) -> Iterator[list[Path]]:
    """Report every published path on failure. Other saves may already use it."""
    published: list[Path] = []
    try:
        yield published
    except (OSError, ValueError, DecimalException) as exc:
        if published:
            raise InputError(f"{exc}\n{_retained_paths_message(published)}") from exc
        raise
    finally:
        if created is not None:
            created.extend(published)


def _copy_regular_file(source: Path, target: Path, created: list[Path]) -> None:
    if target.exists():
        raise InputError(f"project input already exists: {target}")
    # Stage next to the target with the same permissions a normal copy would get.
    staged: Path | None = target.with_name(f".corridor-input-{uuid4().hex}.tmp")
    staged.touch(mode=0o666, exist_ok=False)
    try:
        shutil.copyfile(source, staged)
        try:
            staged = publish_new_file(staged, target)
        except FileExistsError as exc:
            raise InputError(f"project input already exists: {target}") from exc
        created.append(target)
    finally:
        if staged is not None:
            staged.unlink(missing_ok=True)


def _copy_route_folder(source: Path, target: Path, created: list[Path]) -> None:
    try:
        target.mkdir()
    except FileExistsError as exc:
        raise InputError(f"project input folder already exists: {target}") from exc
    created.append(target)
    copied = 0
    for item in sorted(source.iterdir(), key=lambda child: child.name):
        try:
            metadata = item.lstat()
        except OSError as exc:
            raise InputError(f"route folder could not be read: {source}") from exc
        if not stat_module.S_ISREG(metadata.st_mode) or not item.name.lower().endswith(".json"):
            continue
        _copy_regular_file(item, target / item.name, created)
        copied += 1
        if copied > MAX_FOLDER_FILES:
            raise InputError(f"route folder exceeds the {MAX_FOLDER_FILES}-file project budget: {source}")
    if not copied:
        raise InputError(f"route folder contains no JSON route files: {source}")


def prepare_project_directory(
    directory: Path,
    scenario: Path,
    routes: Path | None = None,
    baseline: Path | None = None,
    variants: dict[str, Path] | None = None,
    *,
    created: list[Path] | None = None,
) -> dict[str, Path]:
    """Make the chosen inputs self-contained inside the project directory.

    Inputs already inside the directory are used in place; inputs outside are
    explicitly copied into ``inputs/``. The same source chosen twice is stored
    once and referenced twice. Nothing is copied silently: every collision or
    unreadable source raises before the manifest is written.

    Published files and directories stay in place on failure. An optional
    list receives their paths, including those published before an error.
    """
    with _record_project_paths(created) as published:
        return _place_project_inputs(directory, scenario, routes, baseline, variants, published)


def _place_project_inputs(
    directory: Path,
    scenario: Path,
    routes: Path | None,
    baseline: Path | None,
    variants: dict[str, Path] | None,
    created: list[Path],
) -> dict[str, Path]:
    project_dir = Path(directory).resolve()
    if not project_dir.is_dir():
        raise InputError(f"project directory must exist: {directory}")
    sources = {"scenario": scenario}
    if routes is not None:
        sources["routes"] = routes
    if baseline is not None:
        sources["baseline"] = baseline
    for name, source in sorted((variants or {}).items()):
        sources[f"variant {name}"] = source
    if len(sources) > MAX_PROJECT_INPUTS:
        raise InputError(f"project exceeds the {MAX_PROJECT_INPUTS}-input budget")

    # Plan names before publishing anything. Different external sources can
    # share a basename, while selecting one source twice needs just one copy.
    inputs_dir = project_dir / "inputs"
    placed: dict[str, Path] = {}
    copies: dict[Path, Path] = {}
    for label, source in sources.items():
        if source is None:
            raise InputError(f"project {label} needs a readable input")
        resolved = Path(source).resolve()
        if resolved == project_dir or not (resolved.is_file() or resolved.is_dir()):
            raise InputError(f"project input is not a readable file or folder: {source}")
        if label == "scenario" and not resolved.is_file():
            raise InputError(f"project scenario must be a file: {source}")
        if resolved.is_relative_to(project_dir):
            placed[label] = resolved
        else:
            target = inputs_dir / resolved.name
            if target in copies and copies[target] != resolved:
                raise InputError(f"project input name collision: {target}")
            copies[target] = resolved
            placed[label] = target

    if copies:
        try:
            inputs_dir.mkdir()
        except FileExistsError:
            if not inputs_dir.is_dir():
                raise InputError(f"project inputs path must be a directory: {inputs_dir}")
        else:
            created.append(inputs_dir)
    for target, source in copies.items():
        if source.is_dir():
            _copy_route_folder(source, target, created)
        else:
            _copy_regular_file(source, target, created)
    return placed


def manifest_document(manifest: ProjectManifest) -> dict[str, object]:
    def ref_document(ref: InputRef) -> dict[str, object]:
        return {"path": ref.path, "sha256": ref.sha256, "folder": ref.folder}

    document: dict[str, object] = {
        "project_version": PROJECT_MANIFEST_VERSION,
        "project_id": manifest.project_id,
        "scenario": ref_document(manifest.scenario),
        "experiments": [
            {"name": experiment.name, "analysis": experiment.analysis, "fields": dict(experiment.fields)}
            for experiment in manifest.experiments
        ],
    }
    if manifest.description:
        document["description"] = manifest.description
    if manifest.routes is not None:
        document["routes"] = ref_document(manifest.routes)
    if manifest.baseline is not None:
        document["baseline"] = ref_document(manifest.baseline)
    if manifest.variants:
        document["variants"] = {name: ref_document(ref) for name, ref in manifest.variants.items()}
    if manifest.derived_variants:
        document["variants"] = document.get("variants", {})
        for name, variant in manifest.derived_variants.items():
            document["variants"][name] = {
                "base": variant.base,
                "changes": {
                    "transaction": dict(variant.transaction),
                    "routes": {route_id: dict(fields) for route_id, fields in variant.routes.items()},
                },
            }
    return document


def manifest_text(manifest: ProjectManifest) -> str:
    return json.dumps(manifest_document(manifest), ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def build_manifest(
    project_dir: Path,
    *,
    project_id: str,
    description: str = "",
    scenario: Path,
    routes: Path | None = None,
    baseline: Path | None = None,
    variants: dict[str, Path] | None = None,
    derived_variants: dict[str, DerivedVariant] | None = None,
    experiments: tuple[Experiment, ...] = (),
) -> ProjectManifest:
    """Fingerprint the chosen inputs and assemble a validated manifest."""
    if len(variants or {}) > MAX_VARIANTS:
        raise InputError(f"variants exceed the {MAX_VARIANTS}-variant budget")
    if len(experiments) > MAX_EXPERIMENTS:
        raise InputError(f"experiments exceed the {MAX_EXPERIMENTS}-experiment budget")
    refs: dict[str, Path] = {}
    if scenario is not None:
        refs["scenario"] = scenario
    if routes is not None:
        refs["routes"] = routes
    if baseline is not None:
        refs["baseline"] = baseline
    if len(refs) + len(variants or {}) > MAX_PROJECT_INPUTS:
        raise InputError(f"project exceeds the {MAX_PROJECT_INPUTS}-input budget")
    manifest = ProjectManifest(
        project_id=require_identifier(project_id, "project_id"),
        description=description,
        scenario=make_input_ref(project_dir, Path(scenario)),
        routes=make_input_ref(project_dir, Path(routes)) if routes is not None else None,
        baseline=make_input_ref(project_dir, Path(baseline)) if baseline is not None else None,
        variants={name: make_input_ref(project_dir, path) for name, path in sorted((variants or {}).items())},
        derived_variants=dict(sorted((derived_variants or {}).items())),
        experiments=tuple(experiments),
    )
    return manifest


def create_project(
    directory: Path,
    *,
    project_id: str,
    scenario: Path,
    description: str = "",
    routes: Path | None = None,
    baseline: Path | None = None,
    variants: dict[str, Path] | None = None,
    derived_variants: dict[str, DerivedVariant] | None = None,
    experiments: tuple[Experiment, ...] = (),
) -> ProjectManifest:
    """Publish inputs and then the manifest. Report retained paths on failure."""
    manifest_path = directory / PROJECT_MANIFEST_NAME
    if manifest_path.exists():
        raise InputError(f"project manifest already exists: {manifest_path}")
    require_identifier(project_id, "project_id")
    if description:
        _project_description(description)
    for name in variants or {}:
        require_identifier(name, "variants name")
    with _record_project_paths() as published:
        placed = _place_project_inputs(directory, scenario, routes, baseline, variants, published)
        manifest = build_manifest(
            directory, project_id=project_id, description=description, scenario=placed["scenario"],
            routes=placed.get("routes"), baseline=placed.get("baseline"),
            variants={name: placed[f"variant {name}"] for name in variants or {}},
            derived_variants=derived_variants, experiments=experiments,
        )
        write_project(directory, manifest)
    return manifest


def write_project(manifest_path: Path, manifest: ProjectManifest, *, replace: bool = False) -> None:
    """Explicitly write a manifest; create refuses replacement, updates replace atomically."""
    target = Path(manifest_path)
    if target.is_dir():
        target = target / PROJECT_MANIFEST_NAME
    elif target.suffix != ".json":
        raise InputError("project manifest must be a .json file path or an existing directory")
    if target.exists() and not replace:
        raise InputError(f"project manifest already exists: {target}")
    text = manifest_text(manifest)
    # Refuse a document the loader cannot read. add-experiment and add-variant
    # build a manifest directly, so a budget miss used to replace a valid
    # project with one project validate could not open.
    parse_manifest(json.loads(text))
    try:
        atomic_write_text(target, text, replace=replace)
    except FileExistsError as exc:
        if replace:
            raise
        raise InputError(f"project manifest already exists: {target}") from exc


def parse_experiment_argument(text: str) -> Experiment:
    """Parse ``NAME:ANALYSIS:KEY=VALUE;KEY=VALUE`` with strict field validation."""
    parts = text.split(":", 2)
    if len(parts) != 3 or not parts[2].strip():
        raise InputError("experiment must be NAME:ANALYSIS:KEY=VALUE with fields separated by semicolons")
    name, analysis, fields_text = parts
    fields: dict[str, str] = {}
    for chunk in fields_text.split(";"):
        key, separator, value = chunk.partition("=")
        if not separator or not key.strip() or not value.strip():
            raise InputError(f"experiment field must be KEY=VALUE: {chunk}")
        if key.strip() in fields:
            raise InputError(f"experiment field repeated: {key.strip()}")
        fields[key.strip()] = value.strip()
    return validate_experiment(name, analysis, fields)


def validate_experiment(name: str, analysis: str, fields: dict[str, str]) -> Experiment:
    """Validate one experiment configuration before it enters a project draft."""
    experiment = _parse_experiment({"name": name, "analysis": analysis, "fields": fields}, 0)
    # Keep older manifests readable so an invalid saved experiment can still be removed.
    if analysis not in VARIABLE_ANALYSES:
        try:
            if analysis == "deadline-target":
                validate_deadline_probability(experiment.fields["probability"])
            elif analysis == "resolution-quantiles":
                validate_resolution_probabilities(experiment.fields["probabilities"].split(","))
        except InputError as exc:
            raise InputError(f"experiment {name} ({analysis}): {exc}") from exc
        return experiment
    allowed = (TRANSACTION_PARAMETERS if analysis in ("transaction-sweep", "transaction-grid")
               else SENSITIVITY_PARAMETERS)
    axes = ("parameter",) if "parameter" in experiment.fields else ("parameter_a", "parameter_b")
    for axis in axes:
        parameter = experiment.fields[axis].strip()
        if parameter not in allowed:
            raise InputError(f"experiment {name} ({analysis}): unsupported {axis} {parameter}, "
                             f"choose from {', '.join(allowed)}")
        experiment.fields[axis] = parameter
    check_experiment_rows(experiment, 1)
    if len(axes) == 2 and experiment.fields["parameter_a"] == experiment.fields["parameter_b"]:
        raise InputError(f"experiment {name} ({analysis}): grid parameters must be distinct")
    return experiment


def check_experiment_rows(experiment: Experiment, route_count: int) -> None:
    """Check the shared per-axis and per-experiment budgets before staging changes."""
    if experiment.analysis not in ROW_LIMITED_ANALYSES:
        return
    name, analysis = experiment.name, experiment.analysis
    if analysis == "resolution-quantiles":
        fields = ("probabilities",)
    else:
        fields = ("values",) if "values" in experiment.fields else ("values_a", "values_b")
    combinations = 1
    for field in fields:
        count = len(experiment.fields[field].split(","))
        if count > MAX_SENSITIVITY_VALUES:
            raise InputError(f"experiment {name} ({analysis}): {field} has {count} values, "
                             f"maximum {MAX_SENSITIVITY_VALUES}")
        combinations *= count
    if combinations > MAX_SENSITIVITY_ROWS:
        raise InputError(f"experiment {name} ({analysis}): {combinations} combinations per route "
                         f"exceed the {MAX_SENSITIVITY_ROWS}-row budget")
    rows = combinations * route_count
    if rows > MAX_SENSITIVITY_ROWS:
        unit = "probabilities" if analysis == "resolution-quantiles" else "combinations"
        raise InputError(f"experiment {name} ({analysis}): {combinations} {unit} across "
                         f"{route_count} routes need {rows} rows, maximum {MAX_SENSITIVITY_ROWS}")


def execute_experiment(experiment: Experiment, scenario) -> dict[str, object]:
    """Run one saved experiment through the ordinary library analyses."""
    analysis = experiment.analysis

    def values(field: str) -> list[Decimal]:
        return [Decimal(chunk.strip()) for chunk in experiment.fields[field].split(",") if chunk.strip()]

    if analysis == "sensitivity":
        return run_sensitivity(scenario, experiment.fields["parameter"], values("values"))
    if analysis == "transaction-sweep":
        return run_transaction_sweep(scenario, experiment.fields["parameter"], values("values"))
    if analysis == "transaction-grid":
        return run_transaction_grid(scenario, experiment.fields["parameter_a"], values("values_a"),
                                    experiment.fields["parameter_b"], values("values_b"))
    if analysis == "stress-grid":
        return run_stress_grid(scenario, experiment.fields["parameter_a"], values("values_a"),
                               experiment.fields["parameter_b"], values("values_b"))
    if analysis == "deadline-target":
        return deadline_target(scenario, experiment.fields["probability"])
    if analysis == "resolution-quantiles":
        return resolution_quantiles(scenario, values("probabilities"))
    raise InputError(f"unsupported experiment analysis: {analysis}")


def experiment_from_cli(
    name: str,
    analysis: str,
    *,
    parameter: str | None = None,
    values: str | None = None,
    parameter_a: str | None = None,
    values_a: str | None = None,
    parameter_b: str | None = None,
    values_b: str | None = None,
    probability: str | None = None,
    probabilities: str | None = None,
) -> Experiment:
    """Assemble and validate one experiment from explicit CLI fields."""
    if analysis not in ANALYSES:
        raise InputError(f"experiment analysis must be one of {', '.join(ANALYSES)}")
    if analysis in VARIABLE_ANALYSES:
        if analysis in ("transaction-grid", "stress-grid"):
            fields = {"parameter_a": parameter_a, "values_a": values_a, "parameter_b": parameter_b, "values_b": values_b}
        else:
            fields = {"parameter": parameter, "values": values}
    elif analysis == "deadline-target":
        fields = {"probability": probability}
    else:
        fields = {"probabilities": probabilities}
    missing = [field for field, value in fields.items() if value is None]
    if missing:
        raise InputError(f"experiment {analysis} requires {', '.join(missing)}")
    return validate_experiment(name, analysis, {key: value for key, value in fields.items() if value is not None})
