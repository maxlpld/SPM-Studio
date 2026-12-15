"""Is the editable copy of a script figure the same figure?

A captured document is only useful if drawing it gives the figure the script drew. This module checks exactly
that, right after the capture and with Matplotlib alone: every plot and colour bar of the document is built
again, drawn at its place on a page of the same size, and the page is compared with the original figure.

``check(fig, doc)`` returns ``''`` when they agree and a short reason when they do not. A figure that does not
pass is kept as a picture (``as_picture``): it can still be placed and annotated in the Figure editor, and a
preset never touches it. A figure is therefore never changed without its author seeing it.
"""
from __future__ import annotations

import io

import numpy as np

from . import model

CELL_MM = 2.0                # the page is compared cell by cell: sub-pixel differences of edges do not count
CELL_LIMIT = 30.0            # a cell differs when its mean colour is further than this (0–255)
ALLOWED = 0.002              # share of differing cells that is still "the same figure" (measured on the
                             # bundled scripts: 0 to 0.0006; one thin curve missing: 0.005)


def _flatten(rgba, background=(255.0, 255.0, 255.0)):
    a = np.asarray(rgba, dtype=np.float32)
    alpha = a[..., 3:4] / 255.0
    return a[..., :3] * alpha + np.asarray(background, np.float32) * (1.0 - alpha)


def _over(page, rgba):
    a = np.asarray(rgba, dtype=np.float32)
    alpha = a[..., 3:4] / 255.0
    h, w = min(page.shape[0], a.shape[0]), min(page.shape[1], a.shape[1])
    page[:h, :w] = a[:h, :w, :3] * alpha[:h, :w] + page[:h, :w] * (1.0 - alpha[:h, :w])


def redraw(doc: dict, dpi: float):
    """The plots and colour bars of a document, drawn again with Matplotlib on a white page (RGB array).

    The page has exactly the size of the document, fractions of a pixel included, as the figure it was captured
    from: positions then fall on the same pixels."""
    import matplotlib
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from . import panels
    page_w, page_h = doc['page']['w'], doc['page']['h']
    inches = (page_w / 25.4, page_h / 25.4)
    width, height = int(inches[0] * dpi + 1e-6), int(inches[1] * dpi + 1e-6)
    page = np.full((height, width, 3), 255.0, np.float32)
    background = doc['page'].get('background')
    if background and background != 'none':
        r, g, b, _a = model.color_alpha(background)
        page[:] = (r * 255.0, g * 255.0, b * 255.0)
    for item in doc['items']:
        if item['type'] not in ('plot', 'colorbar') or item.get('hidden'):
            continue
        family = item.get('family') or 'DejaVu Sans'
        with matplotlib.rc_context({**panels.BASE_RC, 'font.family': [family, 'DejaVu Sans']}):
            w_pt, h_pt = item['w'] * model.PT_PER_MM, item['h'] * model.PT_PER_MM
            build = panels.build_colorbar if item['type'] == 'colorbar' else panels.build_plot
            fig, _built = build(doc, item, w_pt, h_pt)
            box = [item['x'] / page_w, 1.0 - (item['y'] + item['h']) / page_h, item['w'] / page_w, item['h'] / page_h]
            fig.set_dpi(dpi)
            fig.set_size_inches(*inches)
            for ax in fig.axes:
                ax.set_position(box)
            canvas = FigureCanvasAgg(fig)
            canvas.draw()
            _over(page, canvas.buffer_rgba())
    return page


def _cells(image, size: int):
    h, w = image.shape[0] - image.shape[0] % size, image.shape[1] - image.shape[1] % size
    return image[:h, :w].reshape(h // size, size, w // size, size, 3).mean(axis=(1, 3))


def difference(fig, doc: dict) -> float:
    """The share of the page (0–1) where the document, drawn again, is not the figure. The texts of the page
    itself (panel letters, a title over all panels) are left out: they are plain text objects."""
    dpi = float(fig.dpi)
    reference = _flatten(fig.canvas.buffer_rgba())
    mine = redraw(doc, dpi)
    h, w = min(reference.shape[0], mine.shape[0]), min(reference.shape[1], mine.shape[1])
    if abs(reference.shape[0] - mine.shape[0]) > 3 or abs(reference.shape[1] - mine.shape[1]) > 3:
        return 1.0
    size = max(3, int(round(CELL_MM / 25.4 * dpi)))
    delta = np.abs(_cells(reference[:h, :w], size) - _cells(mine[:h, :w], size)).mean(axis=2)
    per_mm = dpi / 25.4 / size                               # cells per millimetre
    for item in doc['items']:
        if item['type'] == 'text':
            x0 = max(0, int(np.floor((item['x'] - 1.5) * per_mm)))
            y0 = max(0, int(np.floor((item['y'] - 1.5) * per_mm)))
            x1 = int(np.ceil((item['x'] + item['w'] + 1.5) * per_mm))
            y1 = int(np.ceil((item['y'] + item['h'] + 1.5) * per_mm))
            delta[y0:y1, x0:x1] = 0.0
    return float((delta > CELL_LIMIT).mean()) if delta.size else 0.0


def check(fig, doc: dict) -> str:
    """``''`` when the document draws the figure; else why it is kept as a picture."""
    notes = [str(n) for n in doc.get('notes') or []]
    if notes:
        return ' '.join(notes)
    if not any(i['type'] in ('plot', 'colorbar') for i in doc['items']):
        return 'The figure has no ordinary plot.'
    try:
        share = difference(fig, doc)
    except Exception as exc:
        return f'The editable copy could not be checked ({type(exc).__name__}: {exc}).'
    if share > ALLOWED:
        return f'The editable copy differs from the figure on {share * 100:.1f} % of the page.'
    return ''


def as_picture(fig, name='Figure', source=None, reason='') -> dict:
    """A document that holds the figure as one picture (what the script drew, pixel for pixel)."""
    width, height = fig.bbox.width / fig.dpi * 25.4, fig.bbox.height / fig.dpi * 25.4
    doc = model.new_doc(name, width, height)
    buffer = io.BytesIO()
    fig.savefig(buffer, format='png', dpi=300)
    item = model.item_defaults('picture')
    item.update(name=str(name)[:40], x=0.0, y=0.0, w=width, h=height, kind='png',
                data=model.put_bytes(doc, buffer.getvalue()))
    model.add(doc, item)
    doc['picture_only'] = True
    doc['notes'] = [reason] if reason else []
    if source:
        doc['source'] = dict(source)
    return doc
