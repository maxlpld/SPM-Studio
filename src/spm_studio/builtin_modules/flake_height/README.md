# Flake / island height (experimental)

Uses the selected line ROI (otherwise column-averaged image profile) and left/right
fractional windows. Reports right minus left in raw SI units and independent-sample
SEM, not structural-layer-height confidence intervals. Optionally detects local extrema
with SciPy prominence. Does **not** reproduce the original GUI's full mask/fit workflow;
real experimental comparison against that source is pending.


## Results

Results go to `Script results/Flake / island height/` in the folder you work in (the project folder, otherwise the scan's), named `<scan>_flake_<result>`; a new run adds `_2`, `_3` …. Figures are saved in the formats ticked next to **Run** (SVG by default).

- `heights.svg` — (a) the profiles with the detected edges, (b) the height of each line, left and right, (c) the stripe spacing when stripes were found.
- `heights.csv` — every line and trace: left/right heights, signed heights, edge positions.
- `stripes.csv` — spacing between neighbouring stripes, only when stripes were found.

