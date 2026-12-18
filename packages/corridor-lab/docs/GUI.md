# GUI usage

Launch the installed desktop interface with:

```text
corridorlab-gui
```

The GUI requires Python 3.11 or newer with Tcl/Tk available. From a Windows
checkout, install the local package first:

```text
py -3.11 -m pip install --user .
```

If `corridorlab-gui` is not available on `PATH`, use the module fallback:

```text
py -3.11 -m corridor_lab.gui
```

For a source checkout on Windows, double-click `CorridorLab.pyw`. The window
uses four keyboard-reachable tabs so ordinary laptop sizes stay readable, and
the status line at the bottom always names the latest outcome. The built-in
fictional Amber to Birch demo works without example files after installation.

## 1. Scenario

Load the built-in demo or **Open Scenario File...**, then edit the transaction
either structurally or as JSON:

- The structured editor shows the declared send amount, deadline hours, and
  volume per period. Leave a field empty to keep the declared value. Amounts
  keep their exact decimal digits; nothing passes through binary floats.
- **Apply Edits** validates the edited scenario as a whole before it replaces
  the active scenario. A rejected draft leaves the active scenario, the JSON
  draft, and the current report untouched, and the status line says so.
- Applied edits are in-memory and unsaved: the scenario label says
  "edited in memory, unsaved" until **Save Scenario As...** writes a file.
- **Edit Scenario JSON...** (or `Ctrl+E`) opens the raw JSON editor. **Load
  Fictional Template** changes only that draft, **Validate and Use** replaces
  the active scenario only after strict validation succeeds, and **Save
  Scenario As...** is the only way it writes a scenario file.

The app asks before discarding an edited JSON draft when you close the
editor, quit the app or load the template. Choose **No** to keep editing.
A failed save keeps the draft open. Saving a valid draft leaves the active
scenario unchanged.

## 2. Compare Routes

**Compare Selected Routes** and **Pareto Frontier** use the selected route
file or folder; otherwise they use routes embedded in the scenario. **Evaluate
Embedded Routes** always uses embedded routes. Reports show separate metrics
per declared route and never merge currencies into a composite score; a
ranking appears only when the scenario declares an objective with guardrails.

**Portfolio Batch** evaluates each JSON scenario file in a chosen directory
with bounded enumeration, per-file results, unresolved precedence, and
opt-in paths. Reports from a batch cannot be written inside the scanned
directory, keeping scanned inputs and result evidence apart.

## 3. Investigate

**Save Current Settings...** starts with the current controls for the latest
supported analysis, or Transaction Sweep if there is none. Check the values,
give the experiment a name and save it. Switching analysis types in the
dialog keeps each set of edits separate. Use **Save Project As...** to
persist the staged experiments. If you change scenarios or projects while
the dialog is open, reopen it to capture the new inputs.

This tab groups the assumption analyses on the declared data:

- **Vary declared inputs:** Sensitivity, Transaction Sweep, Transaction Grid
  (two distinct transaction fields), and the two-parameter Stress Grid.
- **Declared assumption analyses:** Cost Ledger (unrounded sender-cost
  components with currencies), Deadline Profile (exact success and resolution
  probabilities over time), Outcome Ledger (probability-weighted
  contributions), Guardrail Headroom (signed margins), Loss Profile
  (principal-loss exceedance), Feasible Amount (minimum amounts on the
  declared precision grid), and Break-even Check (whole-volume costs around
  declared crossovers).
- **Targets and quantiles:** Deadline Target finds the earliest declared time
  meeting a requested delivery probability and marks unreachable rows instead
  of inventing times; Resolution Quantiles reports exact discrete final-state
  times.
- **Baseline comparison:** select a baseline scenario JSON and **Run Diff**
  compares the active scenario (candidate, after) against it (before).
  Currencies, precisions, and rounding must match; deltas are candidate minus
  baseline.

Infeasible or unreachable outcomes are explained in the report rather than
hidden. Every analysis runs against embedded routes. One exception keeps
saved projects working: when **Open Project...** loads a project whose
scenario embeds no routes but which saved a route selection, the saved
routes stand in for the embedded ones, as they do for the `corridorlab
project` commands, and the status line says so. The scenario file is not
rewritten, and **Save Project As...** copies it unmodified.

## 4. Report

The preview shows Markdown, JSON, or CSV for the current report; a format an
analysis does not support (CSV for Pareto, for example) explains itself
instead of exporting. **Explain Report** (or `Ctrl+H`) opens the text-first
Markdown explanation that defines currencies, units, and metrics. **Save
Report...** is the only action that writes a report file, after you choose a
path in the save dialog. Report destinations that would replace a tracked
scenario or route input, including symlinks, hard links, and paths inside a
selected route folder, are rejected before anything is written, and a failed
save preserves any previous report file. **Export Evidence...** writes the
current report as a self-explaining evidence document; while a project is
open it also lists every project input with its verified SHA-256 under
`inputs.project_inputs`, as `corridorlab project run --evidence` does.

The GUI calls Corridor Lab library functions directly. It does not start a
subprocess, fetch live data, send telemetry, or persist state. For a headless
controller check that opens no window:

```text
corridorlab-gui --smoke-test
```

## Transaction sweeps

Choose a transaction field from the read-only selector, enter comma-separated decimal values, and select **Sweep**. It uses embedded routes and previews a bounded what-if report in all three formats. The active scenario stays unchanged, including after an invalid sweep. Save Report explicitly exports the current result.
