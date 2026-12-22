# Building and adapting scripts for SPM Studio

Give this file to a person or an AI agent who builds or changes a script (a *tool* of the Tools list) or a
personalisation file (profile, export profile, theme, colormap, plot style, shortcuts, LaTeX or slide template).
It is complete: following it gives a file that SPM Studio loads the first time.

## 1. Where things live

| What | Folder | Opened from |
|---|---|---|
| Scripts (one sub-folder each) | `~/.local/share/spm-studio/scripts/` on Linux; the app shows the real path | **Tools › Open Scripts folder**; the *Scripts* project of the AI panel works here |
| Personalisation (one sub-folder per kind) | `~/.config/spm-studio-ai/customization/` on Linux | **Settings › Library**; the *Personalisation* project of the AI panel works here |
| Results of a script run | `<work folder>/Script results/<Script name>/` | **Open results** button next to Run |

Nothing is hard-coded: the Tools list is whatever folders the scripts folder holds, read again a few seconds
after any change. Deleting a folder removes the tool. **Settings › Library** exports any of these as one `.zip`
and imports a `.zip` from a colleague.

The *work folder* is the folder of the open project, otherwise the folder of the scan.

## 2. A script is one folder

```
my_analysis/
├── module.json     what it is: id, name, options (JSON, no comments)
├── module.py       the analysis: def run(ctx): ...
└── README.md       what it does, how, its options and its files ("Read me" button)
```

Helper `.py` files and small data files may sit in the same folder (import them by name: the folder is on the
path). To adapt an existing script, **copy its folder**, then change `id`, `name`, `short_name` and `version` in
the copy, so both stay usable.

## 3. `module.json`

```json
{
  "api_version": "1.0",
  "id": "step_height",
  "name": "Step height",
  "short_name": "steps",
  "version": "1.0.0",
  "description": "Height of monatomic steps along drawn lines. Assumes flat terraces.",
  "category": "Topography",
  "mode": "analysis",
  "status": "experimental",
  "entrypoint": "module:run",
  "interaction": "none",
  "snapshot_channels": "selected",
  "requires": ["numpy", "scipy", "matplotlib"],
  "selection": {"tools": ["line"], "multiple": true, "preview": "profiles"},
  "parameters": {
    "trace":       {"type": "choice", "label": "Traces", "default": "selected",
                    "choices": ["selected", "forward", "backward", "both"], "group": "Profiles"},
    "fit_window_nm": {"type": "float", "label": "Fit window (nm)", "default": 2.0, "min": 0.1, "max": 50},
    "smoothing_px":  {"type": "integer", "label": "Smoothing (px)", "default": 0, "min": 0, "max": 20,
                      "group": "Detection", "advanced": true},
    "save_profiles": {"type": "bool", "label": "Also save the profiles (CSV)", "default": false,
                      "group": "Extra files", "advanced": true}
  }
}
```

| Key | Rule |
|---|---|
| `api_version` | Exactly `"1.0"`. |
| `id` | Lowercase letters, digits, `_`; starts with a letter; unique among all scripts. Use the folder name. |
| `name` | Shown in Tools, and the name of the results folder. |
| `short_name` | Optional. Lowercase identifier used in result file names (`<scan>_steps_heights.svg`). Default: `id`. |
| `version` | Raise it at every change. |
| `mode` | `"analysis"`. Scripts only read saved data: no instruments, no network. |
| `status` | `"experimental"` until checked on real data, then `"operational"`. |
| `entrypoint` | `"module:run"`. |
| `interaction` | `"none"`; `"histogram_masks"` only for the named value-mask editor. |
| `snapshot_channels` | `"selected"` (the selected channel, both traces; fast) or `"all"` (every channel; slower). |
| `snapshot_parameter_channels` | Names of `channel` options whose channels are added to the snapshot (e.g. a topography channel next to a KPFM channel) instead of `"all"`. |
| `requires` | Every import outside the Python standard library (`numpy`, `scipy`, `matplotlib`, `skimage`, `PIL`). |
| `selection` | `tools`: any of `line`, `rectangle`, `point`; `multiple`: keep several; `preview`: `none`, `profiles` (needs `line`), `histogram`. |
| `multi_scan` | Optional `true` when one run reads several scans (`ctx.source_paths`): results are then named after the work folder. |
| `needs_scan` | Optional `false` for a script that reads its own files, chosen with a `folder` or `file` option, instead of the open scan. It runs with no scan open (`ctx.data` is one empty pixel, `ctx.channel` is empty), its options are remembered, and without a project its results go next to the chosen files. Set `multi_scan` to `true` with it. Example: *Bias-Z spectroscopy*. |
| `author` | Optional. Who conceived and wrote the analysis; shown under the description (*Idea and method: …*). Say it in the docstring of `module.py` and in the README too. |
| `panels` | Optional app panels: `layer_overlay` (live channel overlay + GIF), `molecule_artwork` (artwork picker + live preview), `scan_picker`. |

Unknown keys are refused, and the reason is written in the Logs panel.

### Options (`parameters`): the same layout in every script

The panel shows options in the order of the file. Follow the layout of the built-in scripts:

1. **Basic options first**, a few that change the result (what to measure, which channel, which traces).
2. `"group": "Name"` on the **first** option of a group puts a heading above it; the next options belong to it.
3. `"advanced": true` hides an option behind **Advanced settings ▸**. Put every option a first-time user can
   leave alone there, after the basic ones: fine-tuning, statistics, figure details.
4. A last advanced group **Extra files** holds every *“Also save …”* switch (off by default).
5. `"visible_when": {"other_option": "value"}` shows an option only when another choice has that value.

Usual group names: *Channels*, *Profiles*, *Detection*, *Fit*, *Statistics*, *Figure*, *Extra files*.

| `type` | Widget | Value in `ctx.parameters` |
|---|---|---|
| `float` | number field (`min`, `max`) | float; use SI or put the unit in the label |
| `integer` | spin box (`min`, `max`) | int |
| `bool` | check box | bool |
| `string` / `text` | line / text field | str |
| `choice` | list (`choices`) | one of `choices` |
| `channel` | channels of the open scan | channel name |
| `direction` | forward / backward | str |
| `color` | colour picker (never a hex field) | `#RRGGBB` |
| `file`, `folder` | path picker | str path |

Optional on any option: `description` (tooltip), `group`, `advanced`, `visible_when`.
Labels are short (2–5 words) with the unit in brackets; the description tells the rest.

## 4. `module.py` and the `ctx` object

```python
import numpy as np
from spm_studio.core.plots import plot_style


def run(ctx):
    data = np.asarray(ctx.data, float)                 # selected channel, SI unit ctx.unit; never changed in place
    ctx.progress(10, "Measuring")
    ...
    ctx.save_table("heights", ["line", "height_m"], rows)          # → <scan>_steps_heights.csv
    col = ctx.colors()
    with plot_style(ctx.plot_config) as plt:
        fig, ax = plt.subplots()
        k, unit = ctx.display_units(heights, "m")                 # e.g. (1e12, "pm")
        ax.plot(x, heights * k, color=col["new"], label="Measured")
        ax.set(xlabel="Line", ylabel=f"Height ({unit})", title="Step heights")
        ax.legend(loc="best", fontsize="x-small")
        ctx.save_figure(fig, "heights")                           # → <scan>_steps_heights.svg (+ PDF/PNG if chosen)
    ctx.progress(100, "Done")
```

| `ctx.` | What |
|---|---|
| `data`, `unit`, `channel`, `direction` | Selected image (2-D NumPy, SI), its unit, channel and trace. |
| `image(channel, direction)` | Another channel/trace of the same scan (same grid, else `ValueError`). |
| `arrays`, `channel_units`, `channel_geometries` | Everything in the snapshot (`"Z|forward"` → array). |
| `geometry` | `shape`, `size_m` (x, y), `center_m`, `angle_deg`, `scan_direction`, `calibrated`; `pixel_to_local()`, `local_to_pixel()`. |
| `roi`, `rois` | Drawn selections, `kind` + `points_px` as (column, row). Use `rois` and add `roi` if it is not in it. |
| `parameters` | Options, already checked against the manifest. |
| `metadata`, `processing`, `scan_path`, `source_paths` | Scan header, processing steps, the scan file, the scans of the list. |
| `plot_config`, `plot_formats` | Figure style and the formats chosen next to Run. |
| `log(text, level)`, `progress(percent, text)` | Logs panel; progress bar under Run. |
| `save_figure(fig, result)` | Saves a figure in the chosen formats with the shared style, no overlapping panels, and its editable copy (`.spmfig`, see section 6). |
| `save_table(result, columns, rows)` | CSV result (one header line). |
| `save_data(result, array)` | `.npy` result. |
| `result_file(path, title)` | Registers any other file written in `ctx.output_dir` (GWY, JSON, Markdown …). |
| `result_table(columns, rows, title)` | Table shown in the app (not a file). |
| `overlay(primitives)` | Lines, rectangles, points, polygons drawn on the scan (`points_px`, `#RRGGBB`). |
| `find_result(module_id, result, ext)` | Newest published result of another script for this scan, e.g. `ctx.find_result("lattice_measurements", "result")`. |
| `display_units(values, unit)` | `(factor, label)` to show metres as nm/pm, volts as mV … |
| `colors()` | The shared colours (below). |
| `output_dir` | Private folder of this run: write files there, register the ones that are results. |

Import heavy packages inside `run`. Raise an exception with a clear sentence (and units) when the input cannot
give a result: it appears in the panel and the Logs. No `input()`, no Tk, no windows: the script runs in its own
process.

## 5. Results: what is saved, where, under which name

SPM Studio publishes each run into **one folder per script**, flat, in the work folder:

```
<work folder>/Script results/Step height/20261119-KBr001_008_steps_heights.svg
                                        20261119-KBr001_008_steps_heights.csv
                                        20261119-KBr001_008_steps_heights_2.svg     ← second run
```

* Name = `<scan>_<short_name>_<result>.<ext>`. A run over several scans (`multi_scan`) uses the work folder's
  name instead of the scan. A new run never overwrites: all its files get `_2`, `_3` ….
* **Only registered files are published** (`save_figure`, `save_table`, `save_data`, `result_file`). Anything else
  stays in the run's private folder with the run's inputs, where **Saved runs** finds it.
* Figures are written only in the formats ticked next to **Run** (SVG, PDF, PNG; one, two or all three).
* The same content is never published twice.
* Beside each figure saved with `save_figure` there is one `<same name>.spmfig`: the figure in editable form.
  It is not a result to describe in the README and the script never writes or reads it itself.

Rules for a clean result folder:

1. **One figure per purpose.** Put related panels in one figure (a b c letters are added) rather than several
   files that show nearly the same thing. No figure that is a subset of another one.
2. **One table per kind of number**, with the unit in each column name (`height_m`, `cpd_V`).
3. Diagnostics, per-item figures, raw masks, intermediate arrays: only behind an *Extra files* switch, off by
   default.
4. Short result names (`heights`, `profiles`, `statistics`, `overlay`), never the scan or script name again.
5. Files that other scripts read (e.g. `lattice_result.json`) are registered results; settings and provenance
   records are not.

## 6. Figures: one look for every script

`plot_style(ctx.plot_config)` and `ctx.save_figure` give every figure the same paper look: closed black frame
with inward ticks, titles on the left, a b c panel letters, legends on a white borderless box, no axis offsets,
fonts and sizes from **Results & figures**. Keep to these rules:

| Rule | How |
|---|---|
| Colours | `col = ctx.colors()`: `col["new"]` dark blue = result / after / main series; `col["old"]` pale grey-blue = reference / before; `col["accent"]` red = what to look at; `col["band"]` uncertainty or tolerance band; `col["line"]` zero lines and guides; `col["cycle"]` for several series, in order. Never Matplotlib's default colours. |
| Before → after | Pale (`old`) → dark (`new`), the same in legends and arrows. |
| Units | Physical units through `ctx.display_units` (pm, nm, mV …); distances on image axes in nm, never pixels when the scan is calibrated. Axis label = `Quantity (unit)`. |
| Titles | Short, on the left (`ax.set_title("Step heights")`); no figure-wide title unless the user sets one. |
| Legends | `ax.legend(loc="best", fontsize="x-small")`; one entry per series; put long results in the table, not in the legend. |
| Scan images | Draw scans as the Export panel does: `spm_studio.core.script_figures.export_scan_figure(...)` (colourbar, scale bar, colormap and contrast set on the scan). |
| Layout | Let `save_figure` lay the figure out; do not call `tight_layout` or `subplots_adjust` yourself. A figure that needs a hand-made layout sets `fig._spm_manual_layout = True`; one that needs its own page colour (a dark map) sets `fig._spm_background = "#1e1e1e"`. |
| Size | Start from `ctx.plot_config["figure_width_in"]` × `figure_height_in`; for *n* stacked panels multiply the height by about `0.5 · n + 1`. |

### Editable figures, presets and the Auto switch

`ctx.save_figure` also saves the figure as `<name>.spmfig` beside its pictures: every curve, axis, legend, note
and image of the Matplotlib figure, with its data, in a form the **Figure editor** opens. A script has nothing to
do for this. What the user then does with it is chosen in the **Figures** row at the top of the script panel:

* **Auto on** (the default): the pictures are final as soon as the run ends. With a **figure preset** selected,
  they are written again with the look of that preset (fonts, frame, ticks, line widths, colours, legend).
* **Auto off**: after the run the figures open in the Figure editor, starting from the preset. There the user
  moves and resizes plots, edits every text, axis, curve and legend, adds notes, arrows and markers, combines
  several plots and scan images on one page, and exports over the result files.

So that a figure stays fully editable:

* Draw with ordinary Matplotlib artists on ordinary axes: `plot`, `scatter`, `errorbar`, `bar`, `fill_between`,
  `stairs`, `imshow`, `axhline`/`axvline`/`axvspan`, `text`, `annotate`, `legend`, `colorbar`, `twinx`, inset axes.
* **Give every curve a `label`.** It is its name in the legend, in the editor and for the colour cycle of a
  preset. A curve without a label is treated as a guide line and keeps its colour.
* One `ax.legend()` per axes at most; do not draw a legend by hand with `text` and `Line2D`.
* Anything else (3-D axes, polar axes, custom artists) is still saved, as a picture: the editable copy is
  compared with the figure when it is written, and a figure it cannot reproduce exactly is kept in it as one
  picture that can be placed and annotated but not restyled. The log of the run says which figures those are.

Figure presets are files of the personalisation folder `figure_presets/` (their format is in section 10).

## 7. `README.md` of a script

For a colleague who has never seen it, short: **What it does** (one paragraph) · **How** (method, formulas,
references, assumptions) · **How to use it** (channel, what to draw, order) · **Options** (one line each) ·
**Results** (each file and table, with units) · **Limits** (when not to trust it).

## 8. Check before saying it is finished

With the Python that runs SPM Studio (the AI panel gives an AI its path), in the script folder:

```
python -m json.tool module.json
python -m py_compile module.py
```

A quick run without the app (replace the scan path):

```python
from pathlib import Path
import tempfile
from spm_studio.core.io import read_scan
from spm_studio.core.module_api import ModuleContext
import module

scan = read_scan("scan.sxm"); ch = scan.channels["Z"]
out = Path(tempfile.mkdtemp())
ctx = ModuleContext(scan.path, "Z", "forward", ch.traces["forward"], ch.unit, ch.geometry, scan.metadata,
                    {"trace": "selected", "fit_window_nm": 2.0, "smoothing_px": 0, "save_profiles": False},
                    out, [scan.path], {f"Z|{t}": a for t, a in ch.traces.items()}, plot_config={"schema_version": 1},
                    plot_formats=("svg",))
module.run(ctx)
print(sorted(p.name for p in out.iterdir()))
```

Then in the app: the script is in **Tools** (else the reason is in Logs), open a scan, choose it, **Run**, look at
the files with **Open results**.

## 9. Never

* Write next to the user's scans or anywhere but `ctx.output_dir`.
* Change another script or SPM Studio's own code to make a script work.
* Send commands to instruments, use the network, or install packages from a script.
* Fill, invent or silently alter measured values (NaN stays NaN; say what was excluded).
