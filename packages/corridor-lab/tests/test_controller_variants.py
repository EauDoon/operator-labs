import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path

from corridor_lab.cli import main as cli_main
from corridor_lab.gui_controller import CorridorGuiController
from corridor_lab.projects import MAX_VARIANTS, PROJECT_MANIFEST_NAME, load_project
from helpers import route, scenario


def make_variant_project(root: Path) -> Path:
    """Create a project with a derived variant; root IS the project directory."""
    project_root = root
    project_root.mkdir(parents=True, exist_ok=True)
    inputs = project_root / "inputs"
    inputs.mkdir()
    (inputs / "scenario.json").write_text(json.dumps(scenario(routes=[route("fictional-embedded")])), encoding="utf-8")
    with redirect_stdout(StringIO()):
        assert cli_main(["project", "create", "--directory", str(project_root), "--project-id", "fictional-variants",
                         "--scenario", str(inputs / "scenario.json"),
                         "--experiment", "deadline-sweep:transaction-sweep:parameter=deadline_hours;values=1,2,8"]) == 0
        assert cli_main(["project", "add-variant", str(project_root), "--variant", "tight",
                         "--changes", "transaction.deadline_hours=1"]) == 0
    return project_root / PROJECT_MANIFEST_NAME


class ControllerVariantTests(unittest.TestCase):
    def test_standalone_variants_use_the_original_inputs_until_replaced(self):
        controller = CorridorGuiController()
        self.assertIsNone(controller.load_builtin_demo().error)
        self.assertIsNone(controller.apply_transaction_edits(deadline_hours="9").error)
        source = controller.scenario_source
        original = controller.transaction_fields()
        self.assertIsNone(controller.add_variant("tight", {"transaction": {"deadline_hours": "2"}}).error)
        changes = {"transaction": {"send_amount": "1256.00"}}
        self.assertIsNone(controller.add_variant("large", changes).error)
        self.assertIsNone(controller.add_variant("both", changes, base="tight").error)
        before = controller.compare_variants().report
        self.assertIsNotNone(before)
        for name, fields in (
            ("tight", dict(original, deadline_hours="2")),
            ("large", dict(original, send_amount="1256.00")),
            ("both", dict(original, send_amount="1256.00", deadline_hours="2")),
            ("tight", dict(original, deadline_hours="2")),
        ):
            self.assertIsNone(controller.apply_variant(name).error)
            self.assertEqual(controller.transaction_fields(), fields)
            self.assertEqual(controller.scenario_source, f"Variant {name} applied to {source}")
            self.assertEqual(controller.compare_variants().report, before)
            self.assertEqual(controller.last_report_scenario_source, source)

        self.assertIsNotNone(controller.validate_and_use_scenario_text("{").error)
        self.assertIsNone(controller.apply_variant("large").error)
        self.assertEqual(controller.transaction_fields()["deadline_hours"], "9")
        draft = json.loads(controller.scenario_draft_text)
        draft["transaction"]["deadline_hours"] = "6"
        self.assertIsNone(controller.validate_and_use_scenario_text(json.dumps(draft)).error)
        self.assertIsNone(controller.active_variant)
        self.assertIsNone(controller.apply_variant("large").error)
        self.assertEqual(controller.transaction_fields()["deadline_hours"], "6")

    def test_saved_variant_names_remain_distinct_from_the_declared_base(self):
        with tempfile.TemporaryDirectory() as temporary:
            manifest = make_variant_project(Path(temporary))
            scenario_id = "fictional-test-scenario"
            before = manifest.read_bytes()
            with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
                self.assertEqual(cli_main(["project", "add-variant", str(manifest), "--variant", "scenario",
                                           "--changes", "transaction.deadline_hours=-1"]), 2)
            self.assertEqual(manifest.read_bytes(), before)
            with redirect_stdout(StringIO()):
                for name in ("scenario", scenario_id):
                    self.assertEqual(cli_main(["project", "add-variant", str(manifest), "--variant", name,
                                               "--changes", "transaction.deadline_hours=0.1"]), 0)
            with redirect_stdout(StringIO()) as output:
                self.assertEqual(cli_main(["project", "show-variant", str(manifest), "--variant", "scenario",
                                           "--format", "json"]), 0)
            change, = json.loads(output.getvalue())["rows"]
            self.assertEqual((change["field"], change["base"], change["variant"]), ("deadline_hours", "3", "0.1"))
            with redirect_stdout(StringIO()) as output:
                self.assertEqual(cli_main(["project", "compare-variants", str(manifest), "--variant", "scenario",
                                           "--format", "json"]), 0)
            rows = json.loads(output.getvalue())["rows"]
            probabilities = {r["variant"]: r["value"] for r in rows if r["metric"] == "probability_by_deadline"}
            self.assertEqual(probabilities, {"Base scenario (scenario)": "0.8", "scenario": "0"})

            controller = CorridorGuiController()
            self.assertIsNone(controller.open_project(manifest).error)
            self.assertIsNone(controller.robustness_over_variants("probability_by_deadline_at_least=0.8").error)
            details = {r["scenario"]: r["satisfied"] for r in controller.last_report["rows"]
                       if r["constraint"] == "probability_by_deadline_at_least"}
            self.assertTrue(details[f"Base scenario ({scenario_id})"])
            self.assertFalse(details[scenario_id])
            self.assertFalse(details["scenario"])
            self.assertIsNone(controller.apply_variant("scenario").error)
            self.assertEqual(controller.transaction_fields()["deadline_hours"], "0.1")

    def test_open_project_loads_variants_and_applies_them(self):
        with tempfile.TemporaryDirectory() as temporary:
            manifest_path = make_variant_project(Path(temporary))
            controller = CorridorGuiController()
            self.assertIsNone(controller.open_project(manifest_path).error)
            self.assertEqual(controller.variant_names(), ("tight",))
            applied = controller.apply_variant("tight")
            self.assertIsNone(applied.error)
            self.assertEqual(controller.transaction_fields()["deadline_hours"], "1")
            self.assertTrue(controller.scenario_unsaved)
            self.assertEqual(controller.active_variant, "tight")
            self.assertIsNone(controller.last_report)
            self.assertIsNone(controller.compare().error)

    def test_evidence_follows_the_declared_variant_base_instead_of_click_history(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            manifest = make_variant_project(root / "project")
            controller = CorridorGuiController()
            self.assertIsNone(controller.open_project(manifest).error)
            base = str(manifest.parent / "inputs" / "scenario.json")
            amount = {"transaction": {"send_amount": "115.00"}}
            self.assertIsNone(controller.add_variant("wide", amount).error)
            for name in ("tight", "wide", "wide"):
                self.assertIsNone(controller.apply_variant(name).error)
            self.assertEqual(controller.transaction_fields()["deadline_hours"], "3")
            active = f"Variant wide applied to {base}"
            self.assertEqual(controller.scenario_source, active)

            for label, action, expected in (
                ("current", controller.evaluate, active),
                ("diff", lambda: controller.show_variant_diff("tight"), base),
                ("compare", controller.compare_variants, base),
                ("robustness", lambda: controller.robustness_over_variants("probability_by_deadline_at_least=0.8"), base),
                ("again", controller.evaluate, active),
            ):
                self.assertIsNone(action().error)
                output = root / f"{label}.json"
                self.assertIsNone(controller.export_evidence(output).error)
                self.assertEqual(json.loads(output.read_text(encoding="utf-8"))["inputs"]["scenario"], expected)

    def test_variant_diff_and_comparison_match_the_cli(self):
        with tempfile.TemporaryDirectory() as temporary, redirect_stdout(StringIO()):
            project_root = Path(temporary) / "project"
            manifest_path = make_variant_project(project_root)
            controller = CorridorGuiController()
            self.assertIsNone(controller.open_project(manifest_path).error)
            diff = controller.show_variant_diff("tight")
            self.assertIsNone(diff.error)
            comparison = controller.compare_variants()
            self.assertIsNone(comparison.error)
            cli_diff = Path(temporary) / "diff.json"
            cli_comparison = Path(temporary) / "comparison.json"
            self.assertEqual(cli_main(["project", "show-variant", str(project_root), "--variant", "tight", "--format", "json", "--output", str(cli_diff)]), 0)
            self.assertEqual(cli_main(["project", "compare-variants", str(project_root), "--format", "json", "--output", str(cli_comparison)]), 0)
            self.assertEqual(diff.report, json.loads(cli_diff.read_text(encoding="utf-8")))
            self.assertEqual(comparison.report, json.loads(cli_comparison.read_text(encoding="utf-8")))

    def test_save_project_preserves_file_and_derived_variants_on_transfer(self):
        with tempfile.TemporaryDirectory() as temporary, redirect_stdout(StringIO()):
            root = Path(temporary)
            source, destination = root / "sender", root / "recipient"
            source.mkdir()
            destination.mkdir()
            base, alternative = source / "base.json", source / "alternative.json"
            base.write_text(json.dumps(scenario(routes=[route("base")])), encoding="utf-8")
            alternative.write_text(json.dumps(scenario(routes=[route("other")])), encoding="utf-8")
            original = alternative.read_bytes()
            self.assertEqual(cli_main(["project", "create", "--directory", str(source), "--project-id", "sender",
                                       "--scenario", str(base), "--variant", f"alternate={alternative}"]), 0)
            controller = CorridorGuiController()
            self.assertIsNone(controller.open_project(source).error)
            self.assertIsNone(controller.add_variant("wide", {"transaction": {"volume_per_period": "500"}}).error)
            self.assertIsNone(controller.save_project(destination, "recipient").error)
            source.rename(root / "offline")
            copied = load_project(destination)
            self.assertFalse(copied.problems)
            self.assertIn("alternate", copied.manifest.variants)
            self.assertEqual(copied.resolved["variant alternate"].read_bytes(), original)
            self.assertEqual(set(copied.manifest.derived_variants), {"wide"})
            fresh = CorridorGuiController()
            self.assertIsNone(fresh.open_project(destination).error)
            self.assertEqual(fresh.variant_names(), ("wide",))
            self.assertIsNone(fresh.apply_variant("wide").error)
            self.assertEqual(fresh.transaction_fields()["volume_per_period"], "500")

    def test_file_variants_reserve_names_and_count_toward_the_desktop_limit(self):
        with tempfile.TemporaryDirectory() as temporary, redirect_stdout(StringIO()):
            root = Path(temporary)
            base = root / "base.json"
            base.write_text(json.dumps(scenario(routes=[route()])), encoding="utf-8")
            args = ["project", "create", "--directory", str(root), "--project-id", "mixed", "--scenario", str(base)]
            for index in range(MAX_VARIANTS - 1):
                args.extend(["--variant", f"file-{index}={base}"])
            self.assertEqual(cli_main(args), 0)
            controller = CorridorGuiController()
            self.assertIsNone(controller.open_project(root).error)
            changes = {"transaction": {"deadline_hours": "5"}}
            self.assertIn("file-0", str(controller.add_variant("file-0", changes).error))
            self.assertIsNone(controller.add_variant("fits", changes).error)
            self.assertIn(str(MAX_VARIANTS), str(controller.add_variant("extra", changes).error))
            self.assertEqual(controller.variant_names(), ("fits",))
            self.assertIsNone(controller.open_project(make_variant_project(root / "next")).error)
            self.assertIsNone(controller.add_variant("file-0", changes).error)

    def test_staged_variant_persists_through_save_project(self):
        with tempfile.TemporaryDirectory() as temporary, redirect_stdout(StringIO()):
            source_root = Path(temporary) / "source"
            manifest_path = make_variant_project(source_root)
            controller = CorridorGuiController()
            self.assertIsNone(controller.open_project(manifest_path).error)
            self.assertIsNone(controller.add_variant("wide", {"transaction": {"volume_per_period": "500"}}).error)
            self.assertEqual(controller.variant_names(), ("tight", "wide"))
            destination = Path(temporary) / "saved"
            destination.mkdir()
            self.assertIsNone(controller.save_project(destination, "fictional-saved-variants").error)
            fresh = CorridorGuiController()
            self.assertIsNone(fresh.open_project(destination / PROJECT_MANIFEST_NAME).error)
            self.assertEqual(fresh.variant_names(), ("tight", "wide"))
            self.assertIsNone(fresh.apply_variant("wide").error)
            self.assertEqual(fresh.transaction_fields()["volume_per_period"], "500")

    def test_rejected_variant_change_leaves_state_untouched(self):
        with tempfile.TemporaryDirectory() as temporary:
            manifest_path = make_variant_project(Path(temporary))
            controller = CorridorGuiController()
            self.assertIsNone(controller.open_project(manifest_path).error)
            rejected = controller.add_variant("bad", {"transaction": {"deadline_hours": "-3"}})
            self.assertIsNotNone(rejected.error)
            self.assertEqual(controller.variant_names(), ("tight",))
            self.assertEqual(controller.transaction_fields()["deadline_hours"], "3")

    def test_compare_variants_explains_unknown_names(self):
        with tempfile.TemporaryDirectory() as temporary:
            manifest_path = make_variant_project(Path(temporary))
            controller = CorridorGuiController()
            self.assertIsNone(controller.open_project(manifest_path).error)
            result = controller.compare_variants(("ghost",))
            self.assertIsNotNone(result.error)
            self.assertIn("ghost", result.error)


if __name__ == "__main__":
    unittest.main()


class ChainedVariantControllerTests(unittest.TestCase):
    def test_chained_variant_applies_cumulative_changes(self):
        with tempfile.TemporaryDirectory() as temporary, redirect_stdout(StringIO()):
            manifest_path = make_variant_project(Path(temporary))
            controller = CorridorGuiController()
            self.assertIsNone(controller.open_project(manifest_path).error)
            self.assertIsNone(controller.add_variant(
                "tight-plus-fee", {"routes": {"fictional-embedded": {"fixed_fee_send": "5.00"}}}, base="tight").error)
            self.assertIsNone(controller.apply_variant("tight-plus-fee").error)
            fields = controller.transaction_fields()
            self.assertEqual(fields["deadline_hours"], "1")
            diff = controller.show_variant_diff("tight-plus-fee")
            self.assertIsNone(diff.error)
            by_field = {row["field"]: row for row in diff.report["rows"]}
            self.assertEqual(by_field["deadline_hours"]["variant"], "1")
            self.assertEqual(by_field["fixed_fee_send"]["variant"], "5.00")
            comparison = controller.compare_variants()
            self.assertIn("tight-plus-fee", {row["variant"] for row in comparison.report["rows"]})

    def test_chained_base_must_exist_and_cycles_are_refused(self):
        with tempfile.TemporaryDirectory() as temporary:
            manifest_path = make_variant_project(Path(temporary))
            controller = CorridorGuiController()
            self.assertIsNone(controller.open_project(manifest_path).error)
            missing = controller.add_variant("orphan", {"transaction": {"deadline_hours": "2"}}, base="ghost")
            self.assertIsNotNone(missing.error)
            self.assertIn("unknown variant", missing.error)
            self.assertIsNone(controller.add_variant(
                "swap", {"transaction": {"deadline_hours": "1"}}, base="tight").error)
            cycle = controller.add_variant(
                "tight-cycle", {"transaction": {"deadline_hours": "1"}}, base="tight")
            self.assertIsNone(cycle.error)
