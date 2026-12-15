# Figures: Auto, presets and the Figure editor

Since 0.0.39 every figure a script saves can be adjusted inside SPM Studio, by hand or with a saved look, and
several plots, scan images and pictures can be put together on one page, annotated and exported. This page is
the user guide first, then the architecture for people who work on the code.

## For users

### The Figures row

At the top of the script panel:

| Control | What it does |
|---|---|
| **Auto** on (default) | The figures of a run are final when the run ends. With a preset selected they are written again with that look; with *As the script draws it* nothing is changed. |
| **Auto** off | After the run, the figures open in the Figure editor, starting from the selected preset. The result files stay as the script drew them until you press **Export** there. |
| Preset list | *As the script draws it*, the built-in presets, and your own. |
| Figure button | Opens the Figure editor. |

Both choices are remembered. The file formats are still the ones ticked next to **Run**.

### The Figure editor

Open it from the Figures row, from **Figures** in the top bar, with **Edit figure…** under a result that is shown,
or with right-click › **Edit figure…** in the list of results.

- **Select**: click an object. Inside a plot, the click also says what you touched: a curve, a legend row, the
  title, an axis, a note. The properties on the right show exactly that.
- **Move and resize**: drag; the handles resize and rotate. Shift keeps one direction or the proportions. Guides
  snap to the page and to the other objects (Ctrl ignores them). Arrow keys move by 0.5 mm, with Shift by 5 mm.
- **Text**: double-click any text to type in place: titles, axis labels, legend rows, notes. Renaming a legend row
  renames its curve, and the reverse. Mathematics goes between `$ … $`.
- **Curves** (tab *Curves*): colour, width, line style, markers (shape, size, fill, edge), line + markers or
  markers only, opacity, order, which axis, shown or hidden.
- **Axes** (tabs *X*, *Y*, *Y right*): label, range, scale, reversed; ticks inside, outside, both or none; small
  ticks, mirrored ticks, number size, colour, rotation, step, format, fixed positions and their labels.
- **Legend** (tab *Legend*): no box, boxed or custom; anywhere (drag it) or docked; columns; labels in the colour
  of their curve; rows reordered by dragging, grouped under titles, split into a second legend.
- **Tools** (left): text, line, arrow, curved line, rectangle, ellipse, callout, marker. A marker placed on a
  plot or a scan belongs to it and follows it; on a scan its position is shown in nanometres.
- **Add**: an image of the open scan (as displayed, or any channel as recorded), a scan file, a picture, the plots
  of another figure, a colour bar, a legend, panel letters.
- **Insets**: right-click a plot, a scan or a picture › **Make it an inset…**; then drag it, or type its position
  and size as percentages of the plot it sits in.
- **Arrange**: order, alignment, even spacing, groups, **Arrange in a grid…** (aligned axes, no overlapping labels,
  optional page width such as 183 mm), panel letters, **Fit the page to the content**.
- **Presets**: choose one, **Apply** (the whole figure, or the selected plots). **⋯ › Save the look of the selected
  plot as a preset…** makes your own.
- **Export**: SVG, PDF, PNG, JPG; resolution; transparent background; cropped to the drawing or the whole page;
  text kept as text or turned into outlines. A figure of a script is exported over its result files.

Undo and redo cover everything (Ctrl+Z, Ctrl+Shift+Z).

### Files

| File | What it is |
|---|---|
| `name.spmfig` | The editable figure, beside `name.svg` / `.pdf` / `.png`. One JSON file with the data inside; it opens on any computer. |
| `figure_presets/*.json` | Your presets, in the personalisation folder. Format: the `README.md` of that folder. |

## Architecture

The code is the package `src/spm_studio/figures/`. Lengths are millimetres on the page; text sizes and line
widths are points.

### 1. State model: the figure document (`model.py`)

One plain dictionary, saved as JSON (`.spmfig`, format `spm-studio-figure`, version 1). Nothing in it refers to
Qt or Matplotlib.

```
document
├─ page        {w, h, background}                 millimetres
├─ items[]     back → front; each {id, type, name, parent, group, hidden, locked, …}
│   ├─ plot      box x/y/w/h = the axes; title, xaxis, yaxis, y2axis, frame, grid, background,
│   │            series[] (line, scatter, bar, errorbar, fill, stairs, image), legends[], texts[]
│   ├─ colorbar  attached to a plot's image or standing alone
│   ├─ scan      an SPM image: data, size in nm, display style, colour table, scale bar, colour bar
│   ├─ picture   SVG or bitmap
│   └─ text, rect, ellipse, line, curve, callout, marker
└─ data        arrays by key (zlib + base64), referenced as {"ref": key}
```

- **Absolute geometry.** Every object stores its own box. An object with a `parent` (an inset, a colour bar, a
  marker on a scan) is moved and scaled with it by `model.set_bounds` / `model.move`; nothing is computed at
  draw time.
- **Two-way curve ↔ legend sync by construction.** A legend row is `{"series": id}`: it has no label or style of
  its own, so the curve and its row can never disagree.
- **Undo** is a snapshot of `page` + `items` (`model.snapshot`); arrays are immutable once stored and are shared.

### 2. Capture (`capture.py`)

In the script process, `ctx.save_figure` hands the Matplotlib figure to `capture.from_figure`, which draws it once
and reads every artist into a document: axes (also twin and inset axes), ticks as Matplotlib chose them, lines,
collections, patches, images with their colour tables, texts and annotations, legends, colour bars, panel
letters.

**The copy is checked at once (`verify.py`).** Every plot and colour bar of the document is built again with
Matplotlib, drawn at its place on a page of the same size, and the page is compared with the figure the script
drew. Only a document that gives the same figure is kept. A figure with something the capture does not know (a
polar or 3-D plot, a rare artist) or that does not pass the comparison is kept **as a picture** inside its
`.spmfig`: it can be placed and annotated in the editor, a preset never touches it, and the log of the run says
so. A figure is therefore never changed without its author seeing it.

### 3. Real-time preview pipeline (`panels.py`, `mplqt.py`, `paint.py`)

```
item of the document ──build──▶ Matplotlib figure whose axes fill it exactly
                     ──draw───▶ QtRenderer (a Matplotlib renderer that paints with QPainter)
                     ──into───▶ QPicture  +  the extents of every part (title, axes, curves, legend rows…)
QPicture ──replay──▶ screen, SVG, PDF, PNG        (the same drawing calls: the export is what is on screen)
```

- **One renderer for screen and files** (`mplqt.QtRenderer`): vector paths stay paths, text stays text with the
  font Matplotlib resolved, images stay images. There is no second, approximate preview.
- **A cache keyed by content** (`panels.PanelCache`): a plot is drawn again only when something that changes its
  drawing changes. Moving, stacking, selecting and zooming replay the cached picture. A change typically takes
  30–60 ms for the one plot it touches.
- **Hit testing without a second pass**: while drawing, the renderer records where each tagged artist landed
  (`Panel.parts`), so a click is resolved to "this curve" or "this legend row" from numbers already known.
- Scans are drawn with the Export panel's own helpers (colour bar, scale bar), so they look the same as in
  *Export…*.

### 4. Presets (`presets.py`, `layout.py`)

A preset is a small JSON file (`spm-studio-figure-preset`): sections `font`, `axes`, `lines`, `legend`,
`colorbar`, `page`, `panel_letters`, `scan`, `export`; every key optional. `presets.apply` writes the look into a
document and never touches data, limits, labels or positions. `layout.apply_preset` then calls `layout.refit`:
each plot keeps the room it had on the page and its axes give way to larger or smaller text, so a preset never
makes labels collide.

### 5. Workspace canvas and layers (`scene.py`, `inspector.py`, `studio.py`)

- **Canvas**: a `QGraphicsScene` in points with one graphics item per object of the document, each cached by Qt
  in device pixels. The z-order of the scene is the order of `items`.
- **Overlay layer**: selection outlines, handles, snapping guides and the rubber band are painted in the scene's
  foreground, never stored in the document.
- **Interaction**: one state machine in the scene (select, move, resize, rotate, point handles, legend and note
  dragging inside a plot, drawing tools). While dragging, graphics items are only translated; the document is
  written once on release, as one undo step.
- **Properties panel**: forms declared as lists of fields bound to paths in the document; each field is one undo
  step and the canvas redraws at once. The panel is rebuilt when the selection changes.
- **Window**: tabs (one document each), objects list, tools, export dialog; `layout.py` holds everything that
  puts things on a page (scans, pictures, other figures, grids, insets, panel letters).

### 6. Auto (`pipeline.py`, `panel.py`)

`MainWindow._finish_figures` runs after the results of a run are published:

- Auto on + preset → `pipeline.restyle_run`: load each `.spmfig`, `layout.apply_preset`, write the same formats
  again, save the styled document.
- Auto off → the Figure editor opens the run's documents with the preset applied as the first undo step.

### Tests

`tests/test_v0039_figures.py`: capture and redraw against Matplotlib's own output, the file format, presets and
layout, export, mouse and keyboard interaction in the editor, the properties panel, the Auto switch through the
main window.
