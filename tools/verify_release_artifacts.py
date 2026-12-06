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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", choices=LAUNCHERS)
    parser.add_argument("version", help="numeric release version, for example 2.9.0")
    parser.add_argument("--portable", type=Path, required=True, help="directory with the Windows ZIP and its .sha256 sidecar")
    parser.add_argument("--dist", type=Path, required=True, help="directory with the wheel, source distribution and SHA256SUMS")
    parser.add_argument("--expect", type=Path, help="also match an independently saved JSON receipt")
    args = parser.parse_args()
    try:
        receipt = make_receipt(args.package, args.version, args.portable, args.dist)
        if args.expect is not None:
            expected = json.loads(read_small(args.expect), object_pairs_hook=unique_fields)
            # Comparing serialized values also distinguishes JSON booleans from integer sizes.
            if json.dumps(expected, sort_keys=True) != json.dumps(receipt, sort_keys=True):
                raise ValueError("Files differ from the independently saved receipt.")
    except (OSError, ValueError, RecursionError) as exc:
        print(f"Artifact verification failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(receipt, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
