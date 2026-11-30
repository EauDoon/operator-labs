import contextlib
import io
import json
import tempfile
import unittest
from copy import deepcopy
from decimal import Decimal, localcontext
from pathlib import Path

from helpers import route, scenario
from corridor_lab.canonical import InputError
from corridor_lab.cli import main
from corridor_lab.study import load_design, materialize, starter
from corridor_lab.study_decisions import compare, replay, seal, switches


def baseline(metric="maximize_expected_recipient_amount"):
    first, second = route("a"), route("b")
    for item, probability in ((first, "0.8"), (second, "0.9")):
        item.update({"fx_rate": "1", "fixed_fee_send": "0", "percent_fee_bps": "0", "fx_spread_bps": "0"})
        item["liquidity"]["prefunding_amount_send"] = "0"
        item["outcomes"][0]["probability"] = probability
        failed = item["outcomes"][1]
        failed["probability"] = str(1 - Decimal(probability))
        failed["recovery_amount_send"] = "0"
    return scenario([first, second], {"metric": metric, "guardrails": {"minimum_probability_by_deadline": "0.75"}})


def sample(metric="maximize_expected_recipient_amount"):
    study = starter(baseline(metric))
    study["cases"]["stress"]["transfers"] = [{"route": "a", "from": "success", "to": "failure", "mass": "0.2"}]
    return study


class StudyTests(unittest.TestCase):
    def test_weighted_comparison_and_materialization(self):
        with localcontext() as ctx:
            ctx.prec = 5
            design = load_design(sample())
            result = compare(design)
        self.assertEqual(["proposed"], result["eligible_ranking"])
        policies = result["policies"]
        self.assertEqual("70", policies["current"]["weighted_objective"])
        self.assertEqual(["stress"], policies["current"]["failed_cases"])
        self.assertEqual(["minimum_probability_by_deadline"], policies["current"]["cases"]["stress"]["failed_guardrails"])
        self.assertEqual("90", policies["proposed"]["weighted_objective"])
        self.assertEqual("30", policies["current"]["cases"]["stress"]["weighted_value"])
        raw = materialize(design, "stress")
        self.assertEqual(["0.6", "0.4"], [o["probability"] for o in raw["routes"][0]["outcomes"]])
        self.assertEqual("0.8", design.document["baseline"]["routes"][0]["outcomes"][0]["probability"])

    def test_budget_and_both_objective_directions(self):
        for metric, total, delta in [("maximize_expected_recipient_amount", "85", "15"),
                                     ("minimize_expected_sender_cost", "15", "-15")]:
            comparison = compare(load_design(sample(metric)))
            hold = switches(comparison, "current", "proposed", 0)
            self.assertEqual(["stress"], hold["failed_cases"])
            plan = switches(comparison, "current", "proposed", 1)
            self.assertEqual(["stress"], plan["selected_cases"])
            self.assertEqual({"control": "a", "stress": "b"}, plan["assignments"])
            self.assertTrue(plan["eligible"])
            self.assertEqual((total, delta), (plan["weighted_objective"], plan["signed_change"]))
            self.assertEqual(["stress", "control"], switches(comparison, "current", "proposed", 2)["selected_cases"])

    def test_never_switch_into_ineligible_case_and_skip_unhelpful_switch(self):
        design = load_design(sample())
        held = switches(compare(design), "proposed", "current", 2)
        self.assertEqual([], held["selected_cases"])
        self.assertEqual("90", held["weighted_objective"])

    def test_complete_coverage_and_synthetic_boundaries(self):
        for mutate in (
            lambda s: s["baseline"].update(fictional=False),
            lambda s: s["baseline"].pop("objective"),
            lambda s: s["policies"]["current"].pop("stress"),
            lambda s: s["policies"]["current"].update(control=[]),
            lambda s: s["cases"]["control"].update(weight="0.499"),
            lambda s: s["cases"]["stress"]["transfers"][0].update(mass="0.8"),
            lambda s: s["cases"]["stress"]["transfers"][0].update(to="success"),
            lambda s: s["cases"]["stress"]["transfers"][0].update(route="missing"),
            lambda s: s["cases"].update({str(i): s["cases"]["stress"] for i in range(33)}),
            lambda s: s["cases"]["stress"].update(transfers=s["cases"]["stress"]["transfers"] * 17),
        ):
            design = sample()
            mutate(design)
            with self.subTest(mutate=mutate), self.assertRaises(InputError):
                load_design(design)

    def test_v1_numeric_exponent_round_trip(self):
        source = baseline()
        source["transaction"]["volume_per_period"] = Decimal("1e18")
        design = load_design(starter(source))
        self.assertEqual(Decimal("1e18"), design.cases["control"].transaction.volume_per_period)

    def test_seal_and_tamper(self):
        original = seal(load_design(sample()), "current", "proposed", 1)
        self.assertTrue(replay(original)["verified"])
        for mutate in (lambda p: p["plan"].update(weighted_objective="0"),
                       lambda p: p["plan"].update(eligible=1),
                       lambda p: p["plan"].update(limit=True),
                       lambda p: p["plan"].update(current=[]),
                       lambda p: p.update(study_sha256="bad"),
                       lambda p: p["study"]["baseline"].update(description="edited")):
            packet = deepcopy(original)
            mutate(packet)
            with self.assertRaises(InputError):
                replay(packet)

    def test_real_cli_author_revision_export_and_recover(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            initial = root / "source.json"
            initial.write_text(json.dumps(baseline()), encoding="utf-8")

            def run(action, path, *args, expected=0):
                with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
                    status = main(["study", action, str(path), *map(str, args)])
                self.assertEqual(expected, status, err.getvalue())
                return out.getvalue()

            first, second, third, fourth = [root / f"study-{i}.json" for i in range(4)]
            run("init", initial, "--output", first)
            saved = first.read_bytes()
            run("split", first, "--case", "control", "--new-case", "pilot", "--weight", "0.2", "--output", second)
            run("transfer", second, "--case", "pilot", "--route", "b", "--from", "success", "--to", "failure",
                "--mass", "0.3", "--output", third)
            run("assign", third, "--case", "pilot", "--policy", "proposed", "--route", "a", "--output", fourth)
            self.assertEqual(saved, first.read_bytes())
            run("assign", fourth, "--case", "pilot", "--policy", "proposed", "--route", "b", "--output", first, expected=2)
            self.assertEqual(saved, first.read_bytes())
            result = json.loads(run("compare", fourth))
            self.assertEqual("0.2", result["policies"]["proposed"]["cases"]["pilot"]["weight"])
            self.assertEqual("a", result["policies"]["proposed"]["cases"]["pilot"]["route"])
            self.assertEqual("88", result["policies"]["proposed"]["weighted_objective"])
            external = root / "case.json"
            run("materialize", fourth, "--case", "pilot", "--output", external)
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(0, main(["evaluate", str(external)]))
            ranking = json.loads(out.getvalue())["ranking"]
            self.assertEqual("b", ranking["guardrail_rejections"][0]["route_id"])
            packet = root / "packet.json"
            run("seal", fourth, "--current", "current", "--proposed", "proposed", "--limit", 1, "--output", packet)
            moved = root / "review.json"
            packet.rename(moved)
            self.assertTrue(json.loads(run("replay", moved))["verified"])
            external.write_text('{"version":"bad","version":"bad"}', encoding="utf-8")
            run("replay", external, expected=2)
            self.assertTrue(json.loads(run("replay", moved))["verified"])
