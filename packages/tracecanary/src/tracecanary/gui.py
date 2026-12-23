"""Tkinter desktop interface for TraceCanary.

Tkinter is imported only when an interactive window is requested, so normal
library and CLI imports remain usable in headless environments.
"""

from __future__ import annotations

import argparse
import sys
import threading
import webbrowser
from collections.abc import Callable, Sequence
from pathlib import Path

from tracecanary import __version__
from tracecanary.canonical import InputError
from tracecanary.gui_controller import (
    EXIT_PASS,
    EXIT_UNRESOLVED,
    GuiResult,
    TraceCanaryController,
    result_report,
)
from tracecanary.charts import STATUS_ROLES, finding_counts, report_figures
from tracecanary.findings import FINDINGS
from tracecanary.html_report import headline
from tracecanary.output import protect_inputs, write_report
from tracecanary.theme import PALETTE, ChartPane, ScrollArea, apply_theme, style_text

TAB_TITLES = (
    "1. Files",
    "2. Contract",
    "3. Control",
    "4. Leaks",
    "5. Retention",
    "6. Batch",
    "7. Campaign",
)

SCOPES = ("resource", "scope", "span", "event", "link")


class BackgroundBatch:
    """Run one bounded batch operation on a worker thread.

    The worker only calls library functions and stores its result; every
    widget update happens on the Tk main thread. A finished job is polled
    exactly once per window, so a superseded or closed window can never
    apply a stale result.
    """

    def __init__(self, operation: Callable[[], GuiResult]) -> None:
        self.operation = operation
        self.result: GuiResult | None = None
        self.error: str | None = None
        self._finished = threading.Event()
        self._thread = threading.Thread(target=self._work, daemon=True)

    def _work(self) -> None:
        try:
            self.result = self.operation()
        except Exception as exc:  # belt and braces: controller methods already catch
            self.error = str(exc) or type(exc).__name__
        finally:
            self._finished.set()

    def start(self) -> None:
        self._thread.start()

    def finished(self) -> bool:
        return self._finished.is_set()


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="tracecanary-gui",
        description=(
            "Offline desktop interface for TraceCanary privacy-regression checks. "
            "Reports are written only through Save Report; starter files are written "
            "only into an empty directory chosen by the user."
        ),
        allow_abbrev=False,
    )
    parser.add_argument(
        "--smoke-test",
        action="store_true",
        help="exercise the controller and built-in demo without opening a window",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return EXIT_PASS if exc.code in (0, None) else EXIT_UNRESOLVED
    if args.smoke_test:
        return smoke_test()
    return launch_window()


def smoke_test() -> int:
    """Exercise deterministic built-in demo logic without importing Tkinter."""
    controller = TraceCanaryController()
    reports = [controller.built_in_demo() for _ in range(3)]
    if all(report.status == "pass" and report.exit_code == EXIT_PASS for report in reports) and len({report.json for report in reports}) == 1:
        _write_stream(sys.stdout, "TraceCanary GUI smoke test: pass")
        return EXIT_PASS
    _write_stream(sys.stderr, "TraceCanary GUI smoke test: unresolved")
    return EXIT_UNRESOLVED


def launch_window() -> int:
    """Import Tkinter lazily and start the interactive desktop window."""
    try:
        import tkinter as tk
        from tkinter import filedialog, messagebox, simpledialog, ttk
    except ImportError:
        _startup_error("TraceCanary GUI is unavailable because Tkinter is not installed.")
        return EXIT_UNRESOLVED
    try:
        window = TraceCanaryWindow(tk, ttk, filedialog, messagebox, simpledialog)
        window.fit_screen()
    except tk.TclError:
        _startup_error("TraceCanary GUI could not open a window in this environment.")
        return EXIT_UNRESOLVED
    window.run()
    return EXIT_PASS


def _startup_error(message: str) -> None:
    """Report startup failure without assuming pythonw provides stderr."""
    if not _write_stream(sys.stderr, message):
        _show_windows_error(message)


def _write_stream(stream: object, message: str) -> bool:
    if stream is None:
        return False
    try:
        stream.write(message + "\n")
        stream.flush()
    except (AttributeError, OSError):
        return False
    return True


def _show_windows_error(message: str) -> None:
    """Use a minimal Windows dialog only when pythonw provides no stderr."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, message, "TraceCanary", 0x10)
    except (AttributeError, OSError):
        return


def save_gui_report(target: Path, result: GuiResult, view: str) -> None:
    """Write a rendered GUI report under the same protection as CLI output.

    The destination must not replace any input the result depends on and must
    stay outside a scanned batch directory. The write itself is the bounded
    atomic replacement used by the CLI, so a failed write preserves the
    previous file and removes temporary files.
    """
    protect_inputs(target, list(result.inputs), result.input_dir)
    if view == "html" and not result.page:
        raise InputError("this result has no web page")
    write_report(target, {"html": result.page, "json": result.json}.get(view, result.human))


class TraceCanaryWindow:
    """Guided local UI that delegates all analysis to TraceCanaryController."""

    def __init__(self, tk: object, ttk: object, filedialog: object, messagebox: object, simpledialog: object | None = None) -> None:
        self._tk = tk
        self._ttk = ttk
        self._filedialog = filedialog
        self._messagebox = messagebox
        self._simpledialog = simpledialog
        self._controller = TraceCanaryController()
        self._result: GuiResult | None = None
        self._view = "human"
        self._root = tk.Tk()
        # Windows gui-scripts have no console, so the title shows the version.
        self._root.title(f"TraceCanary {__version__}")
        self._root.minsize(880, 640)
        self._fonts = apply_theme(self._root, tk, ttk)
        self._contract = tk.StringVar()
        self._input = tk.StringVar()
        self._baseline = tk.StringVar()
        self._candidate = tk.StringVar()
        self._control = tk.StringVar()
        self._batch_dir = tk.StringVar()
        # A report does not name its files, so it is shown only while the
        # files that it was made from are still the selected ones.
        self._selectors = (self._contract, self._input, self._baseline, self._candidate, self._control, self._batch_dir)
        self._result_selection: tuple[str, ...] = ()
        for selector in self._selectors:
            selector.trace_add("write", self._selection_changed)
        self._minimum_ratio = tk.StringVar(value="0.95")
        self._batch_ratio = tk.StringVar(value="0.95")
        self._population_scope = tk.StringVar(value="span")
        self._population_minimum = tk.StringVar(value="1")
        self._recursive = tk.BooleanVar(value=False)
        self._include_paths = tk.BooleanVar(value=False)
        self._require_zero = tk.BooleanVar(value=False)
        self._use_baseline = tk.BooleanVar(value=False)
        self._batch_population = tk.BooleanVar(value=False)
        self._batch_population_summary = tk.StringVar(value="from the Retention tab")
        self._batch_job: BackgroundBatch | None = None
        # The batch directory of the last opened project, whose saved per-file
        # threshold the campaign applies while the batch selector names it.
        self._project_batch_dir: str | None = None
        self._contract_editor = None
        self._contract_text = None
        self._contract_editor_status = None
        self._status = tk.StringVar(value="Status: awaiting input")
        for index in range(len(TAB_TITLES)):
            self._root.bind_all(f"<Control-Key-{index + 1}>", self._make_tab_shortcut(index), add="+")
        self._build()

    def fit_screen(self) -> None:
        width, height = self._root.winfo_screenwidth(), self._root.winfo_screenheight()
        self._root.geometry(f"{min(1180, width)}x{min(860, height - 80)}")

    def run(self) -> None:
        self._root.mainloop()

    def _build(self) -> None:
        frame = self._ttk.Frame(self._root, padding=(18, 14, 18, 14))
        frame.grid(sticky="nsew")
        self._root.columnconfigure(0, weight=1)
        self._root.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(1, weight=1)

        header = self._ttk.Frame(frame)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        header.columnconfigure(1, weight=1)
        self._ttk.Label(header, text="TraceCanary", style="Title.TLabel").grid(row=0, column=0, sticky="w")
        self._ttk.Label(header, text="Offline. Results never show matched canary values.", style="Muted.TLabel").grid(row=0, column=1, sticky="e")

        # The divider lets the user give the space to the controls or the result.
        panes = self._ttk.PanedWindow(frame, orient="vertical")
        panes.grid(row=1, column=0, sticky="nsew")
        self._notebook = self._ttk.Notebook(panes, height=290)
        panes.add(self._notebook, weight=1)
        self._build_files_tab()
        self._build_contract_tab()
        self._build_control_tab()
        self._build_leak_tab()
        self._build_survival_tab()
        self._build_batch_tab()
        self._build_campaign_tab()
        result = self._ttk.Frame(panes, padding=(0, 12, 0, 0))
        panes.add(result, weight=2)
        self._build_result(result)

    def _build_result(self, frame: object) -> None:
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(1, weight=1)
        actions = self._ttk.Frame(frame)
        actions.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        actions.columnconfigure(0, weight=1)
        self._status_label = self._ttk.Label(actions, textvariable=self._status, anchor="w", style="Heading.TLabel", wraplength=500)
        self._status_label.grid(row=0, column=0, sticky="w")
        self._ttk.Button(actions, text="Save as Web Page...", command=self._save_web_page, style="Primary.TButton").grid(row=0, column=1, padx=8)
        self._ttk.Button(actions, text="Save Report...", command=self._save).grid(row=0, column=2)

        views = self._ttk.Notebook(frame, height=240)
        views.grid(row=1, column=0, sticky="nsew")
        self._views = views
        self._charts = ChartPane(views, self._tk, self._ttk, self._fonts)
        views.add(self._charts.frame, text="Summary")
        self._charts.show("No result yet", "Run the built-in demo on the Files tab, or select a contract and an export.", [])

        text_view = self._ttk.Frame(views)
        views.add(text_view, text="Text")
        text_view.columnconfigure(0, weight=1)
        text_view.rowconfigure(1, weight=1)
        controls = self._ttk.Frame(text_view)
        controls.grid(row=0, column=0, sticky="ew", padx=8, pady=10)
        controls.columnconfigure(3, weight=1)
        self._ttk.Label(controls, text="Format").grid(row=0, column=0)
        self._format = self._tk.StringVar(value="human")
        box = self._ttk.Combobox(controls, textvariable=self._format, values=("human", "json"), state="readonly", width=9)
        box.grid(row=0, column=1, padx=8)
        box.bind("<<ComboboxSelected>>", lambda _event: self._show(self._format.get()))
        self._ttk.Label(controls, text="Find").grid(row=0, column=2, padx=(12, 8))
        self._find_var = self._tk.StringVar()
        self._find_entry = self._ttk.Entry(controls, textvariable=self._find_var, width=12)
        self._find_entry.grid(row=0, column=3, sticky="ew")
        self._find_entry.bind("<Return>", lambda _event: self._find_in_result())
        self._ttk.Button(controls, text="Highlight", command=self._find_in_result).grid(row=0, column=4, padx=(8, 0))
        self._report = self._tk.Text(text_view, wrap="word", height=6, state="disabled")
        style_text(self._report, self._fonts)
        self._report.grid(row=1, column=0, sticky="nsew")
        self._report.tag_configure("find", background=PALETTE["limit"], foreground=PALETTE["canvas"])
        scroll = self._ttk.Scrollbar(text_view, orient="vertical", command=self._report.yview)
        scroll.grid(row=1, column=1, sticky="ns")
        self._report.configure(yscrollcommand=scroll.set)

    def _find_in_result(self) -> None:
        needle = self._find_var.get().strip()
        self._report.tag_remove("find", "1.0", "end")
        if not needle:
            return
        start = "1.0"
        count = 0
        while True:
            position = self._report.search(needle, start, stopindex="end", nocase=True)
            if not position:
                break
            end = f"{position}+{len(needle)}c"
            self._report.tag_add("find", position, end)
            start = end
            count += 1
        self._status.set(
            f"Status: {count} match(es) for {needle!r} highlighted." if count else f"Status: no match for {needle!r}."
        )

    def _add_selector(self, frame: object, row: int, label: str, variable: object, *, directory: bool = False) -> None:
        self._ttk.Label(frame, text=label).grid(row=row, column=0, sticky="w", padx=(0, 14), pady=3)
        self._ttk.Entry(frame, textvariable=variable).grid(row=row, column=1, sticky="ew", pady=3)
        command = self._browse_directory if directory else self._browse
        self._ttk.Button(frame, text="Browse...", command=lambda: command(variable)).grid(row=row, column=2, sticky="e", padx=(8, 0), pady=3)

    def _tab(self, index: int, title: str, note: str) -> object:
        """Add a tab that scrolls when its controls do not fit, and return the frame to fill."""
        area = ScrollArea(self._notebook, self._tk, self._ttk)
        self._notebook.add(area.frame, text=TAB_TITLES[index])
        area.body.columnconfigure(0, weight=1)
        self._ttk.Label(area.body, text=title, style="Heading.TLabel").grid(row=0, column=0, sticky="w")
        self._ttk.Label(area.body, text=note, wraplength=780, style="Muted.TLabel").grid(row=1, column=0, sticky="w", pady=(4, 10))
        return area.body

    def _section(self, parent: object, row: int, title: str, note: str) -> object:
        """Add a full-width titled group and return the frame its controls go in."""
        box = self._ttk.LabelFrame(parent, text=title, padding=(14, 8, 14, 12))
        box.grid(row=row, column=0, sticky="ew", pady=(14, 0))
        box.columnconfigure(0, weight=1)
        self._ttk.Label(box, text=note, wraplength=760, style="Muted.TLabel").grid(row=0, column=0, sticky="w", pady=(0, 8))
        content = self._ttk.Frame(box)
        content.grid(row=1, column=0, sticky="ew")
        return content

    def _buttons(self, parent: object, row: int, *buttons: tuple[str, Callable[[], None]]) -> list[object]:
        """Add a row of buttons. The first one is the main action of its tab."""
        frame = self._ttk.Frame(parent)
        frame.grid(row=row, column=0, sticky="w")
        made = []
        for column, (text, command) in enumerate(buttons):
            style = {"style": "Primary.TButton"} if column == 0 else {}
            button = self._ttk.Button(frame, text=text, command=command, **style)
            button.grid(row=0, column=column, padx=(0, 8))
            made.append(button)
        return made

    def _build_files_tab(self) -> None:
        tab = self._tab(0, "Choose the synthetic files to check", "New here? Run the demo, or create the starter files and use the other tabs on them.")
        self._buttons(tab, 2, ("Run Built-in Demo", self._demo), ("Create Starter Files...", self._create_starter),
                      ("Open Project...", self._open_project), ("Save Project As...", self._save_project))
        files = self._ttk.Frame(tab)
        files.grid(row=3, column=0, sticky="ew", pady=(14, 0))
        files.columnconfigure(1, weight=1)
        self._add_selector(files, 0, "Contract", self._contract)
        self._add_selector(files, 1, "Input (sanitized export)", self._input)
        self._add_selector(files, 2, "Control (unsanitized)", self._control)
        self._add_selector(files, 3, "Baseline (before)", self._baseline)
        self._add_selector(files, 4, "Candidate (after)", self._candidate)
        self._add_selector(files, 5, "Batch directory", self._batch_dir, directory=True)
        self._ttk.Label(
            tab,
            text="Starter files go into an empty directory you choose: a safe export, four leaks, a control, a retention regression, a partial export, an invalid export and the contract. A project keeps your selections and thresholds in one portable directory, and opening it reports missing or changed inputs.",
            wraplength=780, style="Muted.TLabel",
        ).grid(row=4, column=0, sticky="w", pady=(12, 0))

    def _build_contract_tab(self) -> None:
        tab = self._tab(1, "Is the contract usable?",
                        "Validate confirms that the contract parses. Inspect lists its checks, limits and conflicts without canary values. Review explains malformed or ineffective rules and suggests a fix.")
        self._buttons(tab, 2, ("Validate", self._validate), ("Inspect Contract", self._inspect), ("Review Contract", self._review_contract),
                      ("Edit Contract JSON...", self._open_contract_editor))
        self._ttk.Label(tab, text="A saved contract contains canary configuration. Reports never do.", style="Muted.TLabel").grid(row=3, column=0, sticky="w", pady=(12, 0))

    def _build_control_tab(self) -> None:
        tab = self._tab(2, "Were the canaries exercised?",
                        "Checks that the unsanitized control contains every canary the contract declares. This proves that the test data works. It is not a privacy pass, so check the sanitized export next.")
        self._buttons(tab, 2, ("Check Positive Control", self._control_check))
        self._ttk.Label(tab, text="Uses the Control file from the Files tab, or the Input file when no control is selected.", style="Muted.TLabel").grid(row=3, column=0, sticky="w", pady=(12, 0))

    def _build_leak_tab(self) -> None:
        tab = self._tab(3, "Did the sanitized export leak?",
                        "Check looks in the Input export for exact canary values, forbidden attribute keys and forbidden paths. Diff compares the Candidate with a Baseline that passes.")
        self._buttons(tab, 2, ("Check Sanitized Export", self._check), ("Diff Baseline and Candidate", self._diff))

    def _build_survival_tab(self) -> None:
        tab = self._tab(4, "Did the required telemetry survive?",
                        "Coverage counts each required field against its population. The retention matrix locates the entities that lost one.")
        self._buttons(tab, 2, ("Coverage", self._coverage), ("Retention Matrix", self._retention_matrix), ("Coverage Diff", self._coverage_diff))

        gates = self._section(tab, 3, "Gates", "A gate reports a regression when the Input export misses the limit you set. An empty population stays unresolved.")
        self._ttk.Label(gates, text="Minimum field ratio, 0 to 1").grid(row=0, column=0, sticky="w", padx=(0, 14))
        self._ttk.Entry(gates, textvariable=self._minimum_ratio, width=10).grid(row=0, column=1, sticky="w", pady=3)
        self._ttk.Button(gates, text="Coverage Gate", command=self._coverage_gate, width=16).grid(row=0, column=3, sticky="w", padx=(8, 0))
        self._ttk.Label(gates, text="Minimum population").grid(row=1, column=0, sticky="w", padx=(0, 14))
        self._ttk.Entry(gates, textvariable=self._population_minimum, width=10).grid(row=1, column=1, sticky="w", pady=3)
        self._ttk.Combobox(gates, textvariable=self._population_scope, values=SCOPES, state="readonly", width=10).grid(row=1, column=2, sticky="w", padx=(8, 0))
        self._ttk.Button(gates, text="Population Gate", command=self._population_gate, width=16).grid(row=1, column=3, sticky="w", padx=(8, 0))
        self._ttk.Label(gates, text="Declared drop counters").grid(row=2, column=0, sticky="w", padx=(0, 14))
        self._ttk.Checkbutton(gates, text="Require zero", variable=self._require_zero).grid(row=2, column=1, columnspan=2, sticky="w", pady=3)
        self._ttk.Button(gates, text="Dropped Telemetry", command=self._dropped, width=16).grid(row=2, column=3, sticky="w", padx=(8, 0))

    def _build_batch_tab(self) -> None:
        tab = self._tab(5, "Check a directory of exports",
                        "Every file in the Batch directory gets its own result. One unresolved file makes the batch unresolved. Symlinked files are skipped and the contract limits the number of files.")
        options = self._ttk.Frame(tab)
        options.grid(row=2, column=0, sticky="w")
        self._ttk.Checkbutton(options, text="Include subdirectories", variable=self._recursive).grid(row=0, column=0, sticky="w")
        self._ttk.Checkbutton(options, text="Show file names in the report", variable=self._include_paths).grid(row=0, column=1, sticky="w", padx=(16, 0))
        self._ttk.Checkbutton(options, text="Compare each file with the Baseline", variable=self._use_baseline).grid(row=1, column=0, sticky="w")
        population = self._ttk.Frame(options)
        population.grid(row=1, column=1, sticky="w", padx=(16, 0))
        self._ttk.Checkbutton(population, text="Apply the population gate", variable=self._batch_population).grid(row=0, column=0, sticky="w")
        self._ttk.Label(population, textvariable=self._batch_population_summary, style="Muted.TLabel").grid(row=0, column=1, sticky="w", padx=(6, 0))
        self._ttk.Label(tab, text="").grid(row=3, column=0)
        (self._batch_button,) = self._buttons(tab, 4, ("Run Batch Check", self._batch))

        coverage = self._section(tab, 5, "Coverage across the directory", "Adds up counts and populations, and never averages percentages. The ratio is optional and applies to each file on its own.")
        self._ttk.Label(coverage, text="Minimum ratio per file").grid(row=0, column=0, sticky="w", padx=(0, 14))
        self._ttk.Entry(coverage, textvariable=self._batch_ratio, width=10).grid(row=0, column=1, sticky="w")
        self._coverage_batch_button = self._ttk.Button(coverage, text="Run Coverage Batch", command=self._coverage_batch)
        self._coverage_batch_button.grid(row=0, column=2, sticky="w", padx=(8, 0))

    def _build_campaign_tab(self) -> None:
        tab = self._tab(6, "Run every check in one pass",
                        "Checks the contract, the control, the baseline, the candidates, the batch directory and the thresholds from the other tabs. A failing baseline is never used.")
        self._campaign_button, *_ = self._buttons(
            tab, 2, ("Run Campaign", self._campaign), ("Save Summary As...", self._save_campaign_summary),
            ("Save Evidence As...", self._save_campaign_evidence), ("Compare Summaries...", self._compare_summaries))
        self._ttk.Label(tab, text="Compare two saved summaries to see new, resolved and persistent findings by code. A matching code is not proof of the same entity.",
                        wraplength=780, style="Muted.TLabel").grid(row=3, column=0, sticky="w", pady=(12, 0))

    def _batch_population_config(self, mode: str) -> tuple[str | None, int | None, GuiResult | None]:
        """Capture the batch population gate from the survival-tab entries.

        A ticked gate whose minimum is empty or not a whole number returns
        guidance. The caller shows it and does not start the run, so a batch
        never passes without the gate the user asked for.
        """
        if not self._batch_population.get():
            return None, None, None
        minimum, guidance = self._controller.batch_population_minimum(self._population_minimum.get(), mode=mode)
        if guidance is not None:
            return None, None, guidance
        return self._population_scope.get(), minimum, None

    def _campaign(self) -> None:
        contract = self._contract.get().strip()
        if not contract:
            self._messagebox.showerror("TraceCanary", "Select a contract JSON file before running a campaign.")
            return
        input_path = self._input.get().strip() or None
        baseline_path = self._baseline.get().strip() or None
        candidate_path = self._candidate.get().strip() or None
        batch_path = self._batch_dir.get().strip() or None
        control_path = self._control.get().strip() or None
        minimum_ratio = self._minimum_ratio.get().strip() or None
        population_scope = self._population_scope.get()
        population_minimum, guidance = self._controller.campaign_population_minimum(self._population_minimum.get())
        if guidance is not None:
            self._apply(guidance)
            return
        effective_scope = population_scope if population_minimum is not None else None
        recursive = bool(self._recursive.get())
        include_paths = bool(self._include_paths.get())
        batch_minimum_ratio = None
        if batch_path is not None and self._project_batch_dir is not None and batch_path == self._project_batch_dir:
            batch_minimum_ratio = self._batch_ratio.get().strip() or None

        def operation():
            return self._controller.run_campaign_selections(
                contract_path=contract,
                input_path=input_path,
                baseline_path=baseline_path,
                candidate_path=candidate_path,
                batch_path=batch_path,
                control_path=control_path,
                minimum_ratio=minimum_ratio,
                population_scope=effective_scope,
                population_minimum=population_minimum,
                batch_recursive=recursive,
                batch_include_paths=include_paths,
                batch_minimum_ratio=batch_minimum_ratio,
            )

        self._run_background(operation, "Status: campaign running (bounded by contract limits); the window stays responsive.", buttons=(self._campaign_button,))

    def _save_campaign_summary(self) -> None:
        if self._result is None or self._result.mode != "campaign":
            self._messagebox.showerror("TraceCanary", "Run a campaign before saving its summary.")
            return
        selected = self._filedialog.asksaveasfilename(
            title="Save value-free campaign summary",
            defaultextension=".json",
            filetypes=[("JSON summary", "*.json"), ("All files", "*.*")],
        )
        if not selected:
            return
        result = self._controller.save_campaign_summary(selected, self._result)
        self._apply(result)

    def _save_campaign_evidence(self) -> None:
        if self._result is None or self._result.mode != "campaign":
            self._messagebox.showerror("TraceCanary", "Run a campaign before exporting evidence.")
            return
        selected = self._filedialog.asksaveasfilename(
            title="Export value-free campaign evidence",
            defaultextension=".json",
            filetypes=[("Evidence document", "*.json"), ("All files", "*.*")],
        )
        if not selected:
            return
        result = self._controller.save_campaign_evidence(selected, self._result)
        self._apply(result)
        if result.status == "pass":
            self._status.set("Status: evidence exported. Value-free: no canary values, contracts, or trace inputs are bundled.")

    def _compare_summaries(self) -> None:
        baseline = self._filedialog.askopenfilename(title="Select the baseline campaign summary", filetypes=[("JSON summaries", "*.json")])
        if not baseline:
            return
        candidate = self._filedialog.askopenfilename(title="Select the candidate campaign summary", filetypes=[("JSON summaries", "*.json")])
        if not candidate:
            return
        self._apply(self._controller.compare_saved_summaries(baseline, candidate))

    def _make_tab_shortcut(self, index: int):
        def handler(_event: object) -> str:
            try:
                self._notebook.select(index)
            except Exception:
                pass
            return "break"

        return handler

    def _browse(self, variable: object) -> None:
        selected = self._filedialog.askopenfilename(title="Select JSON file", filetypes=[("JSON files", "*.json"), ("All files", "*")])
        if selected:
            variable.set(selected)

    def _browse_directory(self, variable: object) -> None:
        selected = self._filedialog.askdirectory(title="Select a directory of OTLP trace JSON exports")
        if selected:
            variable.set(selected)

    def _open_project(self) -> None:
        selected = self._filedialog.askopenfilename(
            title="Open tracecanary project manifest",
            filetypes=[("TraceCanary project", "tracecanary.project.json"), ("JSON files", "*.json"), ("All files", "*")],
        )
        if not selected:
            return
        result = self._controller.open_project(selected)
        if result.project_paths is not None:
            paths = result.project_paths
            self._contract.set(str(paths.contract))
            self._input.set(str(paths.input) if paths.input else "")
            self._baseline.set(str(paths.baseline) if paths.baseline else "")
            self._candidate.set(str(paths.candidate) if paths.candidate else "")
            self._batch_dir.set(str(paths.batch_dir) if paths.batch_dir else "")
            # A project saves no control, so one left from other files must not
            # reach its campaign.
            self._control.set("")
            # Saved values only: a blank entry means the project saved no such
            # threshold, so Run Campaign gates exactly what `campaign run`
            # gates. Defaults used to fill a 0.95 ratio and a span >= 1 gate.
            minimum_ratio, scope, minimum = paths.coverage
            self._minimum_ratio.set(minimum_ratio or "")
            self._batch_ratio.set(paths.batch_minimum_ratio or "")
            self._population_scope.set(scope or "span")
            self._population_minimum.set(str(minimum) if minimum is not None else "")
            self._project_batch_dir = str(paths.batch_dir) if paths.batch_dir else None
        self._apply(result)
        if result.project_paths is not None:
            self._status.set("Status: project opened. Saved settings are applied; run an action before results apply to them.")

    def _save_project(self) -> None:
        contract = self._contract.get().strip()
        if not contract:
            self._messagebox.showerror("TraceCanary", "Select a contract JSON file before saving a project.")
            return
        population_minimum, guidance = self._controller.campaign_population_minimum(self._population_minimum.get(), mode="project-save")
        if guidance is not None:
            self._apply(guidance)
            return
        destination = self._filedialog.askdirectory(title="Choose an existing project directory", mustexist=True)
        if not destination:
            return
        project_id = self._simpledialog.askstring("Save project", "Project identifier (letters, numbers, dot, underscore, colon, slash, hyphen):", parent=self._root)
        if not project_id or not project_id.strip():
            return
        description = self._simpledialog.askstring("Save project", "Optional description:", parent=self._root) or ""
        result = self._controller.save_project(
            destination,
            project_id=project_id.strip(),
            description=description.strip(),
            contract_path=contract,
            input_path=self._input.get(),
            baseline_path=self._baseline.get(),
            candidate_path=self._candidate.get(),
            batch_dir=self._batch_dir.get(),
            batch_recursive=bool(self._recursive.get()),
            batch_include_paths=bool(self._include_paths.get()),
            batch_minimum_ratio=self._batch_ratio.get() or None,
            minimum_ratio=self._minimum_ratio.get() or None,
            population_scope=self._population_scope.get() if self._population_minimum.get().strip() else None,
            population_minimum=population_minimum,
        )
        self._apply(result)
        if result.status == "pass":
            self._status.set("Status: project saved. Settings and synthetic inputs were copied explicitly; reports stay separate.")

    def _review_contract(self) -> None:
        self._apply(self._controller.review_contract(self._contract.get()))

    def _open_contract_editor(self) -> None:
        if self._contract_editor is not None and self._contract_editor.winfo_exists():
            self._contract_editor.deiconify()
            self._contract_editor.lift()
            self._contract_text.focus_set()
            return
        editor = self._tk.Toplevel(self._root)
        editor.title("Edit Synthetic Contract JSON")
        editor.minsize(760, 560)
        editor.configure(background=PALETTE["canvas"])
        editor.columnconfigure(0, weight=1)
        editor.rowconfigure(2, weight=1)
        self._contract_editor = editor
        self._contract_editor_status = self._tk.StringVar(
            value="Validate checks the draft without applying it. Save Contract As... writes canary configuration and is explicit."
        )
        self._ttk.Label(
            editor,
            text="Edit only synthetic configuration. Canary values stay in this draft; Validate never writes a file.",
            wraplength=700,
        ).grid(row=0, column=0, sticky="w", padx=12, pady=(12, 6))
        controls = self._ttk.Frame(editor, padding=(12, 0, 12, 6))
        controls.grid(row=1, column=0, sticky="ew")
        self._ttk.Button(controls, text="Load Minimal Template", command=self._load_contract_template).grid(row=0, column=0, padx=(0, 6))
        self._ttk.Button(controls, text="Load Selected Contract", command=self._load_selected_contract).grid(row=0, column=1, padx=6)
        self._ttk.Button(controls, text="Validate", command=self._validate_contract_draft).grid(row=0, column=2, padx=6)
        self._ttk.Button(controls, text="Save Contract As...", command=self._save_contract_draft).grid(row=0, column=3, padx=6)
        self._ttk.Label(controls, textvariable=self._contract_editor_status, wraplength=330).grid(row=0, column=4, sticky="w", padx=(12, 0))
        self._contract_text = self._tk.Text(editor, wrap="none", undo=True)
        style_text(self._contract_text, self._fonts)
        self._contract_text.grid(row=2, column=0, sticky="nsew", padx=12, pady=(0, 8))
        selected = self._contract.get().strip()
        if selected:
            try:
                self._contract_text.insert("1.0", Path(selected).read_text(encoding="utf-8"))
            except OSError:
                self._contract_text.insert("1.0", self._controller.contract_template_text())
        else:
            self._contract_text.insert("1.0", self._controller.contract_template_text())
        editor.protocol("WM_DELETE_WINDOW", self._close_contract_editor)
        self._contract_text.focus_set()

    def _close_contract_editor(self) -> None:
        if self._contract_editor is not None:
            self._contract_editor.destroy()
        self._contract_editor = None
        self._contract_text = None
        self._contract_editor_status = None

    def _load_contract_template(self) -> None:
        self._contract_text.delete("1.0", "end")
        self._contract_text.insert("1.0", self._controller.contract_template_text())
        self._contract_editor_status.set("Minimal template loaded into the draft. Replace the placeholder canary value before use.")

    def _load_selected_contract(self) -> None:
        selected = self._contract.get().strip()
        if not selected:
            self._contract_editor_status.set("Select a contract file first, then Load Selected Contract.")
            return
        try:
            self._contract_text.delete("1.0", "end")
            self._contract_text.insert("1.0", Path(selected).read_text(encoding="utf-8"))
            self._contract_editor_status.set("Selected contract loaded into the draft; changes are not applied until saved.")
        except OSError as exc:
            self._contract_editor_status.set(f"The selected contract could not be read. ({exc})")

    def _validate_contract_draft(self) -> None:
        text = self._contract_text.get("1.0", "end-1c")
        try:
            self._controller.validate_draft_text(text)
            self._contract_editor_status.set("Draft validates strictly. Nothing was written; use Save Contract As... to keep it.")
        except Exception as exc:
            self._contract_editor_status.set(f"Validation failed: {exc}")

    def _save_contract_draft(self) -> None:
        text = self._contract_text.get("1.0", "end-1c")
        selected = self._filedialog.asksaveasfilename(
            parent=self._contract_editor,
            title="Save synthetic contract (includes canary configuration)",
            defaultextension=".json",
            filetypes=[("JSON files", "*.json"), ("All files", "*.*")],
        )
        if not selected:
            return
        result = self._controller.save_contract_draft(text, selected)
        self._contract_editor_status.set(result.human)
        if result.status != "pass":
            self._messagebox.showerror("TraceCanary", result.human)
            return
        self._status.set(f"Status: contract saved to {selected} (canary configuration, not a value-free report).")

    def _validate(self) -> None:
        self._apply(self._controller.validate(self._contract.get()))

    def _inspect(self) -> None:
        self._apply(self._controller.inspect(self._contract.get()))

    def _check(self) -> None:
        self._apply(self._controller.check(self._contract.get(), self._input.get()))

    def _diff(self) -> None:
        self._apply(self._controller.diff(self._contract.get(), self._baseline.get(), self._candidate.get()))

    def _control_check(self) -> None:
        control = self._control.get() if self._control.get().strip() else self._input.get()
        self._apply(self._controller.control_check(self._contract.get(), control))

    def _coverage(self) -> None:
        self._apply(self._controller.coverage(self._contract.get(), self._input.get()))

    def _retention_matrix(self) -> None:
        self._apply(self._controller.retention_matrix(self._contract.get(), self._input.get()))

    def _dropped(self) -> None:
        self._apply(self._controller.dropped_telemetry(self._contract.get(), self._input.get(), bool(self._require_zero.get())))

    def _coverage_gate(self) -> None:
        self._apply(self._controller.coverage_gate(self._contract.get(), self._input.get(), self._minimum_ratio.get()))

    def _coverage_diff(self) -> None:
        self._apply(self._controller.coverage_diff(self._contract.get(), self._baseline.get(), self._candidate.get()))

    def _population_gate(self) -> None:
        self._apply(self._controller.population_gate(self._contract.get(), self._input.get(), self._population_scope.get(), self._population_minimum.get()))

    def _batch(self) -> None:
        contract = self._contract.get()
        directory = self._batch_dir.get() or self._input.get()
        recursive = bool(self._recursive.get())
        include_paths = bool(self._include_paths.get())
        baseline = self._baseline.get() if self._use_baseline.get() else None
        population_scope, population_minimum, guidance = self._batch_population_config("batch")
        if guidance is not None:
            self._apply(guidance)
            return
        self._run_background(
            lambda: self._controller.batch(
                contract,
                directory,
                recursive=recursive,
                include_paths=include_paths,
                baseline_path=baseline,
                population_scope=population_scope,
                population_minimum=population_minimum,
            ),
            "Status: batch running (bounded by the contract file limit); the window stays responsive.",
            buttons=(self._batch_button,),
        )

    def _coverage_batch(self) -> None:
        contract = self._contract.get()
        directory = self._batch_dir.get() or self._input.get()
        recursive = bool(self._recursive.get())
        include_paths = bool(self._include_paths.get())
        minimum_ratio = self._batch_ratio.get() or None
        population_scope, population_minimum, guidance = self._batch_population_config("coverage-batch")
        if guidance is not None:
            self._apply(guidance)
            return
        self._run_background(
            lambda: self._controller.coverage_batch(
                contract,
                directory,
                recursive=recursive,
                include_paths=include_paths,
                minimum_ratio=minimum_ratio,
                population_scope=population_scope,
                population_minimum=population_minimum,
            ),
            "Status: coverage batch running (bounded by the contract file limit); the window stays responsive.",
            buttons=(self._coverage_batch_button,),
        )

    def _selection(self) -> tuple[str, ...]:
        return tuple(selector.get() for selector in self._selectors)

    def _selection_changed(self, *_: str) -> None:
        """Clear a result that no longer describes the selected files."""
        if self._result is None or self._selection() == self._result_selection:
            return
        self._result = None
        self._status_label.configure(foreground=PALETTE["ink"])
        self._status.set("Status: the selection changed. Run an action again.")
        self._charts.show("No result for this selection", "The selected files changed, so the last result was cleared. Run an action again.", [])
        self._set_report_text("")

    def _run_background(self, operation: Callable[[], GuiResult], pending_message: str, *, buttons: tuple[object, ...] = ()) -> None:
        if self._batch_job is not None and not self._batch_job.finished():
            return
        job = BackgroundBatch(operation)
        self._batch_job = job
        selection = self._selection()
        for button in (self._batch_button, self._coverage_batch_button, *buttons):
            button.configure(state="disabled")
        self._status.set(pending_message)
        job.start()
        self._root.after(50, lambda: self._poll_batch(job, buttons, selection))

    def _poll_batch(self, job: BackgroundBatch, buttons: tuple[object, ...], selection: tuple[str, ...]) -> None:
        if self._batch_job is not job:
            return
        if not job.finished():
            self._root.after(50, lambda: self._poll_batch(job, buttons, selection))
            return
        self._batch_job = None
        for button in (self._batch_button, self._coverage_batch_button, *buttons):
            button.configure(state="normal")
        if job.error is not None:
            self._messagebox.showerror("TraceCanary", f"The operation could not be completed: {job.error}")
            self._status.set(f"Status: operation failed ({job.error})")
            return
        if self._selection() != selection:
            self._status.set("Status: the selection changed during the run, so its result was not kept. Run it again.")
        elif job.result is not None:
            self._apply(job.result)

    def _demo(self) -> None:
        self._apply(self._controller.built_in_demo())

    def _create_starter(self) -> None:
        destination = self._filedialog.askdirectory(title="Select an empty directory for synthetic starter files", mustexist=True)
        if not destination:
            return
        result = self._controller.create_starter_files(destination)
        if result.starter_paths is not None:
            paths = result.starter_paths
            self._contract.set(str(paths.contract))
            self._input.set(str(paths.input))
            self._control.set(str(paths.control))
            self._baseline.set(str(paths.baseline))
            self._candidate.set(str(paths.candidate))
            self._batch_dir.set(str(paths.batch_dir))
        self._apply(result)
        if result.starter_paths is not None:
            self._status.set("Status: starter files created and selected. Every other tab is ready to use.")

    def _apply(self, result: GuiResult) -> None:
        self._result = result
        self._result_selection = self._selection()
        self._view = "human"
        role = STATUS_ROLES.get(result.status, "ink")
        if result.mode == "control-check" and result.status == "pass":
            label = "CONTROL PASS (all canaries exercised; not a privacy pass)"
        else:
            label = f"{result.status.upper()} (exit {result.exit_code})"
        self._status.set(f"Status: {label}")
        self._status_label.configure(foreground=PALETTE[role])
        self._show_summary(result, role)
        self._show("human")

    def _show(self, view: str) -> None:
        if self._result is None:
            return
        self._view = view
        self._format.set(view)
        self._set_report_text(self._result.human if view == "human" else self._result.json)

    def _set_report_text(self, text: str) -> None:
        self._report.configure(state="normal")
        self._report.delete("1.0", "end")
        self._report.insert("1.0", text)
        self._report.configure(state="disabled")

    def _show_summary(self, result: GuiResult, role: str) -> None:
        report = result_report(result)
        if report is None:
            first, _, rest = result.human.strip().partition("\n")
            self._charts.show(first, rest, [], role=role)
            return
        if not result.page:  # The page was withheld, so the summary is too.
            self._charts.show("", "", [], role=role)
            return
        _kind, title, lede, role = headline(report)
        notes = []
        for code, count in sorted(finding_counts(report).items()):
            known = FINDINGS.get(code)
            if known is not None:
                notes.append((f"{code}: {known.title}" + (f" ({count})" if count > 1 else ""), f"{known.meaning} Next step: {known.next_step}"))
        self._charts.show(title, lede, report_figures(report), role=role, notes=notes)

    def _save_web_page(self) -> None:
        """Save the current result as one HTML file, then open it in the default browser."""
        if self._result is None:
            self._status.set("Status: run an action before saving")
            return
        selected = self._filedialog.asksaveasfilename(
            title="Save result as a web page",
            defaultextension=".html",
            filetypes=[("Web page", "*.html"), ("All files", "*.*")],
        )
        if selected and self._write_result(Path(selected), "html"):
            self._status.set(f"Status: web page saved to {selected}")
            webbrowser.open(Path(selected).resolve().as_uri())

    def _save(self) -> None:
        if self._result is None:
            self._status.set("Status: run an action before saving")
            return
        is_json = self._view == "json"
        selected = self._filedialog.asksaveasfilename(
            title="Save TraceCanary report",
            defaultextension=".json" if is_json else ".txt",
            filetypes=[("JSON report", "*.json"), ("Text report", "*.txt")],
        )
        if not selected:
            return
        if self._write_result(Path(selected), self._view):
            self._status.set(f"Status: report saved to {selected}")

    def _write_result(self, target: Path, view: str) -> bool:
        try:
            save_gui_report(target, self._result, view)
        except InputError as exc:
            self._messagebox.showerror("TraceCanary", f"The report could not be saved: {exc}")
        except OSError:
            self._messagebox.showerror("TraceCanary", "The report could not be saved.")
        else:
            return True
        return False


if __name__ == "__main__":
    raise SystemExit(main())
