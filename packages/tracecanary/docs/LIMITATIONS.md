# Limitations

TraceCanary is a regression test, not a general privacy scanner or compliance tool.

- It matches only exact configured synthetic strings. Substrings, encodings, hashes, transformations, and unknown sensitive values are not detected unless represented by another explicit rule.
- Its OTLP reader supports only the trace JSON shape needed for resource, instrumentation-scope, span, event, and link attribute checks. It does not ingest protobuf, logs, or metrics.
- A forbidden path is evaluated against scalar values after structural validation. It is not a general JSON-policy engine.
- Baseline comparison uses counts of contract-required fields by default, so a field that moves from one span to another is not seen. Span matching (`comparison_mode` `span_identity`) sees it, but needs the same trace and span identifiers on both sides: use it for one synthetic corpus that is replayed through two pipelines. Independent runs normally create new identifiers.
- Span matching does not compare parent and child relations, span names, or the events and links of one span with each other. Neither mode establishes semantic equivalence of arbitrary spans or attributes.
- A pass means this contract found no configured regression in this input. It does not demonstrate safety, redaction correctness, policy compliance, or absence of sensitive data.
- Input limits are guardrails, not a complete denial-of-service defense. Run untrusted files with appropriate host-level controls.
- The optional desktop GUI is a local view over the same checker. It requires a Tkinter-capable Python installation to open a window and does not provide additional analysis or privacy guarantees. Its starter-files action writes fictional fixtures only after the user selects an empty directory; it does not create or transform real traces.
