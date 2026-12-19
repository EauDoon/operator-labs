import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from corridor_lab.cli import main as cli_main
from corridor_lab.gui import CorridorLabApp
from corridor_lab.gui_controller import CorridorGuiController
from corridor_lab.projects import PROJECT_MANIFEST_NAME
from helpers import route, scenario


def make_project(root: Path, *, with_routes: bool = True, with_baseline: bool = True, with_variant: bool = False) -> Path:
    inputs = root / "inputs"
    inputs.mkdir(parents=True, exist_ok=True)
    scenario_path = inputs / "scenario.json"
    scenario_path.write_text(json.dumps(scenario(routes=[route("fictional-embedded")])), encoding="utf-8")
    routes_path = None
    if with_routes:
        routes_path = inputs / "routes"
        routes_path.mkdir(exist_ok=True)
        (routes_path / "one.json").write_text(json.dumps(route("fictional-route-one")), encoding="utf-8")
    baseline_path = None
    if with_baseline:
        baseline_path = inputs / "baseline.json"
        baseline_path.write_text(json.dumps(scenario(routes=[route("fictional-embedded")])), encoding="utf-8")
    manifest = cli_main(["project", "create", "--directory", str(root), "--project-id", "fictional-gui-project",
                         "--scenario", str(scenario_path),
                         *(["--variant", f"reference={scenario_path}"] if with_variant else []),
                         *(["--routes", str(routes_path)] if routes_path else []),
                         *(["--baseline", str(baseline_path)] if baseline_path else []),
                         "--experiment", "deadline-sweep:transaction-sweep:parameter=deadline_hours;values=1,2,8"])
    assert manifest == 0
    return root / PROJECT_MANIFEST_NAME


class ControllerProjectTests(unittest.TestCase):
    def test_copy_refuses_changed_inputs_and_can_retry_without_losing_edits(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "example.json"
            source.write_text(json.dumps(scenario(routes=[route()])), encoding="utf-8")
            folder = root / "selected"
            folder.mkdir()
            one = folder / "one.json"
            one.write_text(json.dumps(route("original")), encoding="utf-8")
            controller = CorridorGuiController()
            self.assertIsNone(controller.load_scenario_file(source).error)
            self.assertIsNone(controller.load_routes_path(folder).error)
            self.assertIsNone(controller.apply_transaction_edits("1100.00").error)
            report = controller.compare().report
            draft = controller.scenario_draft_text
            target = root / "copy"
            target.mkdir()
            for path, changed in ((source, scenario(routes=[route("another")])), (one, route("revised"))):
                original = path.read_bytes()
                path.write_text(json.dumps(changed), encoding="utf-8")
                self.assertIn("changed on disk", controller.save_project(target, "copy").error)
                self.assertEqual(list(target.iterdir()), [])
                self.assertEqual(controller.scenario_draft_text, draft)
                self.assertIs(controller.last_report, report)
                self.assertEqual(controller.scenario_file, source)
                path.write_bytes(original)
            self.assertIsNone(controller.save_project(target, "copy").error)
            self.assertTrue(controller.has_unsaved_changes())
            self.assertEqual(controller.transaction_fields()["send_amount"], "1100.00")

    def test_copy_checks_saved_routes_against_selection_not_applied_variant(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source.json"
            source.write_text(json.dumps(scenario(routes=[])), encoding="utf-8")
            selection = root / "one.json"
            selection.write_text(json.dumps(route("original")), encoding="utf-8")
            controller = CorridorGuiController()
            self.assertIsNone(controller.load_scenario_file(source).error)
            self.assertIsNone(controller.load_routes_path(selection).error)
            project = root / "project"
            project.mkdir()
            self.assertIsNone(controller.save_project(project, "project").error)
            self.assertIsNone(controller.open_project(project).error)
            self.assertIsNone(controller.add_variant("lower", {"routes": {"original": {"fixed_fee_send": "1"}}}).error)
            self.assertIsNone(controller.apply_variant("lower").error)
            copy = root / "copy"
            copy.mkdir()
            self.assertIsNone(controller.save_project(copy, "copy").error)
            controller.routes_path.write_text(json.dumps(route("new")), encoding="utf-8")
            third = root / "third"
            third.mkdir()
            self.assertIn("routes changed on disk", controller.save_project(third, "third").error)
            self.assertEqual(list(third.iterdir()), [])

    def test_route_budget_uses_the_current_scenario_before_staging(self):
        controller = CorridorGuiController()
        raw = scenario(routes=[route("first"), route("second")])
        self.assertIsNone(controller.validate_and_use_scenario_text(json.dumps(raw)).error)
        fields = {"parameter_a": "fx_rate", "parameter_b": "fixed_fee_send",
                  "values_a": ",".join(map(str, range(1, 17))), "values_b": ",".join(map(str, range(1, 18)))}
        self.assertIn("544", str(controller.add_saved_experiment("large", "stress-grid", fields).error))
        self.assertEqual(controller.saved_experiment_names(), ())
        fields["values_b"] = fields["values_a"]
        self.assertIsNone(controller.add_saved_experiment("fits", "stress-grid", fields).error)

    def test_oversized_grid_does_not_change_draft(self):
        with tempfile.TemporaryDirectory() as temporary:
            controller = CorridorGuiController()
            self.assertIsNone(controller.open_project(make_project(Path(temporary))).error)
            fields = {"parameter_a": "fx_rate", "parameter_b": "fixed_fee_send",
                      "values_a": ",".join(map(str, range(1, 28))), "values_b": ",".join(map(str, range(1, 20)))}
            result = controller.add_saved_experiment("large", "stress-grid", fields)
            self.assertIn("513", str(result.error))
            self.assertIn("512", str(result.error))
            self.assertEqual(controller.saved_experiment_names(), ("deadline-sweep",))

    def test_quantile_route_budget_preserves_the_desktop_draft(self):
        controller = CorridorGuiController()
        raw = scenario(routes=[route(f"route-{i}") for i in range(9)])
        self.assertIsNone(controller.validate_and_use_scenario_text(json.dumps(raw)).error)
        values = ",".join(f"0.{i:02d}" for i in range(1, 57))
        add = controller.add_saved_experiment
        self.assertIsNone(add("fits", "resolution-quantiles", {"probabilities": values}).error)
        result = add("large", "resolution-quantiles", {"probabilities": values + ",0.57"})
        self.assertIn("513", str(result.error))
        self.assertEqual(controller.saved_experiment_names(), ("fits",))

    def test_invalid_quantile_leaves_desktop_draft_unchanged(self):
        with tempfile.TemporaryDirectory() as temporary:
            controller = CorridorGuiController()
            self.assertIsNone(controller.open_project(make_project(Path(temporary))).error)
            result = controller.add_saved_experiment("early", "resolution-quantiles", {"probabilities": "0,0.5"})
            self.assertIn("early", str(result.error))
            self.assertEqual(controller.saved_experiment_names(), ("deadline-sweep",))
            self.assertIsNone(controller.add_saved_experiment("early", "deadline-target", {"probability": "0"}).error)

    def test_refuse_transaction_parameter_in_route_sensitivity(self):
        with tempfile.TemporaryDirectory() as temporary:
            controller = CorridorGuiController()
            self.assertIsNone(controller.open_project(make_project(Path(temporary))).error)
            result = controller.add_saved_experiment(
                "typo", "sensitivity", {"parameter": "deadline_hours", "values": "1,2"})
            self.assertIn("typo", str(result.error))
            self.assertEqual(controller.saved_experiment_names(), ("deadline-sweep",))

    def test_project_switch_with_invalid_routes_preserves_working_state(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            controller = CorridorGuiController()
            self.assertIsNone(controller.open_project(make_project(root / "first")).error)
            self.assertIsNone(controller.apply_transaction_edits(send_amount="119.00").error)
            result = controller.run_saved_experiment("deadline-sweep")
            self.assertIsNone(result.error)
            active = controller.scenario
            draft = controller.scenario_draft_text
            selected = controller.selected_routes

            incoming = root / "second"
            incoming.mkdir()
            source, routes = incoming / "scenario.json", incoming / "route.json"
            source.write_text(json.dumps(scenario(routes=[route("other")])), encoding="utf-8")
            routes.write_text("{}", encoding="utf-8")
            self.assertEqual(cli_main(["project", "create", "--directory", str(incoming),
                                       "--project-id", "second", "--scenario", str(source), "--routes", str(routes)]), 0)
            rejected = controller.open_project(incoming)
            self.assertIn("route.json", rejected.error)
            self.assertEqual(controller.last_error, rejected.error)
            self.assertIs(controller.scenario, active)
            self.assertEqual(controller.scenario_draft_text, draft)
            self.assertTrue(controller.scenario_unsaved)
            self.assertEqual(controller.selected_routes, selected)
            self.assertIs(controller.last_report, result.report)
            self.assertEqual(controller.run_saved_experiment("deadline-sweep").report, result.report)

            routes.write_text(json.dumps(route("repaired")), encoding="utf-8")
            self.assertEqual(cli_main(["project", "refresh", str(incoming), "--input", "routes"]), 0)
            self.assertIsNone(controller.open_project(incoming).error)
            self.assertEqual(controller.project_id, "second")
            self.assertEqual(controller.selected_routes[0].route_id, "repaired")
            self.assertIsNone(controller.last_report)
            self.assertIsNone(controller.baseline_file)

    def test_project_switch_clears_previous_preview_and_empty_selections(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "scenario.json"
            source.write_text(json.dumps(scenario(routes=[route()])), encoding="utf-8")
            self.assertEqual(cli_main(["project", "create", "--directory", str(root),
                                       "--project-id", "fresh", "--scenario", str(source)]), 0)
            tk = Mock()
            tk.StringVar.side_effect = lambda **kwargs: Mock()
            app = CorridorLabApp(Mock(), tk, Mock(), Mock(), Mock(), Mock(), Mock())
            app.filedialog.askopenfilename.return_value = str(root / PROJECT_MANIFEST_NAME)
            app._open_project()
            app.messagebox.showerror.assert_not_called()
            app.baseline_var.set.assert_called_once_with("")
            app.selected_experiment_var.set.assert_called_once_with("")
            app.selected_variant_var.set.assert_called_once_with("")
            app.preview.delete.assert_called_once_with("1.0", "end")

    def test_open_project_loads_inputs_baseline_and_experiments(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            manifest_path = make_project(root)
            controller = CorridorGuiController()
            result = controller.open_project(manifest_path)
            self.assertIsNone(result.error)
            self.assertEqual(result.report["project_id"], "fictional-gui-project")
            self.assertEqual(result.report["experiments"], ["deadline-sweep"])
            self.assertEqual(controller.scenario_source, str(root / "inputs" / "scenario.json"))
            self.assertIsNotNone(controller.selected_routes)
            self.assertEqual(controller.baseline_file, root / "inputs" / "baseline.json")
            self.assertEqual(controller.saved_experiment_names(), ("deadline-sweep",))
            self.assertIsNone(controller.last_report)

    def test_open_project_with_missing_input_reports_and_changes_nothing(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            manifest_path = make_project(root)
            (root / "inputs" / "scenario.json").unlink()
            controller = CorridorGuiController()
            result = controller.open_project(manifest_path)
            self.assertIsNotNone(result.error)
            self.assertIn("missing input", result.error)
            self.assertIsNone(controller.scenario)
            self.assertEqual(controller.saved_experiment_names(), ())

    def test_run_saved_experiment_matches_the_cli_report(self):
        with tempfile.TemporaryDirectory() as temporary, __import__("contextlib").redirect_stdout(__import__("io").StringIO()):
            project_root = Path(temporary) / "project"
            project_root.mkdir()
            manifest_path = make_project(project_root)
            controller = CorridorGuiController()
            self.assertIsNone(controller.open_project(manifest_path).error)
            result = controller.run_saved_experiment("deadline-sweep")
            self.assertIsNone(result.error)
            cli_output = Path(temporary) / "cli-run.json"
            self.assertEqual(cli_main(["project", "run", str(project_root), "--output", str(cli_output)]), 0)
            combined = json.loads(cli_output.read_text(encoding="utf-8"))
            self.assertEqual(result.report, combined["items"][0]["report"])
            self.assertIn(str(project_root / "inputs" / "scenario.json"), [str(path) for path in controller.last_report_inputs])

    def test_portfolio_evidence_ignores_the_open_project_until_project_work_resumes(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            project = make_project(root / "project")
            portfolio = root / "portfolio"
            portfolio.mkdir()
            (portfolio / "one.json").write_text(json.dumps(scenario(routes=[route("batch")])), encoding="utf-8")
            controller = CorridorGuiController()
            self.assertIsNone(controller.open_project(project).error)
            self.assertIsNone(controller.diff_against_baseline(controller.baseline_file).error)
            self.assertIsNone(controller.run_portfolio_batch(portfolio, False, False).error)
            evidence = root / "batch.json"
            self.assertIsNone(controller.export_evidence(evidence).error)
            inputs = json.loads(evidence.read_text(encoding="utf-8"))["inputs"]
            self.assertEqual(inputs["scenario"], f"each JSON scenario in {portfolio}")
            self.assertEqual(inputs["routes"], "routes embedded in each scenario")
            self.assertIsNone(inputs["baseline"])
            self.assertIsNone(inputs["project"])
            self.assertNotIn("project_inputs", inputs)

            self.assertIsNone(controller.compare().error)
            next_evidence = root / "comparison.json"
            self.assertIsNone(controller.export_evidence(next_evidence).error)
            resumed = json.loads(next_evidence.read_text(encoding="utf-8"))["inputs"]
            self.assertEqual(resumed["project"], str(project))
            self.assertEqual(resumed["project_inputs"], controller.project_inputs)

    def test_evidence_keeps_the_analysed_inputs_until_rerun_after_save_as(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source, saved = root / "source", root / "saved"
            manifest = make_project(source)
            saved.mkdir()
            controller = CorridorGuiController()

            def evidence(name):
                path = root / name
                self.assertIsNone(controller.export_evidence(path).error)
                return json.loads(path.read_text(encoding="utf-8"))

            self.assertIsNone(controller.open_project(manifest).error)
            self.assertIsNone(controller.compare().error)
            original = evidence("before.json")
            self.assertEqual(original["inputs"]["project"], str(manifest))
            self.assertIsNone(controller.save_project(saved, "copy").error)
            source.rename(root / "offline")
            self.assertEqual(evidence("again.json"), original)
            self.assertIsNone(controller.compare().error)
            inputs = evidence("rerun.json")["inputs"]
            self.assertEqual(inputs["project"], str(saved / PROJECT_MANIFEST_NAME))
            self.assertEqual(inputs["scenario"], str(saved / "inputs" / "scenario.json"))
            self.assertEqual(inputs["routes"], str(saved / "inputs" / "routes"))

    def test_saving_a_standalone_report_does_not_add_project_inputs_retroactively(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            scenario_path = root / "standalone.json"
            scenario_path.write_text(json.dumps(scenario(routes=[route("test")])), encoding="utf-8")
            saved = root / "saved"
            saved.mkdir()
            controller = CorridorGuiController()
            self.assertIsNone(controller.load_scenario_file(scenario_path).error)
            self.assertIsNone(controller.compare().error)
            self.assertIsNone(controller.save_project(saved, "copy").error)
            path = root / "standalone-evidence.json"
            self.assertIsNone(controller.export_evidence(path).error)
            inputs = json.loads(path.read_text(encoding="utf-8"))["inputs"]
            self.assertIsNone(inputs["project"])
            self.assertNotIn("project_inputs", inputs)
            self.assertEqual(inputs["scenario"], str(scenario_path))

    def test_save_as_uses_copied_inputs_when_original_goes_offline(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source, saved, third = root / "source", root / "saved", root / "third"
            manifest = make_project(source, with_variant=True)
            saved.mkdir()
            third.mkdir()
            controller = CorridorGuiController()
            self.assertIsNone(controller.open_project(manifest).error)
            app = Mock(controller=controller)
            app.baseline_var.get.return_value = str(controller.baseline_file)
            app.filedialog.askdirectory.return_value = str(saved)
            app.simpledialog.askstring.side_effect = ["copied", ""]
            CorridorLabApp._save_project(app)
            app._show_error.assert_not_called()
            source.rename(root / "offline")
            inputs = saved / "inputs"
            self.assertEqual(controller.scenario_file, inputs / "scenario.json")
            self.assertEqual(controller.file_variants, {"reference": inputs / "scenario.json"})
            self.assertEqual(controller.routes_path, inputs / "routes")
            self.assertEqual(controller.baseline_file, inputs / "baseline.json")
            app.scenario_var.set.assert_called_once_with(str(controller.scenario_file))
            app.routes_var.set.assert_called_once_with(str(controller.routes_path))
            app.baseline_var.set.assert_called_once_with(str(controller.baseline_file))
            self.assertIsNone(controller.diff_against_baseline(controller.baseline_file).error)
            self.assertIsNone(controller.save_project(third, "third").error)
            saved.rename(root / "second-offline")
            self.assertIsNone(controller.run_saved_experiment("deadline-sweep").error)
            self.assertIsNone(CorridorGuiController().open_project(third).error)

    def test_save_as_preserves_edits_and_a_pending_baseline_selection(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            controller = CorridorGuiController()
            self.assertIsNone(controller.open_project(make_project(root / "source")).error)
            self.assertIsNone(controller.apply_transaction_edits(deadline_hours="7").error)
            draft = controller.scenario_draft_text
            destination = root / "copy"
            destination.mkdir()
            app = Mock(controller=controller)
            app.baseline_var.get.return_value = str(root / "pending.json")
            app.filedialog.askdirectory.return_value = str(destination)
            app.simpledialog.askstring.side_effect = ["copy", ""]
            CorridorLabApp._save_project(app)
            app._show_error.assert_not_called()
            app.baseline_var.set.assert_not_called()
            self.assertTrue(controller.scenario_unsaved)
            self.assertEqual(controller.scenario_draft_text, draft)
            self.assertTrue(controller.has_unsaved_changes())
            self.assertIn("unsaved", controller.scenario_source)
            self.assertIn(str(destination / "inputs" / "scenario.json"), controller.scenario_source)
            self.assertIsNotNone(controller.save_project(destination, "refused").error)
            self.assertEqual(controller.project_id, "copy")
            self.assertEqual(controller.scenario_file, destination / "inputs" / "scenario.json")

    def test_first_save_uses_the_copied_scenario_as_the_variant_base(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "scenario.json"
            source.write_text(json.dumps(scenario(routes=[route("one")])), encoding="utf-8")
            target = root / "copy"
            target.mkdir()
            live = CorridorGuiController()
            self.assertIsNone(live.load_scenario_file(source).error)
            self.assertIsNone(live.apply_transaction_edits("158.00").error)
            self.assertIsNone(live.add_variant("tight", {"transaction": {"deadline_hours": "1"}}).error)
            self.assertIsNone(live.save_project(target, "copy").error)
            self.assertEqual(live.transaction_fields()["send_amount"], "158.00")
            self.assertTrue(live.has_unsaved_changes())

            reopened = CorridorGuiController()
            self.assertIsNone(reopened.open_project(target).error)
            for controller in (live, reopened):
                self.assertIsNone(controller.apply_variant("tight").error)
                self.assertEqual(controller.transaction_fields()["send_amount"], "100.00")
                self.assertEqual(controller.transaction_fields()["deadline_hours"], "1")

    def test_staged_experiments_persist_through_save_project(self):
        with tempfile.TemporaryDirectory() as temporary, __import__("contextlib").redirect_stdout(__import__("io").StringIO()):
            source_root = Path(temporary) / "source"
            source_root.mkdir()
            manifest_path = make_project(source_root)
            controller = CorridorGuiController()
            self.assertIsNone(controller.open_project(manifest_path).error)
            staged = controller.add_saved_experiment(
                "volume-grid", "transaction-grid",
                {"parameter_a": "deadline_hours", "values_a": "1,2", "parameter_b": "volume_per_period", "values_b": "10,100"},
            )
            self.assertIsNone(staged.error)
            duplicate = controller.add_saved_experiment(
                "volume-grid", "transaction-grid",
                {"parameter_a": "deadline_hours", "values_a": "1,2", "parameter_b": "volume_per_period", "values_b": "10,100"},
            )
            self.assertIsNotNone(duplicate.error)
            destination = Path(temporary) / "saved-project"
            destination.mkdir()
            saved = controller.save_project(destination, "fictional-saved-project", "A saved copy.")
            self.assertIsNone(saved.error)
            fresh = CorridorGuiController()
            reopened = fresh.open_project(destination / PROJECT_MANIFEST_NAME)
            self.assertIsNone(reopened.error)
            self.assertEqual(sorted(fresh.saved_experiment_names()), ["deadline-sweep", "volume-grid"])
            self.assertIsNone(fresh.run_saved_experiment("volume-grid").error)

    def test_reports_and_evidence_never_write_into_the_open_project(self):
        with tempfile.TemporaryDirectory() as temporary, __import__("contextlib").redirect_stdout(__import__("io").StringIO()):
            project_root = Path(temporary) / "project"
            project_root.mkdir()
            manifest_path = make_project(project_root)
            baseline_path = project_root / "inputs" / "baseline.json"
            manifest_before = manifest_path.read_bytes()
            baseline_before = baseline_path.read_bytes()
            controller = CorridorGuiController()
            self.assertIsNone(controller.open_project(manifest_path).error)
            self.assertIsNone(controller.run_saved_experiment("deadline-sweep").error)
            for target in (manifest_path, baseline_path, project_root / "report.md"):
                with self.subTest(target=target.name):
                    saved = controller.save_last_report(target, "markdown")
                    self.assertIsNotNone(saved.error)
                    exported = controller.export_evidence(target)
                    self.assertIsNotNone(exported.error)
            self.assertEqual(manifest_path.read_bytes(), manifest_before)
            self.assertEqual(baseline_path.read_bytes(), baseline_before)
            self.assertFalse((project_root / "report.md").exists())
            self.assertEqual(cli_main(["project", "validate", str(project_root)]), 0)
            outside = Path(temporary) / "report.md"
            self.assertIsNone(controller.save_last_report(outside, "markdown").error)
            self.assertTrue(outside.is_file())

    def test_standalone_file_detaches_project_only_after_validation(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            controller = CorridorGuiController()
            manifest = make_project(root / "source", with_variant=True)
            self.assertIsNone(controller.open_project(manifest).error)
            self.assertIsNone(controller.add_variant("short", {"transaction": {"deadline_hours": "2"}}).error)
            self.assertIsNone(controller.apply_variant("short").error)
            previous = controller.compare().report
            self.assertIsNotNone(controller.load_scenario_file(root / "missing.json").error)
            self.assertIs(controller.last_report, previous)
            self.assertEqual(controller.active_variant, "short")
            self.assertEqual(controller.saved_experiment_names(), ("deadline-sweep",))

            new_file = root / "standalone.json"
            new_file.write_text(json.dumps(scenario(routes=[route("other")])), encoding="utf-8")
            app = Mock(controller=controller)
            app.filedialog.askopenfilename.return_value = str(new_file)
            CorridorLabApp._choose_scenario(app)
            self.assertIsNone(controller.project_id)
            self.assertIsNone(controller.project_base_raw)
            self.assertIsNone(controller.active_variant)
            self.assertIsNone(controller.baseline_file)
            self.assertIsNone(controller.last_report)
            self.assertEqual(controller.saved_experiment_names(), ())
            self.assertEqual(controller.variant_names(), ())
            self.assertEqual(controller.file_variants, {})
            app.baseline_var.set.assert_called_once_with("")
            app._refresh_saved_experiments.assert_called_once()
            app._set_preview.assert_called_once()
            self.assertIsNone(controller.compare().error)
            evidence = root / "new-evidence.json"
            self.assertIsNone(controller.export_evidence(evidence).error)
            inputs = json.loads(evidence.read_text(encoding="utf-8"))["inputs"]
            self.assertIsNone(inputs["project"])
            self.assertNotIn("project_inputs", inputs)
            self.assertIsNone(controller.open_project(manifest).error)
            self.assertIsNone(controller.run_saved_experiment("deadline-sweep").error)

    def test_cancel_standalone_switch_keeps_staged_work(self):
        with tempfile.TemporaryDirectory() as temporary:
            tk = Mock()
            tk.StringVar.side_effect = lambda **kwargs: Mock()
            app = CorridorLabApp(Mock(), tk, Mock(), Mock(), Mock(), Mock(), Mock())
            controller = app.controller
            self.assertIsNone(controller.open_project(make_project(Path(temporary))).error)
            self.assertIsNone(controller.add_variant("short", {"transaction": {"deadline_hours": "2"}}).error)
            previous = controller.compare().report
            app.messagebox.askyesno.return_value = False
            app._load_demo()
            app.filedialog.askopenfilename.return_value = "not-opened.json"
            app._choose_scenario()
            self.assertEqual(app.messagebox.askyesno.call_count, 2)
            app.messagebox.showerror.assert_not_called()
            self.assertEqual(controller.project_id, "fictional-gui-project")
            self.assertEqual(controller.variant_names(), ("short",))
            self.assertIs(controller.last_report, previous)

    def _app_with_editor(self):
        tk = Mock()
        tk.StringVar.side_effect = lambda **kwargs: Mock()
        app = CorridorLabApp(Mock(), tk, Mock(), Mock(), Mock(), Mock(), Mock())
        # Keep the editor and report preview as separate text widgets.
        editor = Mock()
        editor.insert.side_effect = lambda index, text: setattr(editor.get, "return_value", text)
        app.scrolledtext.ScrolledText.return_value = editor
        return app

    def test_selected_routes_survive_transaction_and_variant_without_changing_embedded_evaluation(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            controller = CorridorGuiController()
            self.assertIsNone(controller.open_project(make_project(root / "project")).error)
            self.assertIsNone(controller.add_variant("short", {"transaction": {"deadline_hours": "2"}}).error)
            selected = controller.routes_path
            for apply in (lambda: controller.apply_transaction_edits("158.00"), lambda: controller.apply_variant("short")):
                self.assertIsNone(apply().error)
                self.assertEqual(controller.routes_path, selected)
                self.assertEqual(controller.compare().report["routes"][0]["route_id"], "fictional-route-one")
                target = root / "evidence.json"
                self.assertIsNone(controller.export_evidence(target).error)
                evidence = json.loads(target.read_text(encoding="utf-8"))
                self.assertEqual(evidence["inputs"]["routes"], str(selected))
                self.assertEqual(evidence["report"]["routes"][0]["route_id"], "fictional-route-one")
                self.assertEqual(controller.pareto().report["frontier"][0]["route_id"], "fictional-route-one")
                self.assertEqual(controller.evaluate().report["routes"][0]["route_id"], "fictional-embedded")
                self.assertIsNone(controller.export_evidence(target).error)
                embedded = json.loads(target.read_text(encoding="utf-8"))
                self.assertEqual(embedded["inputs"]["routes"], "routes embedded in the scenario")
                self.assertEqual(controller.compare().report["routes"][0]["route_id"], "fictional-route-one")
            controller.clear_route_selection()
            self.assertIsNone(controller.apply_transaction_edits("163.00").error)
            self.assertEqual(controller.compare().report["routes"][0]["route_id"], "fictional-embedded")

    def test_preview_tracks_accepted_edits_variants_and_route_changes(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            app = self._app_with_editor()
            controller = app.controller
            self.assertIsNone(controller.open_project(make_project(root)).error)
            self.assertIsNone(controller.add_variant("short", {"transaction": {"deadline_hours": "2"}}).error)
            app.format_var.get.return_value = "json"
            app._compare()
            previous = controller.last_report
            app.send_amount_var.get.return_value = "-5"
            app.deadline_var.get.return_value = app.volume_var.get.return_value = ""
            app._apply_transaction_edits()
            app._select_routes(str(root / "missing"))
            self.assertIs(controller.last_report, previous)
            self.assertEqual(json.loads(app.preview.insert.call_args.args[1]), previous)

            app.send_amount_var.get.return_value = "158.00"
            app.selected_variant_var.get.return_value = "short"
            for change in (app._apply_transaction_edits, app._clear_routes,
                           lambda: app._select_routes(str(root / "inputs" / "routes")), app._apply_variant):
                change()
                self.assertIsNone(controller.last_report)
                self.assertIn("Run an analysis", app.preview.insert.call_args.args[1])
                app._refresh_preview()
                self.assertIn("Run an analysis", app.preview.insert.call_args.args[1])
                app._save_report()
                app.filedialog.asksaveasfilename.assert_not_called()
                app._compare()
                self.assertIsNotNone(controller.last_report)
                self.assertEqual(json.loads(app.preview.insert.call_args.args[1]), controller.last_report)

    def test_batch_preview_replaces_previous_csv_and_recovers_in_json(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            app = self._app_with_editor()
            self.assertIsNone(app.controller.open_project(make_project(root)).error)
            app.format_var.get.return_value = "csv"
            app._compare()
            self.assertIn("route_id", app.preview.insert.call_args.args[1])
            portfolio = root / "portfolio"
            portfolio.mkdir()
            (portfolio / "one.json").write_text(json.dumps(scenario(routes=[route()])), encoding="utf-8")
            app.batch_dir_var.get.return_value = str(portfolio)
            app.batch_recursive_var.get.return_value = app.batch_include_paths_var.get.return_value = False
            app._portfolio_batch()
            self.assertIn("CSV", app.status_var.set.call_args.args[0])
            self.assertIn("JSON", app.preview.insert.call_args.args[1])
            self.assertNotIn("route_id", app.preview.insert.call_args.args[1])
            self.assertIsNotNone(app.controller.save_last_report(root / "batch.csv", "csv").error)
            self.assertFalse((root / "batch.csv").exists())
            app.format_var.get.return_value = "json"
            app._refresh_preview()
            self.assertEqual(json.loads(app.preview.insert.call_args.args[1])["report_version"], "corridor-lab.batch/v1")

    def test_open_editor_tracks_successful_switches_and_keeps_pending_drafts(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            app = self._app_with_editor()
            controller = app.controller
            manifest = make_project(root / "project")
            self.assertIsNone(controller.open_project(manifest).error)
            app._open_editor()
            first = app._editor_contents()
            standalone = root / "other.json"
            other = scenario(routes=[route("other")])
            other["scenario_id"] = "second"
            standalone.write_text(json.dumps(other), encoding="utf-8")
            app.filedialog.askopenfilename.return_value = str(standalone)
            app._choose_scenario()
            app.messagebox.askyesno.assert_not_called()
            self.assertEqual(json.loads(app._editor_contents()), other)
            app.editor_text.edit_reset.assert_called()
            previous = controller.compare().report
            app.editor_text.get.return_value = "work in progress"
            app.messagebox.askyesno.return_value = False
            app.filedialog.askopenfilename.return_value = str(manifest)
            app._open_project()
            app.messagebox.askyesno.assert_called_once()
            self.assertEqual(app._editor_contents(), "work in progress")
            self.assertIs(controller.last_report, previous)
            app.messagebox.askyesno.return_value = True
            app.filedialog.askopenfilename.return_value = str(root / "missing")
            app._open_project()
            self.assertEqual(app._editor_contents(), "work in progress")
            self.assertIs(controller.last_report, previous)
            app.filedialog.askopenfilename.return_value = str(manifest)
            app._open_project()
            self.assertEqual(app._editor_contents(), first)
            app._load_demo()
            self.assertEqual(app._editor_contents(), controller.fictional_template_text())

    def test_cancel_keeps_draft_on_template_replacement_and_window_close(self):
        app = self._app_with_editor()
        app._open_editor()
        editor, window = app.editor_text, app.editor_window
        editor.get.return_value = "unfinished draft"
        app.messagebox.askyesno.return_value = False
        app._load_editor_template()
        self.assertEqual(app._editor_contents(), "unfinished draft")
        app._close_editor()
        self.assertIs(app.editor_text, editor)
        window.destroy.assert_not_called()
        app._close_app()
        app.root.destroy.assert_not_called()
        app.messagebox.askyesno.return_value = True
        app._close_editor()
        window.destroy.assert_called_once()
        app._close_app()
        app.root.destroy.assert_called_once()

    def test_editor_close_tracks_only_a_successfully_saved_draft(self):
        with tempfile.TemporaryDirectory() as temporary:
            app = self._app_with_editor()
            app._open_editor()
            window = app.editor_window
            app.messagebox.askyesno.return_value = False
            app.editor_text.get.return_value = "unfinished draft"
            target = Path(temporary) / "draft.json"
            app.filedialog.asksaveasfilename.return_value = str(target)
            app._save_editor_scenario()
            self.assertFalse(target.exists())
            app._close_editor()
            window.destroy.assert_not_called()
            app.messagebox.askyesno.reset_mock()
            draft = app.controller.fictional_template_text() + "\n"
            app.editor_text.get.return_value = draft
            app._save_editor_scenario()
            self.assertEqual(target.read_text(encoding="utf-8"), draft)
            self.assertIsNone(app.controller.scenario)
            app._close_editor()
            window.destroy.assert_called_once()
            app.messagebox.askyesno.assert_not_called()

    def test_open_editor_follows_applied_transaction_and_variant_only_on_success(self):
        with tempfile.TemporaryDirectory() as temporary:
            app = self._app_with_editor()
            controller = app.controller
            self.assertIsNone(controller.open_project(make_project(Path(temporary))).error)
            self.assertIsNone(controller.add_variant("short", {"transaction": {"deadline_hours": "2"}}).error)
            app._open_editor()
            app.send_amount_var.get.return_value = "153.00"
            app.deadline_var.get.return_value = app.volume_var.get.return_value = ""
            app._apply_transaction_edits()
            self.assertEqual(json.loads(app._editor_contents())["transaction"]["send_amount"], "153.00")
            app._validate_editor()
            self.assertEqual(controller.transaction_fields()["send_amount"], "153.00")
            app.messagebox.askyesno.assert_not_called()
            app._load_editor_template()
            draft = app._editor_contents()
            app.selected_variant_var.get.return_value = "short"
            app.messagebox.askyesno.return_value = False
            app._apply_variant()
            app.messagebox.askyesno.assert_called_once()
            self.assertIsNone(controller.active_variant)
            self.assertEqual(app._editor_contents(), draft)
            app.messagebox.askyesno.return_value = True
            app.send_amount_var.get.return_value = "-20"
            app._apply_transaction_edits()
            self.assertEqual(app._editor_contents(), draft)
            app._apply_variant()
            self.assertEqual(controller.active_variant, "short")
            self.assertEqual(json.loads(app._editor_contents())["transaction"]["deadline_hours"], "2")

    def test_open_project_keeps_work_after_cancel_or_failure(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            tk = Mock()
            tk.StringVar.side_effect = lambda **kwargs: Mock()
            app = CorridorLabApp(Mock(), tk, Mock(), Mock(), Mock(), Mock(), Mock())
            controller = app.controller
            first = make_project(root / "first")
            second = make_project(root / "second")
            self.assertIsNone(controller.open_project(first).error)
            self.assertIsNone(controller.apply_transaction_edits(send_amount="119.00").error)
            previous = controller.compare().report
            draft = controller.scenario_draft_text
            app.filedialog.askopenfilename.return_value = ""
            app._open_project()
            app.messagebox.askyesno.assert_not_called()
            app.filedialog.askopenfilename.return_value = str(second)
            app.messagebox.askyesno.return_value = False
            app._open_project()
            app.messagebox.askyesno.assert_called_once()
            app.messagebox.askyesno.return_value = True
            app.filedialog.askopenfilename.return_value = str(root / "missing.json")
            app._open_project()
            app.messagebox.showerror.assert_called_once()
            self.assertIs(controller.last_report, previous)
            self.assertEqual(controller.scenario_draft_text, draft)
            self.assertTrue(controller.scenario_unsaved)
            self.assertEqual(controller.project_source, str(first))
            app.filedialog.askopenfilename.return_value = str(second)
            app._open_project()
            self.assertEqual(app.messagebox.askyesno.call_count, 3)
            self.assertEqual(controller.project_source, str(second))
            self.assertIsNone(controller.last_report)
            self.assertFalse(controller.scenario_unsaved)

    def test_confirm_only_unsaved_settings_including_last_experiment_removal(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            tk = Mock()
            tk.StringVar.side_effect = lambda **kwargs: Mock()
            app = CorridorLabApp(Mock(), tk, Mock(), Mock(), Mock(), Mock(), Mock())
            controller = app.controller
            manifest = make_project(root / "source")
            app.filedialog.askopenfilename.return_value = str(manifest)
            app.messagebox.askyesno.return_value = False
            app._open_project()
            app._open_project()
            app.messagebox.askyesno.assert_not_called()
            self.assertIsNone(controller.remove_saved_experiment("deadline-sweep").error)
            app._open_project()
            app._load_demo()
            app._choose_scenario()
            self.assertEqual(app.messagebox.askyesno.call_count, 3)
            self.assertEqual(controller.saved_experiment_names(), ())
            self.assertEqual(controller.project_source, str(manifest))
            self.assertIsNone(controller.add_variant("short", {"transaction": {"deadline_hours": "2"}}).error)
            self.assertIsNotNone(controller.save_project(root / "missing", "copy").error)
            app._open_project()
            self.assertEqual(controller.variant_names(), ("short",))
            copy = root / "copy"
            copy.mkdir()
            self.assertIsNone(controller.save_project(copy, "copy").error)
            app.messagebox.askyesno.reset_mock()
            app._open_project()
            app.messagebox.askyesno.assert_not_called()
            self.assertEqual(controller.saved_experiment_names(), ("deadline-sweep",))

    def test_standalone_demo_cannot_save_a_previously_open_scenario(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            controller = CorridorGuiController()
            self.assertIsNone(controller.open_project(make_project(root / "source")).error)
            app = Mock(controller=controller)
            CorridorLabApp._load_demo(app)
            target = root / "copy"
            target.mkdir()
            self.assertIsNotNone(controller.save_project(target, "demo").error)
            self.assertEqual(list(target.iterdir()), [])
            self.assertIsNone(controller.scenario_file)
            self.assertIsNone(controller.project_source)
            app.baseline_var.set.assert_called_once_with("")
            app._refresh_saved_experiments.assert_called_once()

    def test_save_project_requires_file_backed_scenario(self):
        controller = CorridorGuiController()
        self.assertIsNone(controller.load_builtin_demo().error)
        with tempfile.TemporaryDirectory() as temporary:
            destination = Path(temporary) / "project"
            destination.mkdir()
            result = controller.save_project(destination, "fictional-project")
            self.assertIsNotNone(result.error)
            self.assertIn("from a file", result.error)


    def test_copy_keeps_reviewed_baseline_and_file_variant_until_rechecked(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            manifest = make_project(root / "source")
            baseline = manifest.parent / "inputs" / "baseline.json"
            other = baseline.with_name("reference.json")
            original = baseline.read_bytes()
            other.write_bytes(original)
            data = json.loads(manifest.read_text(encoding="utf-8"))
            data["variants"] = {"second": dict(data["baseline"], path="inputs/reference.json")}
            manifest.write_text(json.dumps(data), encoding="utf-8")
            controller = CorridorGuiController()
            self.assertIsNone(controller.open_project(manifest).error)
            self.assertIsNone(controller.apply_transaction_edits("1100.00").error)
            report = controller.compare().report
            target = root / "copy"
            target.mkdir()
            replacement = json.dumps(scenario(routes=[route("revised")])).encode("utf-8")
            for path, label in ((other, "variant second"), (baseline, "baseline")):
                path.write_bytes(replacement)
                self.assertIn(f"{label} changed on disk", controller.save_project(target, "copy").error)
                self.assertEqual(list(target.iterdir()), [])
                self.assertIs(controller.last_report, report)
                self.assertEqual(controller.transaction_fields()["send_amount"], "1100.00")
                path.write_bytes(original)
            baseline.write_bytes(replacement)
            self.assertIsNone(controller.diff_against_baseline(baseline).error)
            self.assertIsNone(controller.save_project(target, "copy").error)
            reopened = CorridorGuiController()
            self.assertIsNone(reopened.open_project(target).error)
            self.assertEqual(reopened.baseline_file.read_bytes(), replacement)
            self.assertEqual(reopened.file_variants["second"].read_bytes(), original)
            # A second save checks the copied files, even if the originals change again.
            baseline.write_bytes(original)
            another = root / "another"
            another.mkdir()
            controller.baseline_file.write_bytes(original)
            self.assertIn("baseline changed on disk", controller.save_project(another, "another").error)
            controller.baseline_file.write_bytes(replacement)
            self.assertIsNone(controller.save_project(another, "another").error)
            self.assertTrue(controller.has_unsaved_changes())


if __name__ == "__main__":
    unittest.main()
