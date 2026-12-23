<p align="center"><img src=".github/assets/banner.svg" alt="Operator Labs. Two independent, offline Python tools. Corridor Lab compares declared, fictional cross-border payment routes. TraceCanary detects privacy regressions in synthetic OTLP trace exports. Shown as two routes between the same two endpoints, beside a trace waterfall where a sweep turns one leaking span red." width="100%"></p>

# Operator Labs

[![Corridor Lab CI](https://img.shields.io/github/actions/workflow/status/EauDoon/operator-labs/corridor-lab.yml?branch=main&label=Corridor%20Lab%20CI)](https://github.com/EauDoon/operator-labs/actions/workflows/corridor-lab.yml)
[![TraceCanary CI](https://img.shields.io/github/actions/workflow/status/EauDoon/operator-labs/tracecanary.yml?branch=main&label=TraceCanary%20CI)](https://github.com/EauDoon/operator-labs/actions/workflows/tracecanary.yml)
[![license](https://img.shields.io/github/license/EauDoon/operator-labs)](https://github.com/EauDoon/operator-labs/blob/main/LICENSE)
[![last commit](https://img.shields.io/github/last-commit/EauDoon/operator-labs)](https://github.com/EauDoon/operator-labs)

Two independent Python tools: **Corridor Lab** compares fictional payment routes; **TraceCanary** checks whether a synthetic telemetry export leaks a value or drops a required field. Both run offline after installation. Neither needs an account.

Every report can be a single web page with charts. The page has no script and loads nothing, so it opens offline and is easy to send.

| Corridor Lab: which route wins, and why | TraceCanary: which exports fail, and what to do |
| --- | --- |
| <img src="packages/corridor-lab/.github/assets/html-report.png" alt="Corridor Lab web page. The headline names the first route, above charts of cost against delivered amount and of what the sender pays for." width="100%"> | <img src="packages/tracecanary/.github/assets/html-report.png" alt="TraceCanary web page. The headline says how many files passed, above charts of the files by result and the findings by code." width="100%"> |

## Quick start

Use Python 3.11 or newer. From a downloaded checkout, pick one tool. A virtual environment is recommended.

**Compare payment routes.** Start in the repository root:

```sh
cd packages/corridor-lab
python -m pip install .
python -m corridor_lab compare examples/fictional-corridor/scenario.json --routes examples/fictional-corridor/routes --output compare.html
```

Open `compare.html` in a browser. Compare the ranked routes, expected sender cost and failed guardrails. The ranking applies to the declared assumptions, not real providers or live prices. [Worked example and metric definitions](packages/corridor-lab/docs/WORKED_EXAMPLE.md).

**Check a trace export.** Start in the repository root:

```sh
cd packages/tracecanary
python -m pip install .
python -m tracecanary diff --contract examples/collector-regression/contract.json --baseline examples/collector-regression/baseline.json --candidate examples/collector-regression/candidate.json --output diff.html
```

This fixture intentionally exits with status `1`: the candidate lost the required `telemetry.event.class` field. The report in `diff.html` names the violation and the next step without printing the canary value. A pass covers the chosen contract, not every possible privacy leak. [Collector regression example](packages/tracecanary/examples/collector-regression/README.md).

**Prefer a window?** `corridorlab-gui` and `tracecanary-gui` open desktop apps with the same charts and a built-in demo.

**Check exports in CI.** TraceCanary is also a [GitHub Action](packages/tracecanary/README.md#github-action). It fails the job on a regression and writes an HTML and a SARIF report.

## Go further

Use the [Corridor Lab guide](packages/corridor-lab/README.md) to compare a whole study, check a second cohort or allocate limited route capacity. These worked examples follow a capacity decision from planning through delivery:

- <a name="plan-the-smallest-route-expansion"></a>[Find the smallest expansion](packages/corridor-lab/docs/STUDIES.md#minimum-route-expansion) and <a name="stress-test-the-chosen-expansion"></a>[stress-test it](packages/corridor-lab/docs/STUDIES.md#stress-test-a-fixed-expansion).
- <a name="purchase-capacity-for-several-periods"></a>[Plan a purchase across periods](packages/corridor-lab/docs/STUDIES.md#purchase-fixed-capacity-across-several-periods) or <a name="compare-service-commitments-within-a-budget"></a>[compare plans under a fixed budget](packages/corridor-lab/docs/STUDIES.md#compare-purchases-under-a-fixed-budget).
- <a name="audit-actual-purchase-timing"></a>[Audit a purchase schedule](packages/corridor-lab/docs/STUDIES.md#audit-a-procurement-schedule), <a name="repair-order-dates-and-replay-the-result"></a>[repair a late order](packages/corridor-lab/docs/STUDIES.md#repair-an-order-schedule-within-authorized-dates) and <a name="reconcile-recorded-slot-deliveries"></a>[reconcile partial deliveries](packages/corridor-lab/docs/STUDIES.md#reconcile-recorded-deliveries-against-a-procurement-schedule).

Use the [TraceCanary guide](packages/tracecanary/README.md) to design a synthetic retention study, find the smallest repair to a candidate or check that the files delivered match the recipe. The packages have separate CLIs, desktop interfaces and tests; there is no root Python package.

[Architecture atlas](docs/atlas/index.html) · [Changelog](CHANGELOG.md) · [Roadmap](ROADMAP.md) · [Release checklist](RELEASE-CHECKLIST.md) · [MIT license](LICENSE)
