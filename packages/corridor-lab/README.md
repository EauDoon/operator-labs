# Corridor Lab

Corridor Lab compares declared, fictional cross-border payment routes using
deterministic cost, timing, liquidity, and failure assumptions. It is an
offline scenario engine, not a live pricing service or provider recommendation.

All bundled entities, currencies, rates, fees, probabilities, and timings are
synthetic. Do not use real customer, account, transaction, or provider data.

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
For an explicitly mapped move, only the old path prefix of an unresolved
diagnostic is updated for comparison. A different error still counts as a change.
The current evaluations determine the exit status. The third command only
evaluates the prior unresolved paths. Its status covers those paths alone.
It counts omitted files in the current scan and refuses missing retry targets
or a baseline with no outstanding errors. Keep the original full report.
A partial retry cannot serve as the next baseline.

Each result is deterministic. JSON reports are canonical, UTF-8, sorted-key
documents with an LF terminator. Compare, evaluate, sensitivity, and
stress-grid also accept `--format csv` or `--format markdown`. Pareto and batch
accept JSON or Markdown but not CSV. Use `--output FILE` to write a report, and
`--evidence FILE` to additionally write a self-explaining evidence document
(the report verbatim plus the tool version, analysis identity, declared input
sources, and standing limitations). The input sources name every scenario a
robustness review read, the baseline of a `diff`, and the directory a `batch`
scanned. Evidence paths keep the same input-collision protection as reports,
and both destinations are checked before anything is written. If `--format` is
omitted, it is inferred from `--output` (`.json`, `.md` / `.markdown`, `.csv`)
or from `CORRIDOR_LAB_FORMAT`; otherwise JSON is the default. An explicit
`--format` always wins. `CORRIDOR_LAB_FORMAT` only sets a report default:
`project` subcommands that print no report ignore it.

## Review a Pareto shortlist

```text
corridorlab pareto examples/fictional-corridor/embedded-scenario.json --eligible-only --explain-dominance --format markdown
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

A study models one fictional transaction and a population of cases with declared
weights. Each policy assigns one route to every case. The input file embeds its
baseline, so a study can be reopened in a different folder or reviewed offline.

```text
corridorlab init --output fictional.json
corridorlab study init fictional.json --output study.json
corridorlab study split study.json --case stress --new-case outage --weight 0.1 --output cohort.json
corridorlab study transfer cohort.json --case outage --route fictional-gui-linked-instant --from on-time --to failed-recovered --mass 0.2 --output shocked.json
corridorlab study assign shocked.json --policy proposed --case control --route fictional-gui-linked-instant --output design.json
corridorlab study materialize design.json --case outage --output outage.json
corridorlab evaluate outage.json
corridorlab study compare design.json
corridorlab study switch design.json --current current --proposed proposed --limit 1
corridorlab study seal design.json --current current --proposed proposed --limit 1 --output decision.json
corridorlab study replay decision.json
```

The starter makes two equally weighted copies of your embedded scenario. The
current policy uses its first route and the proposed policy its last. Splitting
a case preserves its assignments and total population weight. Transfers apply
in declared order and keep every outcome's probability positive. To add another
policy, copy a complete assignment map under a new name in the study JSON.
All authoring and packet commands write to a new file. An existing file at the
destination causes exit 2 and leaves earlier revisions available for recovery.

Comparison applies the model before display rounding. A policy must meet every
case's guardrails to enter the ranking. Each row shows its route, unrounded
objective, weight, weighted contribution and any failed guardrails. A switch
budget counts cases regardless of weight. The model first switches cases where
the proposed route repairs a failure, ordered by weighted objective improvement.
It spends remaining slots on positive gains between eligible routes. Equal
gains use case ID order. The signed change is the new objective minus the current
one, so a negative change improves a cost-minimizing objective.

A packet carries the authored design, a switch plan, and SHA-256 fingerprints of
the design and full comparison. Replay recomputes all three using the local
model. Fingerprints support reproducibility. Authorship requires a separate
trusted record. These results describe a declared synthetic population.

**Migration.** Existing v1 files and projects retain their entry points. Use
`study init` with an embedded v1 scenario containing an objective and guardrails.
For a scenario using external route files, first embed those route definitions
under `routes`. Export any study case with `study materialize` to run an existing
v1 analysis. Study limits are 32 cases, 24 policies, 16 transfers per case and
8,192 case/outcome evaluations. Study and decision files are limited to 1 MB.

### Evaluate a frozen policy on a holdout

After sealing a decision, author a separate fictional cohort. For example, extend
the preceding workflow by modeling a higher failure probability on the route
selected for the outage. The decision packet and training files stay available
for later replay.

```text
corridorlab study transfer design.json --case outage --route fictional-gui-tokenized-deposit --from on-time --to failed-recovered --mass 0.22 --output holdout.json
corridorlab study holdout decision.json --design holdout.json
```

The command verifies the original packet first. It evaluates its selected routes
and its original incumbent with the holdout's routes, transaction assumptions,
case weights and outcome transfers. The holdout's own candidate policies have no
effect on either set of assignments. The currency pair, objective and guardrails
must agree between datasets so that the assessments use the same units and rules.

Case IDs match by default. If the holdout uses different IDs, pass
`--mapping mapping.json` with an object mapping each test case ID to a training
case ID, such as `{"overnight":"outage","regular":"control"}`. Multiple test
cases can use the same training assignment. Every referenced route must exist
in the holdout. Both policy scores show each route, weight, objective contribution
and guardrail result. Positive signed advantage favors the frozen decision for
either objective direction.

Exit 0 means the frozen routes meet all holdout guardrails and match or beat
an eligible incumbent. Exit 1 means at least one guardrail failed or an eligible
incumbent performed better. Exit 2 means the inputs could not be compared.
An optional `--output NEW.json` preserves a completed assessment, including
a regression, in a new file. The report fingerprints both designs and the
frozen plan. The datasets are operator-declared simulations. The tool cannot
establish their statistical independence.

Version 2.1 also replays 2.0 decision packets produced by the Python API with
native integer model inputs. Recovery verifies the packet's original SHA-256.

### Allocate a bounded transaction period

A capacity plan declares a whole number of fictional transactions per case,
a maximum number of transactions each route can serve in the same period, and
the allowed routes in each case. Begin with the two-case `study.json` from
the weighted policy example.

```text
corridorlab study capacity-template study.json --output capacity.json
corridorlab study allocate study.json --capacity capacity.json
```

The template gives each case one transaction, gives each route one slot, and
allows all routes. Edit those declarations to reflect the period you want to
model. Case weights from the policy comparison are superseded by explicit
transaction counts. The solver uses the scenario's original per-transaction
cost, recipient value and guardrails. In particular the declared volume used
to calculate liquidity carrying cost stays fixed within both allocations.

To test an independent demand change, save the following as `surge.json`.

```json
{"version":"corridor-lab.demand-shock/v1","demand":{"control":3,"stress":1}}
```

```text
corridorlab study allocate study.json --capacity capacity.json --shock surge.json --output surge-result.json
```

Under the built-in two-route example, the baseline serves 2 of 2 and the surge
serves 2 of 4. The completed report is written with exit 1. It lists each
case's allocation and unserved count, guardrail rejections, and each route's
used and remaining capacity. `no_eligible_route` identifies an unmet case
with no permitted route passing its guardrails. `capacity_limited` identifies
an unmet case with an eligible route whose capacity the allocation cannot use
to serve another transaction.

The solver maximizes total service first. Among all allocations serving that
many transactions it maximizes total expected recipient amount or minimizes
total expected sender cost, as declared in the study. It can reassign an
earlier case to reach this result. Equal solutions use stable case and route ID
ordering. The objective covers served transactions only. The shock is optimized
afresh using the same route capacities and allowed lanes. Its delta compares
period totals, which may include different numbers of served transactions.

Counts and per-run demand totals range from 0 to 4,096. The largest demand total
times the number of declared case/route lanes may be at most 2,000,000. Include
all case and route IDs even when their count is zero. An empty allowed-route
list models a disconnected case. Exit 0 means all requested demand was served
in all runs. Exit 1 identifies a completed shortfall, and exit 2 an invalid or
unwritable request. Output files are create-only.

### Minimum route expansion

A practitioner who has observed a shortfall in `study allocate` needs to know
which routes can absorb it and how many extra transactions they must support.
Start with the original fictional study and capacity plan, a separately declared
demand shock if relevant, and explicit case minimums and upper bounds for each
route's expansion. Keep the study's guardrails and allowed lanes.

Consider two cases with one exclusive eligible route each. Each route initially
holds one slot. If the service minimums are two transactions for the first case
and one for the second, exactly one extra slot on the first route must suffice.
Zero extras, an extra on the second route, or a two-slot minimum falsifies the
plan. If the first route cannot expand, the same request is infeasible. A saved
result must also verify from the moved primary inputs, and a changed allocation
in that result must fail verification.

Using the two-case built-in `study.json` and the `surge.json` above (3 control,
1 stress), save this capacity plan as `exclusive.json`.

```json
{
  "version": "corridor-lab.capacity/v1",
  "demand": {"control": 1, "stress": 1},
  "route_capacity": {"fictional-gui-linked-instant": 1, "fictional-gui-tokenized-deposit": 1},
  "allowed_routes": {"control": ["fictional-gui-linked-instant"], "stress": ["fictional-gui-tokenized-deposit"]}
}
```

Save the commitments and permitted increases as `targets.json`.

```json
{
  "version": "corridor-lab.service-targets/v1",
  "minimum_service": {"control": 2, "stress": 1},
  "max_additional": {"fictional-gui-linked-instant": 1, "fictional-gui-tokenized-deposit": 2}
}
```

```text
corridorlab study expand study.json --capacity exclusive.json --targets targets.json --shock surge.json --output expansion.json
corridorlab study expand study.json --capacity exclusive.json --targets targets.json --shock surge.json --verify expansion.json
```

The original capacity serves 2 of the 3 promised transactions. At least one
additional slot is necessary because each slot can serve one transaction.
The result adds one linked-instant slot and assigns it to control. Three of
four total requests are served, meeting both commitments. If control cannot
expand, change its route's maximum to zero in a new targets file and run again.
The maximum attainable target service falls to 2/3 and the new receipt reports
`infeasible`. Restoring the original bounds reproduces the feasible result.

`base_target_service` measures how many committed transactions fit in current
capacity when those commitments take priority. Subtracting it from `target_total`
gives the reported `slot_lower_bound`. The planner uses whole-transaction
flow with separate existing and additional capacity on each eligible route.
It maximizes target service, minimizes additions and then uses the study's
economic objective to choose among target assignments. For a feasible solution,
`minimum_additional_slots` attains the lower bound. Within the chosen expansion,
the full-demand allocation preserves the case minimums, maximizes service, and
optimizes the declared objective. Other equally small expansions can differ in
how much noncommitted demand they serve. A feasible zero-slot solution can still
require moving existing capacity from one case to another.

An infeasible receipt has no proposed additions or expanded allocation.
`target_shortfalls_at_bounds` shows the shortfalls of one maximum-service
assignment. With shared routes, a different assignment can move a shortfall
between cases. Limits apply to whole transactions per period. Slot costs are
uniform, each upper bound is nonnegative, and total per-route expanded capacity
must fit the 4,096-slot capacity contract. Minimums cannot exceed effective
demand. All case and route IDs must be specified.

Planning returns 0 for feasible, 1 for infeasible and 2 for invalid input.
`--output` creates a new receipt for either completed result. A peer can move
the four primary input files and the receipt, then run the same command with
`--verify`. Verification returns 0 for a faithfully recomputed result, including
infeasibility, and 2 for changed inputs or a changed receipt. The receipt binds
the original study, capacity plan, targets and optional shock by their normalized
content. Its fingerprints support reproducibility and do not authenticate authorship.

### Stress-test a fixed expansion

Once a planner has chosen the routes to expand, test those exact slots against
another fictional period. The acceptance case uses the original study, capacity
plan, training shock, targets and verified receipt from the example above.
A held-out period reverses the demand mix and declares new service commitments.
With one slot on each exclusive route and a previously committed extra slot on
linked-instant, promises of one control and two stress transactions must miss
one stress transaction. Replanning could put a slot on tokenized-deposit and
serve all three. Reporting that result for the original investment would
invalidate the assessment. If linked-instant closes for the period, neither
its original slot nor its expansion can serve a transaction.

Save the held-out period as `later.json`. Include every original case in
both count maps and list each closed route once.

```json
{
  "version": "corridor-lab.expansion-holdout/v1",
  "demand": {"control": 1, "stress": 2},
  "minimum_service": {"control": 1, "stress": 2},
  "unavailable_routes": []
}
```

```text
corridorlab study stress-expansion study.json --capacity exclusive.json --targets targets.json --shock surge.json --receipt expansion.json --holdout later.json --output later-report.json
```

This command returns 1 and saves the completed shortfall report. Both
`baseline.target_served` and `with_expansion.target_served` are 2 of 3.
The fixed linked-instant addition has zero incremental benefit in this period.
The extra linked-instant slot remains idle while one stress transaction is
unserved. To test the outage, add `"fictional-gui-linked-instant"` to
`unavailable_routes` in a new file and rerun against the same receipt. Only
one of three commitments can then be served.

The command recomputes the training receipt from the original study, capacity,
targets and optional training shock. It accepts a feasible receipt, including a
zero-addition decision. The two arms share the held-out demand, minimums,
closures, original eligibility rules and economics. Each open route keeps its
original capacity in the baseline arm and gains exactly its previously
recommended slots in the expansion arm. Closed routes have zero capacity in
both. Assignments may change. Each arm serves as many commitments and
transactions as possible, using the study objective to break ties. A per-case
shortfall is one optimal assignment's outcome. Equally good assignments can
leave a different case short.

Exit 0 means every held-out minimum was met with the fixed decision. Additional
uncommitted demand can still be unserved. Exit 1 records an unmet commitment.
Exit 2 identifies invalid inputs, a stale or infeasible training receipt, or
an unwritable output. Supply a new destination for each report. Moving all
inputs together and rerunning produces the same report. Each report records
the verified training receipt and normalized holdout fingerprints. The period
is operator-authored, with whole-route outages for one period and the same
study cases and route economics as training.

### Purchase fixed capacity across several periods

After a chosen expansion misses a held-out commitment, a planner can use the
same fictional study and capacity declaration, the period files, slot prices
and route purchase limits to design one purchase for all of them. As an
acceptance case, start with three eligible empty routes A, B and C. Each can
gain at most one slot. A and B cost two units per slot and C costs three. One
period closes A and one closes B. Each period needs one transaction. The
individual cheapest plans use different two-unit routes. Buying C once must
serve both periods for three units. A combined four-unit purchase is too
expensive. If C cannot expand, the cheapest purchase needs one slot on each
of A and B for four units. If every eligible route is closed in a period,
that period must identify the unmet commitment even at the purchase bounds.

For a two-route replay, create `study.json` from the built-in fictional scenario
as above. Run `corridorlab study capacity-template study.json --output base.json`
to give each route one existing slot and allow both routes in both cases.
Save these bounds and prices in `prices.json`. Prices are nonnegative whole
units in one common purchasing unit of your choice. The report's `total_cost`
uses that unit. Its `currency` field labels the transaction objective only.

```json
{
  "version": "corridor-lab.slot-purchase/v1",
  "cost_per_slot": {"fictional-gui-linked-instant": 2, "fictional-gui-tokenized-deposit": 3},
  "max_additional": {"fictional-gui-linked-instant": 1, "fictional-gui-tokenized-deposit": 1}
}
```

Save this period as `morning.json`. Copy it to `evening.json` and change the
closed route to `fictional-gui-tokenized-deposit`.

```json
{
  "version": "corridor-lab.expansion-holdout/v1",
  "demand": {"control": 2, "stress": 0},
  "minimum_service": {"control": 2, "stress": 0},
  "unavailable_routes": ["fictional-gui-linked-instant"]
}
```

```text
corridorlab study provision study.json --capacity base.json --purchase prices.json --period morning morning.json --period evening evening.json --output purchase.json
```

The unexpanded routes serve 1/2 in each period. Buying one slot on each
route costs five units once and serves 2/2 in both periods. Each slot can
serve again in a later period. If the tokenized-deposit purchase cap is zero,
the morning period remains at 1/2 even at all permitted bounds. This produces
exit 1, null cost and additions, and a per-period `at_bounds` witness.
Restoring that bound to one reproduces the feasible purchase. Period labels
and normalized input fingerprints let a reviewer compare reports after moving
the files. Reordering periods has no effect.

Each route has a fixed integer price per added slot and one purchase limit.
Service eligibility, costs and currencies of the underlying transactions
come from the study. Per-period assignments can change. The solver checks
whole-slot purchases in order of total purchase cost, then slot count, then
the quantity vector in sorted route-ID order. For the chosen purchase, each
period's report shows its own service commitments, full transaction allocation
and economic outcome. Uncommitted demand can remain unserved.

Pass one to sixteen named periods. A price can range from zero to
1,000,000,000. Existing capacity plus the permitted addition on any route is
at most 4,096. The exact search discards quantities above what a route could
use for its largest eligible open-period commitment. It accepts up to 4,096
remaining purchase vectors. Multiply the vector count by the sum over periods
of `(1 + total minimum service) × (1 + eligible case/route lanes)`. A result
above 3,000,000 returns exit 2. Invalid inputs and output errors also return
2. A feasible purchase returns 0. Reports use a new destination and have a
5 MB file limit. The result covers the supplied fictional periods and prices.

### Compare purchases under a fixed budget

A plan that meets all commitments can exceed the available purchasing budget.
Compare the highest attainable coverage of the least-served case with the
largest total number of promised transactions that can be served. The purchase
stays fixed across all declared periods. A case's coverage is its served
commitment divided by the original minimum promised to that case in that period.

Consider two cases on exclusive routes A and B with commitments of four and two.
A has two initial slots and can buy two more at one unit each. B starts empty and
can buy two at two units each. With a budget of two, an investment protecting
the least-served case must buy one B slot. It serves three commitments with
both cases at one-half coverage. Maximizing volume must instead buy two A slots,
serving four commitments while B gets none. Reporting four units and one-half
coverage for the same purchase would falsify the comparison. At a budget of
six the two criteria must agree on full service.

Using the two-case built-in `study.json`, save these three files. In
`budget-base.json`, each case can use one route.

```json
{
  "version": "corridor-lab.capacity/v1",
  "demand": {"control": 4, "stress": 2},
  "route_capacity": {"fictional-gui-linked-instant": 2, "fictional-gui-tokenized-deposit": 0},
  "allowed_routes": {"control": ["fictional-gui-linked-instant"], "stress": ["fictional-gui-tokenized-deposit"]}
}
```

In `budget-prices.json`, give the first route a slot price of one and the
second a slot price of two in the same purchasing unit.

```json
{
  "version": "corridor-lab.slot-purchase/v1",
  "cost_per_slot": {"fictional-gui-linked-instant": 1, "fictional-gui-tokenized-deposit": 2},
  "max_additional": {"fictional-gui-linked-instant": 2, "fictional-gui-tokenized-deposit": 2}
}
```

In `commitments.json`, both cases promise to serve their full declared demand.

```json
{
  "version": "corridor-lab.expansion-holdout/v1",
  "demand": {"control": 4, "stress": 2},
  "minimum_service": {"control": 4, "stress": 2},
  "unavailable_routes": []
}
```

```text
corridorlab study budget study.json --capacity budget-base.json --purchase budget-prices.json --period shift commitments.json --budget 2 --output rationed.json
corridorlab study budget study.json --capacity budget-base.json --purchase budget-prices.json --period shift commitments.json --budget 6 --output funded.json
```

The first command returns 1 and saves both valid choices. Under `maximin`,
control receives 2/4 and stress receives 1/2. Under `max_volume`, control
receives 4/4 and stress receives 0/2. The `volume_tradeoff` is one promised
transaction. The second command returns 0, with four slots purchased for six
units and all six commitments fulfilled. Each report shows the money spent,
the slots bought, and a feasible route assignment and exact fraction for each
positive promise. Zero commitments have null coverage and do not enter the
minimum. If every commitment is zero, the result has full coverage and zero cost.

Add more `--period NAME FILE` pairs to compare another demand mix or outage.
Each case in each period counts separately. The quantity to allocate is the
period's service commitment, so excess uncommitted demand does not compete
for its slots. An affordable purchase is paid for once. Its slots can be
reused in later periods. The program checks exact integer allocations against
candidate coverage fractions, rounding each required case count upward. For
each fixed purchase, it finds the greatest minimum fraction across all positive
commitments, and the largest total number of committed units served. Either
ordering can be selected for inspection in the report. A wholly unreachable
promise fixes the minimum fraction at zero, so total service decides among the
remaining alternatives.

After the two service criteria, ties favor lower spend, fewer slots, then the
lexicographically smallest quantity vector in sorted route order. Within a
chosen purchase, allocations meet its common coverage guarantee and maximize
promised volume, then optimize the study's transaction objective. The report's
`currency` labels that economic objective. Budget and slot prices share the
operator's purchasing unit.

Budgets are whole units from zero to 10¹⁵. The original 16-period and
5 MB output limits apply. This search admits at most 4,096 affordable
purchase vectors after excluding redundant quantities. Its work estimate
multiplies the period-work sum used by `provision` by the affordable vector
count and one plus the maximum binary-search probes for the distinct attainable
fractions. Estimates above 3,000,000 and other invalid requests return exit 2.
Create a new report path on each run. Moving the original files and rerunning
with the same named periods reproduces both choices.

### Audit a procurement schedule

Before choosing whether to fund an order this period or next, replay the
operator's actual proposed quantities in chronological order. The original
fictional study, capacity, prices and service-period files supply the same
route assumptions as the budget comparison. A separate schedule records
funding releases, orders and delivery lead times.

Consider an empty route priced at two units with a one-period lead time.
Two periods each promise one transaction on that route. Buying one slot
in the first period must serve zero transactions in the first and one in the
second. Moving the same order to the second period must leave both commitments
unserved and one paid slot in transit. If each period contributes only one
funding unit, an order submitted in the first must be rejected and remain
unplaced until the operator explicitly orders again.

Use `study.json`, `budget-base.json` and `budget-prices.json` from the budget
example above. The tokenized-deposit route starts empty and costs two units
per added slot. Save this period file as `one-promise.json`. The command below
uses it for two distinct named periods with identical assumptions.

```json
{
  "version": "corridor-lab.expansion-holdout/v1",
  "demand": {"control": 0, "stress": 1},
  "minimum_service": {"control": 0, "stress": 1},
  "unavailable_routes": []
}
```

Save the funding and actual orders as `schedule.json`. Stage order in this
array determines chronology. The command-line order of the period files has
no effect.

```json
{
  "version": "corridor-lab.procurement-schedule/v1",
  "lead_periods": {"fictional-gui-linked-instant": 0, "fictional-gui-tokenized-deposit": 1},
  "stages": [
    {"period": "first", "funds": 2, "order": {"fictional-gui-linked-instant": 0, "fictional-gui-tokenized-deposit": 1}},
    {"period": "second", "funds": 0, "order": {"fictional-gui-linked-instant": 0, "fictional-gui-tokenized-deposit": 0}}
  ]
}
```

```text
corridorlab study procurement study.json --capacity budget-base.json --purchase budget-prices.json --period first one-promise.json --period second one-promise.json --schedule schedule.json --output timeline.json
```

This replay spends two units in the first stage. Its `service.target_served`
values are 0 and 1, so the report records `first` in `missed_periods` and the
command returns 1. To test a later purchase, copy the schedule and move the
tokenized-deposit quantity of one to the second order. Keep the funding dates
and price fixed. The two service counts are now 0 and 0. The report lists the
accepted order in `pending_deliveries`, due in stage 3. Append a third named
period and an empty order to see the slot arrive. Earlier stage rows reproduce
unchanged.

Each stage starts with the previous cash balance and credits the stated funds.
The complete order must fit both the available balance and the remaining
per-route purchase bounds. Accepted orders are paid once and consume their
purchase limits immediately, including slots still in transit. A rejected
batch leaves all of its requested slots unpurchased and all of its cash
available. The report lists each applicable reason. A later stage can contain
an explicitly submitted new order. An all-zero order records `none`. A
positive-quantity free order can still be accepted or rejected at the cap.

Delivery occurs at the one-based order stage plus the route's lead time. A
zero lead delivers before service in that stage. Closing a route reduces its
usable capacity to zero in the period, while its paid order can still arrive
on time. After reopening, original and installed capacity are both available.
`installed_by_route` counts arrived additions. Per-route capacity in the
stage allocation includes original slots and applies closures. A stage's
report includes the order decision, cash before and after, arrivals, and
service by case and route under the study's guardrails.

Supply each of the one to sixteen declared periods exactly once in the stage
list. Use every route ID in each order and the lead-time map. Funding releases
are whole purchasing units from zero to 10¹⁵ per stage, leads are zero to
sixteen periods, and requested quantities are zero to 4,096 per route per
stage. These fictional orders have fixed prices, deterministic arrival times,
and no cancellations or refunds. Positive uncommitted demand can remain
unserved even when every promise is met. Exit 0 means all orders and service
commitments cleared, including any normally pending deliveries. Exit 1 saves a
completed audit with a declined order or missed commitment. Exit 2 indicates
invalid inputs or an output error. Output is create-only with a 5 MB file limit.

### Repair an order schedule within authorized dates

After the procurement audit identifies a declined order or a service shortfall,
a planner can look for the smallest timing change that clears every stage.
The original study, capacity, purchase terms, named periods and authored
schedule remain the primary inputs. A separate file declares when each movable
order may be submitted. Keep every order batch intact, every funding release
on its original date and the same service promises.

For an acceptance case, start two empty routes A and B with zero lead, one
permitted additional slot each, and prices of one and two. Three stages release
one, two and zero funding units. The first stage promises A service, while
the middle and last promise B service. The original first order buys B and the
middle order buys A. A clear repair must swap both orders. Moving just one
would collide with the other. If the B order stays pinned to the first date,
no allowed repair can clear all the stages. A reviewer must be able to replay
the repaired file with the existing procurement audit.

For a two-period replay, use the preceding procurement example's study,
capacity, prices, and `one-promise.json`. Copy the original schedule to
`late.json`. Set the tokenized-deposit order to zero in the first stage and
one in the second, keeping the first stage's funding release of two. In this
case only the second period has a service promise. Save the first period as
`setup.json`.

```json
{
  "version": "corridor-lab.expansion-holdout/v1",
  "demand": {"control": 0, "stress": 0},
  "minimum_service": {"control": 0, "stress": 0},
  "unavailable_routes": []
}
```

Save the allowed dates in `windows.json`. The key `second` identifies the
positive order by its original stage. Dates refer to positions in the
schedule's stage array. An omitted batch stays on its original date.

```json
{
  "version": "corridor-lab.order-windows/v1",
  "windows": {"second": {"earliest": "first", "latest": "second"}}
}
```

```text
corridorlab study reschedule study.json --capacity budget-base.json --purchase budget-prices.json --period first setup.json --period second one-promise.json --schedule late.json --windows windows.json --output decision.json
corridorlab study reschedule study.json --capacity budget-base.json --purchase budget-prices.json --period first setup.json --period second one-promise.json --schedule late.json --windows windows.json --write-schedule repaired.json
corridorlab study procurement study.json --capacity budget-base.json --purchase budget-prices.json --period first setup.json --period second one-promise.json --schedule repaired.json
```

The original audit misses the second period. Moving that one order forward
from the second stage to the first spends the same two units and delivers before
the promise falls due. The decision reports one changed batch and a total
distance of one stage. The last command audits the exported procurement file
and returns `clear`. To test the authorization boundary, use an empty
`windows` object in a new file. The only allowed placement misses the
commitment, so the report is `infeasible` and there is no schedule to export.
Existing schedules and reports can be moved to another directory and replayed.

Each inclusive window must contain the original stage. The planner can exchange
occupied order dates. Each positive-quantity batch keeps its route quantities
together and occupies a distinct date. The original prices, leads, period order,
funding releases, closures and service minimums still apply. An eligible repair
must pass the native procurement audit with every order accepted and every
service promise met. A normally pending delivery alone can still clear.

Among clear schedules, prefer the fewest changed batches, then the smallest
sum of absolute stage shifts. Ties use the chronological destination positions
of batches in their original order. The report includes the baseline and
proposed audit summaries, the moved batches, the input fingerprints, and counts
of audited placements with financing or purchase-limit exceptions, service
shortfalls, or both. If the original already clears, it is immediately optimal.
If every authorized placement has an exception, the report records infeasibility.

`--output` saves the report. `--write-schedule` creates a standalone native
schedule for a clear result. Both destinations are create-only. Exit 0 means a
clear schedule was found, including the original. Exit 1 means the complete
permitted search found none. Exit 2 indicates an invalid request, output
failure, or a search limit. A limited search leaves the decision unresolved.
The search permits 65,536 generated partial or complete placements and 4,096
extra complete audits beyond the original. Each extra audit contributes the
sum over periods of `(1 + full demand) × (1 + eligible case/route lanes)` to a
3,000,000-unit work limit. Narrowing date windows can reduce this work.

### Reconcile recorded deliveries against a procurement schedule

After a schedule clears its planning audit, the receiving operator needs
to check which paid slots actually arrived by the end of a particular stage.
Use the study, capacity, purchase terms, periods and native schedule from
planning, plus a fictional receiving journal. Each receipt identifies a single
accepted order and route. A saved report lets the next reviewer check the
previously reconciled history before recording later deliveries.

An empty route orders two slots at the first stage with a one-stage lead. The
next two stages each promise two transactions. If one slot is received when
due and the other one stage later, the plan promises two each time but the
receiving ledger must serve one and then two. At the earlier cutoff one
already-paid slot is overdue. At the later cutoff the line closes, and the
earlier missed promise is still visible. A receipt on another order of the
same route cannot settle this line.

Use the two-case built-in `study.json` and the previous examples'
`budget-base.json`, `budget-prices.json` and `setup.json`. The tokenized-deposit
route starts empty, is eligible for the stress case and costs two per slot.
Save the following as `receiving-plan.json`. The order is paid in stage one,
with two slots due in stage two.

```json
{
  "version": "corridor-lab.procurement-schedule/v1",
  "lead_periods": {"fictional-gui-linked-instant": 0, "fictional-gui-tokenized-deposit": 1},
  "stages": [
    {"period":"order","funds":4,"order":{"fictional-gui-linked-instant":0,"fictional-gui-tokenized-deposit":2}},
    {"period":"due","funds":0,"order":{"fictional-gui-linked-instant":0,"fictional-gui-tokenized-deposit":0}},
    {"period":"later","funds":0,"order":{"fictional-gui-linked-instant":0,"fictional-gui-tokenized-deposit":0}}
  ]
}
```

Save the shared service period as `need-two.json` and the first receiving
journal as `due-receipts.json`.

```json
{"version":"corridor-lab.expansion-holdout/v1","demand":{"control":0,"stress":2},
 "minimum_service":{"control":0,"stress":2},"unavailable_routes":[]}
```

```json
{
  "version":"corridor-lab.receipts/v1","through_period":"due",
  "receipts":[{"id":"ticket-01","order_period":"order","route":"fictional-gui-tokenized-deposit",
               "received_period":"due","quantity":1}]
}
```

```text
corridorlab study receive study.json --capacity budget-base.json --purchase budget-prices.json --period order setup.json --period due need-two.json --period later need-two.json --schedule receiving-plan.json --receipts due-receipts.json --output due-report.json
```

The report records four units spent, planned service of 2/2 and recorded service
of 1/2 in `due`. Its `open_orders` lists the accepted order, its due stage, one
unit received and one due unit outstanding. The report ends at the named cutoff.
To receive the balance, save a cumulative journal as `later-receipts.json`.

```json
{
  "version":"corridor-lab.receipts/v1","through_period":"later",
  "receipts":[
    {"id":"ticket-01","order_period":"order","route":"fictional-gui-tokenized-deposit","received_period":"due","quantity":1},
    {"id":"ticket-02","order_period":"order","route":"fictional-gui-tokenized-deposit","received_period":"later","quantity":1}
  ]
}
```

```text
corridorlab study receive study.json --capacity budget-base.json --purchase budget-prices.json --period order setup.json --period due need-two.json --period later need-two.json --schedule receiving-plan.json --receipts later-receipts.json --previous due-report.json --output later-report.json
```

The open order now closes, and the later stage serves 2/2. The earlier missed
promise stays in the history. In each covered stage, `due_short_by_route` adds
up outstanding quantities on individually due lines. A receipt for a different
accepted order can contribute to service, but the earlier balance remains
outstanding. The `credits` list gives each ticket's stage offset from its
own agreed date. Early, on-time and late deliveries have negative, zero and
positive offsets. If a route is closed, recorded slots remain installed and can
serve after it reopens. Approved orders keep their original cash and cap usage.

The cutoff declares that the journal covers every named stage up to and
including `through_period`. The journal can contain up to 4,096 distinct
receipt IDs. Each ticket declares 1 to 4,096 whole slots on one accepted
order and route. Split deliveries use distinct IDs. The command rejects
duplicate IDs, quantities exceeding a specific line, receipts before order
acceptance or beyond the cutoff, and references to rejected orders. It also
accepts a native schedule exported by `study reschedule`.

For continuation, retain the previous report and the original primary files.
The command recomputes that report from the new journal's historical prefix
and the same study, capacity, terms, schedule and period data. Moving files and
reordering receipt records is supported. Changing an earlier record, adding a
backdated receipt, regressing the cutoff, altering the previous result or
changing a bound input returns exit 2. Repeating the identical cutoff and
journal reproduces the same report. The fingerprints and replay establish consistency of the declared records.

Exit 0 means all covered commitments were met, all submitted orders were accepted
and no due line fell short in the covered history. Exit 1 saves a completed
report with one or more exceptions, including an earlier exception that has
since been resolved. Exit 2 leaves no new report. Outputs are create-only.
Primary inputs retain the 1 MB limit. A saved report and its continuation
input both support up to 5 MB.

### Inspect received capacity before putting it into service

A receiving ticket records a declared arrival. An inspection can temporarily hold
some of that ticket's slots and release them in a later stage. Start with the
native receiving report and the same fictional study, capacity, terms, periods
and schedule. The inspection command verifies the receiving report against those
inputs before applying any holds. It preserves purchase and receiving history.

For example, in the receiving walkthrough above, `due-report.json` has one
delivered slot on ticket `ticket-01`. If that slot is held upon arrival, the
due stage can serve zero of two promised transactions. Save `due-inspection.json`:

```json
{"version":"corridor-lab.inspections/v1","through_period":"due","actions":[
  {"id":"check-1","period":"due","receipt_id":"ticket-01","action":"hold","quantity":1}
]}
```

```text
corridorlab study inspect study.json --capacity budget-base.json --purchase budget-prices.json --period order setup.json --period due need-two.json --period later need-two.json --schedule receiving-plan.json --receiving due-report.json --inspections due-inspection.json --output inspected-due.json
```

To release the slot in the later stage when the second slot also arrives, save
`later-inspection.json` with both actions and use the later receiving handoff:

```json
{"version":"corridor-lab.inspections/v1","through_period":"later","actions":[
  {"id":"check-1","period":"due","receipt_id":"ticket-01","action":"hold","quantity":1},
  {"id":"check-2","period":"later","receipt_id":"ticket-01","action":"release","quantity":1}
]}
```

```text
corridorlab study inspect study.json --capacity budget-base.json --purchase budget-prices.json --period order setup.json --period due need-two.json --period later need-two.json --schedule receiving-plan.json --receiving later-report.json --inspections later-inspection.json --previous inspected-due.json --output inspected-later.json
```

The final report shows two usable slots, an empty `held_by_receipt`, and two
transactions served in the last stage. The due stage still records zero served
after inspection and one served before inspection. `reduced_commitment_periods`
identifies stages where holds reduced the number of promised transactions
served. `missed_periods` includes every stage with a usable-service shortfall.
`receiving_exception_periods` carries forward shortfalls and rejected orders
from the physical receiving ledger. A positive hold can remain open on a clear
report if all obligations were met.

The two journals must cover the same cutoff. Up to 4,096 unique inspection
actions can each move 1–4,096 slots on a single known receipt, at or after its
arrival. Multiple holds or multiple releases on one ticket in the same stage
are additive. Opposing actions on that ticket require distinct stages. Only
slots held on that ticket can be released. Baseline slots stay available, and
route closures and case guardrails still constrain service. Each stage applies
arrivals and inspections before allocating service.

All filenames can change after a handoff. An optional earlier inspection
report binds its primary inputs, receipt history, inspection actions and
outcomes through that cutoff. Reordered records replay identically. A change
to settled history, an invalid balance or a conflicting output path returns
exit 2. Exit 1 writes a valid report with a missed commitment or receiving
exception. Exit 0 writes a clear report.


### Compare proposed releases from an inspection cutoff

Use `study clearance` before deciding which held ticket to clear in the next
stage. It replays the original receiving and inspection inputs and checks the
saved inspection report. Both proposals start with that same physical stock and
those same holds. Later orders or unrecorded receipts contribute zero new slots.
The original future demand, service promises, eligibility and route closures apply.

In the inspection example, `ticket-01` is held at the end of `due`. One slot
can be reviewed in `later`. Save these as `rules.json`, `release.json` and
`defer.json`, respectively.

```json
{"version":"corridor-lab.clearance-rules/v1","stage_limits":{"later":1},
 "tickets":{"ticket-01":{"earliest":"later","maximum":1}}}
```

```json
{"version":"corridor-lab.clearance-plan/v1","releases":{"later":{"ticket-01":1}}}
```

```json
{"version":"corridor-lab.clearance-plan/v1","releases":{}}
```

```text
corridorlab study clearance study.json --capacity budget-base.json --purchase budget-prices.json --period order setup.json --period due need-two.json --period later need-two.json --schedule receiving-plan.json --receiving due-report.json --inspections due-inspection.json --checkpoint inspected-due.json --rules rules.json --left release.json --right defer.json --output comparison.json
```

Releasing the ticket serves one of two future promises. Deferring serves zero.
Both proposals exclude the second delivery, which had yet to arrive at the cutoff.
The comparison leaves the actual inspection journal intact. To record a completed
release later, use the ordinary receiving and inspection workflows.

Every future scheduled stage needs a limit of 0–4,096 units. Unused review
capacity expires each stage. An omitted ticket stays held. A ticket's maximum
is cumulative and cannot exceed its held balance. A release must follow the
cutoff and respect its earliest authorized stage. Released slots remain usable
in subsequent open stages. The report lists commitment coverage per case per
stage under both plans and under no release. One plan dominates when it covers
at least as many commitments for every case and stage and strictly more for
at least one. If each leads somewhere, the result is a tradeoff. Equivalent
means their commitment counts agree throughout, even if their balances differ.
Any valid comparison returns exit 0. Invalid evidence, unauthorized proposals
or an exhausted horizon return exit 2 before creating an output.


## Inspect declared cost, timing, and loss

These commands require embedded routes. Use `corridorlab init --output scenario.json`
to create a self-contained fictional input, or use the bundled `embedded-scenario.json`.
All five support JSON, CSV, Markdown, and protected atomic `--output` files.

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

`corridorlab-gui` opens a standard-library Tkinter desktop interface in four
tabs sized for ordinary laptops. Start with **Load Built-in Fictional Demo**
in the Scenario tab for an immediate, installed-package demo that has no
repository file dependency. The tabs are:

- **Scenario:** scenario selector, the built-in demo, a structured transaction
  editor for send amount, deadline hours, and volume per period (empty fields
  keep declared values; exact decimal digits are preserved and never pass
  through binary floats), and the raw JSON editor with strict **Validate and
  Use** plus explicit **Save Scenario As...**. Applied edits are in-memory and
  clearly marked unsaved; rejected drafts leave the active scenario and
  current report untouched.
- **Compare Routes:** compare selected route files or folders against the
  transaction, evaluate embedded routes, show the Pareto frontier as
  separate metrics with no composite score, and run a bounded **Portfolio
  Batch** over a directory of fictional scenarios with per-file results,
  unresolved precedence, opt-in paths, and reports kept outside the scanned
  directory.
- **Investigate:** sensitivity, transaction sweep and grid, two-parameter
  stress grid, cost ledger, deadline profile, outcome ledger, guardrail
  headroom, loss profile, feasible amount, break-even check, deadline target,
  resolution quantiles, and a baseline scenario diff with explicit before and
  after direction.
- **Report:** Markdown, JSON, and CSV previews for the current report, the
  text-first **Explain Report** view (`Ctrl+H`), and **Save Report...**, one
  of only two GUI actions that write files (the other is **Save Scenario
  As...**); both require a path chosen in a save dialog. Report destinations
  that would replace a tracked input are rejected, including symlinks, hard
  links, and paths inside a selected route folder.
  After applying transaction edits or a variant, or changing route selection,
  run the analysis again to populate the cleared preview. Rejected changes
  keep the current report. Compare and Pareto retain your selected route
  file or folder through edits and variants. Choose **Use Embedded** to
  switch back. If a project's saved routes supply the scenario itself,
  applying a variant also updates those routes in memory. Exported evidence
  identifies whether the report used the selection or embedded routes.
  For portfolio batches, choose Markdown or JSON.
  Switching from CSV shows the completed batch without rerunning it.

For a checkout on Windows, double-click `CorridorLab.pyw` to launch the same
interface without installation. The GUI imports the calculation library
directly, never starts a subprocess, and has no network, telemetry, or datastore.
Its `--smoke-test` verifies the controller and built-in demo without opening a
window, including in headless CI environments.

Use `Ctrl+E` to open the scenario editor and `Ctrl+H` to open the Markdown
report explanation. The editor keeps the active scenario unchanged after an
invalid draft and writes no scenario file unless **Save Scenario As...** is
chosen. If the editor is open, it follows a successful project, scenario or
demo load and any transaction or variant you apply. The app asks before
replacing text you edited. Cancel to keep the draft, or save it first.
A failed change leaves the editor untouched.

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
corridorlab evaluate scenario.json [--format json|csv|markdown] [--output FILE]
corridorlab compare scenario.json --routes ROUTE_FILE_OR_DIRECTORY [--format json|csv|markdown] [--output FILE]
corridorlab sensitivity scenario.json --parameter fx_spread_bps --values 10,25,50,100 [--format json|csv|markdown] [--output FILE]
corridorlab stress-grid scenario.json --parameter-a fx_rate --values-a 1.7,1.8 --parameter-b fx_spread_bps --values-b 25,50 [--format json|csv|markdown] [--output FILE]
corridorlab pareto scenario.json [--format json|markdown] [--output FILE]
corridorlab batch SCENARIO_DIRECTORY [--recursive] [--include-paths] [--format json|markdown] [--output FILE]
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

With a limit, the command writes the report and requested evidence, then exits 1 for an excessive regression, unmatched removal or empty comparison. The CSV also includes removed routes and the overall decision. New routes without a baseline remain outside the gate. Invalid mappings or limits exit 2 before writing.

Stress grids now evaluate declared objective guardrails at every cell. JSON and CSV expose pass/failure details; Markdown summarizes passing cells per route. These counts apply only to sampled assumptions and are not probabilities or implicit rankings. Scenarios without objectives retain unranked metric-only grids.

## Saved local projects

The desktop’s **Save Project As** copies named variant files added with `--variant NAME=PATH` alongside derived variants. Both kinds share one set of names and a limit of 32. The variant selector lists only derived variants. Use `corridorlab project open DIR` to list the saved files.

After **Save Project As**, the open desktop session uses the copy’s scenario file, routes, baseline and variant files. You can disconnect the original folder and save another copy without reopening. Unsaved scenario edits stay in memory. The project copies the file on disk. Variants based on `scenario` use that saved input immediately, just as they do after reopening the project. Switching project variants replaces the active variant label. Evidence for the current evaluation names the applied variant. Variant diffs, comparisons and robustness reviews cite the saved project scenario they use as their base.

Loading a standalone scenario file or the built-in demo closes the current project and clears its baseline, experiments and variants from the desktop. The desktop asks before discarding active scenario edits or changes to experiments and derived variants. This also applies when you open or reopen a project. Cancel to keep your edits and current report. Saving a project records the settings and copies the source files. Edits to the active scenario remain in memory. A failed load leaves your work in place. Use **Open Project** to return to saved settings.

In the desktop app, **Open Project** keeps your current scenario, unsaved edits and report if the new project fails to load. After a successful switch, the report preview clears and the baseline, experiments and variants reflect the newly opened project.

`corridorlab project create --directory investigation --project-id fictional-investigation --scenario scenario.json [--routes ROUTES] [--baseline BASELINE] [--variant NAME=PATH ...] [--experiment "NAME:ANALYSIS:KEY=VALUE;..."]` saves a self-contained investigation: the manifest `corridor-lab.project.json` plus explicitly copied inputs. Manifest settings are versioned (`corridor-lab.project/v1`), strictly validated, and reference inputs by relative paths with SHA-256 fingerprints, so you can close the application, move the whole directory, and reopen it: `project validate` and `project open` explain missing or modified inputs instead of accepting them silently. Results are never stored in the manifest; reports stay separate from project settings.

`corridorlab project run [DIR] [--experiment NAME ...] [--format json|markdown] [--output FILE] [--evidence FILE]` reruns saved experiments (sensitivity, transaction sweep/grid, stress grid, deadline target, resolution quantiles) through the same library functions as the standalone commands. Repeating an experiment name selects it once. Selected experiments run in manifest order. If there are no saved experiments, `project run` exits 2. If there are no derived variants, `project run-variants` exits 2. Both refusals leave previous reports and evidence untouched. Reports cannot replace project inputs or land inside the project directory. `project add-experiment` extends an existing manifest explicitly. The GUI offers the same actions under **Open Project...** and **Save Project As...**, with a saved-experiment section on the Investigate tab.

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
All twelve reports support JSON, CSV, Markdown and optional evidence files.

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
