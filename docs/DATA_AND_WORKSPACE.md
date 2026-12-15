# Data tables, the workspace of a project, and Resume

SPM Studio 0.0.39 adds three things that belong together:

1. **Import** brings scans *and* data files (CSV, text tables, NumPy arrays …) into one project.
2. A **data table** can be looked at, calculated with, fitted and plotted; its plot is a figure like any other.
3. Everything that is made or changed — figures, plots, tables, the state of the scans — is **saved while it is
   edited**, with **earlier states** kept, and **Resume** lists it all to continue where it was left, also after a
   crash.

This page says what the user sees, where things are stored, and how the code is laid out.

## 1. Import

The **Import** button of the top bar replaces *Add scans* (same place, same shortcut `Ctrl+O`).

| Command | What it does |
|---|---|
| **Import › Files…** | Scans (`.sxm`, `.gwy`) go to the scan list; data files become data tables, listed under **Data** below the scans. |
| **Import › Folder…** | The same for everything below a folder. Among `.txt`, `.dat`, `.asc`, `.out` … only files that contain rows of numbers are listed (notes and logs are not). |
| **Import › New empty data table** | A table to type or paste values into. |
| **Import › Project archive…** | Opens a project that was exported as one file (section 5). |
| Dropping files or folders on the window | The same as *Files…* / *Folder…*. |
| Right-click a `.csv` result of a script › **Open as a data table** | Imports that result. |

A **new project** (a folder opened for the first time) lists the data files of its folder as well as its scans.
Files that are neither a scan nor a data file are named in the log and left alone.

Data files that are read:

| Files | Notes |
|---|---|
| `.csv .tsv .txt .dat .asc .xy .prn .out` | Separator (comma, semicolon, tab, spaces) and decimal comma are recognised; lines starting with `#`, `%`, `!`, `//` are comments; a first line of names is the header, `Name (unit)` / `Name [unit]` / `Name / unit` give the unit, a second line of units (as OriginPro writes) is understood; the `[DATA]` marker of Nanonis spectroscopy files is understood. |
| `.npy .npz` | One- and two-dimensional arrays (an image-sized array is refused with a clear message). |
| `.xlsx` | The first sheet, when the `openpyxl` package is installed. |
| `.spmtable` | SPM Studio's own table file (section 4). |

**The imported file is never changed.** Reading a file runs no code from it.

## 2. Data tables

Click a table under **Data**: the middle of the window shows it (the scan viewer steps aside; one click on a scan
brings it back, the scan stays loaded).

- **The table.** Only visible cells are drawn: a million rows scroll like ten. Double-click a cell to change it;
  copy and paste work with any spreadsheet; `Delete` empties cells; **Undo/Redo** for everything.
- **Columns.** *Column* adds one — typed in, or **calculated** from the others with a formula
  (`Current / max(Current)`, `col("a name with spaces") * 2`, `sqrt(A**2 + B**2)`, `i` = row number). Right-click a
  column header: name, unit, formula, sort, use as X, delete. Formulas are recalculated when values change.
  A formula is *read* (arithmetic and a fixed list of functions), never run as a program — a project file from
  someone else cannot execute anything.
- **Analysis.** Statistics of every column (N, mean, standard deviation, minimum, median, maximum, sum; can be
  copied), smoothing, derivative, integral and normalising as new columns.
- **Plot** (right). Line, points, line and points, bars, error bars, histogram; X and any number of Y columns;
  logarithmic axes, legend, grid, title and labels; a moving-average smoothing of the drawn curve; and a **fit**
  (line, parabola, cubic, exponential, power law, Gaussian, Lorentzian) whose parameters, standard errors and R²
  are written under the plot. The preview is redrawn as you choose. Long curves are drawn from a thinned copy that
  keeps every peak (the note under the plot says so); the table keeps every point.
- **Open in Figure editor** makes the plot a figure of the project: every element can be changed there, scans,
  pictures and other plots added on the same page, and the page exported. **Add to the open figure** puts the plot
  beside what is already on the page shown in the editor. In the editor, **Add › Plot of a data table** does the
  same from the other side. Plots use the shared figure look and the figure presets.

## 3. Saved while you edit, earlier states, Resume

Nothing needs to be saved by hand.

| What | Saved | Where |
|---|---|---|
| Display, processing, crop, selections of every scan; which tables are in the project; their plots | every 15 s (Settings), as before | `spm-studio-project.json` |
| A figure made in the Figure editor (a new page, a plot of a table, a combination) | about a second after each change | `Workspace/Figures/<name>.spmfig` |
| The editable figure of a script result, when you change it | about a second after each change, in place | `Script results/…/<name>.spmfig` (its pictures change only when you **Export**; until then the tab and Resume say that an export is due) |
| A data table you changed | a second after each change | `Workspace/Tables/<name>.spmtable` |

**Earlier states.** The state a thing had when you started changing it is kept, then one every few minutes while
you work on it, and one before every "go back". Up to 40 per item (fewer for very large tables).

- Figure editor: the **History** button (`Ctrl+H`).
- Data table: the history button of the table bar. The first entry is always the file *as imported*.
- Scan: **Resume › History…** shows the earlier states of that scan (processing steps, crop, selections) and puts
  the chosen one back; the other scans are not touched.

Going back is itself undoable: in the editor and the table it is one Undo step, for a scan the state you left is
added to its history.

**Resume** (top bar). Lists the figures and plots of the project, its data tables, and the scans you worked on,
most recent first, each as it was last saved. *Open* continues there; *History…* shows its earlier states.
After a run that did not end normally (a crash, a power cut, a killed session) the project is reopened as before
and Resume opens by itself, saying that nothing was lost.

Without a project (the *unsaved session*) the same things are kept in the recovery folder of the account; they
move into the project when the session becomes one (*New project*).

## 4. Files

Everything is plain JSON text; every file is written beside itself and renamed, so an interrupted write leaves
the previous state.

```
<project folder>/
    spm-studio-project.json          scans, their state, "data": the tables of the project
    Workspace/
        index.json                   what is here (rebuilt from the folders if it is lost)
        Figures/<name>.spmfig        figure documents (docs/FIGURES.md)
        Tables/<name>.spmtable       changed tables
        History/<id>/<time>_<why>.spmfig|.spmtable      earlier states of one item
        History/file-<hash>/…        earlier states of a result figure changed in the editor
        History/project/<time>_<why>.json               earlier states of the project (for the scans)
    Script results/…                 as before
```

`<why>` is one of `opened`, `auto`, `restore`, `export`, `start`, `import`.

A table file:

```json
{"format": "spm-studio-table", "version": 1, "name": "spectrum", "source": "…/spectrum.csv",
 "notes": ["# comment lines of the file"],
 "plot": {"kind": "line", "x": "Bias", "y": ["dIdV"], "fit": "gaussian", "logy": false},
 "columns": [{"name": "Bias", "unit": "V", "kind": "number", "formula": "", "data": {"n": 201, "z": "<zlib+base64 of float64>"}},
             {"name": "norm", "unit": "", "kind": "number", "formula": "dIdV / max(dIdV)", "data": {"n": 201, "z": "…"}},
             {"name": "Label", "unit": "", "kind": "text", "formula": "", "data": ["up", "down"]}]}
```

`"data"` may also be a plain list of numbers. In the project file a table is one entry of `"data"`:
`{"id", "path" (relative to the project when inside it), "name", "store" (its id in the workspace, "" when it is
as imported), "plot"}`.

## 5. One file for another computer

**Resume › Project archive › Export this project as one file…** writes `<name>.spmproject.zip` with the project
file, the workspace, the script results and every scan and data file of the project. Files that lie outside the
project folder are copied into `External files/` and the project file *of the archive* points to the copies, so
nothing in it refers to this computer. The project on disk is not changed. **Open a project archive…** (also under
*Import*) unpacks it where you choose and opens it; an archive cannot write outside the chosen folder.

Moving or copying a project folder by hand works as before: paths inside it are relative.

## 6. Code

| Module | Role |
|---|---|
| `core/datatable.py` | `DataTable`, readers, the table file, formulas (an AST whitelist), statistics, fits, smoothing, derivative, integral, thinning of long curves. No Qt, no pandas. |
| `core/workspace.py` | `Store` (items, index, earlier states, pruning), the background `Writer` (newest text of a file wins, atomic replace), the project archive. No Qt. |
| `core/project.py` | `scan_state`, `set_scan_state`, `scan_work`, `scan_digest(s)`: the state of one scan inside a project document. |
| `figures/dataplot.py` | Plot description → Matplotlib figure with the shared look → figure document. |
| `figures/studio.py` | `store` / `table_sources` hooks, saving while editing, `HistoryDialog`, `open_document`, `add_document`. Without a store the editor saves by hand as before. |
| `ui/data_view.py` | `DataView`: the table (a `QAbstractTableModel`), columns, analysis, plot panel with preview. |
| `ui/workbench.py` | `Workbench`: Import, the data tables of the project, saving them, Resume, history of tables and scans, the archive dialogs. |
| `ui/browser_panel.py` | The **Data** list under the scans. |
| `ui/projects.py`, `ui/main_window.py` | Hooks only: the project document carries the tables; Import, Resume and drag and drop call the workbench. |

Tests: `tests/test_v0039_data_workspace_resume.py`.
