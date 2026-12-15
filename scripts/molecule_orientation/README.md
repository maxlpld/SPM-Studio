# Molecule orientation (experimental)

**Idea, method and original scripts: Antoine Hinaut.** This tool is the adaptation for SPM Studio of his three
Python scripts (`load.py`, `sxm_orient.py`, `circles.py`); the method and its numbers are his.

For a molecular layer whose molecules alternate between two orientations (two sublattices, like the squares of a
chessboard), the tool finds every molecule, measures its long axis and how elongated it looks, sorts the
molecules into the two sublattices and tests whether their axes differ.

## How to use it

1. Open the scan and select the topography image (channel and trace). Flatten it in the Inspector as usual:
   the tool works on the image as it is processed there.
2. Tell the tool where the molecular layer is: draw one or more **rectangles**, or place **three or more points**
   around the island (its outline, in the order you place them). With nothing drawn the whole image is used.
3. **Run.** The axes are drawn on the scan in the viewer: red for one sublattice, blue for the other.

## What it does

1. **Band-pass**: slow contrast removed (Gaussian 10 px) and light denoising (Gaussian 0.6 px).
2. **Fourier peaks** of the region: the periods of the lattice are written in the Logs; the strongest gives the
   molecular spacing.
3. **Molecules**: the image is interpolated 8 times; every local maximum at least 0.65 spacing from its
   neighbours is a molecule; the weakest 5 % (defects, dark areas) are dropped.
4. **Axis**: around each molecule, the second moments of the intensity (above the 45th percentile of a small
   Gaussian-weighted window), in physical units, give the long axis θ (0° = along +x, counter-clockwise) and the
   eccentricity `1 − sqrt(λ_small / λ_large)` (0 = round).
5. **Lattice**: starting from the molecule in the middle, the lattice is followed from neighbour to neighbour
   (each step uses the vector actually found, so a lattice that bends or drifts is followed); each molecule gets
   two indices *i*, *j*. Molecules that cannot be reached this way are left out.
6. **Sublattices**: *(i + j)* even or odd. For each: number of molecules, mean axis (mean of the double angle,
   weighted by the eccentricity), mean eccentricity. Two t-tests compare `ecc·sin 2θ` and `ecc·cos 2θ` between
   the sublattices. *Red* is the sublattice with the larger mean double angle.
7. **Tilt strength** of a molecule: `ecc·sin 2θ`, counted positive when the axis is tilted the way of its own
   sublattice. The colour scales end at its 95th percentile.

All lengths above are those of the original scripts for a molecular spacing of 6.5 px; for another spacing they
keep the same proportion. The method assumes a square or rectangular lattice with two alternating orientations.

## Options

| Option | Meaning |
|---|---|
| Scan colours | *grey*: grey scale between the 1st and 99.5th percentile of the island (the original figure). *as displayed*: colour map and contrast of the viewer. |
| Tilt map background | *dark* (the original figure) or *white*. |
| Molecular spacing (nm) | 0 = measured. Give it when the Fourier peak found is not the molecular lattice. |
| Weakest maxima dropped (%) | 5 in the original. |
| Lattice vectors a1, a2 (px) | 0 = measured from the steps between neighbouring molecules. The original scripts used a1 = (6.7, 0), a2 = (0, −6.3). |
| Also save the Fourier peaks | The periods and angles found in step 2. |

## Results

Results go to `Script results/Molecule orientation/` in the folder you work in (the project folder, otherwise the scan's), named `<scan>_orientation_<result>`; a new run adds `_2`, `_3` …. Figures are saved in the formats ticked next to **Run** (SVG by default).

- `orientation.svg` — the scan with one line along the long axis of every molecule, red or blue for its sublattice.
- `tilt.svg` — one disc per molecule, coloured by its tilt strength on a red or a blue scale.
- `molecules.csv` — every molecule: position (nm from the bottom-left corner, and pixels), axis (degrees), eccentricity, lattice indices, sublattice, tilt strength.
- `sublattices.csv` — per sublattice: number of molecules, mean axis, mean eccentricity; the two p-values; the molecular spacing and the lattice vectors used.
- `periods.csv` — the Fourier peaks, only with *Also save the Fourier peaks*.

## Differences from the original scripts

- The island outline, the lattice vectors and the first molecule were typed for one scan; here they come from what
  you draw and from the image (the lattice vectors can still be typed).
- Sizes come from the scan and its calibration.
- Positions on the interpolated image are converted back with the exact interpolation scale.
- Reading the `.sxm` file (forward and backward Z, orientation) is done by SPM Studio's reader: select the trace
  you want in the viewer and run the tool on it.
