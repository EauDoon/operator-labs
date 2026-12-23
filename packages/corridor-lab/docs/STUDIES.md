# Weighted policy studies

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

## Evaluate a frozen policy on a holdout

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

## Allocate a bounded transaction period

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

## Minimum route expansion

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

## Stress-test a fixed expansion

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

## Purchase fixed capacity across several periods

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

## Compare purchases under a fixed budget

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

## Audit a procurement schedule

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

## Repair an order schedule within authorized dates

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

## Reconcile recorded deliveries against a procurement schedule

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

## Inspect received capacity before putting it into service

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


## Compare proposed releases from an inspection cutoff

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
