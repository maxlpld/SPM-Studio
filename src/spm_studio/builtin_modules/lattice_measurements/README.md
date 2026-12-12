# Lattice measurements (v13)

By default **only the scan you are currently viewing** is used for the lattice FFT.
Tick *Analyze ALL SXM/GWY scans in current folder* in Tool settings to fit
multiple scans (such as for drift). Leave the checkbox off for one scan.

## Results

Results go to `Script results/Lattice measurements/` in the folder you work in (the project folder, otherwise the scan's), named `<scan>_lattice_<result>`; a new run adds `_2`, `_3` …. Figures are saved in the formats ticked next to **Run** (SVG by default).

- `lattice_overlay.svg` — the scan region with the lattice vectors a and b (Export-panel look).
- `lattice_result.json` — the lattice (a, b, γ, region, pixel size); Molecule placement finds it by itself.
- *Extra files* (Advanced): a Gwyddion `.gwy` of the region; the full-scan diagnostic figures.

Primitive vectors retain arrows and angle arc on the image. Their **a** and
**b** lengths appear in a corner legend (top left by default). Both vector
colors and the legend corner are editable in Tool settings, and the same
choices appear in PDF/SVG and the PNG used by molecule placement.

Select **Molecule placement (SVG / lattice)** afterwards to add scaled SVG/PNG
molecular artwork on the calibrated lattice; the tool reads `lattice_result.json`
from the output folder for this scan automatically.

---

# Lattice measurements — calibrated ROI export

The unchanged full-scan mode delegates to the original MultiFrame 0.1.2 engine and retains its drift/FFT/bootstrap reports.

For a selected rectangle (Tool settings → Draw region), **primitive_auto** analyzes **only the pixels inside that rectangle**, using the original FFT peak, candidate scoring, and Gauss-reduction functions. This ROI-only mode deliberately does **not** estimate drift or its uncertainties. It does not substitute the full MultiFrame multiframe analysis. Line-selection diagnostics remain available through `profile_fft_diagnostic`.

The files written are listed under **Results** above (the cropped region `cropped_scan.npy` stays with the run, for Molecule placement and Export).

If no rectangle was selected, the **original full-scan engine** is used before these additional calibrated outputs are produced. The cropped file's scale comes from the original source metadata, not from on-screen DPI or the raster of the PDF export.

The returned vectors are geometrical periodicities, not adsorption sites. Source-array up/down orientation is not automatically flipped; real instrument orientation should be verified separately.

Select **Physically informed placement** afterwards, provide a PNG, and use `lattice_result.json` (or leave its field blank for the most recent lattice run for the active scan).
