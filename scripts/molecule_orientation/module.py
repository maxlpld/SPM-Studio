"""Molecule orientation on a two-sublattice molecular layer.

**Idea and original implementation: Antoine Hinaut.**

This tool is the adaptation for SPM Studio of three Python scripts conceived and written by Antoine Hinaut
(``load.py``, ``sxm_orient.py`` and ``circles.py``). Everything those scripts do is here, in one script:

* ``load.py`` read the forward and backward Z images of a Nanonis ``.sxm`` file and put them the right way up.
  SPM Studio's own reader does that for every scan; the tool works on the image selected in the viewer
  (channel, trace, with the processing set there — the flattening that ``sxm_orient.py`` expected as
  ``Zflat.npy``).
* ``sxm_orient.py``: band-pass of the image, Fourier peaks of the molecular lattice, detection of every molecule
  on an 8× interpolated image, long axis and eccentricity of each one from the second moments of its
  intensity, indexing of the lattice by propagation from neighbour to neighbour, the two sublattices
  ((i + j) even / odd), their mean axis and the t-tests between them, and the figure with one red or blue
  line per molecule on the scan.
* ``circles.py``: the tilt strength of every molecule (eccentricity × sin 2θ, signed for its sublattice) drawn
  as one disc per molecule, red and blue scales.

What changed in the adaptation, and why (the numbers are Antoine Hinaut's):

* Lengths that were written in pixels for one 256 × 256 image (smoothing, window, minimum distance, line and
  disc size, tolerance) are kept in the same proportion to the molecular spacing, which is measured on the
  image (Fourier peak) or given by the user. With a spacing of 6.5 px they are exactly the original numbers.
* The island outline, the lattice vectors and the first molecule were typed by hand for one scan. Here the
  region is what is drawn on the scan (rectangles, or three or more points for an outline; nothing = the
  whole image), the lattice vectors are measured from the distances between neighbouring molecules (or
  typed), and the first molecule is the one nearest to the middle.
* Positions on the interpolated image are converted back with the exact scale of the interpolation instead
  of a division by 8 (a difference of up to one pixel at the far edge of the image).
* The local maxima are found with SciPy alone (same rule as ``skimage.feature.peak_local_max``), so the tool
  needs no extra package.
* Physical sizes come from the scan (its calibration included), not from typed numbers.
"""
from __future__ import annotations

import numpy as np

__author__ = 'Antoine Hinaut'
__credits__ = ['Antoine Hinaut (idea, method and original scripts)', 'SPM Studio (adaptation)']

# The original numbers of Antoine Hinaut's scripts, written for a molecular spacing of about 6.5 px
# (lattice vectors 6.7 px and 6.3 px). Every length below is scaled by spacing / REFERENCE_SPACING_PX.
REFERENCE_SPACING_PX = 6.5
DENOISE_SIGMA_PX = 0.6          # light denoising before the band-pass
BACKGROUND_SIGMA_PX = 10.0      # slow contrast removed (high-pass)
UPSAMPLING = 8                  # interpolation factor of the detection image
DETECTION_SIGMA_PX = 1.0        # smoothing of the image the maxima are searched in
MIN_DISTANCE_PX = 4.2           # two molecules are at least this far apart
BORDER_PX = 3.6                 # no molecule this close to the edge of the image
WINDOW_HALF_PX = 3.4            # half size of the window around a molecule
WINDOW_SIGMA_PX = 1.9           # Gaussian weight of that window
MOMENT_SIGMA_PX = 0.35          # smoothing of the image the moments are measured on
WINDOW_FLOOR_PERCENTILE = 45.0  # intensity below this percentile of the window does not count
WEAK_PERCENT = 5.0              # the weakest maxima are dropped (defects, dark areas)
NEIGHBOUR_TOLERANCE_PX = 1.8    # a lattice step is accepted this far from the expected place
LINE_HALF_LENGTH_PX = 2.0       # half length of the line drawn on a molecule
DISC_RADIUS_PX = 2.9            # radius of the disc of a molecule
TILT_PERCENTILE = 95.0          # the colour scales end at this percentile of the tilt strength
RED, BLUE = '#ff0000', '#0000ff'
RED_SCALE = ['#fdd0cc', '#f4796b', '#d7191c', '#7f0000']
BLUE_SCALE = ['#cfe3f5', '#6baed6', '#2171b5', '#08306b']


# ---------------------------------------------------------------------------------------------- region
def region_mask(shape, rois) -> np.ndarray:
    """The pixels to analyse: inside the drawn rectangles, or inside the outline made by three or more points
    (in the order they were placed). Nothing drawn: the whole image."""
    ny, nx = shape
    rectangles = [r for r in rois if r.kind == 'rectangle' and len(r.points_px) >= 2]
    points = [tuple(r.points_px[0]) for r in rois if r.kind == 'point' and r.points_px]
    if not rectangles and len(points) < 3:
        if points:
            raise ValueError('Place at least three points to outline the molecular island (or draw a rectangle, '
                             'or remove the points to analyse the whole image).')
        return np.ones(shape, bool)
    mask = np.zeros(shape, bool)
    for roi in rectangles:
        (x0, y0), (x1, y1) = roi.points_px[0], roi.points_px[1]
        c0, c1 = sorted((int(round(x0)), int(round(x1))))
        r0, r1 = sorted((int(round(y0)), int(round(y1))))
        mask[max(0, r0):min(ny, r1 + 1), max(0, c0):min(nx, c1 + 1)] = True
    if len(points) >= 3:
        from matplotlib.path import Path
        rows, cols = np.mgrid[0:ny, 0:nx]
        inside = Path(points).contains_points(np.c_[cols.ravel(), rows.ravel()]).reshape(ny, nx)
        mask |= inside
    if mask.sum() < 64:
        raise ValueError('The drawn region is too small to hold a molecular lattice.')
    return mask


def band_pass(image, scale=1.0):
    """Slow contrast removed and a light denoising (Antoine Hinaut: Gaussian 0.6 px minus Gaussian 10 px)."""
    from scipy import ndimage as ndi
    image = np.asarray(image, float)
    if not np.isfinite(image).all():
        image = np.where(np.isfinite(image), image, np.nanmedian(image))
    return ndi.gaussian_filter(image, DENOISE_SIGMA_PX * scale) - ndi.gaussian_filter(image, BACKGROUND_SIGMA_PX * scale)


# ---------------------------------------------------------------------------------------------- maxima
def local_maxima(image, min_distance, border=0, mask=None):
    """Local maxima at least ``min_distance`` apart, strongest first, as ``(row, column)``.

    The rule of ``skimage.feature.peak_local_max``: a pixel that equals the maximum of the square of half
    size ``min_distance`` around it; of two maxima closer than ``min_distance`` the stronger stays."""
    from scipy import ndimage as ndi
    from scipy.spatial import cKDTree
    image = np.asarray(image, float)
    min_distance = max(1, int(min_distance))
    peaks = (ndi.maximum_filter(image, size=2 * min_distance + 1, mode='nearest') == image) & (image > image.min())
    border = int(border)
    if border > 0:
        peaks[:border] = peaks[-border:] = False
        peaks[:, :border] = peaks[:, -border:] = False
    if mask is not None:
        peaks &= mask
    points = np.argwhere(peaks)
    if not len(points):
        return points
    points = points[np.argsort(image[points[:, 0], points[:, 1]])[::-1]]
    tree = cKDTree(points)
    keep = np.ones(len(points), bool)
    for n, close in enumerate(tree.query_ball_point(points, min_distance - 0.5)):
        if keep[n]:
            for other in close:
                if other > n:
                    keep[other] = False
    return points[keep]


def fourier_peaks(band, mask, pixel_nm=(1.0, 1.0), count=6):
    """The strongest periods of the region, as Antoine Hinaut's script prints them:
    ``[(period_px, period_nm, angle_deg, strength)]``, strongest first."""
    rows, cols = np.nonzero(mask)
    r0, r1, c0, c1 = rows.min(), rows.max() + 1, cols.min(), cols.max() + 1
    block = np.where(mask[r0:r1, c0:c1], band[r0:r1, c0:c1], np.nan)
    inside = np.isfinite(block)
    block = np.where(inside, block - np.nanmean(block), 0.0)
    h, w = block.shape
    if h < 16 or w < 16:
        return []
    window = np.hanning(h)[:, None] * np.hanning(w)[None, :]
    pad_h = min(2048, 1 << int(np.ceil(np.log2(4 * h))))
    pad_w = min(2048, 1 << int(np.ceil(np.log2(4 * w))))
    spectrum = np.abs(np.fft.fftshift(np.fft.fft2(block * window, s=(pad_h, pad_w))))
    cy, cx = pad_h // 2, pad_w // 2
    # periods longer than about a third of the region are slow contrast, not the lattice
    hole_y, hole_x = max(2, int(np.ceil(3.0 * pad_h / h))), max(2, int(np.ceil(3.0 * pad_w / w)))
    spectrum[cy - hole_y:cy + hole_y + 1, cx - hole_x:cx + hole_x + 1] = 0.0
    peaks = local_maxima(spectrum, max(3, int(round(2.5 * max(pad_h / h, pad_w / w)))))[:2 * count]
    found = []
    for row, col in peaks:
        ky, kx = (row - cy) / pad_h, (col - cx) / pad_w           # cycles per pixel
        if ky < 0 or (ky == 0 and kx < 0):
            continue                                              # each period appears twice (±k)
        k = float(np.hypot(kx, ky))
        if k <= 0:
            continue
        period_px = 1.0 / k
        period_nm = 1.0 / float(np.hypot(kx / pixel_nm[0], ky / pixel_nm[1]))
        angle = float(np.degrees(np.arctan2(-ky / pixel_nm[1], kx / pixel_nm[0])) % 180.0)
        found.append((period_px, period_nm, angle, float(spectrum[row, col])))
    return found[:count]


def spacing_from_peaks(peaks) -> float | None:
    """The molecular spacing in pixels: the mean of the periods of the two lattice directions — the strongest
    Fourier peak and the strongest one roughly at right angles to it (6.7 px and 6.3 px give the 6.5 px the
    original numbers were written for). One direction only: its period."""
    usable = [p for p in peaks if p[0] >= 2.5]
    if not usable:
        return None
    first = usable[0]
    for other in usable[1:]:
        turn = abs((other[2] - first[2] + 90.0) % 180.0 - 90.0)
        if turn >= 55.0 and 1 / 1.5 <= other[0] / first[0] <= 1.5:
            return float((first[0] + other[0]) / 2.0)
    return float(first[0])


# ---------------------------------------------------------------------------------------------- molecules
def detect_molecules(band, mask, spacing_px, pixel_nm=(1.0, 1.0), upsampling=None, weak_percent=WEAK_PERCENT,
                     progress=None):
    """Every molecule of the region: position, long axis and eccentricity.

    Returns an array ``(n, 4)``: column, row (pixels of the image), angle of the long axis in radians
    (0 = along +x, counter-clockwise, in [0, π)), eccentricity ``1 − sqrt(λ_small / λ_large)`` of the
    intensity-weighted second moments, measured in physical units."""
    from scipy import ndimage as ndi
    scale = spacing_px / REFERENCE_SPACING_PX
    rows, cols = np.nonzero(mask)
    margin = int(np.ceil((BORDER_PX + WINDOW_HALF_PX) * scale)) + 2
    r0, r1 = max(0, rows.min() - margin), min(mask.shape[0], rows.max() + 1 + margin)
    c0, c1 = max(0, cols.min() - margin), min(mask.shape[1], cols.max() + 1 + margin)
    crop, crop_mask = band[r0:r1, c0:c1], mask[r0:r1, c0:c1]
    if upsampling is None:
        upsampling = int(np.clip(round(UPSAMPLING * REFERENCE_SPACING_PX / spacing_px), 1, UPSAMPLING))
        while upsampling > 1 and crop.size * upsampling ** 2 > 24e6:      # keep the memory reasonable
            upsampling -= 1
    U = int(upsampling)
    if U > 1:
        fine = ndi.zoom(crop, U, order=3)
        fine_mask = ndi.zoom(crop_mask.astype(float), U, order=1) > 0.5
    else:
        fine, fine_mask = crop, crop_mask
    # a pixel of the interpolated image is this many pixels of the image (exact, not 1/U)
    step_y = (crop.shape[0] - 1) / max(1, fine.shape[0] - 1)
    step_x = (crop.shape[1] - 1) / max(1, fine.shape[1] - 1)
    if progress:
        progress(35, 'Finding the molecules')
    smooth = ndi.gaussian_filter(fine, DETECTION_SIGMA_PX * scale * U)
    points = local_maxima(smooth, int(MIN_DISTANCE_PX * scale * U), int(BORDER_PX * scale * U), fine_mask)
    if len(points) < 6:
        raise ValueError(f'Only {len(points)} molecule(s) were found. Check the region, the channel and the '
                         'molecular spacing (Advanced settings).')
    amplitude = smooth[points[:, 0], points[:, 1]]
    points = points[amplitude > np.percentile(amplitude, float(weak_percent))]
    R = max(2, int(WINDOW_HALF_PX * scale * U))
    yy, xx = np.mgrid[-R:R + 1, -R:R + 1]
    weight = np.exp(-(xx ** 2 + yy ** 2) / (2 * (WINDOW_SIGMA_PX * scale * U) ** 2))
    moments = ndi.gaussian_filter(fine, MOMENT_SIGMA_PX * scale * U)
    sx, sy = pixel_nm[0] * step_x, pixel_nm[1] * step_y            # nm per interpolated pixel
    if progress:
        progress(55, f'Measuring the axis of {len(points)} molecules')
    found = []
    for y, x in points:
        if y - R < 0 or x - R < 0 or y + R + 1 > fine.shape[0] or x + R + 1 > fine.shape[1]:
            continue
        patch = moments[y - R:y + R + 1, x - R:x + R + 1]
        w = (patch - np.percentile(patch, WINDOW_FLOOR_PERCENTILE)).clip(0) * weight
        total = w.sum()
        if not np.isfinite(total) or total <= 0:
            continue
        mx, my = (w * xx).sum() / total, (w * yy).sum() / total
        cxx = (w * (xx - mx) ** 2).sum() / total
        cyy = (w * (yy - my) ** 2).sum() / total
        cxy = (w * (xx - mx) * (yy - my)).sum() / total
        values, vectors = np.linalg.eigh(np.array([[cxx * sx ** 2, cxy * sx * sy], [cxy * sx * sy, cyy * sy ** 2]]))
        if values[1] <= 0:
            continue
        axis = vectors[:, 1]
        theta = np.arctan2(-axis[1], axis[0]) % np.pi               # mathematical angle, y up
        eccentricity = 1.0 - np.sqrt(max(values[0], 0.0) / values[1])
        found.append((c0 + (x + mx) * step_x, r0 + (y + my) * step_y, theta, eccentricity))
    if len(found) < 6:
        raise ValueError('Too few molecules could be measured. Check the region and the molecular spacing.')
    return np.array(found, float)


# ---------------------------------------------------------------------------------------------- lattice
def lattice_vectors(points, spacing_px):
    """The two lattice vectors (pixels) from the steps between neighbouring molecules: ``a1`` nearest to +x,
    ``a2`` nearest to "up" on the image (negative row direction), as in Antoine Hinaut's script."""
    from scipy.spatial import cKDTree
    points = np.asarray(points, float)
    tree = cKDTree(points)
    _distances, neighbours = tree.query(points, k=min(5, len(points)))
    steps = (points[neighbours[:, 1:]] - points[:, None, :]).reshape(-1, 2)
    length = np.hypot(steps[:, 0], steps[:, 1])
    steps = steps[(length > 0.6 * spacing_px) & (length < 1.4 * spacing_px)]
    if len(steps) < 8:
        raise ValueError('The molecules do not form a lattice with the given spacing; check the molecular spacing '
                         '(Advanced settings) or give the lattice vectors.')
    angle = np.arctan2(steps[:, 1], steps[:, 0])
    # two directions at right angles give one direction of 4·angle
    base = np.angle(np.mean(np.exp(4j * angle))) / 4.0
    candidates = [base + k * np.pi / 2 for k in range(4)]
    first = min(candidates, key=lambda a: abs(np.angle(np.exp(1j * a))))       # nearest to +x
    vectors = []
    for direction in (first, first - np.pi / 2):                               # then "up" on the image
        unit = np.array([np.cos(direction), np.sin(direction)])
        along = steps @ unit
        across = steps @ np.array([-unit[1], unit[0]])
        chosen = steps[(along > 0) & (np.abs(across) < 0.45 * np.abs(along))]
        if len(chosen) < 4:
            raise ValueError('Only one lattice direction was found; give the lattice vectors (Advanced settings).')
        vectors.append(np.median(chosen, axis=0))
    return vectors[0], vectors[1]


def index_lattice(points, a1, a2, tolerance_px, seed=None):
    """Lattice indices by propagation from neighbour to neighbour (Antoine Hinaut's method).

    From a first molecule, each step ±a1 / ±a2 looks for a molecule within ``tolerance_px`` of the expected
    place; the vector actually found replaces the expected one for the next step, so the indexing follows a
    lattice that bends or drifts. Returns ``(kept, i, j)``: the molecules that were reached and their indices."""
    from scipy.spatial import cKDTree
    points = np.asarray(points, float)
    tree = cKDTree(points)
    if seed is None:
        seed = int(np.argmin(np.hypot(*(points - np.median(points, axis=0)).T)))
    index = {seed: (0, 0)}
    local = {seed: (np.array(a1, float), np.array(a2, float))}
    queue = [seed]
    while queue:
        k = queue.pop(0)
        i, j = index[k]
        v1, v2 = local[k]
        for di, dj, v in ((1, 0, v1), (-1, 0, -v1), (0, 1, v2), (0, -1, -v2)):
            distance, m = tree.query(points[k] + v)
            if distance < tolerance_px and m not in index:
                index[m] = (i + di, j + dj)
                actual = points[m] - points[k]
                local[m] = (actual * di, v2) if di else (v1, actual * dj)
                queue.append(m)
    kept = np.array(list(index), int)
    return kept, np.array([index[k][0] for k in kept], int), np.array([index[k][1] for k in kept], int)


def sublattice_statistics(theta, eccentricity, i, j):
    """The two sublattices ((i + j) even / odd): number, mean axis, mean eccentricity, and the t-tests of
    ``ecc·sin 2θ`` and ``ecc·cos 2θ`` between them. ``red`` is the sublattice with the larger mean double angle."""
    parity = (np.asarray(i) + np.asarray(j)) % 2
    c2 = eccentricity * np.cos(2 * theta)
    s2 = eccentricity * np.sin(2 * theta)
    groups = []
    for p in (0, 1):
        chosen = parity == p
        if not chosen.any():
            raise ValueError('Only one of the two sublattices was found; the lattice vectors may be twice too long.')
        groups.append({'parity': p, 'count': int(chosen.sum()),
                       'mean_axis_deg': float(np.degrees(0.5 * np.arctan2(s2[chosen].mean(), c2[chosen].mean()))),
                       'mean_eccentricity': float(eccentricity[chosen].mean()),
                       'double_angle': float(np.arctan2(s2[chosen].mean(), c2[chosen].mean()))})
    p_sin = p_cos = float('nan')
    if min(g['count'] for g in groups) >= 2:
        from scipy import stats
        p_sin = float(stats.ttest_ind(s2[parity == 0], s2[parity == 1]).pvalue)
        p_cos = float(stats.ttest_ind(c2[parity == 0], c2[parity == 1]).pvalue)
    red = 0 if groups[0]['double_angle'] > groups[1]['double_angle'] else 1
    return {'parity': parity, 'groups': groups, 'p_sin2theta': p_sin, 'p_cos2theta': p_cos, 'red': red}


def tilt_strength(theta, eccentricity, is_red):
    """``ecc·sin 2θ``, counted positive when the axis is tilted the way of its own sublattice
    (Antoine Hinaut, ``circles.py``). Returns the values and the end of the colour scales (95th percentile)."""
    s = eccentricity * np.sin(2 * theta)
    s = np.where(is_red, s, -s)
    top = float(np.percentile(s, TILT_PERCENTILE))
    if not np.isfinite(top) or top <= 0:
        top = float(np.max(np.abs(s))) or 1.0
    return s, top


# ---------------------------------------------------------------------------------------------- figures
def _bounding_box(mask, margin):
    rows, cols = np.nonzero(mask)
    r0, r1 = max(0, rows.min() - margin), min(mask.shape[0], rows.max() + 1 + margin)
    c0, c1 = max(0, cols.min() - margin), min(mask.shape[1], cols.max() + 1 + margin)
    return r0, r1, c0, c1


def _orientation_figure(ctx, image, mask, box, x, y, theta, is_red, scale, pixel_nm):
    """The scan with one line along the long axis of every molecule, red or blue for its sublattice — drawn
    by the Export renderer (scale bar, fonts and page of SPM Studio)."""
    from spm_studio.core import script_figures as figures
    from spm_studio.core.models import ImageStyle
    r0, r1, c0, c1 = box
    crop = np.asarray(image, float)[r0:r1, c0:c1]
    config = ctx.plot_config or {'schema_version': 1}
    if ctx.parameters.get('image_colours', 'grey') == 'grey':
        # the original figure: grey scale between the 1st and 99.5th percentile of the island
        inside = np.asarray(image, float)[mask]
        low, high = np.percentile(inside[np.isfinite(inside)], [1.0, 99.5])
        style = ImageStyle(colormap='gray', range_mode='manual', low=float(low), high=float(high))
    else:
        style = figures.scan_display_style(config, ctx.channel)
    half = LINE_HALF_LENGTH_PX * scale
    ny, nx = crop.shape

    def decorate(painter, rect):
        from PySide6.QtCore import QPointF, Qt
        from PySide6.QtGui import QColor, QPen
        kx, ky = rect.width() / nx, rect.height() / ny
        width = max(1.0, rect.width() * 2.2 / (11.0 * 72.0))        # 2.2 pt on the 11 inch wide original
        painter.save()
        painter.setClipRect(rect)
        for red in (True, False):
            pen = QPen(QColor(RED if red else BLUE), width)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            for px, py, t in zip(x[is_red == red], y[is_red == red], theta[is_red == red]):
                dx, dy = half * np.cos(t), -half * np.sin(t)
                painter.drawLine(QPointF(rect.left() + (px - c0 + 0.5 - dx) * kx, rect.top() + (py - r0 + 0.5 - dy) * ky),
                                 QPointF(rect.left() + (px - c0 + 0.5 + dx) * kx, rect.top() + (py - r0 + 0.5 + dy) * ky))
        painter.restore()

    size_nm = [nx * pixel_nm[0], ny * pixel_nm[1]]
    written = figures.export_scan_figure(ctx.output_dir / 'orientation', scan_path=ctx.scan_path, data=crop,
                                         size_nm=size_nm, channel=ctx.channel, unit=ctx.unit, plot_config=config,
                                         formats=ctx.plot_formats, style=style, decorate=decorate,
                                         show_colorbar=False, colorbar_position='none')
    for path in written:
        ctx.result_file(path, 'Molecule axes on the scan · ' + path.suffix[1:].upper())


def _tilt_figure(ctx, box, x, y, strength, top, is_red, scale, pixel_nm, calibrated):
    """One disc per molecule, coloured by its tilt strength on a red or a blue scale (``circles.py``)."""
    from matplotlib.colors import LinearSegmentedColormap, Normalize
    from spm_studio.core.plots import plot_style
    r0, r1, c0, c1 = box
    dark = ctx.parameters.get('map_background', 'dark') == 'dark'
    ink, paper = ('#ffffff', '#1e1e1e') if dark else ('#000000', '#ffffff')
    red_map = LinearSegmentedColormap.from_list('tilt_red', RED_SCALE)
    blue_map = LinearSegmentedColormap.from_list('tilt_blue', BLUE_SCALE)
    norm = Normalize(0.0, top)
    kx, ky = (pixel_nm if calibrated else (1.0, 1.0))
    unit = 'nm' if calibrated else 'px'
    width, rows_height = (c1 - c0) * kx, (r1 - r0) * ky
    height = rows_height + 1.6 * DISC_RADIUS_PX * scale * ky       # room under the discs for the scale bar
    config = ctx.plot_config or {}
    fig_w = float(config.get('figure_width_in', 6.4)) * 1.35
    map_w = 0.80                                                   # share of the figure width for the map
    fig_h = fig_w * map_w * height / width + 0.25
    with plot_style(ctx.plot_config) as plt:
        fig = plt.figure(figsize=(fig_w, fig_h))
        fig._spm_manual_layout = True                              # the discs have a physical size: fixed layout
        fig.patch.set_facecolor(paper)
        fig._spm_background = paper                                # the page keeps this colour in the files
        ax = fig.add_axes([0.01, 0.01, map_w, 0.98])
        ax.set_facecolor(paper)
        ax.set_xlim(0.0, width)
        ax.set_ylim(height, 0.0)                                   # row 0 at the top, as on the scan
        ax.set_aspect('equal')
        ax.axis('off')
        fig.canvas.draw()
        points_per_unit = ax.get_window_extent().width / width * 72.0 / fig.dpi
        radius = DISC_RADIUS_PX * scale * kx
        area = (2.0 * radius * points_per_unit) ** 2
        clipped = np.clip(strength, 0.0, top)
        px, py = (x - c0 + 0.5) * kx, (y - r0 + 0.5) * ky
        drawn = []
        for chosen, cmap, name in ((is_red, red_map, 'red'), (~is_red, blue_map, 'blue')):
            drawn.append(ax.scatter(px[chosen], py[chosen], s=area, c=clipped[chosen], cmap=cmap, norm=norm,
                                    marker='o', linewidths=0, label=f'{name} sublattice'))
        # scale bar: a round length of about a fifth of the width
        target = width / 5.0
        nice = [1, 2, 5]
        power = 10.0 ** np.floor(np.log10(target))
        length = max(n * power for n in nice if n * power <= target) if target >= power else power
        x1 = width - 0.05 * width
        bar_y = height - 0.25 * DISC_RADIUS_PX * scale * ky
        ax.plot([x1 - length, x1], [bar_y, bar_y], color=ink, lw=3, solid_capstyle='butt')
        ax.text(x1 - length / 2.0, bar_y - 0.35 * DISC_RADIUS_PX * scale * ky, f'{length:g} {unit}', color=ink,
                ha='center', va='bottom', fontsize=10)
        for k, (mappable, name) in enumerate(zip(drawn, ('red', 'blue'))):
            cax = fig.add_axes([map_w + 0.045 + 0.075 * k, 0.25, 0.02, 0.5])
            bar = fig.colorbar(mappable, cax=cax)
            bar.ax.tick_params(colors=ink, labelsize=8)
            bar.outline.set_edgecolor(ink)
            bar.ax.set_title(name, color=ink, fontsize=7, pad=6)
            if k == 1:
                bar.set_label('tilt strength  (ecc·|sin2θ| along sublattice direction)', color=ink, fontsize=8)
        ctx.save_figure(fig, 'tilt')


# ---------------------------------------------------------------------------------------------- the tool
def run(ctx):
    data = np.asarray(ctx.data, float)
    if data.ndim != 2 or min(data.shape) < 32:
        raise ValueError('The selected image is too small for a molecular lattice (at least 32 × 32 pixels).')
    geometry = ctx.geometry
    calibrated = bool(geometry.size_m)
    ny, nx = data.shape
    pixel_nm = ((geometry.size_m[0] * 1e9 / nx, geometry.size_m[1] * 1e9 / ny) if calibrated else (1.0, 1.0))
    unit = 'nm' if calibrated else 'px'
    rois = list(ctx.rois or [])
    if ctx.roi is not None and ctx.roi not in rois:
        rois.append(ctx.roi)
    mask = region_mask(data.shape, rois)
    params = ctx.parameters

    ctx.progress(10, 'Fourier peaks of the lattice')
    peaks = fourier_peaks(band_pass(data), mask, pixel_nm)
    wanted = float(params.get('molecular_spacing_nm', 0.0) or 0.0)
    if wanted > 0:
        spacing_px = wanted / float(np.mean(pixel_nm)) if calibrated else wanted
    else:
        spacing_px = spacing_from_peaks(peaks)
        if spacing_px is None:
            raise ValueError('No periodic lattice was found in the region. Give the molecular spacing '
                             '(Advanced settings) or choose a region that holds the molecular layer.')
    if not 2.5 <= spacing_px <= min(ny, nx) / 3.0:
        raise ValueError(f'A molecular spacing of {spacing_px:.1f} px cannot be analysed: it must be between '
                         f'2.5 px and a third of the image. Check the spacing or the calibration of the scan.')
    scale = spacing_px / REFERENCE_SPACING_PX
    ctx.log(f'Molecular spacing {spacing_px:.2f} px = {spacing_px * float(np.mean(pixel_nm)):.3g} {unit}'
            + (' (given)' if wanted > 0 else ' (from the Fourier peaks)'))
    for period_px, period_nm, angle, _strength in peaks:
        ctx.log(f'  Fourier peak: period {period_px:5.2f} px = {period_nm:4.2f} {unit} at {angle:6.1f} deg')

    band = band_pass(data, scale)
    found = detect_molecules(band, mask, spacing_px, pixel_nm, weak_percent=float(params.get('weak_percent', WEAK_PERCENT)),
                             progress=ctx.progress)
    ctx.log(f'Molecules: {len(found)}')
    points = found[:, :2]
    given = [float(params.get(key, 0.0) or 0.0) for key in ('a1_x_px', 'a1_y_px', 'a2_x_px', 'a2_y_px')]
    if any(given):
        a1, a2 = np.array(given[:2]), np.array(given[2:])
        if not (np.hypot(*a1) > 0 and np.hypot(*a2) > 0):
            raise ValueError('Give both lattice vectors (a1 and a2), or leave the four numbers at 0 to measure them.')
    else:
        a1, a2 = lattice_vectors(points, spacing_px)
    ctx.log(f'Lattice vectors: a1 = ({a1[0]:.2f}, {a1[1]:.2f}) px, a2 = ({a2[0]:.2f}, {a2[1]:.2f}) px')
    ctx.progress(70, 'Indexing the lattice')
    kept, i, j = index_lattice(points, a1, a2, NEIGHBOUR_TOLERANCE_PX * scale)
    ctx.log(f'Indexed {len(kept)} of {len(found)} molecules')
    if len(kept) < 6:
        raise ValueError(f'Only {len(kept)} molecules could be placed on one lattice. Check the lattice vectors '
                         'and the molecular spacing (Advanced settings).')
    x, y, theta, eccentricity = found[kept].T
    stats = sublattice_statistics(theta, eccentricity, i, j)
    parity = stats['parity']
    is_red = parity == stats['red']
    strength, top = tilt_strength(theta, eccentricity, is_red)

    # ---- numbers
    names = {stats['red']: 'red', 1 - stats['red']: 'blue'}
    rows = []
    for n in range(len(x)):
        rows.append([n + 1, x[n] * pixel_nm[0], (ny - 1 - y[n]) * pixel_nm[1], x[n], y[n], float(np.degrees(theta[n])),
                     eccentricity[n], int(i[n]), int(j[n]), names[int(parity[n])], strength[n]])
    ctx.save_table('molecules', ['molecule', f'x_{unit}', f'y_{unit}', 'column_px', 'row_px', 'axis_deg', 'eccentricity',
                                 'i', 'j', 'sublattice', 'tilt_strength'], rows)
    summary = []
    for group in stats['groups']:
        summary.append([names[group['parity']], group['count'], group['mean_axis_deg'], group['mean_eccentricity']])
        ctx.log(f"sublattice {names[group['parity']]}: N = {group['count']}, mean axis {group['mean_axis_deg']:6.1f} deg, "
                f"<ecc> = {group['mean_eccentricity']:.3f}")
    ctx.log(f"p(sin2θ) = {stats['p_sin2theta']:.2g}   p(cos2θ) = {stats['p_cos2theta']:.2g}")
    below = float(np.mean(strength <= 0))
    ctx.log(f'tilt strength: scale up to {top:.3g} (95th percentile); {below * 100:.0f} % of the molecules are '
            'tilted against their sublattice')
    columns = ['sublattice', 'molecules', 'mean_axis_deg', 'mean_eccentricity']
    ctx.save_table('sublattices', columns + ['p_sin2theta', 'p_cos2theta', 'tilt_scale_max', 'fraction_tilted_against',
                                             'spacing_px', f'spacing_{unit}', 'a1_x_px', 'a1_y_px', 'a2_x_px', 'a2_y_px'],
                   [row + [stats['p_sin2theta'], stats['p_cos2theta'], top, below, spacing_px,
                           spacing_px * float(np.mean(pixel_nm)), a1[0], a1[1], a2[0], a2[1]] for row in summary])
    ctx.result_table(columns, [[r[0], r[1], f'{r[2]:.1f}', f'{r[3]:.3f}'] for r in summary],
                     title=f"Sublattices (p sin2θ = {stats['p_sin2theta']:.2g}, p cos2θ = {stats['p_cos2theta']:.2g})")
    if bool(params.get('save_periods', False)):
        ctx.save_table('periods', ['period_px', f'period_{unit}', 'angle_deg', 'strength'], [list(p) for p in peaks])

    # ---- on the scan in the viewer
    half = LINE_HALF_LENGTH_PX * scale
    ctx.overlay([{'type': 'line', 'color': RED if red else BLUE, 'width': 2, 'width_mode': 'scan',
                  'points_px': [[float(px - half * np.cos(t)), float(py + half * np.sin(t))],
                                [float(px + half * np.cos(t)), float(py - half * np.sin(t))]]}
                 for px, py, t, red in zip(x, y, theta, is_red)])

    # ---- figures
    box = _bounding_box(mask, int(np.ceil(0.6 * spacing_px)))
    ctx.progress(80, 'Drawing the axes on the scan')
    _orientation_figure(ctx, data, mask, box, x, y, theta, is_red, scale, pixel_nm)
    ctx.progress(90, 'Drawing the tilt map')
    _tilt_figure(ctx, box, x, y, strength, top, is_red, scale, pixel_nm, calibrated)
    ctx.progress(100, 'Done')
