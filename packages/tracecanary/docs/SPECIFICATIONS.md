# TraceCanary v1 specification

## Input contract

The supported contract version is `tracecanary/v1`; the supported semantic-convention snapshot is `opentelemetry/semconv/1.43.0`. Both identifiers must match exactly. The contract schema is provided in `schemas/contract.schema.json`; runtime validation is authoritative and requires no third-party JSON-schema library.

OpenTelemetry describes its GenAI semantic conventions as Development. TraceCanary pins this reviewed snapshot and checks only a narrow reviewed subset: OTLP JSON resource, instrumentation-scope, span, event, and link attributes used by its explicit contract. It does not implement the full semantic-convention registry. See the official [semantic conventions documentation](https://opentelemetry.io/docs/specs/semconv/) and [GenAI attribute registry](https://opentelemetry.io/docs/specs/semconv/registry/attributes/gen-ai/).

`canaries` is a non-empty list of unique objects with `label`, `category`, and `value`. The values are exact string sentinels. `forbidden_attribute_keys`, `forbidden_attribute_key_prefixes`, and `forbidden_path_prefixes` are optional unique string lists. Path prefixes use RFC 6901-style segments and allow `*` for one segment. `required_retained_fields` is a list of unique `{scope, key}` entries, where scope is `resource`, `scope`, `span`, `event`, or `link`. An entry may add `preserve_value` (default `false`), which requires `comparison_mode` `span_identity`.

`comparison_mode` selects how `diff`, `diff-dir`, `batch --baseline` and campaigns compare a candidate with its baseline. It is `aggregate` (the default, one count for each required field over the whole export) or `span_identity` (each baseline span is matched and judged on its own). See [Span matching](#span-matching).

`limits.max_input_bytes` defaults to 5,000,000 and must be from 1,024 through 50,000,000. `limits.max_nesting` defaults to 100 and must be from 2 through 1,000. `limits.max_batch_files` defaults to 256 and must be from 1 through 10,000; `batch` rejects a directory that contains more JSON files than this limit.

## Supported trace shape

The top-level object contains only `resourceSpans`. Every resource span contains a `resource` object and `scopeSpans` list. Each scope span contains a `spans` list and may identify an instrumentation scope with attributes and a uint32 `droppedAttributesCount`. Every span has a string `name`, an optional `attributes` list, and optional event and link lists. Links may include attributes and uint32 `flags`. Every event has a string `name` and optional attributes list. Every inspected attribute has exactly `key` and `value` fields, with a non-empty string key and an object value. Attribute keys must be unique within each attribute list, including nested `kvlistValue` entries. A non-empty `spanId` must be unique within its `traceId` in the payload; hex identifiers are compared case-insensitively.

This structural subset accepts the fields necessary for the stated v1 checks. Inputs outside the subset return exit code `2` rather than receiving partial analysis. OTLP validation errors include a JSON pointer to the failing resource, instrumentation scope, span, event, link, or attribute. Pointers use field names and array indexes only; they never include span names, attribute keys, or scalar values.

## Finding codes

| Code | Meaning |
| --- | --- |
| `TC001` | An exact synthetic canary survived the export. |
| `TC002` | A forbidden attribute key or key prefix is present. |
| `TC003` | A forbidden JSON-pointer path prefix reaches a scalar value. |
| `TC004` | A contract-required operational field is absent. |
| `TC005` | A candidate has fewer contract-required fields than a passing baseline. |
| `TC006` | A batch item could not be validated, so that item is unresolved. |
| `TC007` | A file of a directory comparison has no counterpart, so that item is unresolved. |
| `TC008` | A baseline span is absent from the candidate (`span_identity` only). |
| `TC009` | A matched span lost or changed a value that `preserve_value` protects. |
| `TC010` | A retained field conflicts with a forbidden key or key prefix. |
| `TC011` | A retained-field entity ratio is below the explicit minimum. |
| `TC012` | A retained-field coverage rate decreased from the baseline. |
| `TC013` | An entity population is below the explicit minimum. |
| `TC014` | Declared dropped counters violate an explicit zero-drop gate. |
| `TC900` | The baseline does not satisfy the contract, so comparison is unresolved. |
| `TC901` | Coverage cannot be gated or compared because requirements or populations are absent, or a baseline is invalid. |
| `TC902` | A positive control does not exercise a declared canary. |
| `TC903` | Spans cannot be matched by identifier, so comparison is unresolved. |

## Report object

Library functions `check_trace` and `diff_traces` return the same JSON object the CLI prints with `--format json`. The object always contains:

- `contract_version`: the pinned contract identifier.
- `mode`: `validate`, `check`, `diff`, `batch`, `demo`, `starter`, `coverage`, `inspect-contract`, `coverage-gate`, `coverage-diff`, `retention-matrix`, `control-check`, `population-gate`, or `dropped-telemetry`. Contract review reports use `contract-review`, and campaign reports from the library use `campaign`. Desktop results and guidance also use `contract-save`, `campaign-compare`, `campaign-evidence`, `campaign-summary`, `project-open`, and `project-save`.
- `status`: `pass`, `regression`, or `unresolved`.
- `summary`: integer counters `canary_leaks` (TC001), `forbidden_attributes` (TC002), `forbidden_paths` (TC003), `missing_retained_fields` (TC004), `baseline_regressions` (TC005, TC008 and TC009), and `total`. Other codes increment only `total`.
- `violations`: findings ordered by code, path, label, and key.

Each finding contains `code`, `message`, and `path`. Canary findings also include `label` and `category`. Forbidden-attribute and retained-field findings include `key` and `scope`. `path` is empty when a finding is not bound to a JSON location. Optional fields are omitted when they are absent or would expose a canary value.

A batch JSON report contains `batch_version` (`tracecanary.batch/v1`), `contract_version`, `status`, and `items`. Each item has `id`, `status`, and a nested single-trace `report`. `--include-paths` adds `path` with a directory-relative POSIX path. Batch `human` output lists item ids and statuses, and quotes each path as a JSON string when `--include-paths` is set; HTML, SARIF and JUnit renderings are derived from the same item list. SARIF output lists a rule for each finding code with its title, meaning and next step.

Every report also has an HTML rendering. It is built only from the report object, so it holds no more than the JSON does. The page is one file with no script and no external reference, and its title, labels and text are checked against the canary values like every other rendering. Tags and styles hold no report data and are not checked.

Inspection modes add their named value-free metadata to the common report.
`control-check` is a positive-control test: pass means every declared canary
appeared as an exact scalar, and missing canaries produce unresolved. This mode
does not run the privacy or retention gate on an intentionally unsanitized input.
`population-gate` and zero-gated `dropped-telemetry` preserve privacy findings.
Coverage batches add `coverage_summary`; an optional minimum ratio applies per
file, never to the aggregate. Structurally valid empty files can be counted as
validated and unresolved together; only invalid files increment `excluded_items`.

## Span matching

With `comparison_mode` `span_identity`, `diff` matches spans by `(traceId, spanId)`, without case. The order of the arrays and the grouping into resources and scopes do not matter.

- A baseline span that the candidate does not have is `TC008`. A new span is permitted, gets the normal privacy checks, and never makes up for a lost span or field.
- `TC005` is a required field that a matched span carries fewer times than before. Event and link fields are counted within their span. Resource and scope fields are read from the resource and the scope that hold the span, and each loss is reported once for each candidate resource or scope.
- `TC009` is a baseline value of a `preserve_value` field that the matched span no longer has. Values are compared as exported JSON: the OTLP type counts, the order of object keys does not. Several event or link values are compared as a multiset.
- `TC903` makes the result unresolved: a span has a missing, empty or all-zero identifier, the baseline has no spans, or a baseline resource or scope holds a required field but no span.

Finding paths start with `/baseline` or `/candidate`, and then give the JSON pointer in that file. Reports hold no identifier, span name or attribute value. The JSON report adds `comparison` with `mode` and `comparable`, and, when the spans could be matched, `baseline_spans`, `candidate_spans`, `matched_spans`, `removed_spans` and `added_spans`. Reports of `aggregate` contracts do not have this object. `inspect-contract`, campaign reports and saved summaries record `comparison_mode` and `preserve_value` only when the contract sets them. `campaign compare` refuses two summaries whose settings differ.

## Directory comparison

`diff-dir` pairs the files of `--baseline-dir` and `--candidate-dir` by relative name and runs `diff` on each pair. The result is a batch report, whose items have the mode `diff`. A name in only one directory is `TC007`, and a file that cannot be validated is `TC006`; both items are unresolved. The rules of `batch` for file names, symlinks, `--recursive` and the item status apply to both directories, and `limits.max_batch_files` bounds the union of the names. Two directories without any JSON file return `2`.

## GUI guidance codes

The desktop GUI reserves `GUI001` through `GUI008` for local, safe guidance. Guidance text is fixed wording, except that `GUI001` (contract review), `GUI005`, and `GUI006` (project actions) may append the underlying error message. That message can name a selected path, a manifest field, or a parser error, but it never quotes trace contents or a contract's canary values.

| Code | Meaning |
| --- | --- |
| `GUI001` | A contract selection is required for the requested action. |
| `GUI002` | An OTLP input selection is required for Check. |
| `GUI003` | A baseline selection is required for Diff. |
| `GUI004` | A candidate selection is required for Diff. |
| `GUI005` | A selected file could not be analyzed as supported JSON. |
| `GUI006` | An empty destination directory is required for synthetic starter files, or a project directory, manifest, or identifier is required or could not be used. |
| `GUI007` | An explicit whole-number population minimum is required, or the entered minimum is invalid. |
| `GUI008` | An explicit minimum retained-field ratio, or a batch directory, is required. |

## Withheld reports

Every rendering is checked against the contract's canary values as it is emitted: single-trace and batch reports, contract reviews, campaign reports, and saved campaign summaries and evidence. When a protected value occurs anywhere in that text, including TraceCanary's own fixed wording, the report is withheld. The CLI exits `2` and writes nothing to stdout or stderr, because any explanation could itself contain the value; the desktop returns an empty result, or an empty summary and no web page when only the wording of the page holds the value. `contract review` reports a `conflict` at `canaries[N]` when a canary value occurs in TraceCanary's fixed report wording (every report mode, every finding code, the text of real reports with findings from every checker and output format, web pages, and identifiers numbered per draft), so the collision can be fixed before a run. Error messages for files that cannot be read are not part of that wording, so such a run can be withheld without a conflict in the review. File names that you choose, such as a save destination, are not checked. When the review's own text contains the value, the review is withheld the same way.

The GUI may create synthetic starter files only after the user selects an empty destination directory. Its file mapping uses `safe-export.json` for Input and Baseline and `missing-operational-fields.json` for Candidate, so Diff demonstrates an intentional retained-field regression.

## Campaign comparison gate

`campaign compare BASELINE CANDIDATE --fail-on-regression` adds a `gate` object to the `tracecanary.campaign-comparison/v1` document: `{"status": "pass" | "regression" | "unresolved", "reasons": [...]}`. Without the flag the document has no `gate` key and is otherwise unchanged. Each reason is value-free and names a phase:

| Reason | Example |
|---|---|
| The campaign or a phase status got worse (pass < regression < unresolved) | `candidates: pass -> regression` |
| A phase that ran in the baseline is absent or skipped in the candidate | `batch: pass -> absent` |
| A finding code is new in a phase | `candidates: new TC001 x2` |
| A persistent code's count increased | `candidates: TC001 1 -> 3` |

A phase absent or skipped in the baseline is judged by its own status and findings. The gate status is `unresolved` whenever the candidate summary's campaign status is unresolved, even if the baseline was unresolved too; otherwise it is `regression` when any reason exists and `pass` when none does. The exit status is `0`, `1` or `2` accordingly, and incompatible or malformed summaries keep `2`. Campaign and summary compatibility identities carry `coverage.batch_minimum_ratio`; a summary without the key (saved before 0.4.0) is treated as having null.

`check` returns `0` for no findings and `1` for findings. `diff` returns `2` when its baseline cannot provide a passing comparison point. Malformed files, duplicate keys, invalid structures, and unsupported versions return `2`.

## Determinism and disclosure

JSON reports have sorted object keys, fixed separators, and one trailing newline. Findings are ordered by code, path, label, and key. Reports never carry or render a matched canary value. Contract files may contain synthetic canary values by design and should be protected according to the test environment's needs.
