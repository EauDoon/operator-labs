"""Span matching: losses and value changes that whole-export counts cannot see."""

import json
import tempfile
import unittest
from copy import deepcopy
from dataclasses import replace
from pathlib import Path

from support import run_cli, write_json
from tracecanary.campaign import campaign_summary, compare_summaries, run_campaign
from tracecanary.canonical import InputError
from tracecanary.comparison import diff_traces
from tracecanary.contract import ContractError, parse_contract
from tracecanary.html_report import render_html
from tracecanary.inspection import inspect_contract
from tracecanary.otlp import validate_trace
from tracecanary.report import render_human, render_json

ROOT = Path(__file__).resolve().parents[1]
MARKER = "TCANARY_IDENTITY_FIXTURE_123"
TRACE = "1234567890abcdef1234567890abcdef"
FIRST, SECOND, THIRD = "1234567890abcdef", "fedcba0987654321", "1234123412341234"
METHOD = ("span", "http.request.method")


def attribute(key, value="fictional"):
    return {"key": key, "value": {"stringValue": value}}


def span(span_id, attrs=(), events=(), links=()):
    return {
        "traceId": TRACE, "spanId": span_id, "name": "synthetic operation",
        "attributes": [attribute(key) for key in attrs],
        "events": [{"name": "synthetic event", "attributes": [attribute(key) for key in keys]} for keys in events],
        "links": [{"traceId": TRACE, "spanId": THIRD, "attributes": [attribute(key) for key in keys]} for keys in links],
    }


def group(*spans, resource=("service.name",), scope=()):
    return {"resource": {"attributes": [attribute(key) for key in resource]},
            "scopeSpans": [{"scope": {"name": "fictional", "attributes": [attribute(key) for key in scope]}, "spans": list(spans)}]}


def trace(*groups):
    return {"resourceSpans": list(groups)}


def pair():
    return trace(group(span(FIRST, [METHOD[1]]), span(SECOND)))


def spans(payload, index=0):
    return payload["resourceSpans"][index]["scopeSpans"][0]["spans"]


def raw_contract(*fields, mode="span_identity", preserve=False):
    required = [{"scope": scope, "key": key} | ({"preserve_value": True} if preserve else {}) for scope, key in fields or (METHOD,)]
    return {"contract_version": "tracecanary/v1", "semantic_conventions_version": "opentelemetry/semconv/1.43.0",
            "canaries": [{"label": "fixture", "category": "test", "value": MARKER}],
            "required_retained_fields": required, "comparison_mode": mode}


def compare(before, after, *fields, **options):
    validate_trace(before)
    validate_trace(after)
    return diff_traces(parse_contract(raw_contract(*fields, **options)), before, after)


def codes(report):
    return [item["code"] for item in report["violations"]]


class SpanMatchingTests(unittest.TestCase):
    def test_a_moved_field_cannot_hide_behind_an_equal_total(self):
        after = trace(group(span(FIRST), span(SECOND, [METHOD[1]])))
        self.assertEqual(compare(pair(), after, mode="aggregate")["status"], "pass")
        result = compare(pair(), after)
        self.assertEqual((result["status"], codes(result)), ("regression", ["TC005"]))
        self.assertEqual(result["violations"][0]["path"], "/candidate/resourceSpans/0/scopeSpans/0/spans/0")
        self.assertEqual(result["comparison"], {"mode": "span_identity", "comparable": True, "baseline_spans": 2,
                                                "candidate_spans": 2, "matched_spans": 2, "removed_spans": 0, "added_spans": 0})

    def test_a_new_span_cannot_replace_a_removed_one(self):
        result = compare(pair(), trace(group(span(THIRD, [METHOD[1]]), span(SECOND))))
        self.assertEqual((result["status"], codes(result)), ("regression", ["TC008"]))
        self.assertTrue(result["violations"][0]["path"].startswith("/baseline/"))
        self.assertEqual((result["comparison"]["removed_spans"], result["comparison"]["added_spans"]), (1, 1))
        self.assertEqual(result["summary"]["baseline_regressions"], 1)

    def test_new_spans_order_grouping_and_letter_case_are_not_regressions(self):
        added = pair()
        spans(added).append(span(THIRD))
        regrouped = trace(group(span(SECOND)), group(span(FIRST, [METHOD[1]])))
        upper = pair()
        for item in spans(upper):
            item.update(traceId=item["traceId"].upper(), spanId=item["spanId"].upper())
        for name, after in (("added", added), ("regrouped", regrouped), ("upper", upper)):
            with self.subTest(name):
                self.assertEqual(compare(pair(), after)["status"], "pass")

    def test_the_same_span_id_in_another_trace_is_another_span(self):
        after = pair()
        spans(after)[0]["traceId"] = "f" * 32
        self.assertIn("TC008", codes(compare(pair(), after)))

    def test_an_unusable_identifier_on_either_side_is_unresolved(self):
        for side in ("baseline", "candidate"):
            for key, value in (("spanId", None), ("traceId", None), ("spanId", ""), ("traceId", ""), ("spanId", "0" * 16), ("traceId", "0" * 32)):
                with self.subTest(side=side, key=key, value=value):
                    payloads = {"baseline": pair(), "candidate": pair()}
                    item = spans(payloads[side])[0]
                    item.pop(key)
                    if value is not None:
                        item[key] = value
                    result = compare(payloads["baseline"], payloads["candidate"])
                    self.assertEqual((result["status"], codes(result)), ("unresolved", ["TC903"]))
                    self.assertTrue(result["violations"][0]["path"].startswith(f"/{side}/"))
                    self.assertEqual(result["comparison"], {"mode": "span_identity", "comparable": False})

    def test_a_baseline_without_comparable_spans_is_unresolved(self):
        raw = raw_contract()
        raw["required_retained_fields"] = []
        self.assertEqual(diff_traces(parse_contract(raw), trace(), trace())["status"], "unresolved")
        for scope, groups in (("resource", (group(), group(span(FIRST)))), ("scope", (group(scope=["service.name"]), group(span(FIRST), scope=["service.name"])))):
            with self.subTest(scope):
                before = trace(*groups)
                result = compare(before, before, (scope, "service.name"))
                self.assertEqual((result["status"], codes(result)), ("unresolved", ["TC903"]))

    def test_an_empty_candidate_reports_every_baseline_span(self):
        result = compare(pair(), trace())
        self.assertEqual(result["status"], "regression")
        self.assertEqual(codes(result).count("TC008"), 2)

    def test_shared_context_losses_are_judged_per_span_and_reported_once(self):
        for scope in ("resource", "scope"):
            with self.subTest(scope):
                kept, lost = {scope: ["context.field"]}, {scope: []}
                before = trace(group(span(FIRST), span(SECOND), **kept), group(span(THIRD), **lost))
                after = trace(group(span(FIRST), span(SECOND), **lost), group(span(THIRD), **kept))
                field = (scope, "context.field")
                self.assertEqual(compare(before, after, field, mode="aggregate")["status"], "pass")
                result = compare(before, after, field)
                suffix = "resource" if scope == "resource" else "scopeSpans/0/scope"
                self.assertEqual([(item["code"], item["path"]) for item in result["violations"]],
                                 [("TC005", f"/candidate/resourceSpans/0/{suffix}")])

    def test_event_and_link_fields_are_counted_within_their_span(self):
        for scope in ("event", "link"):
            with self.subTest(scope):
                field, holders = (scope, "kind"), f"{scope}s"
                before = trace(group(span(FIRST, **{holders: [["kind"], ["kind"]]}), span(SECOND)))
                moved = trace(group(span(FIRST, **{holders: [["kind"]]}), span(SECOND, **{holders: [["kind"]]})))
                self.assertEqual(compare(before, moved, field, mode="aggregate")["status"], "pass")
                result = compare(before, moved, field)
                self.assertEqual((codes(result), result["violations"][0]["scope"]), (["TC005"], scope))

    def test_privacy_findings_and_the_baseline_gate_still_apply(self):
        after = pair()
        spans(after)[0].update(name=MARKER)
        del spans(after)[0]["spanId"]
        result = compare(pair(), after)
        self.assertEqual((result["status"], codes(result)), ("unresolved", ["TC001", "TC903"]))
        self.assertNotIn(MARKER, render_json(result) + render_human(result) + render_html(result))
        self.assertEqual(codes(compare(after, pair())), ["TC900"])

    def test_no_rendering_holds_identifiers_names_or_values(self):
        after = trace(group(span(SECOND)))
        before = pair()
        snapshot = deepcopy((before, after))
        result = compare(before, after, preserve=True)
        self.assertEqual((before, after), snapshot)
        for output in (render_json(result), render_human(result), render_html(result)):
            for value in (TRACE, FIRST, SECOND, "synthetic operation", "fictional"):
                self.assertNotIn(value, output)
        self.assertIn("Span matching: 1 matched; 1 removed; 0 added.", render_human(result))
        self.assertIn("Span matching", render_html(result))


class PreservedValueTests(unittest.TestCase):
    def changed(self, value):
        after = pair()
        spans(after)[0]["attributes"][0]["value"] = value
        return after

    def test_a_changed_value_or_type_is_a_regression_only_when_protected(self):
        for value in ({"stringValue": "CHANGED"}, {"intValue": "12"}):
            with self.subTest(value=value):
                self.assertEqual(compare(pair(), self.changed(value))["status"], "pass")
                result = compare(pair(), self.changed(value), preserve=True)
                self.assertEqual((result["status"], codes(result)), ("regression", ["TC009"]))
                self.assertEqual(result["summary"]["baseline_regressions"], 1)
                self.assertNotIn("CHANGED", render_json(result) + render_human(result) + render_html(result))

    def test_values_cannot_be_swapped_between_spans(self):
        before = trace(group(span(FIRST, [METHOD[1]]), span(SECOND, [METHOD[1]])))
        spans(before)[1]["attributes"][0]["value"]["stringValue"] = "second"
        after = deepcopy(before)
        first, second = spans(after)
        first["attributes"], second["attributes"] = second["attributes"], first["attributes"]
        self.assertEqual(codes(compare(before, after, preserve=True)), ["TC009", "TC009"])

    def test_a_lost_field_has_no_value_left(self):
        after = trace(group(span(FIRST), span(SECOND)))
        self.assertEqual(codes(compare(pair(), after, preserve=True)), ["TC004", "TC005", "TC009"])

    def test_event_values_ignore_order_and_additions_but_not_losses(self):
        field = ("event", "kind")
        before = trace(group(span(FIRST, events=[["kind"], ["kind"]])))
        spans(before)[0]["events"][1]["attributes"][0]["value"]["stringValue"] = "second"
        after = deepcopy(before)
        events = spans(after)[0]["events"]
        events.reverse()
        events.append({"name": "extra", "attributes": [attribute("kind", "third")]})
        self.assertEqual(compare(before, after, field, preserve=True)["status"], "pass")
        events[0]["attributes"][0]["value"]["stringValue"] = "fictional"
        self.assertEqual(codes(compare(before, after, field, preserve=True)), ["TC009"])

    def test_nested_values_ignore_key_order_and_keep_array_order(self):
        values = [{"stringValue": "one"}, {"intValue": "2"}]
        before = self.changed({"arrayValue": {"values": values}})
        self.assertEqual(compare(before, self.changed({"arrayValue": {"values": values[::-1]}}), preserve=True)["status"], "regression")
        self.assertEqual(compare(before, deepcopy(before), preserve=True)["status"], "pass")

    def test_a_shared_context_value_is_reported_once(self):
        for scope in ("resource", "scope"):
            with self.subTest(scope):
                before = trace(group(span(FIRST), span(SECOND), **{scope: ["context.field"]}))
                after = deepcopy(before)
                holder = after["resourceSpans"][0]
                holder = holder["resource"] if scope == "resource" else holder["scopeSpans"][0]["scope"]
                holder["attributes"][0]["value"]["stringValue"] = "other"
                self.assertEqual(codes(compare(before, after, (scope, "context.field"), preserve=True)), ["TC009"])


class ContractTests(unittest.TestCase):
    def test_the_default_is_aggregate_and_keeps_the_report_shape(self):
        raw = raw_contract()
        del raw["comparison_mode"]
        contract = parse_contract(raw)
        self.assertEqual(contract.comparison_mode, "aggregate")
        self.assertNotIn("comparison", diff_traces(contract, pair(), pair()))
        inspection = inspect_contract(contract)["inspection"]
        self.assertNotIn("comparison_mode", inspection)
        self.assertEqual(inspection["required_fields"], [{"id": "required-0001", "scope": "span"}])

    def test_invalid_settings_are_refused(self):
        for value in (None, True, 1, [], {}, "unknown", "SPAN_IDENTITY"):
            with self.subTest(mode=value), self.assertRaises(ContractError):
                parse_contract(raw_contract(mode=value))
        for value in (0, 1, "true", None, [], {}):
            raw = raw_contract()
            raw["required_retained_fields"][0]["preserve_value"] = value
            with self.subTest(preserve_value=value), self.assertRaises(ContractError):
                parse_contract(raw)
        with self.assertRaises(ContractError):
            parse_contract(raw_contract(mode="aggregate", preserve=True))

    def test_a_contract_built_in_code_cannot_fall_back_to_totals(self):
        contract = parse_contract(raw_contract(preserve=True))
        for mode in ("span_identit", "aggregate"):
            with self.subTest(mode), self.assertRaises(ContractError):
                diff_traces(replace(contract, comparison_mode=mode), pair(), pair())

    def test_the_schema_declares_the_same_settings(self):
        schema = json.loads((ROOT / "schemas" / "contract.schema.json").read_text(encoding="utf-8"))
        self.assertEqual(schema["properties"]["comparison_mode"], {"enum": ["aggregate", "span_identity"], "default": "aggregate"})
        field = schema["properties"]["required_retained_fields"]["items"]["properties"]
        self.assertEqual(field["preserve_value"], {"type": "boolean", "default": False})

    def test_inspection_shows_the_settings(self):
        report = inspect_contract(parse_contract(raw_contract(preserve=True)))
        self.assertEqual(report["inspection"]["comparison_mode"], "span_identity")
        self.assertIn("1 fields must keep their value", render_human(report))
        self.assertIn("Fields that must keep their value", render_html(report))


class SurfaceTests(unittest.TestCase):
    def test_diff_and_batch_exit_statuses(self):
        missing = pair()
        del spans(missing)[0]["spanId"]
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            contract = write_json(root / "contract.json", raw_contract())
            baseline = write_json(root / "baseline.json", pair())
            for name, payload, expected in (("pass", pair(), 0), ("removed", trace(group(span(SECOND))), 1), ("missing", missing, 2)):
                with self.subTest(name):
                    candidate = write_json(root / name / "candidate.json", payload)
                    code, stdout, _ = run_cli("diff", "--contract", contract, "--baseline", baseline, "--candidate", candidate, "--format", "json")
                    self.assertEqual(code, expected)
                    self.assertIn("comparison", json.loads(stdout))
                    code, _, _ = run_cli("batch", "--contract", contract, "--baseline", baseline, "--input-dir", candidate.parent)
                    self.assertEqual(code, expected)

    def test_campaigns_record_the_settings_and_refuse_a_mixed_comparison(self):
        with tempfile.TemporaryDirectory() as temporary:
            moved = write_json(Path(temporary) / "moved.json", trace(group(span(FIRST), span(SECOND, [METHOD[1]]))))
            summaries = {}
            for name, options in (("totals", {"mode": "aggregate"}), ("spans", {}), ("values", {"preserve": True})):
                campaign = run_campaign(parse_contract(raw_contract(**options)), baseline_payload=pair(), candidates=[("candidate", moved)])
                summaries[name] = campaign_summary(campaign)
        self.assertEqual(summaries["totals"]["campaign_status"], "pass")
        self.assertEqual(summaries["spans"]["campaign_status"], "regression")
        self.assertNotIn("comparison_mode", summaries["totals"]["compatibility"])
        self.assertEqual(compare_summaries(summaries["spans"], summaries["spans"])["compatibility"]["comparison_mode"], "span_identity")
        for before, after in (("totals", "spans"), ("spans", "totals"), ("spans", "values")):
            with self.subTest(before=before, after=after), self.assertRaises(InputError):
                compare_summaries(summaries[before], summaries[after])


if __name__ == "__main__":
    unittest.main()
