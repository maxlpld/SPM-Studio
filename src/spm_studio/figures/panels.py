"""A plot (or a colour bar) of a figure document as a live panel.

``render(doc, item)`` builds the Matplotlib axes described by the object, draws them once with the application's
painter and returns a :class:`Panel`: the recorded picture (replayed on the screen and in every exported file),
the box of everything drawn, and the *parts* — where each curve, legend entry, title, axis and note is — so that a
click on the canvas knows what it touched.

Coordinates of a panel are points, the origin at the top left of the axes box, y pointing down.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field

import numpy as np

from . import model

GEOMETRY_KEYS = ('x', 'y', 'rot', 'parent', 'group', 'locked', 'hidden', 'name')
LINESTYLES = {'-': '-', '--': '--', '-.': '-.', ':': ':', 'none': 'None'}
BASE_RC = {'axes.unicode_minus': True, 'axes.formatter.useoffset': False, 'axes.formatter.limits': (-3, 4),
           'axes.formatter.use_mathtext': True, 'mathtext.fontset': 'dejavusans', 'mathtext.default': 'it',
           'path.simplify': True, 'path.simplify_threshold': 0.11, 'text.usetex': False, 'axes.autolimit_mode': 'data',
           'axes.xmargin': 0.05, 'axes.ymargin': 0.05, 'legend.fancybox': False, 'legend.shadow': False,
           'legend.borderaxespad': 0.4, 'legend.borderpad': 0.4, 'legend.columnspacing': 2.0,
           'legend.handletextpad': 0.8, 'legend.handleheight': 0.7, 'legend.markerscale': 1.0,
           'legend.numpoints': 1, 'legend.scatterpoints': 1, 'hatch.linewidth': 1.0, 'lines.solid_capstyle': 'projecting',
           'lines.dash_capstyle': 'butt', 'lines.solid_joinstyle': 'round', 'lines.dash_joinstyle': 'round',
           'errorbar.capsize': 0.0, 'scatter.edgecolors': 'face', 'image.resample': True,
           'axes.titley': None, 'axes.axisbelow': 'line', 'xtick.alignment': 'center', 'ytick.alignment': 'center_baseline',
           'xtick.major.pad': 3.5, 'ytick.major.pad': 3.5, 'xtick.minor.pad': 3.4, 'ytick.minor.pad': 3.4,
           'axes.labelpad': 4.0, 'font.size': 10.0}


@dataclass
class Part:
    """Something of a panel that can be clicked: ``kind`` is ``series``, ``legend``, ``entry``, ``title``,
    ``xlabel``, ``ylabel``, ``y2label``, ``xaxis``, ``yaxis``, ``y2axis``, ``text``, ``label`` or ``plot``."""
    kind: str
    ref: str = ''                    # series / legend / text id
    index: int = -1                  # the entry of a legend
    box: tuple = (0.0, 0.0, 0.0, 0.0)  # x, y, w, h (points)
    line: object = None              # n×2 array of a curve (points), NaN between pieces
    points: object = None            # n×2 array of markers
    radius: float = 3.0
    polygon: object = None           # n×2 closed outline (filled shapes)


@dataclass
class Panel:
    picture: object = None
    box: tuple = (0.0, 0.0, 1.0, 1.0)       # everything drawn (points, relative to the axes box)
    size: tuple = (1.0, 1.0)
    parts: list = field(default_factory=list)
    limits: dict = field(default_factory=dict)   # the limits Matplotlib ended with: {'x': (lo, hi), 'y': ..., 'y2': ...}
    to_data: object = None                   # (px, py) points -> (x, y) data of the main axes
    error: str = ''

    def hit(self, x: float, y: float, tolerance=4.0):
        """The part under a point (panel coordinates), the most specific first; ``None`` outside everything."""
        best = None
        for part in reversed(self.parts):
            if part.kind in ('entry', 'text', 'title', 'xlabel', 'ylabel', 'y2label', 'label') and _inside(part.box, x, y, 1.5):
                return part
        for part in reversed(self.parts):
            if part.kind == 'legend' and _inside(part.box, x, y, 0.0):
                return part
        distance = tolerance
        for part in reversed(self.parts):
            if part.kind != 'series':
                continue
            d = _distance(part, x, y)
            if d is not None and d < distance:
                best, distance = part, d
        if best is not None:
            return best
        for part in reversed(self.parts):
            if part.kind == 'series' and part.polygon is not None and _in_polygon(part.polygon, x, y):
                return part
        for part in self.parts:
            if part.kind in ('xaxis', 'yaxis', 'y2axis') and _inside(part.box, x, y, 0.0):
                return part
        for part in self.parts:
            if part.kind == 'plot' and _inside(part.box, x, y, 0.0):
                return part
        return None

    def find(self, kind: str, ref: str = '', index: int = -1):
        for part in self.parts:
            if part.kind == kind and part.ref == ref and (index < 0 or part.index == index):
                return part
        return None


def _inside(box, x, y, pad):
    return box[0] - pad <= x <= box[0] + box[2] + pad and box[1] - pad <= y <= box[1] + box[3] + pad


def _distance(part: Part, x: float, y: float):
    best = None
    if part.points is not None and len(part.points):
        d = np.hypot(part.points[:, 0] - x, part.points[:, 1] - y)
        d = d[np.isfinite(d)]
        if len(d):
            best = max(0.0, float(d.min()) - part.radius)
    if part.line is not None and len(part.line) > 1:
        a, b = part.line[:-1], part.line[1:]
        ok = np.isfinite(a).all(axis=1) & np.isfinite(b).all(axis=1)
        if ok.any():
            a, b = a[ok], b[ok]
            ab = b - a
            length = np.maximum(1e-12, (ab ** 2).sum(axis=1))
            t = np.clip(((x - a[:, 0]) * ab[:, 0] + (y - a[:, 1]) * ab[:, 1]) / length, 0.0, 1.0)
            d = float(np.hypot(a[:, 0] + t * ab[:, 0] - x, a[:, 1] + t * ab[:, 1] - y).min())
            best = d if best is None else min(best, d)
    return best


def _in_polygon(polygon, x, y) -> bool:
    from matplotlib.path import Path
    finite = np.isfinite(polygon).all(axis=1)
    start = 0
    for stop in list(np.flatnonzero(~finite)) + [len(polygon)]:
        piece = polygon[start:stop]
        start = stop + 1
        if len(piece) >= 3 and Path(piece).contains_point((x, y)):
            return True
    return False


# ---------------------------------------------------------------------------------------------- cache
def signature(doc: dict, item: dict) -> str:
    """Changes exactly when the drawing of the panel changes (not when it is only moved)."""
    core = {k: v for k, v in item.items() if k not in GEOMETRY_KEYS}
    extra = None
    if item['type'] == 'colorbar' and item.get('parent') and item.get('series'):
        parent = model.find(doc, item['parent'])
        series = model.find_series(parent, item['series']) if parent else None
        if series is not None:
            extra = {k: series.get(k) for k in ('lut', 'cmap', 'vmin', 'vmax', 'norm')}
    text = json.dumps([core, extra], sort_keys=True, default=str)
    return hashlib.sha1(text.encode('utf-8')).hexdigest()


class PanelCache:
    """One rendered panel per object, rendered again only when its drawing changed."""

    def __init__(self):
        self._panels = {}

    def get(self, doc: dict, item: dict, **options) -> Panel:
        key = (signature(doc, item), tuple(sorted(options.items())))
        found = self._panels.get(item['id'])
        if found is None or found[0] != key:
            found = (key, render(doc, item, **options))
            self._panels[item['id']] = found
        return found[1]

    def forget(self, item_id=None):
        if item_id is None:
            self._panels.clear()
        else:
            self._panels.pop(item_id, None)


# ---------------------------------------------------------------------------------------------- rendering
def render(doc: dict, item: dict, *, text_as_text=True) -> Panel:
    """Draw one plot or colour bar. A drawing error never escapes: the panel then says what went wrong."""
    import matplotlib
    from . import mplqt
    width = max(2.0, item['w'] * model.PT_PER_MM)
    height = max(2.0, item['h'] * model.PT_PER_MM)
    family = item.get('family') or 'DejaVu Sans'
    try:
        with matplotlib.rc_context({**BASE_RC, 'font.family': [family, 'DejaVu Sans']}):
            if item['type'] == 'colorbar':
                fig, built = build_colorbar(doc, item, width, height)
            else:
                fig, built = build_plot(doc, item, width, height)
            pic, renderer = mplqt.picture(fig, text_as_text=text_as_text)
            panel = Panel(picture=pic, size=(width, height))
            b = renderer.bounds or [0.0, 0.0, width, height]
            x0, y0, x1, y1 = min(b[0], 0.0), min(b[1], 0.0), max(b[2], width), max(b[3], height)
            panel.box = (x0 - 1.0, y0 - 1.0, x1 - x0 + 2.0, y1 - y0 + 2.0)
            panel.parts = _parts(item, built, renderer.groups, width, height)
            ax = built['ax']
            panel.limits = {'x': tuple(ax.get_xlim()), 'y': tuple(ax.get_ylim())}
            if built.get('ax2') is not None:
                panel.limits['y2'] = tuple(built['ax2'].get_ylim())
            inverse = ax.transData.inverted()
            panel.to_data = lambda px, py, _inv=inverse, _h=height: tuple(
                float(v) for v in _inv.transform((px, _h - py)))
            return panel
    except Exception as exc:                                      # a broken object must not break the page
        return _error_panel(width, height, f'{type(exc).__name__}: {exc}')


def _error_panel(width, height, message) -> Panel:
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QPainter, QPen, QPicture
    pic = QPicture()
    p = QPainter(pic)
    p.setPen(QPen(QColor('#c8102e'), 0.8, Qt.PenStyle.DashLine))
    p.drawRect(QRectF(0, 0, width, height))
    font = p.font()
    font.setPixelSize(8)
    p.setFont(font)
    p.drawText(QRectF(4, 4, width - 8, height - 8), int(Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap),
               'This plot cannot be drawn:\n' + message)
    p.end()
    return Panel(picture=pic, box=(0.0, 0.0, width, height), size=(width, height),
                 parts=[Part('plot', box=(0.0, 0.0, width, height))], error=message)


def _text_props(spec: dict, family: str) -> dict:
    return {'fontsize': float(spec.get('size', 10.0)), 'color': _mpl_color(spec.get('color', '#000000')),
            'fontweight': 'bold' if spec.get('bold') else 'normal',
            'fontstyle': 'italic' if spec.get('italic') else 'normal',
            'fontfamily': [spec.get('family') or family, 'DejaVu Sans']}


def _mpl_color(value, default='#000000'):
    text = str(value or '').strip().lower()
    if text in ('', 'none', 'transparent'):
        return 'none'
    return text if text.startswith('#') and len(text) in (7, 9) else default


def _dash(style, dashes):
    if style == 'custom' and dashes:
        return (0, tuple(float(d) for d in dashes))
    return LINESTYLES.get(style, '-')


def _cmap(doc, lut_ref, name='gray'):
    from matplotlib.colors import ListedColormap
    table = model.get_array(doc, lut_ref)
    if table is None:
        import matplotlib
        try:
            return matplotlib.colormaps[name]
        except Exception:
            return matplotlib.colormaps['gray']
    table = np.asarray(table, float)[:, :3] / 255.0
    return ListedColormap(table, name=str(name or 'custom'))


def _norm(kind, lo, hi):
    from matplotlib.colors import LogNorm, Normalize
    if kind == 'log' and lo is not None and hi is not None and lo > 0 and hi > lo:
        return LogNorm(lo, hi)
    return Normalize(lo, hi)


def _transform(ax, coords):
    if coords == 'axes':
        return ax.transAxes
    if coords == 'xdata':
        return ax.get_xaxis_transform()
    if coords == 'ydata':
        return ax.get_yaxis_transform()
    return ax.transData


def build_plot(doc: dict, item: dict, width: float, height: float):
    """The Matplotlib figure of one plot: its axes fill the figure exactly (labels are drawn around it)."""
    from matplotlib.figure import Figure
    family = item.get('family') or 'DejaVu Sans'
    fig = Figure(figsize=(width / 72.0, height / 72.0), dpi=72.0)
    fig.patch.set_visible(False)
    ax = fig.add_axes([0.0, 0.0, 1.0, 1.0])
    ax2 = None
    background = _mpl_color(item.get('background', '#ffffff'))
    ax.set_facecolor(background)
    ax.patch.set_visible(background != 'none')
    if item.get('y2axis'):
        ax2 = ax.twinx()
        ax2.set_position([0.0, 0.0, 1.0, 1.0])
        ax2.patch.set_visible(False)
    frame = item['frame']
    for axes in (ax, ax2):
        if axes is None:
            continue
        for side in ('left', 'right', 'top', 'bottom'):
            spine = axes.spines[side]
            spine.set_visible(bool(frame.get(side, True)) and axes is ax)
            spine.set_linewidth(float(frame.get('width', 0.9)))
            spine.set_edgecolor(_mpl_color(frame.get('color', '#000000')))
    artists = {}
    for series in item['series']:
        host = ax2 if (series.get('axis') == 'y2' and ax2 is not None) else ax
        try:
            made = _series(doc, host, series)
        except Exception:
            made = None
        if made is not None:
            artists[series['id']] = made
    _axis(ax, 'x', item['xaxis'], family)
    _axis(ax, 'y', item['yaxis'], family)
    ax.xaxis.set_gid('xaxis')
    ax.yaxis.set_gid('yaxis')
    ax.xaxis.label.set_gid('xlabel')
    ax.yaxis.label.set_gid('ylabel')
    if ax2 is not None:
        _axis(ax2, 'y', item['y2axis'], family, right=True)
        ax2.xaxis.set_visible(False)
        ax.tick_params(axis='y', which='both', right=False)
        ax2.yaxis.set_gid('y2axis')
        ax2.yaxis.label.set_gid('y2label')
    aspect = item.get('aspect', 'auto')
    if aspect not in (None, 'auto'):
        try:
            ax.set_aspect(float(aspect), adjustable='box', anchor='C')
        except (TypeError, ValueError):
            pass
    grid = item['grid']
    if grid.get('on'):
        ax.grid(True, which='major', color=_mpl_color(grid.get('color', '#b0b0b0')),
                linewidth=float(grid.get('width', 0.8)), linestyle=LINESTYLES.get(grid.get('style', '-'), '-'),
                alpha=float(grid.get('alpha', 1.0)))
        ax.set_axisbelow(True)
    else:
        ax.grid(False)
    title = item['title']
    title_artist = None
    if str(title.get('text', '')).strip():
        title_artist = ax.set_title(title['text'], loc=title.get('loc', 'left'), pad=float(title.get('pad', 5.0)),
                                    **_text_props(title, family))
        title_artist.set_gid('title')
        if title.get('x') is not None:
            title_artist.set_x(float(title['x']))
    top = ax2 if ax2 is not None else ax
    texts = {}
    for spec in item['texts']:
        if not spec.get('visible', True) or not str(spec.get('text', '')).strip():
            continue
        try:
            texts[spec['id']] = _plot_text(ax, spec, family)
            texts[spec['id']].set_gid('text:' + spec['id'])
        except Exception:
            continue
    legends = {}
    for spec in item['legends']:
        if not spec.get('visible', True):
            continue
        try:
            made = _legend(top, item, spec, artists, family)
        except Exception:
            made = None
        if made is not None:
            legends[spec['id']] = made
    return fig, {'ax': ax, 'ax2': ax2, 'artists': artists, 'legends': legends, 'texts': texts,
                 'title': title_artist}


def _axis(ax, which, spec, family, right=False):
    from matplotlib import ticker
    axis = ax.xaxis if which == 'x' else ax.yaxis
    scale = spec.get('scale', 'linear')
    try:
        (ax.set_xscale if which == 'x' else ax.set_yscale)(scale)
    except Exception:
        scale = 'linear'
    lo, hi = spec.get('min'), spec.get('max')
    if lo is None or hi is None:
        ax.relim()
        ax.autoscale(enable=True, axis=which)
        ax.autoscale_view(scalex=which == 'x', scaley=which == 'y')
        cur = ax.get_xlim() if which == 'x' else ax.get_ylim()
        lo = min(cur) if lo is None else lo
        hi = max(cur) if hi is None else hi
    if scale == 'log' and lo <= 0:
        lo = min(hi * 1e-3, 1e-12) if hi > 0 else 1e-12
    if hi == lo:
        hi = lo + 1.0
    limits = (hi, lo) if spec.get('invert') else (lo, hi)
    (ax.set_xlim if which == 'x' else ax.set_ylim)(*limits, auto=False)
    axis.set_visible(bool(spec.get('visible', True)))
    label = spec['label']
    side = spec.get('side') or ('right' if right else '')
    setter = ax.set_xlabel if which == 'x' else ax.set_ylabel
    setter(label.get('text', ''), labelpad=float(label.get('pad', 4.0)), **_text_props(label, family))
    opposite = side in ('top', 'right')
    if which == 'y' and spec.get('offset_side') == 'right':
        axis.set_offset_position('right')
    axis.set_label_position(('top' if opposite else 'bottom') if which == 'x' else ('right' if opposite else 'left'))
    t = spec['ticks']
    direction = t.get('direction', 'in')
    show = bool(t.get('show', True)) and direction != 'none'
    mirror = bool(t.get('mirror', True)) and not right
    labels = bool(t.get('labels', True))
    near = show and not right
    common = {'direction': direction if direction in ('in', 'out', 'inout') else 'out',
              'width': float(t.get('width', 0.8)), 'color': _mpl_color(t.get('color', '#000000'))}
    sides = ({'bottom': (near or (show and opposite and not mirror)) if not opposite else (show and mirror),
              'top': (show and mirror) if not opposite else show,
              'labelbottom': labels and not opposite, 'labeltop': labels and opposite} if which == 'x' else
             {'left': (show and not right and (not opposite or mirror)) if not right else False,
              'right': (show and (mirror or opposite)) if not right else show,
              'labelleft': labels and not opposite and not right, 'labelright': labels and (opposite or right)})
    ax.tick_params(axis=which, which='major', length=float(t.get('length', 4.0)) if show else 0.0,
                   pad=float(t.get('pad', 3.5)),
                   labelsize=float(t.get('size', 9.0)), labelcolor=_mpl_color(t.get('color', '#000000')),
                   labelrotation=float(t.get('rotation', 0.0)),
                   **common, **sides)
    minor = bool(t.get('minor', True)) and show and scale in ('linear', 'log') and bool(spec.get('visible', True))
    axis.set_minor_locator(ticker.NullLocator())        # small ticks are drawn as one artist, see _minor_marks
    _tick_room(axis, which, t)
    values, texts = t.get('values'), t.get('texts')
    fixed_text = False
    if values is not None:                             # an empty list: no ticks at all
        axis.set_major_locator(ticker.FixedLocator([float(v) for v in values]))
        minor = minor and len(values) > 1
        if texts and len(texts) == len(values):
            axis.set_major_formatter(ticker.FixedFormatter([str(v) for v in texts]))
            fixed_text = True
    elif float(t.get('step') or 0.0) > 0 and scale == 'linear':
        span = abs(hi - lo) / float(t['step'])
        if span <= 200:
            axis.set_major_locator(ticker.MultipleLocator(float(t['step'])))
    elif int(t.get('count') or 0) > 0 and scale == 'linear':
        axis.set_major_locator(ticker.MaxNLocator(nbins=int(t['count'])))
    elif scale == 'linear':
        axis.set_major_locator(ticker.AutoLocator())
    fmt = str(t.get('format') or '').strip()
    done = fixed_text
    if fmt and not done:
        try:
            if '{' in fmt:
                fmt.format(x=1.0)
                axis.set_major_formatter(ticker.StrMethodFormatter(fmt))
            else:
                fmt % 1.0
                axis.set_major_formatter(ticker.FormatStrFormatter(fmt))
            done = True
        except Exception:
            pass
    if scale == 'linear' and not done:
        axis.set_major_formatter(_scalar_formatter(bool(t.get('sci_math', True))))
    written = t.get('minor_labels') if scale == 'log' and labels and show else None
    if written:
        try:
            axis.set_minor_locator(ticker.FixedLocator([float(v) for v, _ in written]))
            axis.set_minor_formatter(ticker.FixedFormatter([str(text) for _, text in written]))
            ax.tick_params(axis=which, which='minor', length=float(t.get('minor_length') or 2.2), width=0.0,
                           direction=common['direction'], pad=float(t.get('minor_pad', 3.4)),
                           labelsize=float(t.get('size', 9.0)), labelcolor=_mpl_color(t.get('color', '#000000')),
                           **{k: v for k, v in sides.items() if k.startswith('label')})
        except Exception:
            pass
    if minor:
        try:
            small = dict(common)
            if t.get('minor_width'):
                small['width'] = float(t['minor_width']) / 0.75
            _minor_marks(ax, axis, which, scale, (lo, hi), small,
                         float(t.get('minor_length') or float(t.get('length', 4.0)) * 0.55), sides)
        except Exception:
            pass


def _tick_room(axis, which, t):
    """Automatic ticks count the room of a number from its size; a captured figure may have counted with another
    size (see ``capture._tick_room``). Same count here, so the same ticks."""
    room = float(t.get('room', 1.0) or 1.0)
    if abs(room - 1.0) <= 0.01:
        return
    size = float(t.get('size', 9.0)) * room * (3.0 if which == 'x' else 2.0)

    def tick_space():
        ax = axis.axes
        box = ax.get_window_extent()
        length = (box.width if which == 'x' else box.height) * 72.0 / ax.figure.dpi
        return int(np.floor(length / size)) if size > 0 else 2 ** 31 - 1
    axis.get_tick_space = tick_space


def _minor_marks(ax, axis, which, scale, limits, common, length, sides):
    """The small ticks of an axis as one artist per side (a Matplotlib tick object each would cost a
    millisecond, fifty times per axis)."""
    from matplotlib import ticker
    from matplotlib.lines import Line2D
    locator = ticker.AutoMinorLocator() if scale == 'linear' else ticker.LogLocator(subs=np.arange(2.0, 10.0))
    locator.set_axis(axis)
    values = np.asarray(locator(), float)
    lo, hi = min(limits), max(limits)
    values = values[(values >= lo) & (values <= hi)]
    majors = np.asarray(axis.get_majorticklocs(), float)
    if len(majors) and len(values):
        tol = abs(hi - lo) * 1e-9 if scale == 'linear' else 0.0
        keep = [not (np.abs(majors - v) <= max(tol, abs(v) * 1e-9)).any() for v in values]
        values = values[np.asarray(keep, bool)]
    if not len(values) or len(values) > 400:
        return
    direction = common['direction']
    # Matplotlib's tick markers: 0 left, 1 right, 2 up, 3 down
    if which == 'x':
        places = (('bottom', 0.0, {'in': 2, 'out': 3, 'inout': '|'}), ('top', 1.0, {'in': 3, 'out': 2, 'inout': '|'}))
        transform = ax.get_xaxis_transform()
    else:
        places = (('left', 0.0, {'in': 1, 'out': 0, 'inout': '_'}), ('right', 1.0, {'in': 0, 'out': 1, 'inout': '_'}))
        transform = ax.get_yaxis_transform()
    for side, at, markers in places:
        if not sides.get(side):
            continue
        fixed = np.full(len(values), at)
        xs, ys = (values, fixed) if which == 'x' else (fixed, values)
        mark = Line2D(xs, ys, linestyle='None', marker=markers[direction],
                      markersize=length * (2.0 if direction == 'inout' else 1.0), markeredgewidth=common['width'] * 0.75,
                      markeredgecolor=common['color'], color=common['color'], transform=transform, clip_on=False,
                      zorder=2.01)
        ax.add_artist(mark)


def _scalar_formatter(math=True):
    """Numbers as plain text (fast to draw, and real text in the files); only a common power of ten, when there
    is one, is typeset (×10⁻³)."""
    from matplotlib import ticker

    class Plain(ticker.ScalarFormatter):
        def __call__(self, x, pos=None):
            text = super().__call__(x, pos)
            head = '$\\mathdefault{'
            if text.startswith(head) and text.endswith('}$'):
                text = text[len(head):-2].replace('\\ ', ' ')
            return text
    formatter = Plain(useMathText=bool(math), useOffset=False)
    formatter.set_powerlimits((-3, 4))
    return formatter


def _marker(series):
    marker = series.get('marker', 'none')
    return None if marker in (None, '', 'none') else marker


def _line_kwargs(series) -> dict:
    color = _mpl_color(series.get('color', '#1f4e79'))
    return {'color': color, 'linewidth': float(series.get('width', 1.5)),
            'linestyle': _dash(series.get('style', '-'), series.get('dashes')),
            'drawstyle': series.get('draw', 'default') if series.get('draw') in ('steps-pre', 'steps-mid',
                                                                                 'steps-post') else 'default',
            'marker': _marker(series), 'markersize': float(series.get('msize', 4.0)),
            'markerfacecolor': _mpl_color(series.get('mface')) if series.get('mface') else color,
            'markeredgecolor': _mpl_color(series.get('medge')) if series.get('medge') else color,
            'markeredgewidth': float(series.get('mewidth', 1.0)), 'alpha': float(series.get('alpha', 1.0)),
            'solid_capstyle': series.get('cap') if series.get('cap') in ('butt', 'round', 'projecting') else 'projecting'}


def _series(doc, ax, s):
    """Add one series to the axes; returns its artist (what a legend shows for it)."""
    kind = s.get('kind', 'line')
    common = {'zorder': float(s.get('z', 2.0)), 'label': s.get('label') or '_nolegend_'}
    visible = bool(s.get('visible', True))
    get = lambda key: model.get_array(doc, s.get(key))
    artist = None
    if kind == 'line':
        x, y = get('x'), get('y')
        artist, = ax.plot(np.asarray(x, float), np.asarray(y, float), transform=_transform(ax, s.get('coords')),
                          scalex=s.get('coords') in ('data', 'xdata'), scaley=s.get('coords') in ('data', 'ydata'),
                          **_line_kwargs(s), **common)
    elif kind == 'errorbar':
        x, y = np.asarray(get('x'), float), np.asarray(get('y'), float)
        yerr = [np.asarray(get('ylo'), float), np.asarray(get('yhi'), float)] if s.get('ylo') is not None else None
        xerr = [np.asarray(get('xlo'), float), np.asarray(get('xhi'), float)] if s.get('xlo') is not None else None
        kw = _line_kwargs(s)
        artist = ax.errorbar(x, y, yerr=yerr, xerr=xerr, ecolor=_mpl_color(s.get('ecolor')) if s.get('ecolor') else kw['color'],
                             elinewidth=float(s.get('ewidth', 1.0)), capsize=float(s.get('capsize', 2.0)),
                             capthick=float(s.get('ewidth', 1.0)), **kw, **common)
        for child in artist.get_children():
            child.set_visible(visible)
        return artist
    elif kind == 'scatter':
        x, y = np.asarray(get('x'), float), np.asarray(get('y'), float)
        size = s.get('size', 20.0)
        size = np.asarray(model.get_array(doc, size), float) if isinstance(size, dict) else float(size)
        kw = {'s': size, 'marker': _marker(s) or 'o', 'linewidths': float(s.get('ewidth', 1.0)),
              'alpha': float(s.get('alpha', 1.0))}
        edge = s.get('edge', 'none')
        if s.get('values') is not None:
            artist = ax.scatter(x, y, c=np.asarray(get('values'), float), cmap=_cmap(doc, s.get('cmap')),
                                vmin=s.get('vmin'), vmax=s.get('vmax'),
                                edgecolors=_mpl_color(edge) if edge not in ('', 'none', 'face') else 'face', **kw, **common)
        else:
            color = s.get('color', '#1f4e79')
            colors = np.asarray(model.get_array(doc, color), float) if isinstance(color, dict) else _mpl_color(color)
            artist = ax.scatter(x, y, c=colors if isinstance(color, dict) else None,
                                color=None if isinstance(color, dict) else colors,
                                edgecolors=_mpl_color(edge) if edge not in ('', 'none', 'face') else 'face', **kw, **common)
    elif kind == 'bar':
        x, size = np.asarray(get('x'), float), np.asarray(get('height'), float)
        thick = s.get('width', 0.8)
        thick = np.asarray(model.get_array(doc, thick), float) if isinstance(thick, dict) else float(thick)
        bottom = s.get('bottom', 0.0)
        bottom = np.asarray(model.get_array(doc, bottom), float) if isinstance(bottom, dict) else float(bottom or 0.0)
        colors = [_mpl_color(c) for c in s['colors']] if s.get('colors') else _mpl_color(s.get('color'))
        kw = {'color': colors, 'edgecolor': _mpl_color(s.get('edge', 'none')), 'linewidth': float(s.get('ewidth', 1.0)),
              'alpha': float(s.get('alpha', 1.0))}
        if s.get('orient') == 'h':
            artist = ax.barh(x, size, height=thick, left=bottom, **kw, **common)
        else:
            artist = ax.bar(x, size, width=thick, bottom=bottom, **kw, **common)
        for child in artist.patches:
            child.set_visible(visible)
        return artist
    elif kind == 'fill':
        from matplotlib.collections import PolyCollection
        xy = np.column_stack([np.asarray(get('x'), float), np.asarray(get('y'), float)])
        finite = np.isfinite(xy).all(axis=1)
        polys, start = [], 0
        for stop in list(np.flatnonzero(~finite)) + [len(xy)]:
            if stop - start >= 2:
                polys.append(xy[start:stop])
            start = stop + 1
        artist = PolyCollection(polys, facecolors=_mpl_color(s.get('color', 'none')),
                                edgecolors=_mpl_color(s.get('edge', 'none')), linewidths=float(s.get('ewidth', 1.0)),
                                linestyles=LINESTYLES.get(s.get('style', '-'), '-'), alpha=float(s.get('alpha', 1.0)),
                                transform=_transform(ax, s.get('coords')), **common)
        ax.add_collection(artist, autolim=s.get('coords') == 'data')
    elif kind == 'stairs':
        artist = ax.stairs(np.asarray(get('values'), float), np.asarray(get('edges'), float),
                           baseline=s.get('baseline'), fill=bool(s.get('fill')),
                           orientation='vertical' if s.get('orient', 'v') == 'v' else 'horizontal',
                           facecolor=_mpl_color(s.get('color', 'none')) if s.get('fill') else 'none',
                           edgecolor=_mpl_color(s.get('edge', '#1f4e79')), linewidth=float(s.get('ewidth', 1.5)),
                           linestyle=LINESTYLES.get(s.get('style', '-'), '-'), alpha=float(s.get('alpha', 1.0)), **common)
    elif kind == 'image':
        data = get('data')
        interp = s.get('interp', 'nearest')
        kw = {'extent': s.get('extent'), 'origin': s.get('origin', 'upper'), 'aspect': 'auto',
              'interpolation': 'none' if interp in ('nearest', 'none') else interp,
              'alpha': float(s.get('alpha', 1.0)), 'zorder': common['zorder']}
        if data.ndim == 3:
            artist = ax.imshow(data, **kw)
        else:
            artist = ax.imshow(np.ma.masked_invalid(np.asarray(data, float)), cmap=_cmap(doc, s.get('lut'), s.get('cmap')),
                               norm=_norm(s.get('norm'), s.get('vmin'), s.get('vmax')), **kw)
        ax.set_aspect('auto')
    if artist is not None:
        artist.set_visible(visible)
    return artist


def _plot_text(ax, spec, family):
    props = _text_props(spec, family)
    kw = {'ha': spec.get('ha', 'left'), 'va': spec.get('va', 'baseline'), 'rotation': float(spec.get('rot', 0.0)),
          'zorder': float(spec.get('z', 3.0)), 'alpha': float(spec.get('alpha', 1.0)), **props}
    fill, edge = _mpl_color(spec.get('fill', 'none')), _mpl_color(spec.get('edge', 'none'))
    if fill != 'none' or edge != 'none':
        size = max(1.0, float(spec.get('size', 9.0)))
        kw['bbox'] = {'facecolor': fill, 'edgecolor': edge, 'linewidth': float(spec.get('edge_width', 0.8)),
                      'boxstyle': f"square,pad={float(spec.get('pad', 2.0)) / size:.3f}"}
    transform = _transform(ax, spec.get('coords', 'data'))
    arrow = spec.get('arrow')
    if arrow:
        return ax.annotate(spec['text'], xy=(arrow['x'], arrow['y']), xycoords='data', xytext=(spec['x'], spec['y']),
                           textcoords=transform,
                           arrowprops={'arrowstyle': arrow.get('style', '-|>'), 'color': _mpl_color(arrow.get('color')),
                                       'linewidth': float(arrow.get('width', 0.8)), 'shrinkA': 0.0, 'shrinkB': 0.0},
                           annotation_clip=False, **kw)
    return ax.text(spec['x'], spec['y'], spec['text'], transform=transform, clip_on=False, **kw)


def _proxy(handle: dict):
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch
    kind = handle.get('kind', 'line')
    if kind == 'patch':
        return Patch(facecolor=_mpl_color(handle.get('face', handle.get('color'))),
                     edgecolor=_mpl_color(handle.get('edge', 'none')))
    if kind == 'marker':
        return Line2D([], [], linestyle='None', marker=handle.get('marker') or 'o',
                      color=_mpl_color(handle.get('color')), markersize=float(handle.get('msize', 4.0)))
    marker = handle.get('marker', 'none')
    return Line2D([], [], color=_mpl_color(handle.get('color')), linewidth=float(handle.get('width', 1.5)),
                  linestyle=LINESTYLES.get(handle.get('style', '-'), '-'),
                  marker=None if marker in ('none', '', None) else marker, markersize=float(handle.get('msize', 4.0)))


def legend_rows(item: dict, spec: dict) -> list:
    """The rows a legend really shows: ``(entry index, label, series or None, section?)`` — hidden curves and
    curves kept out of the legend are skipped."""
    rows = []
    for index, entry in enumerate(spec.get('entries', [])):
        if entry.get('hidden'):
            continue
        if 'section' in entry:
            rows.append((index, str(entry['section']), None, True))
        elif 'series' in entry:
            series = model.find_series(item, entry['series'])
            if series is None or not series.get('visible', True) or not series.get('legend', True):
                continue
            label = str(series.get('label') or '').strip()
            if label:
                rows.append((index, label, series, False))
        elif entry.get('label'):
            rows.append((index, str(entry['label']), None, False))
    return rows


def _legend(ax, item, spec, artists, family):
    from matplotlib.legend import Legend
    from matplotlib.lines import Line2D
    rows = legend_rows(item, spec)
    if not rows:
        return None
    handles, labels = [], []
    for index, label, series, section in rows:
        if section:
            handles.append(Line2D([], [], linestyle='None', marker=None))
        elif series is not None:
            handle = artists.get(series['id'])
            if handle is None or series.get('kind') == 'image':
                continue
            handles.append(handle)
        else:
            handles.append(_proxy(spec['entries'][index].get('handle') or {}))
        labels.append(label)
    rows = [r for r in rows if r[3] or r[2] is None or (artists.get(r[2]['id']) is not None and r[2].get('kind') != 'image')]
    if not handles:
        return None
    loc = spec.get('loc', 'best')
    kw = {'ncols': max(1, int(spec.get('ncols', 1))), 'fontsize': float(spec.get('size', 8.0)),
          'handlelength': float(spec.get('handle_length', 2.0)), 'labelspacing': float(spec.get('spacing', 0.5)),
          'prop': {'family': [spec.get('family') or family, 'DejaVu Sans'], 'size': float(spec.get('size', 8.0)),
                   'weight': 'bold' if spec.get('bold') else 'normal'}}
    kw.pop('fontsize')
    if loc == 'free':
        kw.update(loc='upper left', bbox_to_anchor=(float(spec.get('x', 0.02)), 1.0 - float(spec.get('y', 0.02))),
                  borderaxespad=0.0)
    elif loc == 'outside right':
        kw.update(loc='upper left', bbox_to_anchor=(1.02, 1.0), borderaxespad=0.0)
    elif loc == 'outside top':
        kw.update(loc='lower left', bbox_to_anchor=(0.0, 1.02), borderaxespad=0.0)
    else:
        kw['loc'] = loc
    frame = spec.get('frame', 'custom')
    if frame == 'none':
        kw['frameon'] = False
    elif frame == 'box':
        kw.update(frameon=True, facecolor='#ffffff', edgecolor='#000000', framealpha=1.0)
    else:
        face, edge = _mpl_color(spec.get('face', '#ffffff')), _mpl_color(spec.get('edge', 'none'))
        kw.update(frameon=True, facecolor=face, edgecolor=edge,
                  framealpha=float(spec.get('alpha', 0.9)) if face != 'none' else 0.0)
    color = spec.get('text_color', 'auto')
    if color == 'match':
        kw['labelcolor'] = 'linecolor'
    elif color not in ('auto', '', None):
        kw['labelcolor'] = _mpl_color(color)
    if str(spec.get('title') or '').strip():
        kw['title'] = spec['title']
        kw['title_fontproperties'] = {'family': [spec.get('family') or family, 'DejaVu Sans'],
                                      'size': float(spec.get('title_size') or spec.get('size', 8.0)),
                                      'weight': 'bold' if spec.get('title_bold', True) else 'normal'}
    legend = Legend(ax, handles, labels, **kw)
    if frame != 'none':
        legend.get_frame().set_linewidth(float(spec.get('edge_width', 0.8)) if frame != 'box' else 0.8)
    legend.set_zorder(20.0)
    for n, (_index, _label, _series, section) in enumerate(rows):
        if section and n < len(legend.get_texts()):
            legend.get_texts()[n].set_fontweight('bold')
            if color == 'match':
                legend.get_texts()[n].set_color('#000000')
    _collapse_section_handles(legend, [r[3] for r in rows])
    ax.add_artist(legend)
    legend._spm_rows = rows
    legend.set_gid('legend:' + spec['id'])
    made = list(getattr(legend, 'legend_handles', None) or getattr(legend, 'legendHandles', []))
    for n, row in enumerate(rows):
        gid = f"entry:{spec['id']}:{row[0]}"
        if n < len(legend.get_texts()):
            legend.get_texts()[n].set_gid(gid)
        if n < len(made) and made[n] is not None:
            made[n].set_gid(gid)
    return legend


def _collapse_section_handles(legend, sections):
    """A section title starts at the left edge of the legend (no room kept for a handle it does not have)."""
    try:
        n = 0
        for column in legend._legend_handle_box.get_children():
            for row in column.get_children():
                if n < len(sections) and sections[n]:
                    handle_area, _text_area = row.get_children()
                    handle_area.width = 0.0
                    row.sep = 0.0
                n += 1
    except Exception:
        pass


def build_colorbar(doc: dict, item: dict, width: float, height: float):
    from matplotlib import ticker
    from matplotlib.cm import ScalarMappable
    from matplotlib.figure import Figure
    family = item.get('family') or 'DejaVu Sans'
    fig = Figure(figsize=(width / 72.0, height / 72.0), dpi=72.0)
    fig.patch.set_visible(False)
    cax = fig.add_axes([0.0, 0.0, 1.0, 1.0])
    source = item
    parent = model.find(doc, item.get('parent', ''))
    if parent is not None and parent['type'] == 'plot' and item.get('series'):
        series = model.find_series(parent, item['series'])
        if series is not None:
            source = {'lut': series.get('lut') if series.get('kind') == 'image' else series.get('cmap'),
                      'cmap': series.get('cmap') if series.get('kind') == 'image' else 'custom',
                      'vmin': series.get('vmin'), 'vmax': series.get('vmax'), 'norm': series.get('norm', 'linear')}
    lo = source.get('vmin') if source.get('vmin') is not None else 0.0
    hi = source.get('vmax') if source.get('vmax') is not None else 1.0
    mappable = ScalarMappable(norm=_norm(source.get('norm'), lo, hi), cmap=_cmap(doc, source.get('lut'), source.get('cmap')))
    vertical = item.get('orient', 'h') == 'v'
    side = item.get('side') or ('right' if vertical else 'bottom')
    bar = fig.colorbar(mappable, cax=cax, orientation='vertical' if vertical else 'horizontal', ticklocation=side)
    t = item['ticks']
    direction = t.get('direction', 'out')
    way = direction if direction in ('in', 'out', 'inout') else 'out'
    bar.ax.tick_params(which='major', labelsize=float(t.get('size', 9.0)), labelcolor=_mpl_color(t.get('color')),
                       color=_mpl_color(t.get('color')), length=float(t.get('length', 3.5)) if direction != 'none' else 0.0,
                       width=float(t.get('width', 0.8)), direction=way, pad=float(t.get('pad', 3.5)))
    if t.get('minor') and direction != 'none':
        bar.minorticks_on()
        bar.ax.tick_params(which='minor', color=_mpl_color(t.get('color')), direction=way,
                           length=float(t.get('minor_length') or float(t.get('length', 3.5)) * 0.55),
                           width=float(t.get('minor_width') or float(t.get('width', 0.8)) * 0.75))
    else:
        bar.ax.minorticks_off()
    _tick_room(bar.ax.yaxis if vertical else bar.ax.xaxis, 'y' if vertical else 'x', t)
    if int(t.get('count') or 0) > 0 and source.get('norm') != 'log':
        bar.locator = ticker.MaxNLocator(nbins=int(t['count']))
        bar.update_ticks()
    fmt = str(t.get('format') or '').strip()
    if fmt:
        try:
            fmt % 1.0
            bar.formatter = ticker.FormatStrFormatter(fmt)
            bar.update_ticks()
        except Exception:
            pass
    elif source.get('norm') != 'log':
        bar.formatter = _scalar_formatter(bool(t.get('sci_math', True)))
        bar.update_ticks()
    label = item['label']
    if str(label.get('text', '')).strip():
        bar.set_label(label['text'], labelpad=float(label.get('pad', 4.0)), **_text_props(label, family))
    (bar.ax.yaxis if vertical else bar.ax.xaxis).label.set_gid('label')
    outline = float(item.get('outline', 0.8))
    bar.outline.set_visible(outline > 0)
    bar.outline.set_linewidth(outline)
    bar.outline.set_edgecolor(_mpl_color(item.get('outline_color', '#000000')))
    title = item.get('title') or {}
    if str(title.get('text', '')).strip():
        cax.set_title(title['text'], pad=float(title.get('pad', 6.0)), **_text_props(title, family))
        cax.title.set_gid('title')
    return fig, {'ax': cax, 'ax2': None, 'artists': {}, 'legends': {}, 'texts': {}, 'title': None, 'bar': bar}


# ---------------------------------------------------------------------------------------------- what can be clicked
def _display(points, height):
    points = np.array(points, float, copy=True)
    points[:, 1] = height - points[:, 1]
    return points


def _parts(item, built, groups, width, height) -> list:
    """The clickable parts of a panel, from what the renderer recorded while drawing (nothing is measured twice)."""
    def box(gid):
        g = groups.get(gid)
        return None if g is None else (g[0], g[1], g[2] - g[0], g[3] - g[1])
    parts = [Part('plot', box=(0.0, 0.0, width, height))]
    ax, ax2 = built['ax'], built.get('ax2')
    if item['type'] == 'colorbar':
        if box('label'):
            parts.append(Part('label', box=box('label')))
        return parts
    for kind in ('xaxis', 'yaxis', 'y2axis'):
        b = box(kind)
        if b is None:
            continue
        b = list(b)
        if kind == 'xaxis':                 # a strip along the whole axis, a little wider than its numbers
            b[0], b[2] = 0.0, width
            b[1], b[3] = b[1] - 3.0, b[3] + 6.0
        else:
            b[1], b[3] = 0.0, height
            b[0], b[2] = b[0] - 3.0, b[2] + 6.0
        parts.append(Part(kind, box=tuple(b)))
    for sid, artist in built['artists'].items():
        series = model.find_series(item, sid)
        if series is None or not series.get('visible', True):
            continue
        host = ax2 if (series.get('axis') == 'y2' and ax2 is not None) else ax
        try:
            part = _series_part(host, series, artist, height)
        except Exception:
            part = None
        if part is not None:
            parts.append(part)
    for kind in ('title', 'xlabel', 'ylabel', 'y2label'):
        if box(kind):
            parts.append(Part(kind, box=box(kind)))
    for tid in built['texts']:
        if box('text:' + tid):
            parts.append(Part('text', ref=tid, box=box('text:' + tid)))
    for lid, legend in built['legends'].items():
        if not box('legend:' + lid):
            continue
        parts.append(Part('legend', ref=lid, box=box('legend:' + lid)))
        for index, _label, _series, _section in getattr(legend, '_spm_rows', []):
            b = box(f'entry:{lid}:{index}')
            if b:
                parts.append(Part('entry', ref=lid, index=index, box=b))
    return parts


def _series_part(ax, series, artist, height):
    kind = series.get('kind')
    sid = series['id']
    if kind == 'line':
        path = artist.get_path()
        points = _display(artist.get_transform().transform(path.vertices), height)
        if series.get('draw', 'default') != 'default' and len(points) > 1:
            points = np.repeat(points, 2, axis=0)[1:-1] if series['draw'] == 'steps-post' else points
        has_line = series.get('style') != 'none'
        return Part('series', ref=sid, line=points if has_line else None,
                    points=points if series.get('marker', 'none') != 'none' else None,
                    radius=float(series.get('msize', 4.0)) / 2.0)
    if kind == 'errorbar':
        line = artist.lines[0]
        if line is not None:
            points = _display(line.get_transform().transform(line.get_path().vertices), height)
        else:
            return None
        return Part('series', ref=sid, line=points if series.get('style') != 'none' else None, points=points,
                    radius=max(3.0, float(series.get('msize', 4.0)) / 2.0))
    if kind == 'scatter':
        points = _display(artist.get_offset_transform().transform(artist.get_offsets()), height)
        sizes = np.asarray(artist.get_sizes(), float)
        return Part('series', ref=sid, points=points, radius=float(np.sqrt(sizes.max()) / 2.0) if len(sizes) else 3.0)
    if kind == 'bar':
        polys = []
        for patch in artist.patches:
            corners = patch.get_transform().transform(patch.get_path().vertices[:4])
            polys.extend([_display(corners, height), [[np.nan, np.nan]]])
        return Part('series', ref=sid, polygon=np.vstack(polys[:-1])) if polys else None
    if kind == 'fill':
        polys = []
        for path in artist.get_paths():
            verts = _display(artist.get_transform().transform(path.vertices), height)
            polys.extend([verts, [[np.nan, np.nan]]])
        return Part('series', ref=sid, polygon=np.vstack(polys[:-1])) if polys else None
    if kind == 'stairs':
        verts = _display(artist.get_transform().transform(artist.get_path().vertices), height)
        return Part('series', ref=sid, line=verts, polygon=verts if series.get('fill') else None)
    if kind == 'image':
        x0, x1, y0, y1 = artist.get_extent()
        corners = ax.transData.transform([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])
        return Part('series', ref=sid, polygon=_display(corners, height))
    return None
