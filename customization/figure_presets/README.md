# Figure presets — how to build one for SPM Studio

**Read this before creating or changing a file in this folder** (person or AI assistant).

A figure preset is one `.json` file here. It is a named look for the figures that analysis scripts save:
fonts, frame and ticks, line widths and colours, legend, colour bars, panel letters, page and export options.
It holds style only, never data.

It is chosen in the **Figures** row at the top of the script panel:

- **Auto on** — every figure of a run is given the preset and its files are written directly.
- **Auto off** — the Figure editor opens after the run; the preset is the starting look.

In the Figure editor the same presets are in the **Preset** list (**Apply** restyles the figure or the selected
plots; **⋯ › Save the look of the selected plot as a preset…** writes a file here).

A preset is not a plot style: a plot style (`plot_styles/`) is what a script draws with; a figure preset restyles
the finished figure afterwards, whichever script made it.

## Complete example (every section and key)

```json
{
  "format": "spm-studio-figure-preset",
  "version": 1,
  "name": "My group",
  "description": "Closed frame, 8 pt text, our colours.",
  "font": {"family": "DejaVu Sans", "title": 9, "label": 8, "ticks": 7, "legend": 7, "text": 7},
  "text_color": "#000000",
  "axes": {
    "frame": ["left", "bottom", "right", "top"],
    "line_width": 0.8, "color": "#000000", "background": "#ffffff",
    "tick_direction": "in", "tick_length": 3.5, "tick_width": 0.8,
    "minor_ticks": true, "mirror_ticks": true,
    "grid": false, "grid_color": "#d9dde3", "grid_width": 0.6, "grid_style": "-",
    "title_loc": "left", "title_bold": false
  },
  "lines": {
    "width": 1.2, "marker_size": 3.5,
    "colors": ["#1f4e79", "#c8102e", "#2a7f62", "#d08c00"],
    "styles": ["-", "--", "-.", ":"],
    "markers": ["o", "s", "^", "D"]
  },
  "legend": {"frame": "none", "face": "#ffffff", "edge": "#000000", "edge_width": 0.8, "alpha": 1.0,
             "loc": "best", "text_color": "match", "columns": 1},
  "colorbar": {"outline": 0.8, "tick_direction": "out"},
  "page": {"background": "#ffffff"},
  "panel_letters": {"style": "a", "bold": true, "size": 10},
  "scan": {"font_size": 7, "colorbar": "below"},
  "export": {"dpi": 600, "transparent": false}
}
```

Only `name` is required. **Every section and every key is optional: what a preset does not say is left as the
script drew it.** A preset with only `"lines": {"colors": [...]}` changes the colours and nothing else. Unknown
keys are ignored.

| Key | Meaning and allowed values |
|---|---|
| `font.family` | A font installed on the computer (`DejaVu Sans` is always there). |
| `font.title`, `label`, `ticks`, `legend`, `text` | Text sizes in points: plot titles, axis labels, tick numbers, legends, notes inside plots. |
| `text_color` | Colour of titles, labels, numbers and notes. |
| `axes.frame` | Which sides of the frame are drawn: any of `left`, `bottom`, `right`, `top`. |
| `axes.line_width`, `axes.color`, `axes.background` | Frame line width (points), frame colour, colour inside the axes (`"none"` = transparent). |
| `axes.tick_direction` | `in`, `out`, `inout` or `none`. |
| `axes.tick_length`, `axes.tick_width` | Points. |
| `axes.minor_ticks`, `axes.mirror_ticks` | Small ticks between the numbered ones; ticks also on the opposite side. |
| `axes.grid`, `grid_color`, `grid_width`, `grid_style` | Grid lines; style is `-`, `--`, `-.` or `:`. |
| `axes.title_loc`, `axes.title_bold` | `left`, `center` or `right`; bold titles. |
| `lines.width`, `lines.marker_size` | Points; applied to data curves (not to reference lines or fits drawn dashed by the script when `styles` is absent). |
| `lines.colors`, `styles`, `markers` | Cycles applied in order to the named curves of each plot. Styles: `-`, `--`, `-.`, `:`. Markers: `o`, `s`, `^`, `v`, `D`, `+`, `x`, `*`, `.`, `none`. |
| `legend.frame` | `none` (no box), `box` (white with a black border) or `custom` (uses `face`, `edge`, `edge_width`, `alpha`). |
| `legend.loc` | `best`, `upper right`, `upper left`, `lower right`, `lower left`, `upper center`, `lower center`, `center left`, `center right`, `center`, `outside right`, `outside top`. |
| `legend.text_color` | `auto` (the text colour), `match` (each label in the colour of its curve) or a colour. |
| `legend.columns` | 1 to 8. |
| `colorbar.outline`, `colorbar.tick_direction` | Outline width (points); `in`, `out`, `inout`, `none`. |
| `page.background` | Page colour; `"none"` = transparent. |
| `panel_letters.style`, `bold`, `size` | `a`, `A`, `(a)` or `a)`; applied to the letters a figure already has. |
| `scan.font_size`, `scan.colorbar` | For scan images placed in the Figure editor: text size; `below`, `right`, `left`, `none`. |
| `export.dpi`, `export.transparent` | Used by **Auto on**: resolution 72–2400; transparent page. The file formats are not part of a preset: they are the ones ticked next to **Run**. |

Colours are `#rrggbb`, `#rrggbbaa` (with opacity) or `"none"`.

Applying a preset keeps the layout: when the text becomes larger or smaller, each plot keeps the room it had on
the page and its axes are resized to fit.

## Built-in presets

`Paper`, `Paper, open frame`, `Colour-blind safe`, `Presentation` and `Dark slide` are part of SPM Studio and are
always listed. A file here whose `name` is one of these replaces it.

## Check

```
python -m json.tool my_preset.json
```

The file is listed at once (no restart) in the Figures row, in the Figure editor and in **Settings › Library**.
