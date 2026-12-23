# TraceCanary

TraceCanary detects privacy regressions in OTLP/HTTP JSON trace exports using synthetic canaries and explicit, version-pinned contracts.

It is a deterministic offline checker for OTLP trace attributes. It searches for exact synthetic canary values and forbidden telemetry keys across resource, instrumentation-scope, span, span-event, and span-link attributes, blocks forbidden JSON path prefixes, and verifies operational fields at resource, instrumentation-scope, span, span-event, and span-link scope.

TraceCanary uses only the Python standard library at runtime. It has no network client, credentials, telemetry, account requirement, or production-data fixture.

![The HTML report of a batch check. The headline says how many files passed, and charts show the files by result and the findings by code.](https://raw.githubusercontent.com/EauDoon/operator-labs/main/packages/tracecanary/.github/assets/html-report.png)

One command checks a directory and writes that page. Each finding comes with its meaning and a next step. The page is a single file with no script and no external reference, and it never contains a matched canary value:

```text
tracecanary batch --contract contract.json --input-dir exports --output report.html
```

![Flow diagram showing a pinned privacy contract applied to baseline and candidate trace exports, producing pass, regression, or unresolved reports.](https://raw.githubusercontent.com/EauDoon/operator-labs/main/packages/tracecanary/.github/assets/project-overview.svg)

## Scope

Supported in this release:

- OTLP/HTTP JSON traces with `resourceSpans`.
- Exact synthetic-canary detection anywhere in a supported payload.
- Forbidden attribute keys, key prefixes, and wildcard JSON-pointer path prefixes.
- Required fields at resource, instrumentation-scope, span, span-event, and span-link scope (contract scopes `resource`, `scope`, `span`, `event`, `link`).
- Baseline-to-candidate comparison: retained-field counts, or each span matched by its identifiers, with optional value checks. It works for two files or two directories.
- Stable JSON, HTML and human-readable reports.
- Bounded directory checks with deterministic JSON, HTML, SARIF, and JUnit output.
- A GitHub Action that checks a directory of exports on each change.

Not supported:

- Protobuf, logs, metrics, collector execution, or redaction.
- Generic secret or PII discovery.
- Real production traces or a privacy-law compliance determination.
- A claim that no sensitive data can leak.

## Quick start

From a checkout, use the source tree directly:

```powershell
$env:PYTHONPATH = "src"
python -m tracecanary validate fixtures/v1/contract.json
python -m tracecanary check --contract fixtures/v1/contract.json --input fixtures/v1/safe-export.json --format json
python -m tracecanary diff --contract fixtures/v1/contract.json --baseline fixtures/v1/safe-export.json --candidate fixtures/v1/missing-operational-fields.json
python -m tracecanary explain TC005
```

The `diff` exits with `1` on purpose: the candidate lost fields that the baseline kept. `explain` prints the meaning of a finding code and what to do next. Without a code it lists every one.

On POSIX shells, replace the first line with `PYTHONPATH=src` before each command or export it for the session. Installing the package also provides the `tracecanary` and `tracecanary-gui` commands.

After local installation, write the synthetic fixtures into a new directory:

```text
tracecanary fixture create --output example
```

It refuses a non-empty output directory. From a fresh checkout, set `PYTHONPATH=src` before using `python -m tracecanary fixture create --output example`. All generated values are fictional.

## GitHub Action

Check the exports that your own test run produces, and keep the report with the run:

```yaml
- uses: actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0 # v7.1.0
  with:
    python-version: "3.13"
- id: tracecanary
  uses: EauDoon/operator-labs/packages/tracecanary@<COMMIT_SHA>
  with:
    contract: telemetry/contract.json
    input-dir: build/trace-exports
- if: always()
  uses: actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9 # v7.0.2
  with:
    name: tracecanary-report
    path: tracecanary-report
```

Replace `<COMMIT_SHA>` with a full commit SHA of this repository. The step fails on a regression and on an unresolved result.

| Input | Meaning |
| --- | --- |
| `contract` | Path of the contract. Required. |
| `input-dir` | Directory of sanitized exports. Required. |
| `baseline` | Optional export that passes the contract. Each file is also compared with it. |
| `recursive` | `true` includes subdirectories. The default is `false`. Any other value stops the step. |
| `report-dir` | Directory for the reports, outside `input-dir`. The default is `tracecanary-report`. |

The outputs are `status` (`pass`, `regression` or `unresolved`), `html` and `sarif` (the report paths). The job summary shows the result of each file. The reports include file names, so do not put private data in them.

## Desktop app

```text
python -m pip install .
tracecanary-gui
```

If the launcher is not on `PATH`, use `python -m tracecanary.gui`. In a checkout, expose `src` first (`PYTHONPATH=src python -m tracecanary.gui`, or `$env:PYTHONPATH = "src"` in PowerShell). On Windows you can also double-click [TraceCanary.pyw](TraceCanary.pyw).

![The desktop app after a batch check. The tab has the batch options, and the result below shows the status, a headline and two charts.](https://raw.githubusercontent.com/EauDoon/operator-labs/main/packages/tracecanary/.github/assets/desktop-batch.png)

Each tab answers one question. `Ctrl+1` to `Ctrl+7` switch tabs.

| Tab | Question | What it does |
| --- | --- | --- |
| **1. Files** | What do I check? | Select the contract, input, control, baseline, candidate and batch directory. Run the demo, create starter files, or open and save a project. |
| **2. Contract** | Is the contract usable? | Validate, inspect or review the contract, or edit its JSON. |
| **3. Control** | Were the canaries exercised? | Check that the unsanitized control contains every declared canary. The result reads `CONTROL PASS`. It is never a privacy pass. |
| **4. Leaks** | Did the sanitized export leak? | Check one export, or compare a candidate with a baseline. |
| **5. Retention** | Did the required telemetry survive? | Coverage, retention matrix, coverage comparison, and gates for ratio, population and dropped telemetry. |
| **6. Batch** | Does every file pass? | Check a directory, with an optional baseline and population gate, or add up its coverage. |
| **7. Campaign** | Does everything pass together? | Run every selected check in one pass, save the summary or evidence, and compare two summaries. |

The result stays below the tabs. **Summary** shows the headline, the charts and a next step for each finding. **Text** shows the report as text or JSON, with a search box. When you select another file, the last result is cleared, so a result always belongs to the files on screen. **Save as Web Page...** writes the HTML report and opens it in your browser.

The app writes a file only after you choose where. It refuses a destination that would replace a tracked input (symlinks and hard links included) or that is inside a scanned batch directory. It calls the TraceCanary library directly and never starts a subprocess.

**Run Built-in Demo** checks a safe synthetic export in memory, so it needs no files. **Create Synthetic Starter Files...** writes the fictional bundle into an empty directory you choose and fills in the selectors. Each file shows one result:

| Starter file | Result |
| --- | --- |
| `safe-export.json` | Passes |
| `leaked-*.json` | Each has a leak |
| `missing-operational-fields.json` | Lost retained event fields |
| `sparse-retention.json` | Fails a coverage gate, for example at `--minimum-ratio 0.95` |
| `invalid-export.json` | Unresolved |
| `positive-control.json` | Exercises every canary for `control-check` |

`tracecanary-gui --smoke-test` checks the installation without opening a window.

## Author and replay a synthetic retention study

Use a rehearsal to check whether a declared monitoring threshold distinguishes a healthy export from a deliberate retention regression. The entire input is an editable recipe. Start with the two-arm example and generate its fixtures in a fresh directory.

```text
tracecanary rehearsal template --output case.json
tracecanary rehearsal generate case.json --directory replay
tracecanary rehearsal review case.json --format markdown --output review.md
tracecanary coverage-gate --contract replay/contract.json --input replay/candidate-0002.json --minimum-ratio 0.75 --format json
```

The template declares four fictional entities in each of the resource, span and event scopes. Each candidate specifies a local name, an expected verdict and the number of entities that retain their required field in each scope. For example, `"retain": {"event": 2}` keeps the event field in the first two of the four events. Omitted scopes keep every field. Edit the recipe to vary those counts, the exact decimal minimum ratio or the minimum number of passing candidates. Recipes accept 1–32 entities per scope and 1–16 distinct candidates. The fixed fixture and contract come from the package. The recipe accepts no trace inputs, collector addresses or arbitrary transformations.

The example expects the control to pass and the second candidate to fail with 2/4 event coverage. The independent coverage gate on candidate 2 exits 1. The rehearsal exits 0 because both expectations match and one passing candidate meets the floor. A mismatch or a missed floor exits 1. Invalid input or an unresolved result exits 2. Coverage uses the existing checker, including required-field presence even at a ratio of zero.

Review recomputes the fixtures from the recipe. JSON and Markdown packets use candidate ordinals in recipe order, record expected and observed outcomes, field denominators, finding codes and SHA-256 digests, and omit local names, paths, trace values and canaries. Generation writes its canonical recipe, pinned contract, baseline and numbered synthetic OTLP files together. A copied canonical recipe can regenerate the same bytes with the same generator version. Match the fingerprints in the packet against the generated files when handing a case to another reviewer. An existing fixture directory is refused. If the process is terminated during publication and leaves an empty reservation, replay the saved recipe to a fresh directory. Keep `contract.json` with the replay inputs since it contains the synthetic canary configuration.

### Repair one candidate

```text
tracecanary rehearsal repair case.json --candidate partial-events --output repaired.json
tracecanary rehearsal review repaired.json --format markdown
```

Repair writes a fresh recipe after replaying it through the existing coverage gate. At a threshold of 0.75 and a population of four, the example adds one required event field, moving from two retained events to three. For each scope it rounds the exact required count up and keeps at least one occurrence even when the ratio is zero. Counts already above the threshold stay as authored. The selected candidate now expects a pass. Other candidates, the original recipe and the study floor are preserved.

The JSON receipt lists the per-scope changes, original and proposed recipe fingerprints, verified candidate result and overall study verdict. Exit 0 means the proposed study passed. Exit 1 means the verified proposal was written and other study requirements still fail. Exit 2 means no proposal was written. Existing output paths are refused.

### Compare two recipe revisions

```text
tracecanary rehearsal compare case.json repaired.json --format markdown
tracecanary rehearsal compare case.json repaired.json --fail-on-loss --output comparison.json
```

Comparison replays each design against the same built-in fictional model. It matches local candidate names exactly across reordering. Reports show one-based ordinals in each recipe, expected and observed verdicts, retained counts and denominators for each scope, and exact after-minus-before rate differences. A rename appears as a removal and an addition. Local names, paths and named recipe fingerprints are omitted from the comparison. Ordinals can be mapped back to a candidate by anyone with the corresponding recipe.

Rates compare each synthetic population on its own denominator. Changing a threshold can change the observed verdict even when the rate is identical. Both thresholds, population sizes, passing floors and study verdicts are shown. The coverage preservation gate flags any decrease in a matched field's rate or the removal of an earlier candidate. Changing only an expectation, the passing floor or the coverage threshold can change a study verdict while the preservation gate still passes. An added candidate is evaluated and reported, and has no historical rate to preserve.

By default a completed comparison exits 0. Add `--fail-on-loss` to exit 1 on a preservation regression. No shared candidate identity or an unresolved replay yields an unresolved report and exits 2 with either setting. Invalid inputs exit 2. Reports can be saved atomically to a path separate from both recipes.

### Verify and recover a delivered fixture directory

Keep the original recipe separately when handing off a generated directory. After copying or moving that directory, run the verifier against its actual files.

```text
tracecanary rehearsal verify case.json received-fixtures --output delivery.json
```

Verification inventories the directory, checks the delivered recipe, contract, baseline and every numbered candidate against the exact SHA-256 of its expected bytes, then runs the coverage gate on the delivered baseline and candidates using the built-in contract and the independent recipe's threshold. A changed delivered contract cannot weaken this check. The JSON receipt gives each role’s byte-match result, expected synthetic gate outcome and on-disk gate outcome. If altered bytes match a different expected role the receipt lists the possible roles, which can reveal a file swap. Identical synthetic files can legitimately match more than one role. Unexpected names and payload data stay out of the receipt.

Exit 0 means the delivery faithfully reproduces the independent recipe, even when the case deliberately exercises a failing gate. The receipt records the reference study verdict separately. Missing or extra files, changed valid bytes, and different gate outcomes return 1. An invalid recipe, unreadable evidence, nonregular or linked artifacts, an inconclusive gate, or a handoff changing during inspection returns 2. Verification examines up to 64 directory entries, accepts each expected file up to 64 KiB and never traverses subdirectories. Save the receipt outside the handoff. The original reference must be an independent, singly linked regular file outside the handoff. Anyone who controls both the original and the delivery can supply a different study.

To recover after a failed verification, preserve the received directory and generate a new copy from the retained recipe. Inspect the new copy before handing it on.

```text
tracecanary rehearsal generate case.json --directory recovered-fixtures
tracecanary rehearsal verify case.json recovered-fixtures --output recovery.json
```

## Saved local projects

`tracecanary project create --directory investigation --project-id fictional-campaign --contract contract.json [--input export.json] [--baseline before.json] [--candidate after.json] [--batch-dir exports --batch-recursive --batch-include-paths --batch-minimum-ratio 0.95] [--minimum-ratio 0.95] [--population-scope span --population-minimum 1]` saves a self-contained, portable project: the validated `tracecanary.project/v1` manifest plus explicitly copied synthetic inputs. Relative paths resolve against the project directory, and each input (including the batch directory) records a SHA-256 fingerprint, so `project validate` and `project open` explain missing or modified inputs instead of accepting them silently. Saved settings are separate from result evidence; the desktop **Open Project...** applies them to the selectors only, and reports still require an explicit save. It fills each threshold entry with the saved value and leaves it blank when the project saved none, so **Run Campaign** gates exactly what `campaign run PROJECT` gates, including the saved batch per-file threshold while the batch selector still names the project's batch directory.

A population gate needs both `--population-scope` and `--population-minimum`; half a gate is refused with exit 2 by `project create`, `batch`, `coverage-batch` and `campaign run` (after command-line overrides merge with the saved gate, so overriding one half of a saved gate still works). Every input a manifest names must resolve inside the project directory when the project loads, just as `project create` requires: a junction or symlinked directory that leads out of the project, or (on Windows) a drive-relative reference such as `C:outside/contract.json`, is reported as a problem. A `project create` or desktop **Save Project As...** that fails part-way removes the copies it made, so a corrected retry starts from the directory as it was.

`tracecanary project refresh PROJECT --input LABEL [--input LABEL ...]` explicitly accepts a deliberate edit (a new canary in the contract, a regenerated batch folder) that `project validate` would otherwise report as changed since the project was saved. Labels are `contract`, `input`, `baseline`, `candidate` and `batch`. Each named input must still be present, resolve inside the project, and pass its check: the contract must load; an input or candidate must be a bounded, structurally valid OTLP export (candidates may leak by design, so their findings do not block); a baseline must satisfy the contract, as `promote-baseline` requires; a batch folder must enumerate within its bounds with the saved recursive setting (its exports may fail by design). The new fingerprints are written only when every named input passes and the project then loads with no problems; otherwise the command exits 2, lists every blocking problem (including unnamed inputs that are still modified or missing) and leaves the manifest byte-identical. A refreshed contract that the saved baseline no longer satisfies is reported as a warning. Output names only the label, the path and `refreshed` or `unchanged`, never a digest of a canary-bearing file. Refresh validates content, which `project create` does not; it never rewrites an input and never touches an input you did not name.

## Regression campaigns

`tracecanary campaign run PROJECT [--control control.json] [--format json|human|html] [--output FILE] [--save-summary summary.json] [--save-evidence evidence.json]` runs one bounded campaign from a saved project: contract validity, canary exercise in the unsanitized positive control (a control pass confirms exercise, never a privacy pass), baseline validity (a failing baseline is never used), per-candidate privacy and retention findings, the batch directory through the bounded batch engine, and the configured coverage and population gates. A population gate applies to every named candidate, whose `TC013` findings appear in the population-gate phase while privacy findings stay with the candidate, and to every batch file in the batch phase. Every phase keeps its own status; the campaign status applies unresolved precedence. Value-free, deterministic summaries are saved only through the explicit `--save-summary` action (outside the project directory), and `tracecanary campaign compare baseline.json candidate.json` compares two saved summaries after strict compatibility checks (same contract version, identical required retained fields by scope and key, the same comparison mode, and identical coverage thresholds and population definitions; incompatible pairs are reported as unsupported rather than compared loosely), aggregating findings by value-free code as persistent, resolved, or new. This implies no entity identity and no cause. `tracecanary project promote-baseline PROJECT --candidate candidate.json` promotes a candidate to the project baseline only after the candidate satisfies the contract. The desktop **Campaign** tab runs the same campaign over the current selectors, including **Include subdirectories** and **Show file names in the report** for the batch directory, saves summaries, and compares saved summaries. A population minimum that is not a whole number shows guidance instead of being ignored.

`campaign run PROJECT` evaluates both the saved `input` and the saved `candidate`, when present.
`campaign run --candidate extra.json` adds a candidate; it does not replace or
skip either saved selection. A project containing only a baseline and candidate
therefore checks that candidate against the baseline without requiring the path
again on the command line. Its findings appear in the campaign and saved summary:
safe candidates return 0, privacy or retention regressions return 1, and malformed
candidates or failing baselines keep the campaign unresolved (2). Summary comparison returns 0 when the comparison itself succeeds; add
`--fail-on-regression` to gate on the privacy outcome (see below).

`campaign run` prints the campaign as JSON by default; `--format human` prints
the same value-free view the desktop shows, and `--output FILE` writes the
report atomically instead of printing it, leaving stdout for the save
confirmations. `--save-evidence FILE` saves the value-free
`tracecanary.evidence/v1` document (the summary, the tool version and the
standing meaning, never canary values, contracts or traces), the same document
the desktop **Save Evidence As...** writes. Before the campaign runs,
`--output`, `--save-summary` and `--save-evidence` must name different files,
outside the project directory and the batch directory, none of them a campaign
input; a refused destination exits 2 with nothing printed or written. Every
requested text is checked against the canary values before the first byte goes
out, and a hit withholds all of them (exit 2, no output).

`tracecanary campaign compare baseline.json candidate.json --fail-on-regression`
turns the comparison into a CI gate. The output gains a `gate` verdict (`Gate:
PASS`, `REGRESSION` or `UNRESOLVED` in the human view) with value-free reasons
that each name a phase and a status or finding code: the campaign or a phase
status got worse (pass, then regression, then unresolved), a phase that ran in
the baseline is absent or skipped in the candidate, a finding code is new in a
phase, or a persistent code's count increased (`candidates: TC001 1 -> 3`). A
phase that was absent or skipped in the baseline is judged by its own status
and findings. The exit status is 0 for pass, 1 for regression, and 2 when the
candidate campaign is unresolved, even when the baseline was unresolved too;
incompatible or malformed summaries stay unresolved (2). Without the flag the
output and exit status are unchanged.

Campaigns inherit the project's saved `coverage.minimum_ratio` for every named
candidate (saved input, saved candidate, and any additional candidate). For
example, a project created with `--minimum-ratio 0.95` applies that gate when
running `campaign run PROJECT`; the threshold need not be repeated. An explicit
`campaign run PROJECT --minimum-ratio VALUE` overrides it for that run, including
`0`, without changing the saved project. Reports and saved summaries record the
effective threshold, and summary comparison rejects different thresholds. They
also record the batch per-file threshold as `coverage.batch_minimum_ratio`
(null without a batch phase), and comparison rejects summaries whose batch
thresholds differ. Summaries saved before 0.4.0 did not record it: they still
compare with a summary whose campaign had no batch threshold, and are
unsupported against one that had a threshold.
With neither a saved nor an explicit threshold, the existing baseline-diff or
standalone-check behavior remains. The saved `batch.minimum_ratio` remains
independent of the saved named-candidate threshold; an explicit campaign
`--minimum-ratio` overrides both phases.

## Contract development and diagnosis

`tracecanary contract template --output new-contract.json` writes a minimal valid synthetic contract (never overwritten; replace the placeholder canary value before use). `tracecanary contract review draft.json` reads the draft with the contract loader's limits (1 MB, nesting depth 50), on the CLI and in the desktop alike, and adds conservative, value-free diagnostics on top of the strict runtime validator: direct retention conflicts with actionable rule locations, malformed wildcard path prefixes that can never match, forbidden paths that stop before a scalar value, forbidden exact keys shadowed by broader prefix rules, and canary values that occur in TraceCanary's own report wording (a `conflict` at `canaries[N]`: every report containing that wording would be withheld with exit 2 and no output). That wording covers every report mode, every finding code, web pages, and the text of real reports with findings from every checker, batch format, campaign view, summary, comparison and evidence document, plus identifiers numbered per draft such as `required-0001` and `item-0001`. If the review's own text contains such a value, the review itself is withheld the same way. Every diagnostic names a safe structural location, explains the issue, and suggests a correction without weakening the contract; canary values never appear, and passing review is not a privacy guarantee. The desktop **Contract** tab has **Review Contract** and **Edit Contract JSON...**. The editor has a minimal template and strict validation. Its **Save Contract As...** action says that it writes canary configuration, unlike the value-free report exports.

## Commands and exit status

After installation, use:

```text
tracecanary validate contract.json
tracecanary check --contract contract.json --input export.json
tracecanary diff --contract contract.json --baseline safe.json --candidate changed.json
tracecanary diff-dir --contract contract.json --baseline-dir before --candidate-dir after
tracecanary batch --contract contract.json --input-dir exports --format sarif
tracecanary explain TC001
tracecanary fixture create --output example/
tracecanary-gui
```

From a fresh checkout, set `PYTHONPATH=src` and replace `tracecanary` with `python -m tracecanary`; use `python -m tracecanary.gui` for the GUI. `0` means the contract is satisfied. `1` means a privacy or retention regression was detected. `2` means invalid input, an unsupported version, or an unresolved comparison. Invalid OTLP structure, including duplicate attribute keys and duplicate span IDs, is reported with a JSON pointer to the failing resource, span, event, link, or attribute; pointers never include span names or attribute keys.

Exit status `2` with no output at all, on both stdout and stderr, means a report was withheld: a protected canary value occurs in the report's own text, so printing the report, or any explanation of the refusal, could disclose the value. The same applies to every command, including `contract review` and `campaign run`, and the desktop shows an empty result. Use unique synthetic canary values, such as `TCANARY_` followed by random hex digits, that cannot occur in ordinary report wording; `contract review` flags a canary that collides with TraceCanary's fixed report wording before any run.

`validate`, `check`, and `diff` accept `--format human` (default), `json` or `html`. `batch` accepts `--format json` (default), `html`, `human`, `sarif`, or `junit`. Without `--format`, an `--output` name that ends in `.html` selects HTML. SARIF output describes each rule, so a viewer can show its meaning and next step. In `batch`, `--recursive` includes `*.json` files in subdirectories; `--include-paths` adds directory-relative POSIX paths to every output format. Batch input is bounded by `limits.max_batch_files` (default 256). Batch `human` output is a per-item status rollup and does not repeat finding labels. `diff-dir` accepts the same formats and options. A file is part of a batch directory when its name ends in `.json`, compared without case, on every platform; the same rule is used to fingerprint a saved project's batch directory, so a project and a batch over the same folder never disagree about which files belong to it. A saved batch with `--batch-recursive` fingerprints and copies JSON files in subdirectories, matching `batch --recursive`.

A single-trace JSON report contains `contract_version`, `mode`, `status`, `summary`, and `violations`. Each finding has `code`, `message`, and `path`, plus `label`/`category` or `key`/`scope` when they apply. Reports never include the matched canary value.

## Contract overview

The JSON contract is strict. Unknown fields, duplicate keys, unsupported versions, empty canary sets, and malformed limits are rejected. The supported identifiers are `tracecanary/v1` and `opentelemetry/semconv/1.43.0`.

```json
{
  "contract_version": "tracecanary/v1",
  "semantic_conventions_version": "opentelemetry/semconv/1.43.0",
  "canaries": [{"label": "test-prompt", "category": "prompt", "value": "TCANARY_EXAMPLE_123"}],
  "forbidden_attribute_keys": ["gen_ai.prompt"],
  "forbidden_attribute_key_prefixes": ["enduser."],
  "forbidden_path_prefixes": ["/resourceSpans/*/scopeSpans/*/spans/*/attributes/*/value/bytesValue"],
  "required_retained_fields": [{"scope": "resource", "key": "service.name"}]
}
```

`*` matches one JSON-pointer path segment. A path prefix is checked only when it reaches a scalar value. Exact canaries are checked against every string scalar in the validated trace payload.

See [the contract schema](schemas/contract.schema.json), [method](docs/METHOD.md), [threat model](docs/THREAT_MODEL.md), [limitations](docs/LIMITATIONS.md), and [specification](docs/SPECIFICATIONS.md).

## Repository map

- `src/tracecanary/` contains the CLI, contract checker, reports, charts, fixture bundle, and GUI controller/window modules.
- `TraceCanary.pyw` is the Windows double-click checkout launcher.
- `fixtures/v1/` contains synthetic contracts, trace inputs, and expected reports.
- `tests/` contains standard-library unit and controller tests.
- `action.yml` and `action.sh` are the GitHub Action.
- `schemas/` and `docs/` contain the contract schema and method boundaries.

## Development checks

After local installation, or after setting `PYTHONPATH=src` in a checkout, run:

```text
python -m unittest discover -s tests -v
python -m compileall -q src
python -m tracecanary.gui --smoke-test
```

The GitHub Actions workflow runs the suite on Windows, Linux, and macOS, installs the local wheel in an isolated environment without runtime dependencies, checks the CLI and saved-project journey, and runs the headless GUI smoke test. The installed journey runs with Python isolated mode outside the checkout, so source imports cannot hide a packaging failure.

## Explicit report files

`validate`, `check`, `diff`, `diff-dir`, and `batch` accept `--output FILE`. Reports are fully rendered and privacy-checked before atomic UTF-8 replacement; stdout stays empty on successful file output. Outputs cannot alias inputs, and batch output must be outside the scanned directory. The parent directory must already exist. Exit codes retain their usual meaning, including regression reports written with exit 1.

## Compare many exports to a baseline

`tracecanary batch --contract contract.json --baseline baseline.json --input-dir candidates --format junit --output regression.xml` checks every candidate against one passing synthetic baseline. Baseline input is validated before candidates; a failing baseline returns unresolved. Each candidate retains privacy and retained-field checks, and malformed candidates do not hide other results. A batch containing any unresolved item returns 2; otherwise any regression returns 1. The same size, nesting, count, redaction, and path-opt-in rules apply.

## Compare two directories

Use `diff-dir` when each export has its own baseline, for example the same test corpus exported by two collector versions:

```text
tracecanary diff-dir --contract contract.json --baseline-dir before --candidate-dir after --include-paths --output report.html
```

Files are paired by name, and by relative path with `--recursive`. Each pair gets the same comparison as `diff`. A file that is in only one directory is `TC007` and makes the result unresolved (2), so an incomplete export cannot pass. The file limit of the contract applies to all names together.

## Match spans, not totals

The default comparison counts each required field over the whole export. The total stays the same when a field moves from one span to another, and the comparison passes. Add `comparison_mode` to the contract to match each baseline span by its `traceId` and `spanId`:

```json
{
  "comparison_mode": "span_identity",
  "required_retained_fields": [
    {"scope": "span", "key": "http.request.method", "preserve_value": true}
  ]
}
```

These are only the two keys that change. A baseline span that is gone is `TC008`, a matched span that lost a required field is `TC005`, and with `preserve_value` a changed value is `TC009`. New spans are permitted. Reports give locations and counts, never an identifier or a value.

Both exports must come from the same synthetic traces, with their identifiers. If a span has no usable identifier, the result is unresolved (`TC903`). The setting belongs to the contract, so `diff`, `diff-dir`, `batch --baseline`, campaigns and the desktop app all follow it. The [identity retention example](examples/identity-retention/README.md) shows a regression that totals miss, and the [specification](docs/SPECIFICATIONS.md#span-matching) has the exact rules.

## Inspect coverage

`tracecanary dropped-telemetry --contract contract.json --input export.json --require-zero`
reports declared dropped attribute, event, and link counters by entity scope.
Without `--require-zero` the counters are descriptive; with it, any positive
counter produces TC014 and exit 1. Existing privacy findings still fail the check.
Absent counters count as zero according to the supported input representation;
they do not establish that a collector retained all telemetry.

`tracecanary population-gate --contract contract.json --input export.json --scope span --minimum 10`
requires at least the explicitly selected entity count while preserving every
normal privacy check. A smaller or empty population returns regression (1, TC013).
Supported scopes are resource, scope, span, event, and link; the integer minimum
must be from 1 to 1,000,000. This catches small samples that presence or ratio
checks alone can pass. It does not prove telemetry completeness or distinct identity.

`tracecanary control-check --contract contract.json --input unsanitized-control.json`
checks that **every** declared canary occurs as an exact scalar in a synthetic
positive control before sanitization. Missing canaries return unresolved (2),
including substrings the existing exact-match checker cannot detect. The value-free
report uses one-based canary ordinals and occurrence counts. PASS (0) means the
control exercised the canaries, **not** that it is privacy-safe. Run ordinary
`check` on the separately sanitized export; no collector is invoked or configured.

`tracecanary coverage-gate --contract contract.json --input export.json
--minimum-ratio 0.95 --format json` adds an explicit per-required-field entity
coverage gate. Decimal thresholds from 0 to 1 (at most six places) use exact
fraction comparisons. Sparse presence yields `TC011` and exit 1; zero populations
or no retention requirements are unresolved (exit 2), even at threshold zero.
Existing privacy findings still apply. The default checker remains unchanged.

`tracecanary inspect-contract contract.json --format json` inventories effective
limits and check counts without exposing canary values or field keys. Required
fields use stable ordinal IDs. Direct conflicts between required retention and
forbidden attribute keys/prefixes produce `TC010` and exit 1. This conservative
inspection does not prove the absence of every possible contract contradiction.

`tracecanary coverage --contract contract.json --input export.json --format json` runs the same privacy check and adds entity counts, attribute counts by scope, and required-field presence counts. Required IDs refer to the one-based order of `required_retained_fields` in the contract, without copying field keys into coverage metadata. Human output explains the counts. The existing checker requires presence somewhere in a scope; coverage reveals sparse presence across entities without changing that contract rule. Empty exports show zero counts, never implied coverage. Coverage is descriptive, not a completeness or compliance claim.

SARIF findings now retain redacted JSON-pointer locations in result properties and percent-encode artifact URI path characters. JUnit failures and errors include stable finding codes and pointers; `--include-paths` populates each test case file attribute. XML-invalid filename controls are replaced. Default artifacts use anonymous item IDs and contain no file paths. All emitted text remains subject to the protected-value check.

The desktop **Coverage** action uses the selected contract and input, preserves pass/regression/unresolved status, and shows the same value-free counts in Human and JSON views. Use **Save Report** for an explicit export. Missing selections give inline guidance; unreadable inputs show unresolved without disclosing input contents.

### Compare population coverage

`tracecanary coverage-diff --contract contract.json --baseline before.json --candidate after.json --format json`
compares exact retained-field fractions and reports both sample denominators. A decrease is TC012 even when raw presence counts stay constant. Invalid baselines or empty required populations are unresolved. This opt-in command compares samples, not matched entity identities or causal effects; existing `diff` semantics remain unchanged.

### Locate sparse retention

Required retained fields also accept `scope` and `link`. These opt-in rules flow
through check, diff, coverage, gates, batches, and retention matrices just like
resource/span/event fields. Each `scopeSpans` group is one scope population, even
when its optional `scope` object is absent; a missing object has no attributes.
Links with no attribute list remain in the link denominator and missing-path list.

`tracecanary retention-matrix --contract contract.json --input export.json --format json`
shows missing entity locations by required-field ordinal and structural JSON pointer. It includes entities with absent attribute arrays, exposes no attribute keys or values, and rejects more than 10,000 entity-requirement checks instead of truncating. Matrix coverage is descriptive; use `coverage-gate` to enforce per-entity coverage.

### Aggregate bounded batch coverage

Add `--minimum-ratio 0.95` to apply `coverage-gate` independently to **every** file.
An aggregate ratio cannot conceal an individual sparse export. Existing exact
threshold validation, privacy findings, and unresolved empty-population behavior
apply per file. Human and JSON summaries name the per-file threshold alongside
aggregate counts. Omitting the option preserves descriptive batch coverage.
`validated_items` counts structurally valid exports, `unresolved_items` counts
all unresolved results, and `excluded_items` counts malformed inputs omitted from
aggregate denominators. A valid empty export can be an unresolved gate result
without being excluded from the coverage input count.

`batch` and `coverage-batch` also accept an explicit per-file population gate
(`--population-scope span --population-minimum 1`): every structurally valid
export is gated independently, gate findings join each file's own findings
without duplication, and unresolved precedence is unchanged. In the desktop
this is the **Apply the population gate** checkbox on the Batch tab, with the scope
and minimum from the Retention tab. A ticked gate needs a whole-number
minimum; without one the batch does not start and the result is `GUI007`.

`tracecanary coverage-batch --contract contract.json --input-dir exports --format json`
uses the same strict file, nesting, symlink and file-count bounds as `batch`. Each valid export includes normal privacy findings plus coverage. The aggregate sums presence counts and entity denominators, rather than averaging percentages. Invalid items are unresolved and explicitly excluded from aggregate denominators; an empty denominator has a null ratio. Counts describe the supplied files and may double-count repeated entities across exports. Paths remain opt-in. Human, JSON and HTML formats are supported; no production telemetry or collection is enabled.

## License

MIT. See [LICENSE](LICENSE).
