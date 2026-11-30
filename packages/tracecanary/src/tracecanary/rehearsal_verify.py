"""Check a delivered fixture directory against a separately retained fictional recipe."""

import hashlib
import os
import stat
from pathlib import Path

from . import __version__
from .canonical import InputError, parse_json_text
from .contract import parse_contract
from .fixture import bundle
from .inspection import coverage_gate
from .output import protect_inputs
from .rehearsal import review, validate_recipe

MAX_ENTRIES = 64
MAX_BYTES = 65_536


def _linked(info):
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def _ordinary(info):
    return stat.S_ISREG(info.st_mode) and not _linked(info) and info.st_nlink == 1


def _signature(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_nlink,
            info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def _inventory(directory):
    before = directory.lstat()
    if not stat.S_ISDIR(before.st_mode) or _linked(before):
        raise InputError("handoff must be an ordinary directory")
    items = {}
    with os.scandir(directory) as scan:
        for entry in scan:
            if len(items) >= MAX_ENTRIES:
                raise InputError("handoff exceeds the directory entry limit")
            items[entry.name] = (directory / entry.name).lstat()
    if _signature(before) != _signature(directory.lstat()):
        raise InputError("handoff changed during verification")
    return before, items


def _read(directory, name, info, limit=MAX_BYTES):
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    path = directory / name
    with os.fdopen(os.open(path, flags), "rb") as stream:
        current = os.fstat(stream.fileno())
        # On Windows, pathname stat and fstat can encode ctime differently.
        # Match file identity across sources; compare snapshots within each.
        if (not _ordinary(current) or not os.path.samestat(current, info)
                or current.st_size != info.st_size or current.st_size > limit
                or current.st_mtime_ns != info.st_mtime_ns):
            raise InputError("artifact cannot be verified")
        if _signature(path.lstat()) != _signature(info):
            raise InputError("artifact changed during verification")
        data = stream.read(limit + 1)
        if (len(data) != current.st_size or _signature(os.fstat(stream.fileno())) != _signature(current)
                or _signature(path.lstat()) != _signature(info)):
            raise InputError("artifact changed during verification")
    return data


def _artifact(directory, name, info, expected, role, expected_gate, trusted_contract, ratio, digest_roles):
    row = {"role": role, "status": "missing", "bytes_match": None,
           "reference_gate": expected_gate, "actual_gate": None}
    if info is None:
        return row
    if not _ordinary(info) or info.st_size > MAX_BYTES:
        return {**row, "status": "unreadable"}
    try:
        data = _read(directory, name, info)
        digest = hashlib.sha256(data).hexdigest()
        row["bytes_match"] = digest == expected
        row["status"] = "verified" if row["bytes_match"] else "changed"
        if not row["bytes_match"] and digest in digest_roles:
            row["matches_reference_roles"] = digest_roles[digest]
        payload = parse_json_text(data.decode("utf-8"), max_bytes=MAX_BYTES, max_depth=64)
        if role == "recipe":
            validate_recipe(payload)
        elif role == "contract":
            parse_contract(payload)
        else:
            observed = coverage_gate(trusted_contract, payload, ratio)["status"]
            row["actual_gate"] = observed
            if observed == "unresolved":
                row["status"] = "unresolved"
            elif observed != expected_gate:
                row["status"] = "changed"
    except (ValueError, OSError):
        # Parsers can report arbitrary field names. Only structural roles leave this command.
        row["status"] = "unresolved"
    return row


def verify(reference: Path, directory: Path, output: Path | None) -> dict:
    # Existing output safeguards reject a destination resolving into the handoff;
    # the parent check also protects an in-directory symlink that resolves out.
    protect_inputs(output, [reference], directory)
    root_info, items = _inventory(directory)
    ref_info = reference.stat()
    if not _ordinary(ref_info) or ref_info.st_size > 16_384:
        raise InputError("reference must be a bounded ordinary recipe file")
    if reference.resolve().is_relative_to(directory.resolve()) or any(os.path.samestat(ref_info, i) for i in items.values()):
        raise InputError("use an independent reference recipe outside the handoff")
    if output is not None:
        if output.parent.resolve().is_relative_to(directory.resolve()):
            raise InputError("report output must be outside the handoff")
        if output.exists():
            out_info = output.stat()
            if any(os.path.samestat(i, out_info) for i in items.values()):
                raise InputError("report output must not replace a handoff entry")

    # Pin the independent recipe to the same file identity used for the
    # alias check, rather than reopening it through a mutable path later.
    trusted_path = reference.resolve(strict=True)
    raw = _read(trusted_path.parent, trusted_path.name, ref_info, limit=16_384)
    recipe = validate_recipe(parse_json_text(raw.decode("utf-8"), max_bytes=16_384, max_depth=8))
    generated = review(recipe)
    contract = parse_contract(bundle()["contract.json"])
    expected = {
        "recipe.json": ("recipe", generated["recipe_sha256"], None),
        "contract.json": ("contract", generated["contract_sha256"], None),
        "baseline.json": ("baseline", generated["baseline_sha256"], generated["baseline_status"]),
    }
    for arm in generated["candidates"]:
        role = arm["id"]
        expected[role + ".json"] = (role, arm["fixture_sha256"], arm["observed"])
    digest_roles = {}
    for role, digest, _ in expected.values():
        digest_roles.setdefault(digest, []).append(role)
    rows = [
        _artifact(directory, name, items.get(name), digest, role, expected_gate, contract,
                  recipe["minimum_ratio"], digest_roles)
        for name, (role, digest, expected_gate) in expected.items()
    ]
    extras = [info for name, info in items.items() if name not in expected]
    unsafe_extras = sum(not _ordinary(info) for info in extras)
    final_root, final_items = _inventory(directory)
    if (_signature(root_info) != _signature(final_root) or items.keys() != final_items.keys()
            or any(_signature(info) != _signature(final_items[name]) for name, info in items.items())):
        raise InputError("handoff changed during verification")
    if _signature(reference.stat()) != _signature(ref_info):
        raise InputError("reference recipe changed during verification")
    status = "pass"
    if extras or any(row["status"] != "verified" for row in rows):
        status = "regression"
    if unsafe_extras or any(row["status"] in ("unreadable", "unresolved") for row in rows):
        status = "unresolved"
    return {"version": "tracecanary.rehearsal-verification/v1", "package_version": __version__,
            "delivery_status": status, "reference_study_status": generated["status"],
            "artifacts": rows, "unexpected_entries": len(extras), "unsafe_unexpected_entries": unsafe_extras}
