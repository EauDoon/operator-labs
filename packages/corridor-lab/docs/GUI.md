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

For a source checkout on Windows, double-click `CorridorLab.pyw`.

![The Report tab of the desktop app, with a headline, two charts and the save buttons.](https://raw.githubusercontent.com/EauDoon/operator-labs/main/packages/corridor-lab/.github/assets/desktop-report.png)

The window has four tabs. The line at the bottom names the latest outcome, and
the top right corner names the active scenario. The built-in fictional Amber to
Birch demo works without example files after installation.

| Shortcut | Action |
|---|---|
| `Ctrl+1` to `Ctrl+4` | Go to a tab |
| `Ctrl+E` | Open the scenario JSON editor |
| `Ctrl+Enter` | In the editor, validate and use the draft |
| `Ctrl+S` | In the editor, save the draft as a scenario file |
| `Ctrl+H` | Open the text explanation of the report |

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

An open editor follows each project, scenario or demo you load, and each edit or
variant you apply. If you changed its text, the app asks before it replaces the
text. Choose **Cancel** to keep the draft.

**Open Project...** and **Save Project As...** are also on this tab.

## 2. Compare Routes

**Compare Selected Routes** and **Pareto Frontier** use the selected route
file or folder; otherwise they use routes embedded in the scenario. **Evaluate
Embedded Routes** always uses embedded routes. Reports show separate metrics
per declared route and never merge currencies into a composite score; a
ranking appears only when the scenario declares an objective with guardrails.

Compare and Pareto keep the selected route file or folder when you apply edits
or a variant. Choose **Use Embedded** to go back to the routes in the scenario.
After an edit, a variant or a new route selection, the report is cleared because
it no longer matches the inputs. Run the analysis again. A change that is
rejected keeps the current report.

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

- **Vary one or two declared inputs:** one table with a row each for
  Sensitivity, Stress Grid, Transaction Sweep and Transaction Grid. Enter
  comma-separated values. The one-input and two-input rows of a pair share the
  first input.
- **Look inside the embedded routes:** Cost Ledger (unrounded sender-cost
  components with currencies), Deadline Profile (exact success and resolution
  probabilities over time), Outcome Ledger (probability-weighted
  contributions), Guardrail Headroom (signed margins), Loss Profile
  (principal-loss exceedance), Feasible Amount (minimum amounts on the
  declared precision grid), and Break-even Check (whole-volume costs around
  declared crossovers). In the same group, Deadline Target finds the earliest declared time
  meeting a requested delivery probability and marks unreachable rows instead
  of inventing times; Resolution Quantiles reports exact discrete final-state
  times.
- **Find an input that meets your constraints:** Target Search checks every
  candidate value you list against every constraint. Robustness runs the base
  scenario and every derived variant of a project.
- **Compare with a baseline scenario:** select a baseline scenario JSON and **Run Diff**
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

The **Charts** view shows the headline and the charts. The **Text** view shows
the same report as Markdown, JSON or CSV, with a search box. Some analyses have
no CSV form, for example Pareto and portfolio batches. The view then explains
which format to choose, and you do not need to run the analysis again.

**Save as Web Page...** writes the report as one HTML file and opens it in your
browser. The file has no script and no external reference. **Explain Report**
(or `Ctrl+H`) opens the Markdown explanation that defines currencies, units and
metrics. **Save Report...** writes the selected text format. Each action writes only
after you choose a path in the save dialog. Report destinations that would replace a tracked
scenario or route input, including symlinks, hard links, and paths inside a
selected route folder, are rejected before anything is written, and a failed
save preserves any previous report file. **Export Evidence...** writes the
current report as a self-explaining evidence document; while a project is
open it also lists every project input with its verified SHA-256 under
`inputs.project_inputs`, as `corridorlab project run --evidence` does. The
document also says whether the report used your route selection or the embedded
routes.

The GUI calls Corridor Lab library functions directly. It does not start a
subprocess, fetch live data, send telemetry, or persist state. For a headless
controller check that opens no window:

```text
corridorlab-gui --smoke-test
```

## Transaction sweeps

Choose a transaction field, enter comma-separated decimal values, and select **Sweep**. It uses embedded routes and previews a bounded what-if report in every format. The active scenario stays unchanged, including after an invalid sweep. Save Report explicitly exports the current result.
