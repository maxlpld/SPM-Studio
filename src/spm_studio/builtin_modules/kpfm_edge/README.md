# KPFM edge analysis (experimental)

Assumes the specified topography and selected CPD channel share a registered,
identical grid (it refuses shape differences). Calculates 10–90% topographic width,
FWHM of an endpoint-linear CPD residual near the steepest topographic edge,
absolute width difference, and 2-D Pearson correlation between |∇Z| and CPD.
Requires a line ROI or uses averaged columns. Units are SI for values,
metres for calibrated distances. These baseline/crossing choices are NOT verified
equivalent to the old 2,964-line analysis, which was not included.


## Results

Results go to `Script results/KPFM edge analysis/` in the folder you work in (the project folder, otherwise the scan's), named `<scan>_kpfm_edge_<result>`; a new run adds `_2`, `_3` …. Figures are saved in the formats ticked next to **Run** (SVG by default).

- `profiles.svg` — topography (10–90 % width) and contact potential with its residual (FWHM), in nm, pm and mV.
- `profiles.csv` — distance, topography, CPD and residual along the line, in SI units (unit in each column name).

