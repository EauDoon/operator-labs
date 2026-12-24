# Changelog

All notable changes to Operator Labs (Corridor Lab and TraceCanary) are
documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

This file consolidates content previously split across `RELEASE-NOTES.md`
(release drafts) and `PROGRESS.md` (development status). Both source files
are now deprecated; see the deprecation note at the top of each.

## [Unreleased]

### Changed

- Both desktop apps have a new dark layout. Results open with a headline and charts, a Text view keeps the exact report, and every control stays reachable in a small window.

- TraceCanary has a separate Control file selector, so a positive control and a sanitized export can stay selected together. Tabs now have short names: Files, Contract, Control, Leaks, Retention, Batch and Campaign.

- TraceCanary SARIF output describes each rule with its meaning and next step.

- The Corridor Lab README is shorter. The weighted policy study guide is now in `packages/corridor-lab/docs/STUDIES.md`.

### Fixed

- Corridor Lab checks the limits of `diff --max-regression`, `target-search` and `robustness-review` on the calculated amount. It used the amount rounded for display, so a cost of 12.40 shown as 12 passed a ceiling of 12.

- A Corridor Lab batch comparison with `--map-path` no longer reports a moved scenario as changed when its saved error differs only by the old path ([#163](https://github.com/EauDoon/operator-labs/issues/163)).

- On macOS with Tk 8.6, both desktop apps show the controls again when you go back to a tab. The tab could stay empty before.

- TraceCanary clears a desktop result when another file is selected, and does not show a background result whose files are no longer selected.

- The `human` output of TraceCanary batches shows file names when `--include-paths` is set. It ignored the option before.

- TraceCanary contract review also flags a canary value that occurs in the wording of web pages or finding explanations.

- The TraceCanary desktop app withholds the result of a check or a batch, and the message of a failed one, when its text holds a declared canary value. The command line already did this for batches.

- A TraceCanary desktop run keeps the contract it started with. Editing the contract file during a long batch no longer affects the result.

- Corridor Lab now stops Save Project As if the reviewed baseline or a file variant changed on disk. Restore the input or compare the updated baseline and retry without losing draft edits.

- Corridor Lab keeps the active variant’s fee changes when saving a copy with replacement routes. Evaluations now use the same routes as a reopened copy while retaining transaction edits.

- Corridor Lab checks each variant before saving a project copy. If a replacement route selection would break a variant, the app names it and leaves the destination untouched.

- Corridor Lab uses the replacement routes immediately after saving a project copy when the scenario has no routes of its own. Clearing that selection no longer carries old routes into the copy.

- Corridor Lab fills Save Current Settings from the visible analysis controls. Switch between analysis types without losing draft values, then name and stage the experiment.

- Corridor Lab warns before copying a scenario or route selection that changed on disk after loading. Restore the original files to retry with your edits intact.

- Corridor Lab asks before discarding unsaved JSON on editor close, application exit or template replacement. A failed save leaves the draft marked as edited.

- Corridor Lab now runs experiments immediately after saving a project whose scenario relies on a separate route file or folder. Previously you had to reopen the project first.

- Switching standalone Corridor Lab variants no longer carries amounts, deadlines or route changes from a previous selection into an unrelated analysis.

- Corridor Lab now labels applied project variants and exported evidence with the scenario used for the calculation. Switching or reapplying variants no longer adds earlier selections to the source label.

- Corridor Lab now uses the saved scenario as the base for variants immediately after **Save Project As**. Unsaved transaction edits stay in the editor and no longer change the result of a variant before reopening.

- Desktop portfolio evidence now cites the scanned scenarios without attributing them to an unrelated open project. Resuming project work still exports its manifest and inputs.

- Keep the original scenario, manifest and project inputs in Corridor Lab evidence when you save a project copy before exporting an existing report. A new analysis uses the copy.

- Keep the selected route file or folder in Corridor Lab comparisons and Pareto results after transaction edits and variant changes. Keep variant fees on saved routes that supply the scenario and identify the routes actually used in exported evidence.

- Clear the Corridor Lab preview when changed inputs invalidate a report. Explain how to view a portfolio batch if CSV is selected.

- Refresh the open Corridor Lab JSON editor after changing scenarios or applying edits and variants. Ask before replacing an edited draft.

- Ask before discarding unsaved Corridor Lab changes when opening a project, file or demo. Saved experiments and variants alone no longer trigger a warning.

- Stop carrying a previous Corridor Lab project into a standalone scenario or demo. A new analysis no longer cites the old project, and saving the demo cannot copy its files.

- Keep the Corridor Lab desktop working from the new project after **Save Project As** so you can compare and save again when the original folder is offline.

- Preserve named variant files when copying a Corridor Lab project from the desktop. Check names and the 32-variant limit across file and derived variants before staging a new one.

- Keep the current Corridor Lab project, edits and report intact when another project fails to open. Clear the old preview and any absent selections on a successful switch.

- Check the route count before saving Corridor Lab resolution quantiles and warn when refreshed inputs push a saved experiment over 512 rows.

- Warn when refreshing a Corridor Lab scenario or route selection puts saved experiments over their row budget.

- Check new Corridor Lab sweeps and grids against the 512-row budget across the current routes before saving a project or changing a draft.

- Corridor Lab refuses oversized experiment axes and grids that would exceed the row budget even with one route, before changing a project or draft.

- Corridor Lab rejects out-of-range deadline probabilities and invalid resolution quantile lists before saving new experiments.

- Corridor Lab checks parameter names and duplicate grid axes before saving new experiments from the CLI or desktop.

- Corridor Lab refuses empty project runs before replacing reports or evidence and runs a repeated experiment selection once in manifest order.
- Corridor Lab runs each selected project variant once and preserves the first requested order when a name is repeated.

### Added

- `tracecanary diff-dir` compares two directories of exports, paired by file name. A file without a counterpart makes the result unresolved (`TC007`).

- A TraceCanary contract can set `comparison_mode` to `span_identity`. Each baseline span is then matched by its identifiers, so a required field that moves to another span no longer passes. `preserve_value` also protects the value of a required field. The new codes are `TC008`, `TC009` and `TC903`. Contracts without these settings keep their results and report shape.

- Both tools can write a report as a web page. Use `--format html`, or give `--output` a name that ends in `.html`. The page is one file with charts, no script and no external reference.

- **Save as Web Page...** in both desktop apps writes the same page and opens it in your browser.

- `tracecanary explain [CODE...]` prints the meaning of a finding code and the next step.

- A TraceCanary GitHub Action checks a directory of exports, writes HTML and SARIF reports, and fails on a regression or an unresolved result.

- Corridor Lab scenario diffs can now show matched route eligibility under the original guardrails alongside the declared rules with `--baseline-guardrails`.

- Corridor Lab shows why each transaction grid cell fails and counts passing cells per route.

- Corridor Lab can calculate remaining wait and timely delivery for unresolved transfers, and find the first time expected recovery cash reaches a target.

- Corridor Lab scenario diffs can pair renamed routes and check adverse metric changes against explicit limits.

- Corridor Lab target search can use each route’s original transaction as a constraint threshold and check whether multiple routes share any feasible tested value.

- Corridor Lab can compare a portfolio against a prior batch by path and retry just the scenarios that were unresolved.

- Use `corridorlab project replace-experiment` to revise saved experiments by name in one batch while preserving their order.

- Corridor Lab correctly materializes a selected variant named `scenario` and distinguishes both cases when a variant shares a base label in a comparison or robustness review.

- Corridor Lab can gate a robustness review on named routes meeting every constraint in every supplied scenario. Exported reports identify required routes, their decisions, and the first supplied scenario missing each partially covered route.

- Release recipients can compare two deliveries of the same package and version and see the previous and current size and SHA-256 for each file.
- Corridor Lab can apply ticket-specific inspection holds and releases to a verified receiving handoff, recompute usable service, and resume from an earlier inspection report.
- Compare two proposed future ticket-clearance schedules from a verified inspection cutoff under shared stage limits and protected holds.

## [2.9.0] - 2026-12-01

### Added

- Corridor Lab reconciles individually identified receiving records with their
  accepted procurement orders. Reports cover an explicit cutoff, compare
  promised and recorded service, and show partial or overdue order lines.
  An earlier report can be replayed before extending the receiving history.
- TraceCanary follows the repository's shared 2.9.0 package version.

## [2.8.0] - 2026-12-01

### Added

- Corridor Lab can move intact procurement order batches inside operator-defined
  date windows. It finds the fewest moves that clear every stage and exports a
  native schedule for independent procurement replay. Fixed orders, funding
  dates, route lead times and service promises remain binding.
- TraceCanary follows the repository's shared 2.8.0 package version.

## [2.7.0] - 2026-12-01

### Added

- Corridor Lab audits an operator-authored procurement schedule in chronological
  order. Its ledger checks financing and cumulative slot purchase limits at
  order time, reconciles due and outstanding deliveries, and computes service
  from the capacity available in each declared fictional period.
- TraceCanary follows the repository's shared 2.7.0 package version.

## [2.6.0] - 2026-12-01

### Added

- Corridor Lab compares two fixed purchases under one budget. It computes
  the highest attainable worst-case promise coverage and the largest total
  volume of fulfilled commitments, with exact fractions and route assignments
  for each named period.
- TraceCanary follows the repository's shared 2.6.0 package version.

## [2.5.0] - 2026-12-01

### Added

- Corridor Lab chooses one minimum-cost route-capacity purchase that meets
  every named period's service commitments under its own demand and route
  outages. A bounded exact search uses declared whole-slot prices and limits.
  Unattainable periods report the best available service at the purchase bounds.
- TraceCanary follows the repository's shared 2.5.0 package version.

## [2.4.0] - 2026-11-30

### Added

- Corridor Lab verifies an original expansion receipt and stress-tests the same
  per-route additions under a held-out demand mix, minimum service counts and
  whole-route outages. The report compares fulfilled commitments and total
  transactions with and without the previously chosen expansion.
- TraceCanary follows the repository's shared 2.4.0 package version.

## [2.3.0] - 2026-11-30

### Added

- Corridor Lab finds minimum route-capacity additions for per-case service
  commitments under the original study and a declared demand shock. Each
  route has a maximum permitted increase. Results include a lower bound,
  proposed additions and a full-demand allocation that honors the commitments,
  or a witness to infeasibility. Existing inputs can verify a saved result.
- The repository's lockstep policy also advances TraceCanary's package marker
  to 2.3.0. Its 2.2 handoff-verification workflow carries forward.

## [2.2.0] - 2026-11-30

### Added

- Corridor Lab allocates bounded whole-transaction demand across shared route
  capacity and guardrail-eligible lanes. It maximizes transactions served before
  optimizing the declared objective. An independent demand shock reuses the same
  capacities and reports the change in service, shortfall and objective.
- TraceCanary verifies a physically delivered synthetic fixture directory against
  a separately retained recipe and the packaged reference contract. It compares
  actual bytes and recomputes coverage gates from the received traces.

### Fixed

- Corridor Lab report path validation returns exit 2 for cyclic destinations,
  including a missing parent followed by a reference back to the cycle.

## [2.1.0] - 2026-11-30

### Added

- Corridor Lab evaluates a sealed route decision on separately authored test cases.
  It supports explicit case mappings, guardrail reasons, a direction-aware comparison
  against the frozen incumbent, and create-only JSON assessments.
- TraceCanary compares synthetic recipes by candidate identity. JSON and Markdown
  include ordinal matches, additions, removals, counts, denominators, exact
  fraction changes and both rule sets. An opt-in preservation gate detects losses.

### Fixed

- Corridor Lab replays older Python-authored decision packets containing native
  integer model inputs after a JSON round trip and preserves their original digest.
- TraceCanary returns a value-free input error for cyclic report destinations.

## [2.0.0] - 2026-11-30

### Research workflows

- Corridor Lab adds portable weighted studies, probability transfers, case-specific
  policies, weighted comparisons, switch budgets, and replayable decision packets.
- TraceCanary adds synthetic rehearsal recipes, deterministic checker-ready fixtures,
  expectation and portfolio gates, replay-verified minimal repairs for a selected
  candidate, and value-free comparative review packets.
- Existing v1 data and entry points carry forward. Package READMEs cover migration
  and reproducible CLI examples. Both distributions use 2.0.0 in source.

### Added

#### Corridor Lab

- `compare --route-id ID` accepts repeatable route selections from the same
  validated input folder. Rankings and break-even pairs use the chosen subset.

- One-axis transaction sweeps report each candidate's objective guardrail
  result and failed guardrail names in JSON, CSV, and Markdown. Without an
  objective the state is unknown, not a pass; this is not a route ranking.

- **`project refresh` accepts deliberately edited inputs.** After a
  deliberate edit to a project input, every project command refused the
  project as changed since it was saved, and nothing could accept the change
  short of hand-editing SHA-256 values or rebuilding the project.
  `corridorlab project refresh DIR --input LABEL` (`scenario`, `routes`,
  `baseline`, or `variant:NAME` for a file variant; repeatable) validates each
  named input with its own loader, re-checks the merged scenario when saved
  routes stand in for embedded ones, and records the new fingerprints only
  when the project then loads with no problems. Otherwise it exits 2, lists
  every blocking problem (unnamed modified or missing inputs included), and
  leaves the manifest byte-identical. Derived variants that no longer apply
  are named as warnings. Refresh validates content, which `project create`
  does not: it is the stricter, explicit acceptance.
- **`--evidence FILE` on `project run`, `run-variants`, `compare-variants` and
  `show-variant`.** The evidence document embeds the report, names the
  manifest's relative scenario path, the saved routes when they stand in, and
  the manifest path, and adds an optional `inputs.project_inputs` list with
  the label, path, verified SHA-256 and folder flag of every manifest input.
  The desktop **Export Evidence...** adds the same list while a project is
  open. Destinations are checked against every project input, the project
  directory and each other before anything is computed. Standalone evidence
  is unchanged.

#### TraceCanary

- **`campaign run` writes reports and evidence.** New `--format json|human`,
  `--output FILE` and `--save-evidence FILE`. The human view is the shared
  value-free renderer, and the evidence document is the
  `tracecanary.evidence/v1` document the desktop **Save Evidence As...**
  writes (now built by one shared function, so desktop bytes are unchanged).
  `--output`, `--save-summary` and `--save-evidence` must name different files
  outside the project and batch directories, none of them an input, and are
  checked before the campaign runs; every requested text is checked against
  the canary values before anything is printed or written.
- **`campaign compare --fail-on-regression`** adds a gate verdict with
  value-free reasons (a worse campaign or phase status, a phase that stopped
  running, a new finding code, or a higher count for a persistent code) and
  exits 0 pass, 1 regression, 2 unresolved candidate. Without the flag the
  comparison output and exit status are unchanged.
- **`project refresh` accepts deliberately edited inputs.**
  `tracecanary project refresh PROJECT --input LABEL` (`contract`, `input`,
  `baseline`, `candidate` or `batch`) validates each named input (the contract
  must load, inputs and candidates must be structurally valid exports, a
  baseline must satisfy the contract, a batch folder must enumerate within its
  bounds) and records the new fingerprints only when the project then loads
  with no problems. It prints labels, paths and `refreshed` or `unchanged`,
  never a digest of a canary-bearing file, and warns when a refreshed contract
  no longer accepts the saved baseline.

### Fixed

- Corridor Lab decimal strings now use a plain ASCII grammar. A declared
  value such as `"1_000"`, `" 5"` or one written in non-ASCII digits was read
  as a number (`"1_000"` as 1000) in scenario and route files and in CLI
  `--values`. These spellings now fail with `is not a valid decimal` and exit
  2. Signs, a trailing or leading decimal point and exponents still parse.

- Corridor Lab `break-even-check` no longer fails on a valid scenario whose
  break-even volume has more than 18 significant digits. It exited 2 with
  `scenario.transaction.volume_per_period exceeds 18 significant digits`,
  an error about an input the scenario never declared, while `evaluate`
  reported the same crossover.

- TraceCanary `--minimum` and `--population-minimum` reject digit separators,
  surrounding whitespace and non-ASCII digits. `--minimum 0_1` ran as a gate
  of 1; it now exits 2 as a usage error.

- The TraceCanary GUI reads a population minimum as the CLI does: ASCII
  digits only. An entry such as `0_1`, or one written in non-ASCII digits, ran
  as a gate. Population Gate, Run Campaign, Run Batch Check, Run Coverage
  Batch and project save now answer it with the `GUI007` guidance. A
  superscript digit in the entry no longer raises an error. Surrounding space
  is still accepted in an entry.

- A ticked batch population gate in the TraceCanary GUI never runs without
  its minimum. With an empty or invalid minimum the batch used to run with no
  gate and could report a pass; the status line that said so was replaced as
  the run started. The batch now stops with the `GUI007` guidance.

- Project save in the TraceCanary GUI works when an optional selector (input,
  baseline, candidate or batch folder) is blank. A blank entry was read as the
  working directory. For an input, baseline or candidate the save was refused
  with `project input must be a file, not a directory: .`. For a batch folder
  the save copied the JSON files of the working directory into the project,
  or failed when it held none.

- The TraceCanary README listed required fields at resource, span and event
  scope only. The contract and checker also accept `scope` and `link`.

- Corridor Lab project creation now claims each new manifest and copied input
  name atomically. This requires hard-link support on POSIX. A failed save
  retains all published inputs, lists the paths it created, and gives a
  retry path using a fresh directory.

- Corridor Lab robustness reviews now preflight the 512-row report budget, including summary rows, and reject mismatched scenario labels before evaluating any route.

- **Both packages: project inputs that resolve outside the project.**
  `project create` refuses inputs outside the project directory, but loading a
  project followed a junction or symlinked directory inside it, and on Windows
  resolved a drive-relative reference such as `C:outside/scenario.json`
  against the working directory, so such a project validated. These inputs
  are now reported as problems by `project validate`, `open`, `run`,
  `campaign run` and the desktop **Open Project...** (exit 2).
- **Both packages: a failed `project create` blocked its own retry.** A create
  that failed after copying inputs (an invalid project id, an invalid
  threshold, a name collision) left the copies in `inputs/`, and the corrected
  retry then failed with "project input already exists". Settings that need no
  input are now validated before anything is copied. Corridor Lab also
  checks external input names for collisions before publishing copies.
  TraceCanary attempts to remove the paths created by its failed save.
- **Corridor Lab: saved routes were ignored when the scenario embeds none.**
  `project create --routes` copied and fingerprinted a route selection that no
  project command read, so a project laid out like `examples/fictional-corridor`
  validated while `project run` reported every experiment unresolved and
  `compare-variants` exited 2. Project commands and the desktop now use the
  saved routes in that case; scenarios that embed routes behave exactly as
  before, and the scenario file is never rewritten.
- **Corridor Lab: variant commands on an invalid project scenario.**
  `show-variant` crashed with a Python traceback (exit 1) on a scenario that is
  not an object and printed a diff for an incomplete one, and `add-variant`
  saved variants onto either. `show-variant`, `compare-variants` and
  `add-variant` now validate the project scenario first and exit 2 with the
  validator's message.
- **Corridor Lab: `add-variant` saved variants the desktop rejects.** Changes
  such as `transaction.send_amount=-5` or a route the scenario does not have
  used to print `variant saved` and then made `compare-variants` exit 2 for the
  whole project. The derived scenario is now validated before the manifest is
  written, as the desktop does; such variants exit 2 and are not saved.
- **Corridor Lab: `show-variant --output tight.json` wrote Markdown.** An
  `--output` ending in `.json` now gives JSON; an explicit `--format` still
  wins, and Markdown stays the default otherwise.
- **TraceCanary: half a population gate was dropped silently.** `batch` and
  `coverage-batch` with only `--population-minimum` passed where a full gate
  failed, `project create --population-minimum` alone saved no gate, and
  `campaign run` with one half ran without a population-gate phase. A gate now
  needs both a scope and a minimum on every CLI and library surface; half a
  gate exits 2. Saved manifests could never hold half a gate, so no saved
  project changes outcome.
- **TraceCanary: `campaign compare` ignored the batch per-file threshold.**
  Summaries from campaigns with batch thresholds 0 and 1 compared as
  `pass -> pass`, contrary to the README. Campaigns and summaries now record
  `coverage.batch_minimum_ratio` (null without a batch phase), and differing
  values are unsupported (exit 2). A summary saved by 0.3.0 has no such key,
  which counts as null: it still compares with a new summary whose campaign
  had no batch threshold, and is unsupported against one that had a threshold.
- **TraceCanary: contract review missed canary values that clash with report
  wording.** Values such as `TC004`, `coverage-gate`, `retention-matrix` and
  `required-0001` reviewed as pass, yet each withholds real reports. The review
  vocabulary now covers every report mode, every finding code, and real reports
  with findings from every checker and output format, plus identifiers
  numbered per draft. Contracts that passed review before can now report such
  conflicts.
- **TraceCanary desktop: contract review read up to 5 MB.** Every other
  contract loader caps at 1 MB and nesting depth 50; desktop review now uses
  the same limits, and CLI review now accepts the loader's depth 50 instead
  of 32.
- **TraceCanary desktop: Run Campaign after Open Project ignored the saved
  settings.** Opening a project filled a 0.95 ratio and a `span >= 1` gate the
  project never saved, copied the candidate ratio into the batch-ratio entry,
  and never passed a batch ratio to the campaign, so the desktop campaign and
  its summaries differed from `campaign run PROJECT`. The entries now hold the
  saved values (blank when nothing was saved) and the campaign applies the
  saved batch threshold.
- **TraceCanary: `campaign run --save-summary` printed before refusing.** A
  colliding summary path used to leave a printed campaign report and exit 2;
  all destinations are now checked before the campaign runs.

- Both packages reject non-regular JSON inputs before reading them, so named
  pipes cannot indefinitely block local checks. Validation uses the opened
  descriptor, while ordinary files and symlinks to regular files remain supported.
- The Corridor Lab README documented the test suite without the
  `PYTHONPATH=src` setting that CI uses, so the documented command failed on
  a clean checkout. The README now shows the command that CI runs and that
  `CONTRIBUTING.md` documents.
- Corridor Lab desktop: after **Open Project...**, **Save Report...** and
  evidence export protected only the scenario file, so they could overwrite the
  project manifest, baseline, or variant files and leave a project that no
  longer validates. Reports now refuse any destination inside the open project
  directory, as `project run --output` already did.
- Corridor Lab `project add-variant` checked the new name only against derived
  variants, so reusing the name of a file variant saved with
  `project create --variant NAME=PATH` silently replaced that entry in the
  manifest. It now refuses any existing variant name with exit 2 and leaves the
  manifest unchanged.
- TraceCanary desktop: **Run Campaign** checked only the Input selector and
  ignored the Candidate selector, which **Open Project...** fills from a saved
  `--candidate`. A project with a passing baseline and a leaking candidate
  therefore passed in the desktop while `campaign run` reported the
  regression. The desktop campaign now checks both selections, as
  `campaign run` does, and protects the candidate from summary saves.
- TraceCanary `campaign compare` crashed with a Python traceback and exit 1,
  the regression status, when a saved summary had a wrongly typed part (for
  example a phase that is not an object, or a non-list `required_fields`), and
  the desktop **Compare Saved Summaries...** raised the same error. Such
  summaries are now unresolved (exit 2) with a message naming the malformed
  part, never a value.

## [0.3.0] - 2026-10-09

Both packages ship 0.3.0, tagged `corridor-lab-v0.3.0` and
`tracecanary-v0.3.0` on the same `main` commit. This section covers every
change on `main` since 0.2.0 (a3e2b40). The real-window Windows acceptance in
`RELEASE-CHECKLIST.md` is a separate gate from these notes.

### Added

- Installed-wheel saved-project journeys for both packages, including moved
  projects, evidence safety, and modified-input refusal.
- Timed headless smoke checks of both built portable Windows executables.
  Real-window acceptance remains a separate release gate.
- **`--version` on every entry point.** `corridorlab`, `corridorlab-gui`,
  `tracecanary`, and `tracecanary-gui` print their name and version. The
  desktop window titles show the version too, because the Windows GUI
  launchers have no console. Each package's `__version__` is now the single
  source of truth: `pyproject.toml` reads it through
  `[tool.setuptools.dynamic]`, and the installed journeys check the
  distribution metadata and the installed `--version` output against it.
- **Versioned SARIF.** TraceCanary's SARIF `tool.driver` now carries
  `version` and `semanticVersion`, so code-scanning uploads name the release
  that produced them.

#### Corridor Lab

- **Saved local projects.** Portable `corridor-lab.project/v1` manifests
  bundle a scenario, route selection, baseline, named variants, and saved
  experiment configurations with relative paths and SHA-256 input
  fingerprints. Create, validate, open, and rerun from the CLI or the
  desktop; moving a self-contained project directory keeps it valid, and
  missing or modified inputs are reported instead of silently accepted.
  Reports cannot replace project inputs or land inside the project
  directory.
- **Scenario variants.** Derived variants apply controlled changes to
  declared transaction and route fields while preserving every other
  field, with an exact-decimal assumption diff before any result and a
  variant comparison across the declared set (currencies, units,
  guardrail satisfaction; declared cases, never a representative
  distribution, no composite score). `run-variants` reruns a saved
  experiment per variant.
- **Target and constraint analysis.** `target-search` evaluates declared
  candidate values against declared constraints per route (sender-cost
  ceiling, recipient floor, deadline probability, tail hours), reporting
  per-candidate rows, invalid candidates, the smallest tested feasible
  value per route (explicitly not an optimum), and unreachable tested
  sets. `robustness-review` checks constraints across supplied scenarios
  and names each route's first failing scenario.
- **Desktop workbench.** Four-tab workbench with structured
  exact-decimal transaction editing, saved projects, variants, targets,
  robustness, evidence export, and find-in-report. All desktop
  report/evidence exports carry the same input-collision protection as
  the CLI.

#### TraceCanary

- **Saved local projects.** Portable `tracecanary.project/v1` manifests
  hold the contract, synthetic inputs, baseline/candidate references,
  batch configuration, coverage thresholds, and population gates —
  fingerprinted and portable.
- **Regression campaigns.** One bounded pass over existing checkers and
  the batch engine with separate phase meanings (contract, control,
  baseline, candidates, batch, population gate). A failing baseline is
  never used; `project promote-baseline` promotes only validated
  passing candidates. Value-free deterministic summaries save
  explicitly; summary comparison enforces compatibility (same contract
  version) and aggregates findings by value-free code as persistent,
  resolved, or new.
- **Contract authoring and diagnosis.** `contract template` and
  `contract review` (conservative, actionable, value-free diagnostics:
  retention conflicts, malformed wildcard paths, paths stopping before
  a value, shadowed forbidden keys). The desktop gains a transactional
  contract editor whose save action is explicitly labeled as writing
  canary configuration.
- **Evidence exports.** Value-free evidence bundles (campaign summary,
  thresholds, tool version, limitations) that never bundle canary
  values, contracts, or trace inputs.
- **Canary collision diagnostic.** `contract review` reports a `conflict`
  at `canaries[N]` when a canary value occurs in TraceCanary's own fixed
  report wording (for example `PASS`), because every report containing that
  wording would be withheld with exit 2 and no output. The value is never
  echoed. The specification now lists every report mode the code emits,
  the `GUI007` and `GUI008` guidance codes, and how withheld reports behave.

#### Both packages

- CI now runs on Linux, Windows, and macOS for Python 3.11 through 3.14,
  and both packages declare Python 3.13 and 3.14 support. Both suites gave
  identical results on 3.13 and 3.14 before the classifiers were added.
- Dependabot keeps the SHA-pinned workflow actions current with one
  weekly grouped update. The portable Windows builds run on pull requests
  that change their workflow, launcher, or packaging, and never cancel a
  build already in progress.
- **Release gate.** `tools/check_release.py` enforces the lockstep version
  policy, the dynamic pyproject version, package `LICENSE` files equal to the
  root, and this file's structure (one Unreleased section, dated version
  sections in descending order, link references, no repeated subsections).
  It runs with its own unit tests in `Repo checks`. With `--tag` it gates both
  portable Windows workflows, which now trigger on `corridor-lab-v*` and
  `tracecanary-v*`, name their archives with the version, and also retain
  the wheel and sdist with a `SHA256SUMS` file. `--notes X.Y.Z` prints a
  section for release notes. This file now records 0.2.0, 0.1.1, and 0.1.0,
  which were set on `main` but never tagged, and both `docs/RELEASE.md`
  files describe the release process instead of one version.
- Measured bounded workloads are recorded in PROGRESS.md; results sit
  well inside all declared bounds.

### Changed

- **TraceCanary campaign population gates count each finding once and
  cover every input.** The population-gate phase copied every privacy
  finding that `population_gate` re-detects, so a gated campaign reported
  each canary leak and forbidden key twice in its totals and saved summary.
  It also gated only the first named candidate, never gated the batch, and
  showed a privacy regression as a population failure. The phase now holds
  one item per named candidate and only `TC013` findings, privacy findings
  stay in the candidates phase, and batch files are gated in the batch
  phase. `campaign_version` and `summary_version` are unchanged because the
  new fields are additive. Summaries saved before this release with a
  population gate carry the doubled counts, so comparing one with a newer
  summary reports those duplicates as resolved findings; rerun the older
  campaign before comparing. The desktop campaign now honours the
  **Recursive** and **Include paths** batch selectors, as `campaign run` and
  saved projects already did, and a population minimum that is not a whole
  number shows `GUI007` guidance instead of being dropped.
- **License metadata aligned to the repository's MIT license.** The root
  `LICENSE` is MIT, but both packages shipped an Apache-2.0 `LICENSE` and
  declared `License: Apache-2.0` in wheel metadata. Both package `LICENSE`
  files now carry the root MIT text, and each `pyproject.toml` declares the
  SPDX expression `license = "MIT"` with `license-files = ["LICENSE"]`. This
  replaces the TOML-table license and the license classifier, which setuptools
  deprecates and stops building after 2027-02-18. Wheels now carry
  `Metadata-Version: 2.4` and `License-Expression: MIT`.
- A new `Repo checks` workflow runs on every push and pull request, with no
  path filter, and lints the whole repository with pinned `ruff==0.16.10`
  (pyflakes and syntax errors, configured in the root `ruff.toml`). The
  dead imports and unused locals it found are gone; calls kept only for
  their validation keep the call and drop the name. `CONTRIBUTING.md` now
  lists the real local checks instead of `pnpm` commands and a type check
  that never existed.
- The root `SECURITY.md` is now the single security policy. It covers the
  case where GitHub private vulnerability reporting is not enabled (ask for a
  private contact in an issue with no technical detail) and supports the
  latest minor release of each package. The package policies keep their
  security boundaries and link to it instead of naming a `0.2.x` line or
  "the maintainers of the distribution". The issue templates gain the front
  matter GitHub's chooser needs, the bug template asks for `--version`
  output and synthetic inputs only, and a contact link points security
  reports at the policy. The Corridor Lab example README now says to run its
  commands from `packages/corridor-lab`, where the paths resolve.
- Corridor Lab `corridor-lab.evidence/v1` documents gain an additive
  `inputs.baseline` key (`null` when no baseline was read). Batch evidence
  describes `inputs.scenario` as each JSON scenario in the scanned directory.
- Wheel verification selects exactly one built distribution without a version
  literal; TraceCanary now verifies in an isolated environment.
- CI action pins use Node 24. Current-state and release documentation now
  points to this changelog and distinguishes verification from publication.

- Known platform limitation: full manual visual/interaction testing was
  performed on macOS arm64 only; Windows coverage includes an
  automated real-window background-batch regression in CI.

### Deprecated

- None.

### Removed

- **TraceCanary duplicated campaign-comparison renderer.** `cli.py` carried a
  byte-identical private copy of `campaign.render_comparison_human` under the
  name `render_campaign_human`, so `campaign compare --format human` did not
  use the function its own module documents as "shared by the CLI and the
  desktop". The copy is removed and the shared renderer is called directly.
  The internal `tracecanary.cli.render_campaign_human` name is gone; rendered
  output is byte-for-byte unchanged.

### Fixed

- **Corridor Lab `project run` and `project run-variants` crashed on Markdown.**
  Both commands advertise `--format markdown` (also chosen by a `.md`
  `--output` or `CORRIDOR_LAB_FORMAT=markdown`), but the Markdown renderer had
  no branch for `corridor-lab.project-run/v1` and fell through to the route
  table, so every such run ended in a `KeyError: 'routes'` traceback. Project
  runs now render a status table per experiment or variant followed by each
  passing item's own report, nested two heading levels down. A report kind the
  renderer does not know now fails with exit 2 and a diagnostic instead of a
  traceback.
- **Corridor Lab `compare-variants` called the expected recipient amount
  conditional.** The `metric_definition` for `expected_recipient_amount` read
  "conditional recipient amount", which `docs/MODEL.md` defines as the amount
  before weighting by success probability. It now reads "expected recipient
  amount (failure outcomes contribute zero)" in JSON, CSV, and Markdown. The
  metric values are unchanged.
- **Corridor Lab evidence documents misstated their inputs.** `batch
  --evidence` recorded the scenario as "built-in fictional demo",
  `robustness-review` recorded a Python list literal, and `diff` never named
  its baseline. In the desktop, evidence for a portfolio batch named whatever
  scenario had been loaded before it. Evidence now records the scanned batch
  directory, every reviewed scenario separated by `; `, and the diff baseline.
- **Corridor Lab wrote the report before refusing a colliding `--evidence`
  path.** `evaluate victim.json --output out.json --evidence victim.json`
  exited 2 but left `out.json` written. Both destinations are now checked
  against every input and each other before any analysis runs.
- **`CORRIDOR_LAB_FORMAT` broke project commands that emit no report.** An
  unsupported value such as `yaml` made `project validate` and `project
  create` exit 2. Project subcommands now resolve their own formats, as they
  already did for the commands that write reports.
- **TraceCanary refused to promote the candidate a project already held.**
  After `project create --candidate after.json`, the natural next step,
  `project promote-baseline PROJECT --candidate after.json`, failed with
  "project input already exists" because the project's copy has the same
  name. A byte-identical regular file already in the project is now reused;
  a different file with the same name, a link, or a folder is still refused.
  Promotion also validates the new manifest before writing it, so a
  manifest the loader would refuse never replaces a loadable one.
- **Source distributions could not run their own tests.** Both sdists
  shipped `test*.py` but not the data those tests read (examples, routes,
  fixtures, schemas, docs) or Corridor Lab's `tests/helpers.py`, which 22
  test modules import. The extracted suites failed with 22 and 43 problems.
  Each package now has a `MANIFEST.in` that grafts those directories, and
  CI builds each sdist outside the checkout, extracts it, and runs its suite
  on every operating system and Python version. Wheel contents are unchanged.
- **Corridor Lab variant changes could not name a route id that contains a dot.**
  ``route.ROUTE_ID.FIELD`` split on the first dot, so ``my.route`` was read
  as route id ``my`` and a field of ``route.fx_rate``. Route ids may contain
  dots. The field is now the longest known field suffix, and the rest is
  the route id.

- **Corridor Lab target search counted the candidate grid and not its summary rows.**
  A search of 512 data rows then appended one summary row per route and
  returned a report past the 512-row budget. The budget check now includes
  those summary rows.

- **Corridor Lab chain diffs listed a field a descendant had restored.**
  The assumption diff accumulated every write in the chain. A child that
  put the parent's deadline back to the scenario value still appeared as a
  change, with the base and variant numbers equal. Rows now keep only
  fields whose end value differs from the declared scenario.

- **Corridor Lab robustness review named every colliding scenario with the same id.**
  Derived variants keep the base ``scenario_id``, and the review ignored the
  caller label. A passing base and a failing variant were both reported as
  the base scenario, including the first failing case. When scenario ids
  collide, rows now use the label the caller supplied. Unique ids are
  unchanged.

- **TraceCanary accepted a newline as a canary value, then failed every report.**
  A canary value of a single newline is contained in every human and JSON
  rendering, so the protected-value check raised ``UnsafeReportError`` even
  when the trace was clean. Canary text, forbidden strings, and retained
  keys now reject newlines. A unit separator inside a longer sentinel is
  unchanged, so a path collision still fails closed without echoing it.

- **Corridor Lab accepted JSON lone surrogates that cannot be written as UTF-8.**
  ``json.loads`` turns ``\\uD800`` into a lone surrogate. ``validate`` then
  reported the scenario as valid, and a later report write failed while
  encoding UTF-8. Parsing now rejects unpaired surrogates in keys and
  strings, and still accepts a real supplementary-plane character.

- **Corridor Lab CSV formula guard ignored a leading control character.**
  A route label such as a NUL followed by ``=1+1`` was written as a raw cell.
  Spreadsheet software that skips the control then evaluates the rest as a
  formula. Leading C0 controls and DEL are now quoted the same way as ``=``.

- **TraceCanary file fingerprints trusted ``stat`` and then hashed the whole file.**
  A file that was larger than the byte budget, or that grew after ``stat``
  reported a short size, was hashed in full. The fingerprint now reads at
  most one byte past the budget and refuses the input when that read is longer.
- **TraceCanary contract editor accepted a duplicate-key draft and saved a file the loader refuses.**
  The editor parsed drafts with ``json.loads``, which keeps the last copy of a
  repeated key, then wrote the original text. Validation saw a legal contract
  and the saved file failed ``load_contract`` on the duplicate key. Draft
  checks now use the same duplicate-key rejection as the file loader, and the
  unloadable text is not written.
- **TraceCanary contract review said pass for a forbidden path that skipped an array index.**
  `spans`, `attributes`, and the other repeated OTLP fields are arrays, so the
  checker only ever sees an index in the next segment. A prefix such as
  `.../spans/attributes/...` never reaches a scalar, and review treated it as
  clean. Those prefixes are now malformed, the same way an empty segment is.
- **TraceCanary campaign population gate aborted the run when the first candidate could not be read.**
  Each candidate is already recorded as unresolved when its file is missing or
  invalid, and the rest of the campaign continues. The population gate then
  loaded `candidates[0]` again outside that handler, so a missing first file
  raised and the gate, the later candidates' population result, and any batch
  phase were never reported. The gate now records unresolved for that candidate
  and the campaign finishes.
- **TraceCanary recursive project batches ignored nested exports.** Saving
  `--batch-recursive` stored the flag, but the project copy and the SHA-256
  fingerprint only walked the top of the directory. Nested JSON was dropped on
  import, and a later edit to a nested file already inside the project left
  `project validate` green while `campaign run` read the changed file. The copy
  and the fingerprint now use the same nested, case-insensitive `.json` rule as
  `batch --recursive`. A batch with no subdirectories keeps its previous hash.
- **TraceCanary review accepted a trailing slash on a forbidden path.**
  Empty segments are rejected when they appear as `//`, but a single trailing
  slash was not. `pointer_matches` then compared that empty segment to a real
  key and the prefix never matched. A path that otherwise ended at
  `stringValue` contains the segment `value`, so the separate "stops before a
  scalar" warning did not fire either, and the review status was pass. A
  trailing slash is now the same empty-segment malformation as `//`.
- **TraceCanary contract review pointed at the wrong shadowed key.** Every other
  review location is a 1-based rule ordinal (`required_retained_fields[1]` is
  the first field, `forbidden_path_prefixes[1]` is the first prefix). Shadowed
  exact keys used `list.index`, which is 0-based, so the second key was
  reported as `forbidden_attribute_keys[1]` — the first key. The location now
  uses the same ordinal as the other rules.
- **Corridor Lab project updates could replace a readable manifest with one the loader rejects.**
  `project add-experiment` and `project add-variant` built a `ProjectManifest`
  and wrote it without the budget checks `parse_manifest` enforces on open.
  Past 64 experiments or 32 variants the command exited 0, then the next open
  raised and the previous manifest was already gone. `write_project` now parses
  the document it is about to write and leaves the existing file untouched when
  that parse fails.
- **Corridor Lab variant comparison dropped ancestor changes.** `variant_comparison`
  materialized each derived variant with `apply_variant`, which copies the
  project scenario and applies only that variant's own edits. A variant whose
  base is another variant therefore lost every ancestor change: the assumption
  diff and `run-variants` kept the chain, while compare reported metrics for a
  scenario that was never declared. Comparison now materializes the same chain,
  including when the report lists only the descendant.
- **Corridor Lab's worked sensitivity CSV could drift into fiction.** The
  example README documents three commands and the repository checks in the
  expected output of two of them: `expected/compare.md` is asserted against the
  renderer by `test_worked_markdown_fixture_matches_renderer`, while
  `expected/sensitivity.csv` was read by nothing. Any change to the sensitivity
  model or the CSV renderer, or any hand edit of the fixture, left the file
  describing numbers the tool no longer produces and the suite green. A test now
  regenerates the CSV from the documented command and compares it byte for byte.
  The fixture is unchanged.
- **TraceCanary batch file selection depended on the platform's filesystem.**
  `_iter_batch_files` delegated to `Path.glob("*.json")`, which pathlib compiles
  case-insensitively on Windows and case-sensitively on POSIX, so the same
  declared batch directory produced a different batch on each platform. It also
  disagreed with `project.fingerprint_tree`, which already used an explicit
  case-insensitive suffix test: a saved project's batch directory could contain
  a `.JSON` export that `project validate` fingerprinted but `batch --input-dir`
  ignored. Selection now uses the same explicit suffix rule as the fingerprint,
  and the rule is documented in the README. On Windows no result changes; on
  POSIX a capitalised `.JSON` export is now included, which is what a Windows run
  of the same directory already reported.
- **TraceCanary campaign evidence documents reported a copied tool version.**
  `TraceCanaryController.save_campaign_evidence` wrote
  `{"name": "tracecanary", "version": "0.2.0"}` as a literal in the controller,
  separate from `tracecanary.__version__` and from the `pyproject.toml` project
  version, and `test_evidence.py` asserted only `evidence_version`, so every
  `tracecanary.evidence/v1` document kept claiming the previous version after a
  release bump. Meanwhile `test_metadata.py` compared the declared project
  version against its own `"0.2.0"` literal, so the one bump that could have
  revealed the drift failed a test that is about GUI entry points and URLs
  instead. The controller now reads the package version, the evidence test
  asserts it, and the metadata test compares `tracecanary.__version__` with the
  declared project version so a legitimate bump needs no test edit. Output is
  unchanged at the current version.
- **Corridor Lab evidence documents reported a copied tool version.** The
  `tool.version` field in every `corridor-lab.evidence/v1` document came from a
  module-level `TOOL_VERSION = "0.2.0"` literal in `evidence.py`, separate from
  `corridor_lab.__version__` and from the `pyproject.toml` project version, and
  nothing compared them. A release bump therefore left every evidence document
  claiming the previous version with no test failing, in a document whose stated
  purpose is to let another operator know what was tested. `evidence.py` now
  reads the package version, and a test holds `__version__`, the declared
  project version, and the emitted document in agreement. Output is unchanged at
  the current version.
- **TraceCanary project batch fingerprinting ignored the caller's budget and
  hashed the batch directory twice.** `build_manifest` called
  `make_input_ref(folder=True)` with the module default of 256 files while a
  separate second `fingerprint_tree` call used the caller's `max_batch_files`,
  so a looser caller budget was silently refused at the 256-file default
  before the honoured call ever ran, and every byte in the batch directory was
  read and hashed twice. The one `make_input_ref` result now supplies both
  `path` and `sha256` and receives the caller's budgets, and the per-file
  `max_bytes` is threaded through to every input ref rather than only the
  batch. No CLI behaviour changes: the CLI never passed these arguments.
- **TraceCanary gated batch items reported a stale finding summary.**
  `batch --population-scope ... --population-minimum ...` merged the gate's
  TC013 violation into each item but kept the pre-merge `summary` object, so
  `summary.total` under-counted the findings actually listed. A leaking
  export that failed the gate reported `total: 2` against three listed
  violations, and the human renderer printed "2 finding(s)" above three
  lines. The summary is now recomputed from the merged violations. The
  counting itself moved out of `build_report` into a shared `summarize`
  helper rather than being written twice.
- **Corridor Lab CSV export mangled negative metric values.** The
  spreadsheet-formula guard prefixed any cell starting with `=`, `+`, `-`,
  `@`, tab, or CR, so declared negative metrics were written as text with a
  leading apostrophe: a `-0.04` probability delta became `'-0.04`, a `-6`
  guardrail headroom became `'-6`. Every CSV column that can legitimately go
  negative (scenario-diff `delta`, guardrail headroom, break-even cost
  deltas) was affected. A cell that is exactly a plain decimal number is now
  left alone; a sign followed by anything else is still prefixed, so the
  injection guard is unchanged for text.
- **TraceCanary campaign summaries could replace a campaign input.**
  `campaign run --save-summary PATH` only protected the project contract,
  so pointing it at a `--candidate`, `--control`, or `--baseline` file
  outside the project directory overwrote that export with the value-free
  summary. Every input the run actually read is now protected, matching the
  contract itself. Regression covers the collision.
- **TraceCanary `contract review` could destroy its own input.**
  `contract review CONTRACT --output CONTRACT` wrote the review report over
  the contract file and still exited 0, silently losing the reviewed
  contract. The output path is now checked against the contract, matching the
  protection every other report-writing command already applied. A
  regression test covers the collision and the still-valid separate path.
- **TraceCanary saved coverage thresholds.** `campaign run PROJECT` now
  applies the saved `coverage.minimum_ratio` to named candidates instead of
  silently omitting the gate unless the CLI option is repeated. Explicit
  overrides, including zero, take precedence without changing the project;
  summaries record the effective threshold and reject incompatible comparisons.
  The separately saved batch threshold remains independent.
- **TraceCanary saved-candidate campaigns.** `campaign run PROJECT` now
  evaluates the candidate saved by `project create --candidate`, alongside
  the saved input and any explicitly added candidate. Previously a saved
  leaking or malformed candidate could be omitted, yielding a passing
  campaign and a summary with zero candidates. Regression tests cover
  pass/regression/unresolved outcomes, baseline safeguards, fingerprint
  rejection, value-free summaries, and summary comparisons.
- **Corridor Lab (Milestone 8).** Materializing a variant mutated the
  caller's declared base data, so later assumption diffs lied;
  materialization is now deep-copied and a regression proves the base is
  never mutated.
- **TraceCanary (Milestone 8).** `promote-baseline` was calling the
  fingerprint helper with the wrong signature; regression added.

### Security

- **TraceCanary printed texts the protected-value check never saw.** Every
  report is meant to be withheld, silently and with exit 2, when a protected
  canary value occurs in its text. `contract review` (CLI and desktop) checked
  only the review object, then printed a human rendering whose fixed wording
  could contain the value: a contract whose canary was `TraceCanary` reviewed
  as `TraceCanary contract review: PASS`. The desktop campaign returned its
  human rendering unchecked as well. `campaign run` and the contract commands
  caught the withheld-report error as an ordinary failure and printed
  `TraceCanary: UNRESOLVED: `, which itself contains values such as `race`.
  Review and campaign texts, and a campaign summary before it is saved, are
  now checked as emitted, and every withheld result is silent.

### Compatibility

- Python 3.11+; standard-library runtime; offline; no new entry points
  removed; all existing command names, report contracts, deterministic
  outputs, and status semantics preserved.

## [0.2.0] - 2026-09-10

Both packages were set to 0.2.0 on `main` in a3e2b40. This version was never
tagged or published as a release; the summaries below are moved verbatim from
the two `docs/RELEASE.md` files.

### Added

#### Corridor Lab

- Version 0.2.0 adds signed guardrail headroom, a weighted outcome ledger,
  deadline/resolution profiles, whole-volume break-even checks, and bounded
  transaction grids. Existing route evaluation and ranking semantics remain
  unchanged.

#### TraceCanary

- Version 0.2.0 adds value-free contract inspection, exact coverage gates and
  comparisons, missing-retention matrices, and weighted batch coverage.
  Existing check and diff semantics remain unchanged. A release build must run
  from a clean checkout on Windows and Ubuntu with Python 3.11 or newer.

## [0.1.1] - 2026-08-03

Corridor Lab was set to 0.1.1 in db99424 and TraceCanary in 696c04b, while
each package still had its own history. This version was never tagged or
published as a release; the summaries below are the `docs/RELEASE.md` text
that a3e2b40 replaced.

### Added

#### Corridor Lab

- Version 0.1.1 pins the setuptools build backend and adds bounded batch
  portfolios, explicit two-parameter stress grids, and a Pareto frontier that
  keeps expected recipient amount and expected sender cost separate.

#### TraceCanary

- The package version, pinned setuptools build backend, and deterministic
  batch report formats are the v0.1.1 release boundary. A release build must
  run from a clean checkout on Windows and Ubuntu with Python 3.11 or newer.

## [0.1.0] - 2026-08-02

Initial releases: Corridor Lab in c4e7cad and TraceCanary in 3c0aee4, each the
root commit of its own history. On 2026-08-30, c0b0a65 established this
repository's package layout and 8d10f36 imported the TraceCanary history into
it. This version was never tagged.

### Added

- Corridor Lab 0.1.0, the first deterministic comparison of fictional
  cross-border payment routes.
- TraceCanary 0.1.0, the first synthetic-canary privacy-regression checker
  for OTLP/HTTP JSON trace exports.

## Milestone history

This section preserves the milestone-by-milestone development record
previously maintained in `PROGRESS.md`. The program branch was
`dev/program-cycle-1` (from `main` at `96e3030`, the PR #30 merge).

### Baseline (PR #30 merged)

- Desktop workbenches with tabbed workflows, protected atomic report
  exports with tracked-input collision guards, exact-decimal structured
  transaction editing, controller/CLI report agreement, shared bounded
  batch engine with background execution and main-thread-only widget
  updates, synthetic starter bundles covering every acceptance case.
  Verified merged via PR #30.
- Baseline verification: corridor-lab 141 tests, tracecanary 151 tests,
  compile checks, both GUI smoke tests from the checkout and from clean
  installed packages with `PYTHONPATH` unset.

### Milestone 1: reusable local projects (complete pending PR)

Design decisions (lasting rationale):

- Each package gets its own project manifest format; no shared runtime:
  `corridor-lab.project/v1` and `tracecanary.project/v1`. Manifests are
  strict canonical JSON with explicit bounds and duplicate-key
  rejection, like every other package input.
- Relative paths resolve against the project directory; moving a
  self-contained directory keeps it valid. Absolute paths are refused so
  a project stays portable.
- Every referenced input stores a SHA-256 content fingerprint at save
  time; opening reports missing or modified inputs instead of silently
  accepting them. Fingerprints detect change, they never claim identity
  of entities.
- Result evidence stays out of the manifest. Reopening a project must
  not imply an old report describes current inputs; reports carry their
  own declared inputs and the GUI clears stale results on reopen.
- Saving is explicit: create/save-as write to a user-chosen location and
  refuse to replace an existing manifest silently.
- The same source chosen twice (input == baseline) is stored once and
  referenced twice; distinct sources with colliding names are refused.

Implemented (corridor-lab): `projects.py` library, CLI
`project create|validate|open|add-experiment|run` (combined
deterministic project-run reports; reports protected against replacing
inputs or landing inside the project), controller open/save/run, GUI
Open Project / Save Project As / saved-experiment section with a
transactional save-current-settings dialog. Acceptance flow verified
from the installed package: create -> close -> move -> reopen ->
identical deterministic rerun; modified inputs refuse to run with clear
diagnostics.

Implemented (tracecanary): `project.py` library (contract, input,
baseline, candidate, batch directory with tree fingerprints, coverage
threshold, population gate), CLI `project create|validate|open`,
controller open/save, GUI Open Project / Save Project As on the Files
tab. Acceptance flow verified from the installed package including
value-free human summaries.

Corridor tests: 157. TraceCanary tests: 164. Both suites, compile
checks, and GUI smoke tests green at commit `601da11`.

### Milestone 2: Corridor Lab scenario experimentation (implemented on `dev/scenario-experimentation`, base: `dev/program-cycle-1`)

- `variants.py`: derived variants with strict change validation
  (transaction fields plus declared route fee/spread/liquidity fields),
  materialization that preserves every unchanged field, exact-decimal
  assumption diffs, and a variant-comparison analysis table with
  currencies, units, guardrail satisfaction, and an explicit
  not-a-distribution note. No composite score.
- Manifest variants section accepts file references (existing) or
  derived specs (`base: "scenario"` only; chained bases deferred).
- CLI: `project add-variant | show-variant | compare-variants |
  run-variants` with the same input protection as other project
  commands.
- Desktop: variants section on the Investigate tab (Show Assumption
  Diff, Apply Variant, Compare Variants); applied variants are
  in-memory, unsaved, and clearly labeled; controller/CLI agreement
  asserted.
- Corridor tests: 171. Real-window drive passed on macOS arm64.

### Milestone 3: target and constraint analysis (implemented)

- `targeting.py`: strict constraint grammar (four kinds, op enforced per
  kind, currencies attached to cost/amount units), `target_search` over
  declared candidate sets with invalid-candidate reporting, per-route
  summaries ("smallest tested feasible value" — explicitly not an
  optimum — and `unreachable_within_tested_set`), row budget preserved;
  and `robustness_review` across supplied scenarios with matching
  currencies and first-failing-scenario per route. Declared cases,
  never forecasts.
- CLI: `target-search` and `robustness-review` (multiple scenario
  files; report-input protection extended to multi-file commands).
- Desktop: Target Search and Robustness Across Project Scenarios in
  the Investigate tab; the robustness case set is the base scenario
  plus derived variants.
- Hand-derived expected-cost check (fixed + percent + carry/volume +
  loss) and boundary tests: corridor-lab at 182 tests. Real-window
  drive passed.

### Milestone 4: TraceCanary regression campaigns (implemented)

- `campaign.py`: one bounded pass over existing checkers and the batch
  engine. Phases with separate meanings (contract, control, baseline,
  candidates, batch, population gate); a failing baseline is never
  used; unresolved precedence preserved; the combined document is
  re-checked against canary values. Value-free deterministic summaries
  save only through explicit actions; `compare_summaries` performs
  strict compatibility checks (same contract version, summary version)
  and aggregates findings by value-free code as
  persistent/resolved/new with no entity identity implied.
- CLI: `campaign run [--save-summary]`, `campaign compare`, and
  `project promote-baseline` (explicit, validated promotion only).
- Desktop: new **Regression Campaign** tab (7) with background
  execution, main-thread-only widget updates, a new Control
  (unsanitized) selector, Save Summary As..., and Compare Saved
  Summaries.
- TraceCanary tests: 174. Real-window drive passed on macOS arm64.

### Milestone 5: contract development and diagnosis (implemented)

- `authoring.py`: the runtime validator stays authoritative; the
  review covers only what it cannot — retention conflicts with
  actionable rule locations, malformed wildcard paths, paths stopping
  before a scalar value, and forbidden keys shadowed by prefixes.
  Value-free (canary values never appear); passing review is not a
  privacy guarantee.
- CLI: `contract review`, `contract template` (never overwrites).
- Desktop: **Review Contract** and **Edit Contract JSON...** —
  transactional editor (template / load selected / validate / Save
  Contract As...) whose export is explicitly labeled as containing
  canary configuration, distinct from value-free report exports.
- TraceCanary tests: 183. Real-window drive passed on macOS arm64.

### Milestone 6: evidence exports and find-in-report (implemented)

- Corridor Lab `evidence.py`: Export Evidence bundles the current
  report verbatim with tool version, analysis identity, declared input
  sources, and standing limitations; atomic, size-bounded,
  input-collision protected.
- TraceCanary: Save Evidence bundles the value-free campaign summary,
  thresholds, tool version, limitations. The summary is rebuilt from
  known fields, the protected-value check runs before any write, and
  contracts/canaries/inputs are never bundled (hashes of protected
  values are not treated as anonymization).
- Both desktops gained find-in-report highlighting.
- Charts deliberately deferred (documented in ROADMAP): text-first
  tables keep exact values; no chart library is allowed beyond the
  standard library, and an ASCII approximation would obscure rather
  than clarify.
- Corridor 182 tests, TraceCanary 186 tests.

### Milestone 7: cross-platform reliability and performance (implemented)

- CI: macOS added to both package test matrices
  (ubuntu/windows/macos x 3.11/3.12). Portable Windows build workflows
  unchanged.
- New display-guarded window tests: batch results applied on the main
  thread, window closure during work leaves no crash or stale callback,
  repeated batch runs re-enable and re-run.
- Measured bounded workloads (macOS arm64, Python 3.11.16; observation
  only, scripts in each package's tests/measure_workloads.py): corridor
  transaction sweep (24 values x 6 routes) 0.0065 s, stress grid
  (2x24 cells x 6 routes) 0.0097 s, JSON render/parse ~0.4 ms each;
  tracecanary batch (32 files x ~120 KB) 0.0625 s. Well inside all
  bounds; no optimization required and none of the limits changed.

### Milestone 8: integrated journeys and release readiness (implemented)

- Corridor journey (installed package, `PYTHONPATH` unset): create
  project → stage and apply variants → truthful assumption diffs → run
  saved experiment → compare across variants → target search
  (smallest tested feasible value) → robustness across variants →
  export evidence → save-as → reopen in a fresh controller → rerun.
- TraceCanary journey (installed): contract template → review
  (actionable diagnostics) → project with thresholds → control check
  (labeled not a privacy pass) → leak detection → campaign →
  coverage gate → value-free summaries → comparison → value-free
  evidence → move → reopen → explicit validated baseline promotion.
- RELEASE-NOTES.md and RELEASE-CHECKLIST.md drafted (owner approval
  required for any release); root README gains a documentation map.
- Final suites: corridor 183 tests, tracecanary 189 tests, compile
  checks, GUI smoke tests — green at the final head.

### Program state (checkpoint, as preserved from PROGRESS.md)

- Branch `dev/scenario-experimentation`, head `057bcce`; both workflows
  green (Linux/Windows/macOS x 3.11/3.12).
- PRs awaiting owner approval: #31 (M1, base main) and #32 (M2-M8
  commits, base dev/program-cycle-1). The developer never merges own
  work.
- All eight milestones implemented; integrated journeys verified from
  installed packages; release material prepared but nothing merged,
  tagged, or published.
- Resumption note: branch `dev/scenario-experimentation` at `b39fbb3`,
  CI green on both workflows, PRs #31 (M1, base main) and #32 (M2,
  base dev/program-cycle-1) open awaiting owner approval; M3-M5
  commits are stacked on the same branch and will appear in PR #32 or
  follow-ups.
- Await owner approval/merge of PRs #31/#32, then execute
  RELEASE-CHECKLIST.md.

### Verification commands (authoritative, from PROGRESS.md)

```text
cd packages/corridor-lab && PYTHONPATH=src python -m unittest discover -s tests -v && python -m compileall -q src
cd packages/tracecanary && python -m unittest discover -s tests -v && python -m compileall -q src
corridorlab-gui --smoke-test && tracecanary-gui --smoke-test   # after installation
```

### Blockers

None.

## Notes on this consolidation

- The `[Unreleased]` section above is the consolidated release draft
  (sourced from `RELEASE-NOTES.md`).
- The `Milestone history` section above is the consolidated development
  status (sourced from `PROGRESS.md`).
- Both source files now carry a single-line deprecation note at the top
  pointing readers to this CHANGELOG.md.
- No content has been invented; every entry traces back to
  `RELEASE-NOTES.md` or `PROGRESS.md`.

[Unreleased]: https://github.com/EauDoon/operator-labs/commits/main
[2.9.0]: https://github.com/EauDoon/operator-labs/blob/main/README.md#reconcile-recorded-slot-deliveries
[2.8.0]: https://github.com/EauDoon/operator-labs/blob/main/README.md#repair-order-dates-and-replay-the-result
[2.7.0]: https://github.com/EauDoon/operator-labs/blob/main/README.md#audit-actual-purchase-timing
[2.6.0]: https://github.com/EauDoon/operator-labs/blob/main/README.md#compare-service-commitments-within-a-budget
[2.5.0]: https://github.com/EauDoon/operator-labs/blob/main/README.md#purchase-capacity-for-several-periods
[2.4.0]: https://github.com/EauDoon/operator-labs/blob/main/README.md#stress-test-the-chosen-expansion
[2.3.0]: https://github.com/EauDoon/operator-labs/blob/main/README.md#plan-the-smallest-route-expansion
[2.2.0]: https://github.com/EauDoon/operator-labs/pull/101
[2.1.0]: https://github.com/EauDoon/operator-labs/pull/100
[2.0.0]: https://github.com/EauDoon/operator-labs/pull/99
[0.3.0]: https://github.com/EauDoon/operator-labs/compare/a3e2b40...corridor-lab-v0.3.0
[0.2.0]: https://github.com/EauDoon/operator-labs/compare/db99424...a3e2b40
[0.1.1]: https://github.com/EauDoon/operator-labs/compare/c4e7cad...db99424
[0.1.0]: https://github.com/EauDoon/operator-labs/commit/c4e7cad
