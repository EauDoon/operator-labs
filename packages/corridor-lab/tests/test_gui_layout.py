"""Layout checks on a real Tk window. Skipped where Tk or a display is missing."""

import unittest

import helpers  # noqa: F401  (adds src to the import path)

from corridor_lab import gui
from corridor_lab.theme import apply_theme


class LayoutTests(unittest.TestCase):
    def setUp(self):
        try:
            tk, filedialog, messagebox, scrolledtext, simpledialog, ttk = gui._load_tk_modules()
            self.root = tk.Tk()
        except (ImportError, RuntimeError) as error:
            self.skipTest(f"Tk is not available: {error}")
        except Exception as error:  # TclError is importable only with Tk present.
            if type(error).__name__ != "TclError":
                raise
            self.skipTest(f"no display: {error}")
        self.addCleanup(self.root.destroy)
        self.errors = []
        self.root.report_callback_exception = lambda *details: self.errors.append(details)
        self.app = gui.CorridorLabApp(self.root, tk, ttk, filedialog, messagebox, scrolledtext, simpledialog,
                                      fonts=apply_theme(self.root, tk, ttk))
        self.app._load_demo()

    def descendants(self, widget):
        for child in widget.winfo_children():
            yield child
            yield from self.descendants(child)

    def test_controls_return_when_a_tab_is_shown_again(self):
        notebook = self.app.notebook
        for index in (*range(3), *range(3)):
            notebook.select(index)
            self.root.update()
            tab = self.root.nametowidget(notebook.select())
            lost = [str(widget) for widget in self.descendants(tab)
                    if widget.winfo_class() in {"TButton", "TEntry", "TCombobox", "TCheckbutton"} and not widget.winfo_ismapped()]
            self.assertEqual(lost, [], f"tab {index}")

    def test_no_control_is_clipped_at_any_window_size(self):
        for size in ("1180x800", "880x600", "640x420"):
            self.root.geometry(size)
            for index in range(3):
                self.app.notebook.select(index)
                self.root.update()
                tab = self.root.nametowidget(self.app.notebook.select())
                for widget in self.descendants(tab):
                    if widget.winfo_class() not in {"TButton", "TEntry", "TCombobox", "TCheckbutton"}:
                        continue
                    parent = widget.master
                    with self.subTest(size=size, tab=index, widget=str(widget)):
                        self.assertTrue(widget.winfo_ismapped())
                        self.assertLessEqual(widget.winfo_x() + widget.winfo_width(), parent.winfo_width())
                        self.assertLessEqual(widget.winfo_y() + widget.winfo_height(), parent.winfo_height())
                        if widget.winfo_class() == "TButton":
                            self.assertGreaterEqual(widget.winfo_width(), widget.winfo_reqwidth())
        self.assertEqual(self.errors, [])

    def test_the_chart_scrollbar_never_changes_the_chart_width(self):
        # Chart height follows the width, so a width that moved with the bar could redraw forever.
        self.app.notebook.select(3)
        self.root.update()
        pane = self.app.charts
        widths = []
        for lede in ("one line", "line\n" * 200):
            pane.show("Title", lede, [])
            self.root.update()
            widths.append(pane.canvas.winfo_width())
        self.assertEqual(widths[0], widths[1])

    def test_report_tab_draws_the_charts_of_the_last_report(self):
        self.app.notebook.select(3)
        self.root.update()
        texts = [self.app.charts.canvas.itemcget(item, "text") for item in self.app.charts.canvas.find_all()
                 if self.app.charts.canvas.type(item) == "text"]
        self.assertIn("tokenized-deposit ranks first", texts)
        self.assertIn("Cost against delivered amount", texts)


if __name__ == "__main__":
    unittest.main()
