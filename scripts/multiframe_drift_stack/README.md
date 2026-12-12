# MultiFrame physical stack (experimental)

Resamples every included scan onto the selected reference scan's physical pixel
centers using **scan center, range and angle**, not the same pixel crop from
all images. Reports contribution counts and per-pixel population SD, without
nonrigid warping. Same selected channel/direction required on all scans.

## Results

Results go to `Script results/MultiFrame physical stack/` in the folder you work in (the project folder, otherwise the scan's), named `<scan>_multiframe_<result>`; a new run adds `_2`, `_3` …. Figures are saved in the formats ticked next to **Run** (SVG by default).

- A run uses several scans, so its files are named after the work folder.
- `analysis_report.md`, `lattice_summary.csv`, `per_scan_results.csv`, `drift_summary.csv` (when drift is fitted).
- Figures: drift fit, a, b and γ per scan, lattice overlay, noise versus number of frames, the stacked image.
- `stacked_<channel>.npy` and `uncertainty_<channel>.npy` — the stacked image and its uncertainty.
- *Extra files* (Advanced): every file of the original engine (FFT diagnostics, PNG copies, manifests).

**Important restrictions:** The original `spm-multiframe-v0.1.2` engines were
archived in legacy_reference but not integrated; time-dependent drift, atom tracking, primitive lattice fitting,
Z/Δf_t consistency and per-scan crop previews are absent. Full physical
alignment **requires orientation validation** on the user's real acquisitions;
the module refuses to run without explicitly acknowledging this. GWY files
without absolute centers/angles will be skipped (never made up). Not intended
as a validated scientific replacement for `spm-stack`.
