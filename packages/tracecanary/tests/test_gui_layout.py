"""Layout and wiring checks on a real Tk window. Skipped where Tk or a display is missing."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import support  # noqa: F401  (adds src to the import path)

from tracecanary.gui import TAB_TITLES, TraceCanaryWindow


class LayoutTests(unittest.TestCase):
    def setUp(self):
        try:
            import tkinter as tk
            from tkinter import ttk
        except ImportError as error:
            self.skipTest(f"Tk is not available: {error}")
        self.dialogs = Mock()
        self.messages = Mock()
        try:
            self.window = TraceCanaryWindow(tk, ttk, self.dialogs, self.messages)
        except tk.TclError as error:
            self.skipTest(f"no display: {error}")
        self.root = self.window._root
        self.addCleanup(self.root.destroy)
        self.errors = []
        self.root.report_callback_exception = lambda *details: self.errors.append(details)
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        (self.directory / "starter").mkdir()

    def create_starter(self):
        self.dialogs.askdirectory.return_value = str(self.directory / "starter")
        self.window._create_starter()

    def descendants(self, widget):
        for child in widget.winfo_children():
            yield child
            yield from self.descendants(child)

    def test_controls_return_when_a_tab_is_shown_again(self):
        notebook = self.window._notebook
        for index in (*range(len(TAB_TITLES)), *range(len(TAB_TITLES))):
            notebook.select(index)
            self.root.update()
            tab = self.root.nametowidget(notebook.select())
            lost = [str(widget) for widget in self.descendants(tab)
                    if widget.winfo_class() in {"TButton", "TEntry", "TCombobox", "TCheckbutton"} and not widget.winfo_ismapped()]
            self.assertEqual(lost, [], f"tab {index}")

    def test_no_control_is_clipped_or_covered_at_any_window_size(self):
        for size in ("1180x860", "880x640"):
            self.root.geometry(size)
            for index in range(len(TAB_TITLES)):
                self.window._notebook.select(index)
                self.root.update()
                tab = self.root.nametowidget(self.window._notebook.select())
                boxes = []
                for widget in self.descendants(tab):
                    if widget.winfo_class() not in {"TButton", "TEntry", "TCombobox", "TCheckbutton"}:
                        continue
                    parent = widget.master
                    left, top = widget.winfo_rootx(), widget.winfo_rooty()
                    right, bottom = left + widget.winfo_width(), top + widget.winfo_height()
                    with self.subTest(size=size, tab=index, widget=str(widget)):
                        self.assertTrue(widget.winfo_ismapped())
                        self.assertLessEqual(widget.winfo_x() + widget.winfo_width(), parent.winfo_width())
                        self.assertLessEqual(widget.winfo_y() + widget.winfo_height(), parent.winfo_height())
                        self.assertFalse(any(left < r and l < right and top < b and t < bottom for l, t, r, b in boxes))
                    boxes.append((left, top, right, bottom))
        self.assertEqual(self.errors, [])

    def test_control_check_reads_the_control_file_then_falls_back_to_the_input(self):
        self.create_starter()
        self.window._control_check()
        self.assertEqual(self.window._result.status, "pass")
        self.window._control.set("")
        self.window._control_check()
        self.assertEqual(self.window._result.status, "unresolved")

    def test_summary_shows_the_verdict_and_the_next_step(self):
        self.create_starter()
        self.window._input.set(str(self.directory / "starter" / "leaked-prompt.json"))
        self.window._check()
        canvas = self.window._charts.canvas
        texts = " ".join(canvas.itemcget(item, "text") for item in canvas.find_all() if canvas.type(item) == "text")
        self.assertIn("2 findings across 2 codes", texts)
        self.assertIn("Next step: Redact or drop the field", texts)

    def test_missing_selection_and_plain_results_are_explained(self):
        self.window._check()
        canvas = self.window._charts.canvas
        texts = " ".join(canvas.itemcget(item, "text") for item in canvas.find_all() if canvas.type(item) == "text")
        self.assertIn("Select a contract", texts)
        self.assertEqual(self.errors, [])

    def test_save_as_web_page_writes_html_then_opens_it(self):
        target = self.directory / "result.html"
        self.dialogs.asksaveasfilename.return_value = str(target)
        with patch("tracecanary.gui.webbrowser.open") as browser:
            self.window._save_web_page()
            self.assertFalse(target.exists())
            self.window._demo()
            self.window._save_web_page()
        browser.assert_called_once_with(target.resolve().as_uri())
        self.assertIn("No findings in the demo export", target.read_text(encoding="utf-8"))

    def test_the_format_choice_decides_what_is_saved(self):
        self.window._demo()
        self.window._show("json")
        target = self.directory / "result.json"
        self.dialogs.asksaveasfilename.return_value = str(target)
        self.window._save()
        self.assertEqual(json.loads(target.read_text(encoding="utf-8"))["mode"], "demo")


if __name__ == "__main__":
    unittest.main()
