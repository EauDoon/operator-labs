# Corridor Lab

Corridor Lab compares declared, fictional cross-border payment routes using
deterministic cost, timing, liquidity, and failure assumptions. It is an
offline scenario engine, not a live pricing service or provider recommendation.

All bundled entities, currencies, rates, fees, probabilities, and timings are
synthetic. Do not use real customer, account, transaction, or provider data.

![The HTML report of a route comparison. The headline names the first route, and charts show cost against delivered amount and what the sender pays for.](https://raw.githubusercontent.com/EauDoon/operator-labs/main/packages/corridor-lab/.github/assets/html-report.png)

One command turns a scenario into that page. It is a single file with no script and
no external reference, so you can open it offline or send it to a colleague:

```text
corridorlab compare examples/fictional-corridor/scenario.json --routes examples/fictional-corridor/routes --output compare.html
```

![Diagram showing alternative comparison, stress, and Pareto analyses of a synthetic payment scenario, with results available in the GUI or stable reports.](https://raw.githubusercontent.com/EauDoon/operator-labs/main/packages/corridor-lab/.github/assets/project-overview.svg)

## Quick start

Requires Python 3.11 or newer. The runtime uses only the Python standard
library.

```text
python -m pip install .
corridorlab validate examples/fictional-corridor/scenario.json
corridorlab compare examples/fictional-corridor/scenario.json --routes examples/fictional-corridor/routes
corridorlab evaluate examples/fictional-corridor/embedded-scenario.json --format markdown
corridorlab cost-ledger examples/fictional-corridor/embedded-scenario.json --format markdown
corridorlab sensitivity examples/fictional-corridor/embedded-scenario.json --parameter fx_spread_bps --values 10,25,50,100
corridorlab stress-grid examples/fictional-corridor/embedded-scenario.json --parameter-a fx_rate --values-a 1.7,1.8 --parameter-b fx_spread_bps --values-b 25,50
corridorlab pareto examples/fictional-corridor/embedded-scenario.json --format markdown
corridorlab batch examples/fictional-corridor/portfolio --format json
corridorlab-gui
corridorlab-gui --smoke-test
```

On Windows, use `py -3.11 -m pip install --user .` when `python` is not on
`PATH`. If the installed GUI launcher is not on `PATH`, use
`py -3.11 -m corridor_lab.gui` instead.

To compare a subset without copying input files, repeat `--route-id` with
exact identifiers. For example, append
`--route-id fictional-linked-instant --route-id fictional-tokenized-deposit`
to the quick-start `compare` command. The tool validates the route folder,
then computes the ranking and break-even pairs for the selection. Unknown
and repeated identifiers return exit 2.

To review a changed portfolio, save a full report with relative paths outside
the input directory. Use the same recursive scope on the next run.

```text
corridorlab batch portfolio --recursive --include-paths --output prior.json
corridorlab batch portfolio --recursive --include-paths --baseline prior.json
corridorlab batch portfolio --recursive --include-paths --baseline prior.json --retry-unresolved
```

If a scenario moved, add `--map-path old.json=folder/new.json` to the comparison or retry. Repeat once per move. Each source must have disappeared and each destination must be newly scanned. The report keeps the explicit mapping and classifies the result at its new path.

For a full comparison, add `--require-baseline-coverage` to check that every prior scenario is represented after mapping. Coverage is separate from evaluation status. Missing paths produce exit 1 when all evaluations pass. Unresolved input still exits 2. A partial retry cannot prove coverage.

The second command compares results by path even if the item numbers moved.
It lists added, removed, recovered and regressed paths. For matching statuses
it compares the report content, including errors, to classify changes.
The current evaluations determine the exit status. The third command only
evaluates the prior unresolved paths. Its status covers those paths alone.
It counts omitted files in the current scan and refuses missing retry targets
or a baseline with no outstanding errors. Keep the original full report.
A partial retry cannot serve as the next baseline.

Each result is deterministic. JSON reports are canonical, UTF-8, sorted-key
documents with an LF terminator. Compare, evaluate, sensitivity, and
stress-grid also accept `--format csv`, `--format markdown` or `--format html`. Pareto
and batch accept every format except CSV. Use `--output FILE` to write a report, and
`--evidence FILE` to additionally write a self-explaining evidence document
(the report verbatim plus the tool version, analysis identity, declared input
sources, and standing limitations). The input sources name every scenario a
robustness review read, the baseline of a `diff`, and the directory a `batch`
scanned. Evidence paths keep the same input-collision protection as reports,
and both destinations are checked before anything is written. If `--format` is
omitted, it is inferred from `--output` (`.json`, `.md` / `.markdown`, `.csv`, `.html`)
or from `CORRIDOR_LAB_FORMAT`; otherwise JSON is the default. An explicit
`--format` always wins. `CORRIDOR_LAB_FORMAT` only sets a report default:
`project` subcommands that print no report ignore it.

## Review a Pareto shortlist

```text
corridorlab init --output fictional.json
corridorlab pareto fictional.json --eligible-only --explain-dominance --format markdown
```

Use `--eligible-only` to apply the scenario objective's guardrails before
comparing amounts. This can reveal an eligible option otherwise hidden by
a late route. The report lists failed guardrails separately. An empty
eligible set yields an empty frontier. A missing objective gives exit 2.

Use `--explain-dominance` with or without filtering. For each dominated
route the report shows every frontier alternative that is at least as good
on both measures and strictly better on one. Sender savings and recipient
gains use their respective currencies before display rounding. Exact ties
remain on the frontier. Both options are off by default.

## Review the assumptions behind a difference

Add `--require-same-transaction` to `diff` to check the amount, deadline and
volume separately from metric regression limits. A changed input gives exit
1 with the report intact even if all deltas are zero. Equivalent decimal
spellings pass. Currency, precision and rounding mismatches still give exit 2.

Use `--guardrail-transitions` to compare eligibility under each scenario's
own objective, including renamed routes paired with `--map-route OLD=NEW`.
Matched routes show gained, lost, eligible, ineligible or unknown. Unknown
means an objective was absent. Added and removed routes remain unpaired.
This option only reports differences. Both options work in JSON, Markdown
and CSV.

Use `diff candidate.json --baseline original.json --baseline-guardrails`
to see whether a rule change alone explains a loss of eligibility. The
report includes the usual transitions plus `under_baseline` for each
matched route. An unchanged probability of 0.8 passes the original 0.8
floor even if a new 0.9 floor disqualifies the route. The second
comparison keeps the candidate transaction and outcomes. Only the
guardrails are held fixed. A baseline objective is required. This
report does not change the exit conditions of regression checks.

## Weighted policy studies

A study moves from one transaction to a population of cases. The guide follows one
fictional capacity decision from planning to delivery:

- [Weighted policy studies](docs/STUDIES.md#weighted-policy-studies): assign one route to each case of a weighted population, and compare whole policies.
- <a name="evaluate-a-frozen-policy-on-a-holdout"></a>[Evaluate a frozen policy on a holdout](docs/STUDIES.md#evaluate-a-frozen-policy-on-a-holdout): test a sealed decision on a cohort it has not seen.
- <a name="allocate-a-bounded-transaction-period"></a>[Allocate a bounded transaction period](docs/STUDIES.md#allocate-a-bounded-transaction-period): give scarce route slots to the cases that need them.
- <a name="minimum-route-expansion"></a>[Minimum route expansion](docs/STUDIES.md#minimum-route-expansion): find the least extra capacity that clears every case.
- <a name="stress-test-a-fixed-expansion"></a>[Stress-test a fixed expansion](docs/STUDIES.md#stress-test-a-fixed-expansion): check that expansion against other demand.
- <a name="purchase-fixed-capacity-across-several-periods"></a>[Purchase fixed capacity across several periods](docs/STUDIES.md#purchase-fixed-capacity-across-several-periods): plan purchases over time.
- <a name="compare-purchases-under-a-fixed-budget"></a>[Compare purchases under a fixed budget](docs/STUDIES.md#compare-purchases-under-a-fixed-budget): see what each plan delivers for the same money.
- <a name="audit-a-procurement-schedule"></a>[Audit a procurement schedule](docs/STUDIES.md#audit-a-procurement-schedule): check order dates against lead times.
- <a name="repair-an-order-schedule-within-authorized-dates"></a>[Repair an order schedule within authorized dates](docs/STUDIES.md#repair-an-order-schedule-within-authorized-dates): clear a late order with the smallest change of dates.
- <a name="reconcile-recorded-deliveries-against-a-procurement-schedule"></a>[Reconcile recorded deliveries against a procurement schedule](docs/STUDIES.md#reconcile-recorded-deliveries-against-a-procurement-schedule): match partial deliveries to orders.
- <a name="inspect-received-capacity-before-putting-it-into-service"></a>[Inspect received capacity before putting it into service](docs/STUDIES.md#inspect-received-capacity-before-putting-it-into-service): hold received slots until a later stage releases them.
- <a name="compare-proposed-releases-from-an-inspection-cutoff"></a>[Compare proposed releases from an inspection cutoff](docs/STUDIES.md#compare-proposed-releases-from-an-inspection-cutoff): decide which held ticket to clear next.

## Inspect declared cost, timing, and loss

These commands require embedded routes. Use `corridorlab init --output scenario.json`
to create a self-contained fictional input, or use the bundled `embedded-scenario.json`.
All five support JSON, CSV, Markdown, HTML and protected atomic `--output` files.

`corridorlab feasible-amount scenario.json` finds the smallest positive amount on
the declared send-currency precision grid that covers fees and every stated
recovery. It can explain scenarios whose current amount cannot be evaluated.
A 100% proportional fee plus a positive fixed fee is infeasible at every amount.
The result permits zero recipient value and addresses model bounds only, not
commercial availability or profitability. Other transaction assumptions stay fixed.
The current amount is checked against exact fee and recovery bounds before the
reported minimum is rounded up to the currency grid; existing inputs may contain
more decimal places than the display precision.

`corridorlab loss-profile scenario.json --format csv` shows the unconditional
probability of unreturned principal **strictly above** zero and each declared
failure-loss breakpoint, plus expected excess loss above that breakpoint. At zero,
expected excess reconciles to model failure cost. Fees and liquidity carry are
excluded; full recovery has no principal loss. This is a synthetic distribution.

Use `--thresholds 10,20` to compare routes at common amounts in the sending currency, in the order supplied. A loss of exactly 20 contributes nothing above 20. Add `--max-exceedance 0.015` to find the smallest nonnegative threshold per route that leaves at most 1.5% probability above it. The calculation uses the full declared distribution even when you select custom rows. The cap and minimum appear alongside each row in JSON, Markdown and CSV.

`corridorlab resolution-quantiles scenario.json --probabilities 0.5,0.9,0.99,1`
reports exact discrete final-state times, including failure recovery. Probabilities
must be distinct and greater than zero through one; zero is undefined for this
inverse CDF. Up to 64 values and 512 route/value rows are allowed. JSON, CSV, and
Markdown expose the chosen probability beside each time without interpolation.

`corridorlab deadline-target scenario.json --probability 0.95` finds the earliest
declared success time reaching that unconditional probability. If total success
probability is too low, the row is `unreachable` with a null time. Target zero
returns time zero. Failure recovery is not delivery, and times are not interpolated.

`corridorlab cost-ledger scenario.json --format markdown` explains unrounded
per-transaction sender cost as fixed fee, percentage fee, liquidity carry, and
expected failure loss. Components reconcile to the existing model; receive-currency
FX spread is separate. A zero total has null component shares. These are declared
fictional assumptions, not observed costs or route recommendations.

## First screen

`corridorlab-gui` opens the desktop app. Select **Load Built-in Fictional Demo** to see
a result at once, with no file to prepare. The four tabs follow the work: load a
scenario, compare routes, investigate one assumption, then read and save the report.

![The desktop app on the Report tab. It shows the same headline and charts as the web page, with buttons to save the report as a web page or a file.](https://raw.githubusercontent.com/EauDoon/operator-labs/main/packages/corridor-lab/.github/assets/desktop-report.png)

**Save as Web Page...** writes the HTML report and opens it in your browser.
`Ctrl+1` to `Ctrl+4` switch tabs, `Ctrl+E` opens the scenario editor and `Ctrl+H` opens
the text explanation. On Windows, double-click `CorridorLab.pyw` in a checkout to
start without installation. The app never starts a subprocess and has no network
access, telemetry or datastore. [Every tab and control](docs/GUI.md).

## What it calculates

- Conditional and expected recipient amounts.
- Fixed and percentage fees, FX-spread effect, and effective FX rate.
- Per-transaction liquidity carrying cost from explicit prefunding, capital
  cost, holding-period, and volume assumptions.
- Expected loss after failure and recovery states.
- Probability of successful completion by the declared deadline plus expected, median, and 95th-percentile
  time to a final state.
- Pairwise break-even transaction volume for declared sender-currency costs.
- One-parameter sensitivity analysis.
- Bounded scenario portfolios, explicit two-parameter stress grids, and a Pareto frontier with no composite score.

The default `compare` report has no ranking. A ranking is emitted only when a
scenario explicitly states an objective and at least one guardrail.

## Contracts and commands

`schemas/scenario.schema.json` and `schemas/route.schema.json` document v1.
The schemas provide portable structural checks. The runtime validator is
authoritative for duplicate-key rejection, bounded decimal values, exact
probability totals, field constraints, and calculation preconditions. It rejects
unknown fields, non-finite decimals, invalid probabilities, unsupported
precision, and inputs not explicitly marked fictional.

```text
corridorlab validate scenario.json
corridorlab evaluate scenario.json [--format json|csv|markdown|html] [--output FILE]
corridorlab compare scenario.json --routes ROUTE_FILE_OR_DIRECTORY [--format json|csv|markdown|html] [--output FILE]
corridorlab sensitivity scenario.json --parameter fx_spread_bps --values 10,25,50,100 [--format json|csv|markdown|html] [--output FILE]
corridorlab stress-grid scenario.json --parameter-a fx_rate --values-a 1.7,1.8 --parameter-b fx_spread_bps --values-b 25,50 [--format json|csv|markdown|html] [--output FILE]
corridorlab pareto scenario.json [--format json|markdown|html] [--output FILE]
corridorlab batch SCENARIO_DIRECTORY [--recursive] [--include-paths] [--format json|markdown|html] [--output FILE]
```

`evaluate`, `sensitivity`, `stress-grid`, and `pareto` use the routes embedded
in the scenario. `compare` uses only the route file or directory supplied with
`--routes`. `batch` evaluates each JSON scenario file in the supplied
directory.

## Limits

Corridor Lab does not fetch rates, fees, or network status. It does not perform
regulatory, sanctions, compliance, legal, tax, investment, or operational-risk
determinations. It does not select a route unless the user supplies an explicit
objective and guardrails, and even then it only orders the declared assumptions.

See [the model](docs/MODEL.md), [assumptions](docs/ASSUMPTIONS.md),
[limitations](docs/LIMITATIONS.md), [GUI usage](docs/GUI.md), and the
[worked example](docs/WORKED_EXAMPLE.md).

## Repository map

- `src/corridor_lab/` contains the calculation library, CLI, and optional GUI.
- `CorridorLab.pyw` is the checkout double-click launcher.
- `schemas/` contains the v1 structural contracts.
- `routes/templates/` and `examples/` contain only fictional inputs.
- `tests/` contains deterministic model, safety, CLI, and GUI-controller tests.

## Development

```text
PYTHONPATH=src python -m unittest discover -s tests -v
python -m compileall -q src
```

Licensed under the [MIT License](LICENSE).

## Transaction what-if analysis

`corridorlab transaction-grid scenario.json --parameter-a deadline_hours --values-a
1,2 --parameter-b volume_per_period --values-b 10,100 --format markdown` evaluates
the explicit cross-product of two distinct transaction fields. It supports amount,
deadline and volume, at most 64 values per axis and 512 route/cell rows. Every
combination passes the existing transaction and route preconditions. Guardrail
state is null without a declared objective. Check `failed_guardrails` for each
combination in JSON, CSV or Markdown. JSON and Markdown also count passing
cells per route when an objective is present. These counts describe only
the requested samples. Routes and fixed recovery amounts do
not scale implicitly when the send amount changes.

`corridorlab break-even-check scenario.json --format markdown` re-evaluates
sender costs at the floor and ceiling whole volumes around each positive
continuous break-even point, clamped to at least one transaction. The cost delta
is left route minus right route in sender currency. Equal sample volumes are
reported honestly; parallel/nonpositive intersections keep their existing status.
Derived samples must satisfy transaction bounds. This is a comparison, not a route selection.

`corridorlab deadline-profile scenario.json --format markdown` shows exact
successful-delivery and final-resolution cumulative probabilities at declared
event times, zero, and the current deadline. Failure recovery contributes to
resolution only. Values between event times are constant; no interpolation or
forecast is implied. Reports are bounded to 512 rows.

`corridorlab outcome-ledger scenario.json --format csv` breaks down each declared
outcome's weighted recipient amount, failure loss, recovery, and resolution time.
Contributions are unrounded Decimal values in explicitly labeled currencies and
hours. Their totals reconcile to the existing model; fees and liquidity costs
remain separate, so they are not counted twice in outcome losses.

`corridorlab guardrail-headroom scenario.json --format markdown` reports the
signed margin against each declared minimum probability or maximum tail-time
guardrail. Zero meets the threshold; positive is headroom and negative is a
shortfall. It requires an explicit objective and never infers missing guardrails.

`corridorlab transaction-sweep scenario.json --parameter deadline_hours --values 1,2,8 --format markdown` varies `send_amount`, `deadline_hours`, or `volume_per_period` against embedded routes. Values use the same strict transaction validator and bounded row budget as other analyses. All route assumptions, including fixed recovery amounts, remain unchanged. Invalid combinations return exit 2. Each row also reports `guardrails_pass` and `failed_guardrails` for the declared objective, recalculated at that candidate value. With no objective both are null (unknown), not a pass. Guardrail results do not rank or recommend a route.

`corridorlab diff candidate.json --baseline baseline.json --format markdown` compares matching route IDs and lists added or removed routes. Deltas are candidate minus baseline. Currencies, precisions, and rounding must match. This is a descriptive comparison of all changed assumptions, with no inferred causal attribution or route recommendation. By default, CSV contains matched-route metric deltas. JSON and Markdown also list route membership changes.

If a route kept its meaning but changed its ID, pair it explicitly. Use each removed and added ID once.

```sh
corridorlab diff candidate.json --baseline baseline.json --map-route prior=next \
  --max-regression expected_sender_cost=1.25 --max-regression probability_by_deadline=0.05
```

The report retains both IDs. Each limit applies to every paired or unchanged route. Cost and tail hours may rise by at most the specified amount. Recipient amount and deadline probability may fall by at most that amount. Use `expected_sender_cost`, `tail_completion_time_hours`, `expected_recipient_amount` or `probability_by_deadline`. A probability limit of 0.05 permits a drop of five percentage points.

Limits in `diff`, `target-search` and `robustness-review` use the calculated amount before display rounding. A row normally shows amounts at the currency precision. If that rounding would contradict the verdict, the row shows the exact numbers.

With a limit, the command writes the report and requested evidence, then exits 1 for an excessive regression, unmatched removal or empty comparison. The CSV also includes removed routes and the overall decision. New routes without a baseline remain outside the gate. Invalid mappings or limits exit 2 before writing.

Stress grids now evaluate declared objective guardrails at every cell. JSON and CSV expose pass/failure details; Markdown summarizes passing cells per route. These counts apply only to sampled assumptions and are not probabilities or implicit rankings. Scenarios without objectives retain unranked metric-only grids.

## Saved local projects

The desktop’s **Save Project As** copies named variant files added with `--variant NAME=PATH` alongside derived variants. Both kinds share one set of names and a limit of 32. The variant selector lists only derived variants. Use `corridorlab project open DIR` to list the saved files.

After **Save Project As**, the open desktop session uses the copy’s scenario file, routes, baseline and variant files. You can disconnect the original folder and save another copy without reopening. Unsaved scenario edits stay in memory. The project copies the file on disk. Variants based on `scenario` use that saved input immediately, just as they do after reopening the project. Switching project variants replaces the active variant label. Evidence for the current evaluation names the applied variant. Variant diffs, comparisons and robustness reviews cite the saved project scenario they use as their base.

Loading a standalone scenario file or the built-in demo closes the current project and clears its baseline, experiments and variants from the desktop. The desktop asks before discarding active scenario edits or changes to experiments and derived variants. This also applies when you open or reopen a project. Cancel to keep your edits and current report. Saving a project records the settings and copies the source files. Edits to the active scenario remain in memory. A failed load leaves your work in place. Use **Open Project** to return to saved settings.

In the desktop app, **Open Project** keeps your current scenario, unsaved edits and report if the new project fails to load. After a successful switch, the report preview clears and the baseline, experiments and variants reflect the newly opened project.

`corridorlab project create --directory investigation --project-id fictional-investigation --scenario scenario.json [--routes ROUTES] [--baseline BASELINE] [--variant NAME=PATH ...] [--experiment "NAME:ANALYSIS:KEY=VALUE;..."]` saves a self-contained investigation: the manifest `corridor-lab.project.json` plus explicitly copied inputs. Manifest settings are versioned (`corridor-lab.project/v1`), strictly validated, and reference inputs by relative paths with SHA-256 fingerprints, so you can close the application, move the whole directory, and reopen it: `project validate` and `project open` explain missing or modified inputs instead of accepting them silently. Results are never stored in the manifest; reports stay separate from project settings.

`corridorlab project run [DIR] [--experiment NAME ...] [--format json|markdown|html] [--output FILE] [--evidence FILE]` reruns saved experiments (sensitivity, transaction sweep/grid, stress grid, deadline target, resolution quantiles) through the same library functions as the standalone commands. Repeating an experiment name selects it once. Selected experiments run in manifest order. If there are no saved experiments, `project run` exits 2. If there are no derived variants, `project run-variants` exits 2. Both refusals leave previous reports and evidence untouched. Reports cannot replace project inputs or land inside the project directory. `project add-experiment` extends an existing manifest explicitly. The GUI offers the same actions under **Open Project...** and **Save Project As...**, with a saved-experiment section on the Investigate tab.

If a route refresh puts a saved grid over the row limit, replace its definition in place. For example, if the saved experiment is named `pair`, run
```sh
corridorlab project replace-experiment investigation --experiment "pair:transaction-grid:parameter_a=deadline_hours;values_a=4,8;parameter_b=send_amount;values_b=100,200"
corridorlab project run investigation --experiment pair
```
Repeat `--experiment` to replace several definitions at once. Each name must already exist and appear only once in the request. The CLI validates the batch against the current routes before saving. A rejected batch leaves the manifest unchanged. Experiment order stays the same.

When adding experiments, choose a route parameter such as `fx_rate` for sensitivity or stress grids and a transaction parameter such as `deadline_hours` for transaction sweeps or grids. Each grid needs two different parameters. The CLI rejects the whole batch if any axis is invalid. The desktop checks the same choices before adding an experiment. Older projects still open so you can remove or replace an invalid saved experiment.

For `deadline-target`, the probability may be zero or one or any value between them. For `resolution-quantiles`, supply 1 to 64 distinct probabilities greater than zero and at most one. Both the CLI and desktop check those limits before adding an experiment. Each probability produces one row per route. The CLI and desktop check the 512-row limit before saving the experiment. Eight routes fit all 64 probabilities. Nine routes fit at most 56.

Each sweep or grid axis accepts up to 64 distinct values. New grids must also fit within 512 combinations for a single route. For example, a 27 by 19 grid needs 513 rows per route and cannot be saved. When creating a project or adding an experiment, the CLI and desktop check the row count across the current routes. Embedded routes take precedence over a separate saved selection. A 16 by 16 grid with two routes uses exactly 512 rows. A 16 by 17 grid with those routes needs 544 rows, so the whole batch is refused. Execution checks the total again in case the route selection has changed.

Every input a manifest names must resolve inside the project directory when the project loads, just as `project create` requires. A junction or symlinked directory that leads out of the project, or (on Windows) a drive-relative reference such as `C:outside/scenario.json`, is reported as a problem and the input is not used.

**Concurrent saves.** The CLI and desktop **Save Project As...** publish each copied input file and, last, the completed manifest. Each file becomes visible under its destination name only if the name is free. A save that encounters a claimed name reports a collision. Windows uses a same-volume rename. On POSIX, creating a new project requires a destination filesystem that permits hard links. If the filesystem refuses the link, creation fails.

If creation fails, Corridor Lab cleans up its temporary staging files and leaves all published files and directories in place. Another editor or project may already be using them. The error lists the paths this save published. After correcting the error, choose a new empty project directory and retry with the original inputs or the retained copies you want to use.

**Changes on disk.** Before **Save Project As**, the desktop checks the scenario file against its loaded bytes and the selected route file or folder against the routes loaded earlier. If these changed, the save stops before copying files. Restore the original inputs and retry to keep your current edits, or save any drafts you need before loading the revised scenario or selecting the new routes. In-memory edits and applied variants alone do not trigger this warning.

**Saved routes.** When the project scenario embeds no routes (no `routes` key, or an empty list) and the project saves a route selection with `--routes`, every project command (`run`, `run-variants`, `compare-variants`, `show-variant`, `add-variant`) and the desktop after **Save Project As** or **Open Project...** analyse the scenario with those saved routes, in file-name order for a folder. This is the layout of `examples/fictional-corridor`, whose `scenario.json` keeps its routes in `routes/`. The scenario file itself is never rewritten, the merged scenario must pass every scenario rule (unique route IDs, the route budget), and a scenario that embeds routes keeps using exactly those, as before.

**Project evidence.** `project run`, `run-variants`, `compare-variants` and `show-variant` accept `--evidence FILE`. The evidence document embeds the report, names the manifest's relative scenario path (and the saved routes when they stand in for embedded ones) and the manifest path, and lists every manifest input under `inputs.project_inputs` with its label, relative path, SHA-256 and folder flag, as verified when the project loaded. `--output` and `--evidence` are both checked against every project input, the project directory and each other before anything is computed or written. Evidence is written after the report, also when some items are unresolved (the command still exits 2). The desktop **Export Evidence...** uses the scenario, routes, manifest and input list from the analysis that produced the displayed report. A portfolio batch uses the scenarios and embedded routes in its scanned folder, so its evidence omits the open project’s manifest and input list. After **Save Project As**, rerun a project analysis to cite the copy. A standalone report keeps its original scenario and has no `project_inputs` key even if you save a project before exporting.

**Accepting deliberate edits.** After you edit an input on purpose (a corrected fee, a new route file), `project validate` reports it as changed since the project was saved. `corridorlab project refresh DIR --input LABEL [--input LABEL ...]` accepts the edit explicitly. Labels are `scenario`, `routes`, `baseline`, and `variant:NAME` for a file variant. Each named input must still be present, resolve inside the project, and pass its own validator (the scenario loader, or the route loader for routes); when saved routes stand in for embedded ones, the merged scenario must pass too. The new SHA-256 values are written only when every named input passes and the project then loads with no problems; otherwise the command exits 2, lists every blocking problem (including unnamed inputs that are still modified or missing), and leaves the manifest byte-identical. Each label prints `refreshed` with the old and new 12-character digest prefixes, or `unchanged`; a manifest whose named inputs are all unchanged is not rewritten. Derived variants that no longer apply to a refreshed scenario are named as warnings and kept. Refreshing the scenario or routes also warns about each saved sweep, grid or resolution quantile experiment over budget, using the routes that will actually run. Refresh keeps those definitions so you can correct them with `project replace-experiment`. Refresh validates content, which `project create` does not: it is the stricter, explicit acceptance. It never rewrites, moves or deletes an input, and never touches an input you did not name.

## Scenario variants

Run `corridorlab project open DIR` to see each derived variant, its direct base and whether its full chain can run against the current inputs. An unresolved variant appears with its reason. Opening a valid project still succeeds so you can repair cases individually.

If a route was renamed during refresh, update the saved definition with `corridorlab project replace-variant DIR --variant fee --changes "route.NEW_ID.fixed_fee_send=2.00"`. Supply the **complete** replacement set of changes. The command keeps the existing base unless you pass `--base`. It refuses file variants, unknown names, cycles, invalid cases and changes that would break other working cases. It warns if more repairs remain. Run `project compare-variants DIR` again after repair.

In the desktop app, the first successful **Apply Variant** on a standalone scenario or demo keeps the inputs you started with, including earlier transaction edits. Switching variants uses those same inputs. Choose another variant as the base to combine changes deliberately. **Validate and Use** replaces the standalone base with your edited JSON. **Save Project As** switches variants to the saved project inputs.

A saved variant named `scenario` can be selected and compared by name. In a variant’s `base` field, `scenario` always refers to the project’s original input. Comparison and robustness reports label the original separately when a variant shares its label.

Inside a project, `corridorlab project add-variant DIR --variant tight --changes "transaction.deadline_hours=1;route.ROUTE_ID.fixed_fee_send=2.00"` derives a named variant from the project scenario: only the declared transaction fields (send amount, deadline, volume) and declared route fields (rate, fees, spread, liquidity) change, and every other declared field is preserved. The variant is saved only when the project scenario validates and the derived scenario does too, the same check the desktop **Save Variant...** applies, so a negative amount or a route the scenario does not have is refused with exit 2 and the manifest unchanged. A variant may instead derive from another saved variant with `--base NAME`, building a chain materialized in dependency order; missing bases, self-reference, and cycles are rejected. `project show-variant DIR --variant tight` shows the cumulative assumption diff — exactly what changes, with declared base values — before any result is shown. It prints Markdown by default; `--format json` or an `--output` path ending in `.json` gives JSON (`CORRIDOR_LAB_FORMAT` is not consulted for this command). `project compare-variants DIR [--variant ...]` presents route performance across the declared variant set (recipient outcomes, sender costs, deadline probability, tail hours, and guardrail satisfaction when an objective is declared) with currencies and units explicit; variants are declared cases, not forecasts, and no composite score is computed. `project run-variants DIR --experiment NAME [--experiment NAME ...] [--variant ...] [--include-base]` runs the selected experiments for each variant. Experiments follow manifest order within each case. Requested variants follow first selection order. Repeated names count once. Use `--include-base` to put the original scenario first in the report and its evidence. If a selected variant is named `scenario`, the original appears as `Base scenario (scenario)`. Select at most 64 case and experiment pairs per run, including any base rows. An unknown name or an oversized selection leaves existing output and evidence untouched. The desktop exposes the same actions in the Investigate tab, including **Save Variant...** with a Base selector for chaining, and applied variants stay in-memory, unsaved, and clearly labeled.

## Target and constraint analysis

`corridorlab target-search scenario.json --parameter send_amount --values 50,100,200 --constraint "expected_sender_cost_at_most=20" --constraint "probability_by_deadline_at_least=0.8"` evaluates every declared candidate against every declared constraint for each embedded route. Results name the smallest tested feasible value per route, list constraint failures with observed values and thresholds, mark invalid candidates honestly (fixed recovery amounts do not scale with the send amount, so small candidates can be structurally invalid), and mark routes whose tested set contains no feasible candidate as `unreachable_within_tested_set`. Supported constraints: `expected_sender_cost_at_most`, `expected_recipient_amount_at_least`, `probability_by_deadline_at_least`, `tail_completion_time_hours_at_most`. The search is exhaustive over the explicitly declared values only; the smallest tested feasible value is not a mathematical optimum.

Add `--respect-guardrails` to require every probability floor and tail limit in the scenario objective alongside your explicit constraints. Guardrail rows identify which rule excludes a choice. The command refuses this option if the scenario defines no guardrails.

Add `--nearest-current` to find the least change from the transaction you already have. The `nearest` rows show the tested value, original input in `threshold` and signed change in `observed`. A deadline of 6 hours with feasible choices of 5 and 7 returns both, with adjustments of −1 and +1. A feasible unchanged value wins outright. Only feasible values qualify. With repeated `--shared-route`, a separate row or tied pair covers the intersection. Both flags work independently.

When the current transaction is your reference, use `--constraint expected_sender_cost_at_most=baseline`. Each route gets its own cap from the original scenario. The original amount can be outside the tested list. You can mix numeric and baseline limits, including `expected_recipient_amount_at_least=baseline`. The report shows the numeric threshold and its source.

To choose one amount that works across multiple routes, repeat `--shared-route` with distinct embedded IDs.

```sh
corridorlab target-search scenario.json --parameter send_amount --values 50,90,100 \
  --constraint expected_sender_cost_at_most=baseline --shared-route alpha --shared-route bravo
```

Replace alpha and bravo with route IDs from the scenario. Each shared row identifies the routes that failed or could not evaluate that amount. JSON lists the common amounts in numeric order under `shared_values`. The command writes the full report and any requested evidence, then exits 1 if the list is empty. Unknown, repeated or fewer than two IDs exit 2 before output. Shared rows count toward the 512-row limit.

`corridorlab robustness-review a.json b.json ... --constraint "..."` reviews constraint satisfaction across two or more supplied scenarios. Routes are reported per scenario with observed values, and each route's first failing scenario is named. Summary rows give the evaluated and supplied scenario counts. A failure stays false even when coverage is partial; without a failure, partial coverage is unknown (JSON null), not a pass. Scenarios must share currencies, precisions, and rounding. Scenarios are declared cases, not forecasts, and no completeness claim is implied. Both commands support all tabular formats and protected `--output` paths. In the desktop Investigate tab, **Target Search** covers declared candidates and **Robustness Across Project Scenarios** uses the project's base scenario and derived variants as the declared case set.

If a different fallback may serve each scenario, use `--min-passing-routes 2` to require two distinct routes per scenario.
Each route must pass every declared constraint to count once. The `passing_routes` rows list their IDs, the count and any shortfall.
An empty scenario counts as zero. A shortfall exits 1. This gate accepts 1 through 64 and works alongside `--require-route`.
Each scenario summary uses one row of the report budget.

To see how close each route came to its limits, add `--worst-margin`. Positive margins are spare capacity,
zero meets the bound exactly and negative values are misses. For an upper limit the margin is limit minus observed.
For a floor it is observed minus limit. Each constraint uses its own units. All ties for the smallest margin
are marked for that route and constraint. Check evaluated and supplied counts because missing routes have no margin.

For an automated route decision, add `--require-route ROUTE_ID` once per required route. Exit 0 means every named route met all constraints in all supplied scenarios. A failing or partially covered route exits 1 and the command still writes the full report. In saved reports, the summary row for each required route records its result as `pass`, `fail`, or `incomplete`. A route absent from any scenario has a `first_missing_scenario` in its summary, even if the same route also failed a constraint elsewhere. JSON reports and their evidence bundles also record the overall `route_gate_passed` decision. An unknown or repeated route ID exits 2 before writing output.

## Start outside a checkout

After installation, `corridorlab init --output fictional.json` creates a complete, deterministic synthetic scenario with two embedded routes. It refuses an existing file and requires an existing parent directory. Then run `corridorlab evaluate fictional.json`, `corridorlab transaction-sweep fictional.json --parameter volume_per_period --values 10,100,1000`, or open the file in the GUI. This starter does not fetch data or require repository fixtures.

Report output paths cannot replace a scenario, baseline, or route input, including aliases. Reports from route-folder comparison or batch evaluation must be written outside the corresponding input directory so subsequent runs cannot ingest their own outputs.

### Distribution diagnostics

Run `corridorlab COMMAND examples/fictional-corridor/embedded-scenario.json`.
All twelve reports support JSON, CSV, Markdown, HTML and optional evidence files.

Use `unresolved-outlook --at-hours 2` to condition on transfers still unresolved
at hour two. Completed deliveries and recoveries at that instant have left
the group. A recognized failure awaiting recovery remains in it. Read the
conditional probabilities and average remaining hours alongside the unresolved
mass. When that mass is zero all conditional measures are null.

Use `recovery-target --amount 10` to find when cumulative expected recovery
reaches 10 units of sender currency. Each failure contributes its recovery
amount times its probability at recovery completion. A zero target is met
at hour zero. A target above the total is unreachable. This expected value
does not guarantee cash for any individual transfer.

| Command | Question answered |
| --- | --- |
| `delivery-latency` | Among deliveries, what is the mean and requested latency quantile? |
| `failure-latency` | Among failures, when is failure recognized? |
| `recovery-lag` | Once a failure is recognized, how long does its declared recovery take? |
| `loss-tail` | What is the average unreturned principal in the worst probability mass? |
| `delay-tail` | How long do the slowest final resolutions average? |
| `resolution-spread` | How variable is resolution time across all states? |
| `unresolved-outlook` | How long might unresolved transfers still take and what share deliver by the original deadline? |
| `recovery-target` | When does expected recovery cash first reach the requested amount? |
| `deadline-states` | How much probability is delivered, resolved in failure, in recovery, or unknown at cutoff? |
| `overrun` | How much delay beyond cutoff comes from success versus failure? |
| `recovery-cash` | How much expected sender-currency recovery arrives by cutoff versus afterward? |
| `loss-attribution` | Which states contribute the most to expected principal loss? |

For the first three add `--probability 0.95` for a conditional 95th percentile.
For either tail command use e.g. `--probability 0.05` for the worst 5%, not 95%.
The calculation takes only the needed fraction of a state at the boundary.
A missing conditional population is null, not zero. These are model diagnostics, not live estimates.
