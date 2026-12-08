# Release checklist

Implementation, CI, packaging, and publication are separate states. This
checklist does not authorize a tag, release, or package-index upload.

Both packages share one version number (the lockstep policy) and are tagged
separately as `corridor-lab-vX.Y.Z` and `tracecanary-vX.Y.Z`.
`python tools/check_release.py` checks the versions, the pyproject dynamic
version, the package licenses, and the CHANGELOG structure; it runs in the
`Repo checks` workflow on every push and pull request. With
`--tag corridor-lab-vX.Y.Z` it also requires that the tag matches
`__version__` and that CHANGELOG.md has a dated `## [X.Y.Z]` section, and the
portable workflows run that check before building from a tag.
`python tools/check_release.py --notes X.Y.Z` prints that section for
`gh release create --notes-file`.

- [ ] Review the exact candidate diff and CHANGELOG.md's dated section for the release.
- [ ] Owner approves the version increments for both packages.
      Keep package metadata and runtime versions aligned.
- [ ] Both package workflows and `Repo checks` pass on the exact candidate,
      including installed saved-project journeys outside the checkout with
      source imports excluded.
- [ ] Owner approves merging; record the resulting main SHA and its CI results.
- [ ] With separate authorization, build both portable Windows artifacts from
      that SHA. Verify the downloaded bytes with the recipient check below and
      confirm the built executable's timed headless smoke check passes.
- [ ] Record each artifact hash, Windows version, and actual window checks:
      launch without a separate Python install, create synthetic starters, run
      an investigation, save/reopen, export evidence, and close during work.
      A headless test or skipped display test does not satisfy this gate.
- [ ] Obtain explicit approval for tags (`corridor-lab-vX.Y.Z` and
      `tracecanary-vX.Y.Z`, annotated, on the same main commit). Tag
      workflows refuse a tag that disagrees with the package version or the
      CHANGELOG, and retain artifacts for 14 days; they do not create a
      durable GitHub Release.
- [ ] Obtain separate approval before a GitHub Release or package-index upload.
      If approved, verify the published bytes and hashes against the candidate.
- [ ] Record actual version, SHA, checks, artifact hashes, and publication state
      in CHANGELOG.md. Do not mark an unperformed gate complete.

## Verify a downloaded build

Download the portable Windows and Python distribution artifacts for one package
from the chosen workflow run. Unpack the two GitHub Actions download wrappers
into separate directories. Leave the enclosed Windows ZIP, wheel and source
archive intact. From the checkout, run this command with the package and version
you requested. The example uses POSIX shell or Windows Command Prompt.

```text
python tools/verify_release_artifacts.py corridor-lab 2.9.0 --portable received/windows --dist received/python > candidate-receipt.json
```

Use `tracecanary` as the package name for its build. Exit 0 means all three
file digests agree with the sidecars. The JSON records the package, version,
filenames, byte counts and SHA-256 digests. Keep this receipt separately from
the delivery and record the workflow run and commit alongside it. To verify a
later copy, point the same command at the new directories and supply the
earlier receipt:

```text
python tools/verify_release_artifacts.py corridor-lab 2.9.0 --portable copy/windows --dist copy/python --expect candidate-receipt.json
```

A missing file, ambiguous checksum list, changed digest or disagreement with
the earlier receipt exits 1 and reports the problem on stderr. The receipt
checks file identity. Establish build provenance from the workflow run and
record Windows interaction separately.

To identify which files changed between two deliveries of the same package
and version, use the earlier receipt with the second download:

```text
python tools/verify_release_artifacts.py corridor-lab 2.9.0 --portable second/windows --dist second/python --compare candidate-receipt.json
```

The verifier checks the second delivery against its sidecars first. It prints
each filename with its previous and current byte count and SHA-256, and marks
each file `changed` or `unchanged`. Exit 0 means the comparison completed,
including when files changed. Use `--expect` when identical bytes are required.
A partial or incompatible receipt or a failed file check exits 1 with no report.
