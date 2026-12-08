"""Verify one downloaded Operator Labs portable build and Python distribution."""

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

LAUNCHERS = {"corridor-lab": "CorridorLab", "tracecanary": "TraceCanary"}
HEX_DIGEST = r"[0-9a-fA-F]{64}"


def read_small(path: Path) -> bytes:
    if not path.is_file():
        raise ValueError(f"Missing regular file: {path.name}")
    with path.open("rb") as stream:
        data = stream.read(65537)
    if len(data) > 65536:
        raise ValueError(f"File exceeds 64 KiB: {path.name}")
    return data


def distribution_sums(path: Path, names: tuple[str, str]) -> dict[str, str]:
    sums = {}
    for line in read_small(path).decode("utf-8-sig").splitlines():
        match = re.fullmatch(f"({HEX_DIGEST})  (.+)", line)
        if not match or match[2] not in names or match[2] in sums:
            raise ValueError("SHA256SUMS must contain each expected distribution filename exactly once.")
        sums[match[2]] = match[1].lower()
    if set(sums) != set(names):
        raise ValueError("SHA256SUMS is missing an expected wheel or source distribution.")
    return sums


def verified_file(path: Path, expected: str) -> dict:
    if not path.is_file():
        raise ValueError(f"Missing regular file: {path.name}")
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
            size += len(chunk)
    if digest.hexdigest() != expected:
        raise ValueError(f"Checksum mismatch: {path.name}")
    return {"name": path.name, "bytes": size, "sha256": expected}


def make_receipt(package: str, version: str, portable: Path, dist: Path) -> dict:
    if not re.fullmatch(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}", version):
        raise ValueError("Version must be a numeric X.Y.Z release.")
    archive = f"{LAUNCHERS[package]}-{version}-windows-x64.zip"
    stem = f"{package.replace('-', '_')}-{version}"
    wheel, sdist = f"{stem}-py3-none-any.whl", f"{stem}.tar.gz"
    archive_sum = read_small(portable / f"{archive}.sha256").decode("utf-8-sig").strip()
    if not re.fullmatch(HEX_DIGEST, archive_sum):
        raise ValueError(f"Expected one SHA-256 digest in {archive}.sha256.")
    sums = distribution_sums(dist / "SHA256SUMS", (wheel, sdist))
    return {
        "format": "operator-labs-artifacts/v1",
        "package": package,
        "version": version,
        "artifacts": [
            verified_file(portable / archive, archive_sum.lower()),
            verified_file(dist / wheel, sums[wheel]),
            verified_file(dist / sdist, sums[sdist]),
        ],
    }


def unique_fields(pairs: list) -> dict:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("Duplicate field in saved receipt.")
    return fields


def compare_receipt(current: dict, previous: dict) -> dict:
    if (not isinstance(previous, dict) or previous.keys() != current.keys()
            or any(previous[key] != current[key] for key in ("format", "package", "version"))):
        raise ValueError("Saved receipt must describe the same package, version and receipt format.")
    names = {artifact["name"] for artifact in current["artifacts"]}
    rows = previous["artifacts"]
    if not isinstance(rows, list) or len(rows) != len(names):
        raise ValueError("Saved receipt must contain all three artifacts.")
    baseline = {}
    for row in rows:
        if (not isinstance(row, dict) or row.keys() != {"name", "bytes", "sha256"}
                or not isinstance(row["name"], str) or row["name"] not in names or row["name"] in baseline
                or type(row["bytes"]) is not int or row["bytes"] < 0
                or not isinstance(row["sha256"], str) or not re.fullmatch(r"[0-9a-f]{64}", row["sha256"])):
            raise ValueError("Saved receipt includes an invalid or duplicate artifact.")
        baseline[row["name"]] = {"bytes": row["bytes"], "sha256": row["sha256"]}

    artifacts = []
    for row in current["artifacts"]:
        old = baseline[row["name"]]
        new = {"bytes": row["bytes"], "sha256": row["sha256"]}
        if old["sha256"] == new["sha256"] and old["bytes"] != new["bytes"]:
            raise ValueError("Saved receipt gives a conflicting length for the same digest.")
        artifacts.append({"name": row["name"], "status": "unchanged" if old == new else "changed",
                          "previous": old, "current": new})
    return {"format": "operator-labs-artifact-comparison/v1", "package": current["package"],
            "version": current["version"], "artifacts": artifacts}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", choices=LAUNCHERS)
    parser.add_argument("version", help="numeric release version, for example 2.9.0")
    parser.add_argument("--portable", type=Path, required=True, help="directory with the Windows ZIP and its .sha256 sidecar")
    parser.add_argument("--dist", type=Path, required=True, help="directory with the wheel, source distribution and SHA256SUMS")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--expect", type=Path, help="also match an independently saved JSON receipt")
    mode.add_argument("--compare", type=Path, action="append", metavar="RECEIPT",
                      help="report changes from one saved receipt for the same package and version")
    args = parser.parse_args()
    if args.compare and len(args.compare) != 1:
        parser.error("--compare takes one saved receipt")
    try:
        receipt = make_receipt(args.package, args.version, args.portable, args.dist)
        if args.expect is not None:
            expected = json.loads(read_small(args.expect), object_pairs_hook=unique_fields)
            # Comparing serialized values also distinguishes JSON booleans from integer sizes.
            if json.dumps(expected, sort_keys=True) != json.dumps(receipt, sort_keys=True):
                raise ValueError("Files differ from the independently saved receipt.")
        elif args.compare is not None:
            previous = json.loads(read_small(args.compare[0]), object_pairs_hook=unique_fields)
            receipt = compare_receipt(receipt, previous)
    except (OSError, ValueError, RecursionError) as exc:
        print(f"Artifact verification failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(receipt, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
