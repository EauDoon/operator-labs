<p align="center"><img src=".github/assets/banner.svg" alt="Operator Labs. Two independent, offline Python tools. Corridor Lab compares declared, fictional cross-border payment routes. TraceCanary detects privacy regressions in synthetic OTLP trace exports. Shown as two routes between the same two endpoints, beside a trace waterfall where a sweep turns one leaking span red." width="100%"></p>

# Operator Labs

[![Corridor Lab CI](https://img.shields.io/github/actions/workflow/status/EauDoon/operator-labs/corridor-lab.yml?branch=main&label=Corridor%20Lab%20CI)](https://github.com/EauDoon/operator-labs/actions/workflows/corridor-lab.yml)
[![TraceCanary CI](https://img.shields.io/github/actions/workflow/status/EauDoon/operator-labs/tracecanary.yml?branch=main&label=TraceCanary%20CI)](https://github.com/EauDoon/operator-labs/actions/workflows/tracecanary.yml)
[![license](https://img.shields.io/github/license/EauDoon/operator-labs)](https://github.com/EauDoon/operator-labs/blob/main/LICENSE)
[![last commit](https://img.shields.io/github/last-commit/EauDoon/operator-labs)](https://github.com/EauDoon/operator-labs)

Operator Labs contains two independent, offline Python 3.11+ tools. Each keeps
its original distribution name, command-line and desktop entry points,
documentation, and tests. Both are released under the repository's MIT license.

| Package | Purpose |
|---|---|
| [Corridor Lab](packages/corridor-lab/README.md) | Compare declared, fictional cross-border payment routes. |
| [TraceCanary](packages/tracecanary/README.md) | Detect privacy regressions in synthetic OTLP trace exports. |

Install either package directly from its directory:

```text
python -m pip install ./packages/corridor-lab
python -m pip install ./packages/tracecanary
```

The packages remain independent; there is no shared runtime or root Python
distribution.

## Reproducible research workflows

The 2.0 command-line workflows take a study from authoring through independent review.
Both run locally with the Python standard library.

| Corridor Lab study | TraceCanary rehearsal |
|---|---|
| Define a fictional population by splitting the weights of named cases. | Author a finite population of synthetic records and named candidate retention plans. |
| Move probability between outcomes and export a case to the original scenario evaluator. | Materialize deterministic OTLP fixtures and run them through the original coverage gate. |
| Assign each route policy's choices across the full population. | Check expected passes and regressions against observed coverage and a minimum number of passing candidates. |
| Compare weighted policy results and identify guardrail failures by case. | Repair a candidate with the smallest required additions per scope, then verify the proposed recipe with the same gate. |
| Model a switch limit by number of cases, with guardrail repairs first. | Export a value-free review with per-scope counts and fingerprints for replay. |
| Seal the inputs and plan in one packet and recompute it after handoff. | |

Follow the worked [Corridor Lab study](packages/corridor-lab/README.md#weighted-policy-studies)
or the [TraceCanary rehearsal](packages/tracecanary/README.md#author-and-replay-a-synthetic-retention-study).
Existing v1 scenarios, contracts and saved projects continue to work. A study starts
from an embedded scenario. A rehearsal starts from the packaged synthetic fixture.

### Validate a later study

Corridor Lab 2.1 can apply the route choices in a sealed decision to a separately
authored cohort. The holdout report compares those fixed choices with the frozen
incumbent under the new assumptions and explains guardrail failures or a reversal
in the weighted objective. TraceCanary 2.1 matches candidates across two recipes
and compares their field retention rates even when candidate order or population
changes. Either CLI can return a failing gate to a local test runner.

### Allocate demand and verify a delivery

Corridor Lab 2.2 assigns fictional transactions to eligible routes with finite
capacity. A separately declared demand shock shows which cases lose service
and how the total objective changes. TraceCanary 2.2 checks the files a reviewer
actually received against an independently retained recipe, including each
synthetic trace's observed gate result. See the [allocation example](packages/corridor-lab/README.md#allocate-a-bounded-transaction-period)
and [handoff verification](packages/tracecanary/README.md#verify-and-recover-a-delivered-fixture-directory).

### Plan the smallest route expansion

After the allocation identifies a shortfall, Corridor Lab 2.3 finds the fewest
additional route slots needed to meet per-case service commitments within declared
expansion bounds. It can also show when reallocating existing slots is sufficient
or when the commitments are infeasible. A reviewer can recompute the receipt
from the original inputs. See the [worked expansion and recovery example](packages/corridor-lab/README.md#minimum-route-expansion).

### Stress-test the chosen expansion

Corridor Lab 2.4 evaluates the exact additions on a verified expansion receipt
against another period's demand, per-case service commitments and route outages.
It shows what the investment contributes and which commitments miss.
[Run the fixed-expansion example](packages/corridor-lab/README.md#stress-test-a-fixed-expansion).

### Purchase capacity for several periods

Corridor Lab 2.5 chooses the lowest-cost fixed purchase that meets service
commitments across named periods with distinct demand and route outages.
It reports cost, slots and the allocations each period can sustain. When a
commitment is impossible, the report identifies the periods that still fall
short at the purchase limits. [Run the purchase example](packages/corridor-lab/README.md#purchase-fixed-capacity-across-several-periods).

### Compare service commitments within a budget

When full service costs more than the budget, Corridor Lab 2.6 compares two
affordable purchases. One protects the minimum coverage across all positive
case commitments in all periods. The other maximizes total promised service.
Each comes with per-case allocations and their exact coverage fractions.
[Run the budget comparison](packages/corridor-lab/README.md#compare-purchases-under-a-fixed-budget).

### Audit actual purchase timing

Corridor Lab 2.7 replays a fictional operator's scheduled orders alongside
funding releases, delivery lead times and route outages. Each period shows
which orders cleared, which slots arrived and which commitments the available
routes could serve. [Replay the procurement example](packages/corridor-lab/README.md#audit-a-procurement-schedule).

### Repair order dates and replay the result

Corridor Lab 2.8 finds the smallest authorized change to a fictional order
schedule that clears every purchase and service commitment. It exports a
standalone schedule that a reviewer can run through the existing procurement
audit. [Repair and replay a late order](packages/corridor-lab/README.md#repair-an-order-schedule-within-authorized-dates).

### Reconcile recorded slot deliveries

Corridor Lab 2.9 matches receipts to paid procurement order lines. For each
covered stage it compares planned and recorded service, accounts for early or
partial deliveries, and lists open quantities. A reviewer can extend a saved
report after verifying its historical receipts against the same primary files.
[Reconcile a partial delivery](packages/corridor-lab/README.md#reconcile-recorded-deliveries-against-a-procurement-schedule).

## Architecture atlas

Open [the architecture atlas](docs/atlas/index.html) in a local checkout with a
browser. The atlas maps selected Python imports, compares the four fictional
route outcomes, explains the two collector checks, and generates replay
commands for POSIX and PowerShell. Its package filter can export a read-only
JSON graph. The module directory and worked cases also read without JavaScript.

## Worked cases

Both cases use fictional fixtures and run offline from a source checkout. They
show the question, the input, and the result a reviewer can inspect quickly.

### Corridor Lab

**Problem:** Route comparisons can hide the tradeoff between recipient value,
sender cost, timing, and explicit guardrails.

**Example:** The fictional Amber to Birch scenario sends `1000.00 AMR` across
four declared route files.

**Result:** The comparison ranks `fictional-tokenized-deposit` first under the
declared objective, with `1709.1291525 BRC` as its objective value and
`4.38 AMR` expected sender cost. `fictional-correspondent-style` fails both
declared guardrails. This is an ordering of synthetic assumptions, not a route
recommendation.

Run it from `packages/corridor-lab`:

```powershell
$env:PYTHONPATH = "src"
python -m corridor_lab compare examples/fictional-corridor/scenario.json --routes examples/fictional-corridor/routes --format markdown
```

In a POSIX shell (Linux or macOS):

```text
PYTHONPATH=src python -m corridor_lab compare examples/fictional-corridor/scenario.json --routes examples/fictional-corridor/routes --format markdown
```

See the [Corridor Lab worked case](packages/corridor-lab/docs/WORKED_EXAMPLE.md)
for the observed output excerpt and metric definitions.

### TraceCanary

**Problem:** A telemetry export can lose a required operational field even
when the privacy contract has no synthetic canary leak.

**Example:** The collector regression fixture compares a passing baseline with
a candidate whose event no longer retains `telemetry.event.class`.

**Result:** `diff` exits with status `1` and reports `TC004` for the missing
event field plus `TC005` for the baseline count regression. The report contains
no canary value.

Run it from `packages/tracecanary`:

```powershell
$env:PYTHONPATH = "src"
python -m tracecanary diff --contract examples/collector-regression/contract.json --baseline examples/collector-regression/baseline.json --candidate examples/collector-regression/candidate.json
```

In a POSIX shell (Linux or macOS):

```text
PYTHONPATH=src python -m tracecanary diff --contract examples/collector-regression/contract.json --baseline examples/collector-regression/baseline.json --candidate examples/collector-regression/candidate.json
```

See the [TraceCanary collector regression case](packages/tracecanary/examples/collector-regression/README.md)
for the observed output and exit status.

## Documentation map

- [CHANGELOG.md](CHANGELOG.md): implemented changes and the unreleased draft.
- [ROADMAP.md](ROADMAP.md): remaining verification and deferred ideas.
- [RELEASE-CHECKLIST.md](RELEASE-CHECKLIST.md): separate verification,
  release approval, and publication gates.
- PROGRESS.md and RELEASE-NOTES.md preserve historical development records;
  their old branch and approval checkpoints are not current status.
