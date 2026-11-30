"""Author and replay bounded retention experiments on built-in fictional telemetry."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import tempfile
from copy import deepcopy
from pathlib import Path

from . import __version__
from .canonical import InputError, canonical_json, load_json
from .contract import parse_contract
from .fixture import bundle
from .inspection import _parse_minimum_ratio, coverage_gate
from .report import ensure_object_values_absent, ensure_text_values_absent

RECIPE_VERSION = "tracecanary.rehearsal/v1"
MAX_POPULATION = 32
MAX_CANDIDATES = 16
SCOPES = ("resource", "span", "event")


def template() -> dict:
    return {
        "version": RECIPE_VERSION,
        "population": 4,
        "minimum_ratio": "0.75",
        "minimum_passing": 1,
        "candidates": [
            {"name": "control", "retain": {}, "expect": "pass"},
            {"name": "partial-events", "retain": {"event": 2}, "expect": "regression"},
        ],
    }


def write_new_recipe(recipe: dict, output: Path) -> None:
    """Publish a complete editable recipe without replacing an existing path."""
    with tempfile.TemporaryDirectory(dir=output.parent, prefix=".rehearsal-") as temporary:
        staged = Path(temporary) / "recipe.json"
        staged.write_text(json.dumps(recipe, indent=2) + "\n", encoding="utf-8", newline="\n")
        try:
            os.link(staged, output)
        except FileExistsError as exc:
            raise InputError("recipe output must be a new file") from exc


def _integer(value, low, high, field):
    if type(value) is not int or not low <= value <= high:
        raise InputError(f"{field} must be a whole number from {low} to {high}")
    return value


def load_recipe(path: Path) -> dict:
    return validate_recipe(load_json(path, max_bytes=16_384, max_depth=8))


def validate_recipe(recipe: dict) -> dict:
    if not isinstance(recipe, dict) or set(recipe) != set(template()):
        raise InputError("recipe must contain version, population, minimum_ratio, minimum_passing and candidates")
    if recipe["version"] != RECIPE_VERSION:
        raise InputError("unsupported rehearsal recipe version")
    count = _integer(recipe["population"], 1, MAX_POPULATION, "population")
    _parse_minimum_ratio(recipe["minimum_ratio"])
    arms = recipe["candidates"]
    if not isinstance(arms, list) or not 1 <= len(arms) <= MAX_CANDIDATES:
        raise InputError(f"recipe needs 1 to {MAX_CANDIDATES} candidates")
    _integer(recipe["minimum_passing"], 1, len(arms), "minimum_passing")
    names = set()
    for arm in arms:
        if not isinstance(arm, dict) or set(arm) != {"name", "retain", "expect"}:
            raise InputError("each candidate must contain name, retain and expect")
        name = arm["name"]
        if not isinstance(name, str) or not re.fullmatch(r"[a-z][a-z0-9-]{0,39}", name) or name in names:
            raise InputError("candidate names must be unique lowercase identifiers of at most 40 characters")
        names.add(name)
        if arm["expect"] not in ("pass", "regression"):
            raise InputError("candidate expect must be pass or regression")
        retain = arm["retain"]
        if not isinstance(retain, dict) or set(retain).difference(SCOPES):
            raise InputError("retain accepts only resource, span and event counts")
        for scope, quantity in retain.items():
            _integer(quantity, 0, count, scope)
    return recipe


def _make_trace(seed, keys, population, retain):
    """Keep the first N instances of each scope's required field for each arm."""
    resources = []
    for index in range(population):
        group = deepcopy(seed)
        span = group["scopeSpans"][0]["spans"][0]
        entities = {"resource": group["resource"], "span": span, "event": span["events"][0]}
        for scope, keep_count in retain.items():
            if index >= keep_count:
                entity = entities[scope]
                entity["attributes"] = [a for a in entity["attributes"] if a["key"] != keys[scope]]
        resources.append(group)
    return {"resourceSpans": resources}


def _fixtures(recipe):
    files = bundle()
    raw_contract = files["contract.json"]
    seed = files["safe-export.json"]["resourceSpans"][0]
    keys = {f["scope"]: f["key"] for f in raw_contract["required_retained_fields"]}
    baseline = _make_trace(seed, keys, recipe["population"], {})

    def candidates():
        for index, arm in enumerate(recipe["candidates"], 1):
            yield f"candidate-{index:04d}", arm, _make_trace(seed, keys, recipe["population"], arm["retain"])

    return raw_contract, baseline, candidates()


def _digest(obj):
    return hashlib.sha256(canonical_json(obj).encode("utf-8")).hexdigest()


def generate(recipe: dict, directory: Path) -> None:
    """Publish a complete replay directory by a same-filesystem rename."""
    if directory.exists() or directory.is_symlink():
        raise InputError("rehearsal output directory must be new")
    contract, baseline, candidates = _fixtures(recipe)
    with tempfile.TemporaryDirectory(dir=directory.parent, prefix=".rehearsal-") as temp:
        staging = Path(temp) / "fixtures"
        staging.mkdir()

        def save(name, obj):
            (staging / name).write_bytes(canonical_json(obj).encode("utf-8"))

        save("recipe.json", recipe)
        save("contract.json", contract)
        save("baseline.json", baseline)
        for identifier, _, trace in candidates:
            save(identifier + ".json", trace)
        if os.name == "nt":
            # Windows rename already refuses every existing destination.
            os.rename(staging, directory)
            return
        # POSIX rename can replace an empty directory. Reserve the name
        # exclusively before swapping a complete tree into that empty claim.
        directory.mkdir(mode=0o700)
        claim = directory.stat(follow_symlinks=False)
        try:
            os.rename(staging, directory)
        except OSError:
            try:
                if os.path.samestat(claim, directory.stat(follow_symlinks=False)):
                    directory.rmdir()
            except OSError:
                # Another writer may have occupied or removed the claim.
                pass
            raise


def review(recipe: dict) -> dict:
    raw_contract, baseline, candidates = _fixtures(recipe)
    contract = parse_contract(raw_contract)
    ratio = recipe["minimum_ratio"]
    baseline_status = coverage_gate(contract, baseline, ratio)["status"]
    rows = []
    for identifier, arm, trace in candidates:
        gate = coverage_gate(contract, trace, ratio)
        rows.append({
            "id": identifier,
            "fixture_sha256": _digest(trace),
            "expected": arm["expect"],
            "observed": gate["status"],
            "matched": arm["expect"] == gate["status"],
            "finding_codes": sorted({v["code"] for v in gate["violations"]}),
            "fields": gate["coverage_gate"]["fields"],
        })
    passing = sum(row["observed"] == "pass" for row in rows)
    matched = sum(row["matched"] for row in rows)
    status = "pass" if matched == len(rows) and passing >= recipe["minimum_passing"] else "regression"
    if baseline_status != "pass" or any(row["observed"] == "unresolved" for row in rows):
        status = "unresolved"
    packet = {
        "version": "tracecanary.rehearsal-review/v1",
        "package_version": __version__,
        "recipe_version": RECIPE_VERSION,
        "recipe_sha256": _digest(recipe),
        "contract_sha256": _digest(raw_contract),
        "baseline_sha256": _digest(baseline),
        "baseline_status": baseline_status,
        "minimum_ratio": ratio,
        "minimum_passing": recipe["minimum_passing"],
        "passing_candidates": passing,
        "matched_expectations": matched,
        "status": status,
        "candidates": rows,
    }
    ensure_object_values_absent(packet, tuple(c.value for c in contract.canaries))
    return packet


def repair(recipe: dict, candidate: str) -> tuple[dict, dict]:
    """Find the fewest added field occurrences that make one candidate pass."""
    index = next((i for i, arm in enumerate(recipe["candidates"]) if arm["name"] == candidate), None)
    if index is None:
        raise InputError("selected candidate does not exist in the recipe")

    previous = review(recipe)
    proposal = deepcopy(recipe)
    arm = proposal["candidates"][index]
    before = previous["candidates"][index]
    threshold = _parse_minimum_ratio(recipe["minimum_ratio"])
    changes = []
    for field in before["fields"]:
        # Each requirement needs at least one presence, including at ratio zero.
        minimum = max(1, math.ceil(threshold * field["entities"]))
        present = field["present"]
        if minimum > present:
            arm["retain"][field["scope"]] = minimum
            changes.append({"scope": field["scope"], "before": present, "after": minimum,
                            "added": minimum - present})
    arm["expect"] = "pass"
    verified = review(proposal)
    after = verified["candidates"][index]
    if after["observed"] != "pass" or verified["status"] == "unresolved":
        raise InputError("the proposed recipe did not produce a verified repair")
    receipt = {
        "version": "tracecanary.rehearsal-repair/v1",
        "candidate": before["id"],
        "changes": changes,
        "minimum_ratio": recipe["minimum_ratio"],
        "population": recipe["population"],
        "previous_expected": before["expected"],
        "previous_observed": before["observed"],
        "proposed_expected": after["expected"],
        "proposed_observed": after["observed"],
        "previous_recipe_sha256": previous["recipe_sha256"],
        "proposed_recipe_sha256": verified["recipe_sha256"],
        "passing_candidates": verified["passing_candidates"],
        "minimum_passing": verified["minimum_passing"],
        "matched_expectations": verified["matched_expectations"],
        "candidate_count": len(verified["candidates"]),
        "study_status": verified["status"],
    }
    return proposal, receipt


def render_review(packet: dict, output_format: str) -> str:
    if output_format == "json":
        text = canonical_json(packet)
    else:
        rows = packet["candidates"]
        lines = [
            "# Synthetic retention rehearsal", "",
            f"Study verdict **{packet['status'].upper()}**. Baseline **{packet['baseline_status']}**.",
            f"{packet['matched_expectations']} of {len(rows)} expectations matched. "
            f"{packet['passing_candidates']} passed the field coverage gate "
            f"(minimum ratio {packet['minimum_ratio']}, minimum passing candidates {packet['minimum_passing']}).",
            "", "| Candidate | Expected | Observed | Retained / population by scope | Findings |",
            "|---|---|---|---|---|",
        ]
        for row in rows:
            counts = ", ".join(f"{f['scope']} {f['present']}/{f['entities']}" for f in row["fields"])
            codes = ", ".join(row["finding_codes"]) or "None"
            lines.append(f"| {row['id']} | {row['expected']} | {row['observed']} | {counts} | {codes} |")
        lines.extend(["", "## Replay fingerprints", "",
                      f"TraceCanary {packet['package_version']}, recipe {packet['recipe_version']}.", ""])
        for kind in ("recipe", "contract", "baseline"):
            lines.append(f"- {kind} `{packet[kind + '_sha256']}`")
        for row in rows:
            lines.append(f"- {row['id']} `{row['fixture_sha256']}`")
        text = "\n".join(lines) + "\n"
    ensure_text_values_absent(text, tuple(c["value"] for c in bundle()["contract.json"]["canaries"]))
    return text
