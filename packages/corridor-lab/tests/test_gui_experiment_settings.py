"""Exercise the desktop dialog callbacks without a display server."""

import unittest
from unittest.mock import Mock

from corridor_lab.gui import CorridorLabApp


class Variable:
    def __init__(self, value=""):
        self.value = value

    def get(self):
        return self.value

    def set(self, value):
        self.value = value


class ExperimentDialogTests(unittest.TestCase):
    def setUp(self):
        tk = Mock()
        tk.StringVar.side_effect = Variable
        app = self.app = CorridorLabApp(Mock(), tk, Mock(), Mock(), Mock(), Mock(), Mock())
        app.controller.load_builtin_demo()
        app.transaction_values_var.set("3.25,8.5")
        app.grid_values_b_var.set("23,37")
        app._transaction_grid()
        app.ttk.reset_mock()
        app._save_experiment_dialog()
        self.name, *self.fields = [call.kwargs["textvariable"] for call in app.ttk.Entry.call_args_list]
        self.selection = app.ttk.Combobox.call_args.kwargs["textvariable"]
        self.refresh = app.ttk.Combobox.return_value.bind.call_args.args[1]
        self.save = next(call.kwargs["command"] for call in app.ttk.Button.call_args_list
                         if call.kwargs["text"] == "Save Current Settings")

    def test_name_alone_reproduces_the_active_grid(self):
        expected = self.app.controller.last_report
        self.assertEqual(self.selection.get(), "transaction-grid")
        self.name.set("grid")
        self.save()
        self.assertEqual(self.app.controller.run_saved_experiment("grid").report, expected)

    def test_fields_follow_analysis_and_keep_separate_edits(self):
        self.fields[1].set("3,5")
        for analysis, expected in (
            ("transaction-sweep", ["deadline_hours", "3.25,8.5"]),
            ("sensitivity", ["fx_spread_bps", "10,25,50,100"]),
            ("stress-grid", ["fx_spread_bps", "10,25,50,100", "fx_rate", "1.7,1.8"]),
            ("deadline-target", ["0.95"]),
            ("transaction-grid", ["deadline_hours", "3,5", "volume_per_period", "23,37"]),
            ("resolution-quantiles", ["0.5,0.95,1"]),
        ):
            self.selection.set(analysis)
            self.refresh()
            self.assertEqual([field.get() for field in self.fields], expected + [""] * (4 - len(expected)))
        self.name.set("times")
        self.fields[0].set("2")
        self.save()
        self.assertEqual(self.app.controller.saved_experiment_names(), ())
        self.fields[0].set("0.5,0.9")
        self.save()
        expected = self.app.controller.resolution_quantiles("0.5,0.9").report
        self.assertEqual(self.app.controller.run_saved_experiment("times").report, expected)

    def test_a_dialog_cannot_stage_an_experiment_on_a_different_scenario(self):
        self.name.set("grid")
        self.app.controller.load_builtin_demo()
        self.save()
        self.assertEqual(self.app.controller.saved_experiment_names(), ())
        self.assertIn("changed", self.app.messagebox.showerror.call_args.args[1])
