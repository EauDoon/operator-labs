# Identity retention example

## Question

Did each span keep its required field, or does an unchanged total hide a loss?
All values and identifiers in this case are fictional. The baseline has
`http.request.method` on its first span only. The candidate has the same two
spans, but the field moved to the second one.

## Run

From `packages/tracecanary`, compare the two exports with the example's own
contract, which sets `comparison_mode` to `span_identity`:

```powershell
$env:PYTHONPATH = "src"
python -m tracecanary diff --contract examples/identity-retention/contract.json --baseline examples/identity-retention/baseline.json --candidate examples/identity-retention/field-moved.json
```

## Observed output

The command produced this output and exited with status `1`:

```text
TraceCanary: REGRESSION (1 finding(s))
Span matching: 2 matched; 0 removed; 0 added.
- TC005 matched span kept fewer required operational fields than the baseline [key=http.request.method; scope=span] at /candidate/resourceSpans/0/scopeSpans/0/spans/0
```

`TC005` gives the span that lost the field. Remove `comparison_mode` from the
contract and the same command passes, because the export still has one
`http.request.method` in total.
