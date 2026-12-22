# Bias-Z spectroscopy (experimental)

Analyses **Bias-Z runs**: bias sweeps of the first oscillation mode (OC M1) recorded at several heights, forward and
backward. For every sweep it fits a parabola to the frequency shift (contact potential, maximum, width), converts the
excitation into energy per cycle when the free oscillation is known, and compares runs taken with different
oscillation amplitudes. It is the SPM Studio version of the offline page *Bias-Z · M1 offline analysis* (v4), with the
same calculations.

## How to use it

1. Choose **Folder of the runs**. It may hold run ZIPs and run folders, also in sub-folders. For a single
   measurement, choose **or one run (ZIP)** instead. **No scan has to be open.**
2. **Run.** Frequency shift, contact potential, width and excitation need nothing else.
3. For energies, type **Quality factor Q** and the free oscillation (**ratio** amplitude / excitation, or the free
   drive of a single run), then run again. The options are kept for the next time.
4. Read the Logs: they give, for each run, its amplitude and where it comes from, the fit quality, the sweeps that
   were not fitted and what is missing for the energy.

A run is a folder or a ZIP with `analysis.json`, or `spectra_long.csv` (with `session.json`). The same run found twice
counts once.

## How it works

**Fit.** Least-squares parabola around the measured maximum of each sweep, in a window symmetric about it (shortened
at the ends of the sweep):

`Δf(V) = a (V − V_CPD)² + Δf_max`, width `ΔV = 2 √(d / −a)` at `d` Hz below the maximum.

`V_CPD` is the vertex bias with the sign as recorded. A width that reaches outside the window is *extrapolated*
(symbol with a white centre).

**Dissipation.** At constant amplitude and nearly constant drive transfer near resonance:

`E0 = π k A² / Q`, `U0 = A / ratio`, excess `E_diss = E0 (U/U0 − 1)`, total `E = E0 U/U0`

with `A` the peak amplitude, `U` the measured excitation and `U0` the excitation of the free oscillation.

**Amplitude of a run**: the setpoint saved in it; else the amplitude in its name (`A=2nm`) when the measured D1
amplitude agrees within 2 %; else the median of D1, which is a measurement and not a setpoint.

**Amplitude study** (two runs or more): one value per run at one height, forward and backward apart, with an
unweighted straight line. Simulated and measured runs are never mixed.

## Options

| Option | Meaning |
|---|---|
| Folder of the runs / or one run (ZIP) | What to analyse. The ZIP is used when both are filled. |
| Sweeps | Both, forward or backward. |
| Fit half-width (mV) | Window on each side of the measured maximum. |
| Width measured at (Hz) | Drop `d` at which the width is taken. |
| Quality factor Q | 0 = value saved in the run. |
| Free oscillation given as, Ratio or free drive | Kind and value of the reference. A ratio applies to every run, a free drive to one run only. |
| Energy | Excess over the free oscillation, or total. |
| Quantity, At height, At bias | What the amplitude study compares, and where. Empty height = the one shared by the most runs. |
| *Advanced:* Values per run | Values of single runs: `KBr_A2: A=2, U0=14.5; KBr_A5: A=5, k=22` (A nm, k N/m, U0 mV, Q). They come before all other values. |
| Peak amplitude, Stiffness | 0 = automatic; stiffness is then the saved one, else 20 N/m. **Check it for your cantilever.** |
| Accept an unusual free drive | Gives energies although U0 is more than 10 times away from the measured excitation (usually a wrong unit). |
| Only runs containing, Frequency / Excitation channel | Part of a name, to choose runs or channels. |
| Zoom on the peaks | Changes the drawing, not the fits. |
| Leave out extrapolated widths | In the amplitude study. |
| Fit check at Δz | Height shown by *Also save the fit check*; empty = the worst sweep. |

## Results

Saved in `Script results/Bias-Z spectroscopy/` of the project folder; without a project, of the folder of the runs.
With several runs, the figures of each run start with its amplitude and name.

- `fits` (figure): a, sweeps and fits; b, contact potential; c, maximum shift; d, residuals; e, width; f, fit error.
  The colour is the height; solid line and circles = forward, dashed line and squares = backward.
- `dissipation` (figure): measured excitation (mV) and energy per cycle (meV). Named `excitation`, with the first panel
  only, while the free oscillation is not known.
- `amplitude_study` (figure): each quantity against the amplitude. `amplitude_study_simulation` for simulated runs.
- `runs.csv`: one line per run, with amplitude and its source, calibration values, fit quality.
- `fits.csv`: every fit, with its coefficients and errors. `dissipation.csv`: excitation and energy at every bias.
- `amplitude_study.csv`: every value compared, and why a run was left out. `amplitude_statistics.csv`: mean, sample
  standard deviation, slope per nm, R².
- *Extra files:* `fit_check` (one sweep in detail) and `curves.csv` (every sample with its fit and residual).

## Limits

- Residuals should scatter around zero. A systematic curve means the sweep is not a parabola: reduce the window.
- The energy needs the ratio, Q and stiffness of the same mode and settings, and a drive measured at free oscillation.
- The amplitude study describes, it does not explain: another tip, setpoint, reference height or place on the sample
  can look like an amplitude trend. The same Δz does not guarantee the same tip–sample distance.
