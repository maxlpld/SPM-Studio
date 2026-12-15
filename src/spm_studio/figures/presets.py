"""Figure presets: a named look applied to a whole figure document. Qt-free.

A preset is a small JSON file in the personalisation folder ``figure_presets`` (see its README). It never holds
data, only style: fonts, frame and ticks, line widths and colours, legend, colour bars, page, panel letters and
how to export. Every section and every key is optional: what a preset does not say is left as it is.

``apply(doc, preset)`` restyles a document; ``from_plot(doc, plot)`` reads the look of a plot back into a preset.
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path

from . import model

FORMAT = 'spm-studio-figure-preset'
VERSION = 1
FOLDER = 'figure_presets'
SCRIPT_DEFAULT = ''                       # no preset: the figure as the script drew it
PAPER_CYCLE = ['#1f4e79', '#c8102e', '#9aa6b2', '#2a7f62', '#d08c00', '#6b4c9a', '#4a90c2', '#7f4f24']
BRIGHT_CYCLE = ['#4aa8ff', '#ff5d6c', '#f2c14e', '#5fd3a3', '#c792ea', '#ff9f43', '#9bd4e4', '#e0e0e0']
OKABE_ITO = ['#0072b2', '#d55e00', '#009e73', '#cc79a7', '#e69f00', '#56b4e9', '#000000', '#f0e442']

BUILTIN = {
    'Paper': {
        'description': 'Closed frame, ticks inside on four sides, small ticks, white legend without a border.',
        'font': {'family': 'DejaVu Sans', 'title': 11, 'label': 10, 'ticks': 9, 'legend': 8, 'text': 9},
        'text_color': '#000000',
        'axes': {'frame': ['left', 'bottom', 'right', 'top'], 'line_width': 0.9, 'color': '#000000',
                 'background': '#ffffff', 'tick_direction': 'in', 'tick_length': 4.0, 'tick_width': 0.8,
                 'minor_ticks': True, 'mirror_ticks': True, 'grid': False, 'title_loc': 'left', 'title_bold': False},
        'lines': {'width': 1.5, 'marker_size': 4.0},
        'legend': {'frame': 'custom', 'face': '#ffffff', 'edge': 'none', 'alpha': 0.9, 'text_color': 'auto'},
        'colorbar': {'outline': 0.8},
        'page': {'background': '#ffffff'},
        'panel_letters': {'style': 'a', 'bold': True, 'size': 13},
        'export': {'dpi': 600, 'transparent': False}},
    'Paper, open frame': {
        'description': 'Left and bottom axes only, ticks outside, legend without a box.',
        'font': {'family': 'DejaVu Sans', 'title': 11, 'label': 10, 'ticks': 9, 'legend': 8, 'text': 9},
        'text_color': '#000000',
        'axes': {'frame': ['left', 'bottom'], 'line_width': 0.9, 'color': '#000000', 'background': '#ffffff',
                 'tick_direction': 'out', 'tick_length': 4.0, 'tick_width': 0.8, 'minor_ticks': False,
                 'mirror_ticks': False, 'grid': False, 'title_loc': 'left', 'title_bold': False},
        'lines': {'width': 1.5, 'marker_size': 4.0},
        'legend': {'frame': 'none', 'text_color': 'auto'},
        'page': {'background': '#ffffff'},
        'panel_letters': {'style': 'a', 'bold': True, 'size': 13},
        'export': {'dpi': 600, 'transparent': False}},
    'Colour-blind safe': {
        'description': 'The Paper look with the Okabe–Ito colours and legend labels in the colour of their curve.',
        'font': {'family': 'DejaVu Sans', 'title': 11, 'label': 10, 'ticks': 9, 'legend': 8, 'text': 9},
        'axes': {'frame': ['left', 'bottom', 'right', 'top'], 'line_width': 0.9, 'color': '#000000',
                 'background': '#ffffff', 'tick_direction': 'in', 'tick_length': 4.0, 'tick_width': 0.8,
                 'minor_ticks': True, 'mirror_ticks': True, 'grid': False},
        'lines': {'width': 1.6, 'marker_size': 4.5, 'colors': OKABE_ITO},
        'legend': {'frame': 'none', 'text_color': 'match'},
        'export': {'dpi': 600, 'transparent': False}},
    'Presentation': {
        'description': 'Large text and thick lines for slides; open frame, legend labels in the curve colours.',
        'font': {'family': 'DejaVu Sans', 'title': 17, 'label': 15, 'ticks': 13, 'legend': 13, 'text': 13},
        'text_color': '#000000',
        'axes': {'frame': ['left', 'bottom'], 'line_width': 1.4, 'color': '#000000', 'background': '#ffffff',
                 'tick_direction': 'out', 'tick_length': 6.0, 'tick_width': 1.3, 'minor_ticks': False,
                 'mirror_ticks': False, 'grid': False, 'title_loc': 'left', 'title_bold': True},
        'lines': {'width': 2.6, 'marker_size': 7.0},
        'legend': {'frame': 'none', 'text_color': 'match'},
        'colorbar': {'outline': 1.2},
        'panel_letters': {'style': 'a', 'bold': True, 'size': 19},
        'export': {'dpi': 300, 'transparent': True}},
    'Dark slide': {
        'description': 'For dark slides: light text and axes on a transparent page, bright curves.',
        'font': {'family': 'DejaVu Sans', 'title': 16, 'label': 14, 'ticks': 12, 'legend': 12, 'text': 12},
        'text_color': '#f2f2f2',
        'axes': {'frame': ['left', 'bottom'], 'line_width': 1.3, 'color': '#f2f2f2', 'background': 'none',
                 'tick_direction': 'out', 'tick_length': 6.0, 'tick_width': 1.2, 'minor_ticks': False,
                 'mirror_ticks': False, 'grid': False, 'title_loc': 'left', 'title_bold': True},
        'lines': {'width': 2.4, 'marker_size': 6.5, 'colors': BRIGHT_CYCLE},
        'legend': {'frame': 'none', 'text_color': 'match'},
        'colorbar': {'outline': 1.0},
        'page': {'background': 'none'},
        'panel_letters': {'style': 'a', 'bold': True, 'size': 18},
        'export': {'dpi': 300, 'transparent': True}},
}
TICK_DIRECTIONS = ('in', 'out', 'inout', 'none')
LEGEND_FRAMES = ('custom', 'box', 'none')
SIDES = ('left', 'bottom', 'right', 'top')


def folder() -> Path:
    """The personalisation folder of the presets; the example files are copied there the first time."""
    from spm_studio.core import paths
    d = paths.customization_dir() / FOLDER
    d.mkdir(parents=True, exist_ok=True)
    marker = d / '.examples'
    if not marker.exists():
        try:
            source = paths.bundled_studio_root() / 'customization' / FOLDER
            if source.is_dir():
                import shutil
                for example in source.glob('*.json'):
                    if not (d / example.name).exists():
                        shutil.copy2(example, d / example.name)
            marker.write_text('The example presets were copied once; deleted ones do not come back.\n', encoding='utf-8')
        except OSError:
            pass
    return d


def _slug(name: str) -> str:
    return re.sub(r'[^A-Za-z0-9._ -]+', '_', str(name).strip()).strip(' .') or 'preset'


def validate(preset: dict) -> dict:
    """A clean copy of a preset: known sections only, values of the right kind; raises ``ValueError`` on a file
    that is not a preset."""
    if not isinstance(preset, dict):
        raise ValueError('A figure preset is a JSON object')
    if preset.get('format') not in (None, FORMAT):
        raise ValueError('Not an SPM Studio figure preset')
    out = {'format': FORMAT, 'version': VERSION, 'name': str(preset.get('name') or 'Preset').strip()[:80],
           'description': str(preset.get('description') or '')[:400]}

    def section(key, numbers=(), texts=(), flags=(), lists=(), choices=None):
        src = preset.get(key)
        if not isinstance(src, dict):
            return
        clean = {}
        for k in numbers:
            if isinstance(src.get(k), (int, float)) and not isinstance(src.get(k), bool):
                clean[k] = float(src[k])
        for k in texts:
            if isinstance(src.get(k), str):
                clean[k] = src[k]
        for k in flags:
            if isinstance(src.get(k), bool):
                clean[k] = src[k]
        for k in lists:
            if isinstance(src.get(k), list) and all(isinstance(v, str) for v in src[k]):
                clean[k] = list(src[k])
        for k, allowed in (choices or {}).items():
            if k in clean and clean[k] not in allowed:
                del clean[k]
        if clean:
            out[key] = clean
    section('font', numbers=('title', 'label', 'ticks', 'legend', 'text'), texts=('family',))
    section('axes', numbers=('line_width', 'tick_length', 'tick_width', 'grid_width'),
            texts=('color', 'background', 'tick_direction', 'grid_color', 'grid_style', 'title_loc'),
            flags=('minor_ticks', 'mirror_ticks', 'grid', 'title_bold'), lists=('frame',),
            choices={'tick_direction': TICK_DIRECTIONS, 'title_loc': ('left', 'center', 'right')})
    section('lines', numbers=('width', 'marker_size'), lists=('colors', 'styles', 'markers'))
    section('legend', numbers=('alpha', 'columns', 'edge_width'), texts=('frame', 'face', 'edge', 'loc', 'text_color'),
            choices={'frame': LEGEND_FRAMES})
    section('colorbar', numbers=('outline',), texts=('tick_direction',), choices={'tick_direction': TICK_DIRECTIONS})
    section('page', texts=('background',))
    section('panel_letters', numbers=('size',), texts=('style',), flags=('bold',),
            choices={'style': ('a', 'A', '(a)', 'a)')})
    section('scan', numbers=('font_size',), texts=('colorbar',),
            choices={'colorbar': ('below', 'right', 'left', 'none')})
    section('export', numbers=('dpi',), flags=('transparent',))
    if isinstance(preset.get('text_color'), str):
        out['text_color'] = preset['text_color']
    if 'frame' in out.get('axes', {}):
        out['axes']['frame'] = [s for s in out['axes']['frame'] if s in SIDES]
    return out


def names() -> list:
    """Every preset name: the built-in ones, then the files of the personalisation folder (a file with the name
    of a built-in preset replaces it)."""
    found = list(BUILTIN)
    try:
        for path in sorted(folder().glob('*.json'), key=lambda p: p.name.lower()):
            try:
                name = str(json.loads(path.read_text(encoding='utf-8')).get('name') or path.stem)
            except (OSError, ValueError, AttributeError):
                continue
            if name not in found:
                found.append(name)
    except OSError:
        pass
    return found


def _file_of(name: str):
    try:
        for path in folder().glob('*.json'):
            try:
                if str(json.loads(path.read_text(encoding='utf-8')).get('name') or path.stem) == name:
                    return path
            except (OSError, ValueError, AttributeError):
                continue
    except OSError:
        pass
    return None


def load(name: str):
    """The preset called ``name`` (``None`` for the empty name or a name that does not exist)."""
    if not name:
        return None
    path = _file_of(name)
    if path is not None:
        try:
            return validate(json.loads(path.read_text(encoding='utf-8')))
        except (OSError, ValueError):
            pass
    if name in BUILTIN:
        return validate({'name': name, **copy.deepcopy(BUILTIN[name])})
    return None


def is_user(name: str) -> bool:
    return _file_of(name) is not None


def save(preset: dict, name: str | None = None) -> Path:
    clean = validate({**preset, 'name': name or preset.get('name') or 'Preset'})
    existing = _file_of(clean['name'])
    path = existing or folder() / (_slug(clean['name']) + '.json')
    path.write_text(json.dumps(clean, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    return path


def delete(name: str) -> bool:
    """Take a preset file out of the folder. It is moved to the removed items of the Library (recoverable)."""
    path = _file_of(name)
    if path is None:
        return False
    try:
        from spm_studio.core import library
        library.remove_item('figure_presets', path.name)
    except Exception:
        path.unlink()
    return True


# ---------------------------------------------------------------------------------------------- applying
def _is_data_curve(series: dict) -> bool:
    return series.get('kind') in ('line', 'errorbar') and series.get('coords', 'data') == 'data'


def _colourable(series: dict) -> bool:
    kind = series.get('kind')
    if kind in ('line', 'errorbar'):
        return series.get('coords', 'data') == 'data' and bool(str(series.get('label') or '').strip())
    if kind in ('scatter', 'bar', 'stairs'):
        return bool(str(series.get('label') or '').strip()) and not isinstance(series.get('color'), dict) \
            and series.get('values') is None and not series.get('colors')
    return False


def apply(doc: dict, preset: dict | None, ids=None) -> dict:
    """Restyle ``doc`` (or only the objects ``ids``) with a preset. Data, limits, labels and positions are never
    touched."""
    if not preset:
        return doc
    preset = validate(preset)
    font, axes, lines = preset.get('font', {}), preset.get('axes', {}), preset.get('lines', {})
    legend_style, bar_style = preset.get('legend', {}), preset.get('colorbar', {})
    color = preset.get('text_color')
    wanted = set(ids) if ids is not None else None
    for item in doc['items']:
        if wanted is not None and item['id'] not in wanted:
            continue
        kind = item['type']
        if kind == 'plot':
            _apply_plot(item, font, axes, lines, legend_style, color)
        elif kind == 'colorbar':
            if font.get('family'):
                item['family'] = font['family']
            if 'label' in font:
                item['label']['size'] = font['label']
            if 'ticks' in font:
                item['ticks']['size'] = font['ticks']
            if color:
                item['label']['color'] = color
                item['ticks']['color'] = color
            if 'outline' in bar_style:
                item['outline'] = bar_style['outline']
            if 'tick_direction' in bar_style:
                item['ticks']['direction'] = bar_style['tick_direction']
        elif kind in ('text', 'callout'):
            if font.get('family'):
                item['family'] = font['family']
            if color and kind == 'text':
                item['color'] = color
            letters = preset.get('panel_letters', {})
            if item.get('role') == 'panel-letter':
                if 'size' in letters:
                    item['size'] = letters['size']
                if 'bold' in letters:
                    item['bold'] = letters['bold']
                if 'style' in letters:
                    letter = re.sub(r'[^A-Za-z]', '', str(item.get('text', 'a')))[:1].lower() or 'a'
                    item['text'] = {'a': letter, 'A': letter.upper(), '(a)': f'({letter})',
                                    'a)': f'{letter})'}[letters['style']]
            elif 'text' in font and item.get('role') != 'title':
                item['size'] = font['text']
            elif 'title' in font and item.get('role') == 'title':
                item['size'] = font['title'] + 1
        elif kind == 'scan':
            scan = preset.get('scan', {})
            if 'font_size' in scan:
                item['font_size'] = scan['font_size']
            if 'colorbar' in scan:
                item['colorbar'] = scan['colorbar']
        elif kind == 'marker' and font.get('family'):
            item['family'] = font['family']
    if wanted is None:
        page = preset.get('page', {})
        if 'background' in page:
            doc['page']['background'] = page['background']
        doc['preset'] = preset['name']
    return doc


def _apply_plot(item, font, axes, lines, legend_style, color):
    if font.get('family'):
        item['family'] = font['family']
        for label in (item['title'], item['xaxis']['label'], item['yaxis']['label']):
            label['family'] = ''
    names = [k for k in ('xaxis', 'yaxis', 'y2axis') if item.get(k)]
    if 'title' in font:
        item['title']['size'] = font['title']
    if 'title_loc' in axes:
        item['title']['loc'] = axes['title_loc']
        item['title']['x'] = None
    if 'title_bold' in axes:
        item['title']['bold'] = axes['title_bold']
    if color:
        item['title']['color'] = color
    for name in names:
        axis = item[name]
        ticks = axis['ticks']
        if 'label' in font:
            axis['label']['size'] = font['label']
        if 'ticks' in font:
            ticks['size'] = font['ticks']
        if color:
            axis['label']['color'] = color
        if 'color' in axes:
            ticks['color'] = axes['color']
        if 'tick_direction' in axes:
            ticks['direction'] = axes['tick_direction']
            ticks['show'] = axes['tick_direction'] != 'none'
        if 'tick_length' in axes:
            ticks['length'] = axes['tick_length']
            ticks['minor_length'] = None               # the small ticks follow the new length
        if 'tick_width' in axes:
            ticks['width'] = axes['tick_width']
            ticks['minor_width'] = None
        if 'minor_ticks' in axes:
            ticks['minor'] = axes['minor_ticks']
        if 'mirror_ticks' in axes:
            ticks['mirror'] = axes['mirror_ticks']
    hidden = not any(item['frame'].get(s) for s in SIDES) and not item['xaxis'].get('visible', True)
    if not hidden:                                  # a picture panel drawn without axes stays without axes
        if 'frame' in axes:
            for side in SIDES:
                item['frame'][side] = side in axes['frame'] or (side == 'right' and bool(item.get('y2axis')))
        if 'background' in axes:
            item['background'] = axes['background']
        if 'grid' in axes:
            item['grid']['on'] = axes['grid']
    if 'line_width' in axes:
        item['frame']['width'] = axes['line_width']
    if 'color' in axes:
        item['frame']['color'] = axes['color']
    for key, target in (('grid_color', 'color'), ('grid_width', 'width'), ('grid_style', 'style')):
        if key in axes:
            item['grid'][target] = axes[key]
    colours = lines.get('colors') or None
    styles = lines.get('styles') or None
    markers = lines.get('markers') or None
    for series in item['series']:
        if _is_data_curve(series):
            if 'width' in lines and series.get('style') != 'none':
                series['width'] = lines['width']
            if 'marker_size' in lines and series.get('marker', 'none') != 'none':
                series['msize'] = lines['marker_size']
    # the cycles follow the order the reader sees: the rows of the legends first, then what has no row
    listed = [e.get('series') for legend in item['legends'] for e in legend['entries'] if e.get('series')]
    ordered = [model.find_series(item, sid) for sid in dict.fromkeys(listed)]
    ordered = [s for s in ordered if s is not None] + [s for s in item['series'] if s['id'] not in listed]
    n = 0
    for series in ordered:
        if _colourable(series):
            if colours:
                new = colours[n % len(colours)]
                if series.get('kind') in ('stairs',):
                    series['edge'] = new
                    if series.get('fill'):
                        series['color'] = new
                else:
                    series['color'] = new
                    if series.get('kind') == 'errorbar':
                        series['ecolor'] = ''
            if styles and series.get('kind') == 'line' and series.get('style') != 'none':
                series['style'] = styles[n % len(styles)]
                series['dashes'] = None
            if markers and series.get('kind') == 'line':
                series['marker'] = markers[n % len(markers)]
            n += 1
    for text in item['texts']:
        if 'text' in font:
            text['size'] = font['text']
        if color:
            text['color'] = color
            if text.get('arrow'):
                text['arrow']['color'] = color
    for legend in item['legends']:
        if 'legend' in font:
            legend['size'] = font['legend']
            legend['title_size'] = None                 # the title of a legend has the size of its rows
        legend['family'] = ''
        for key in ('frame', 'face', 'edge', 'alpha', 'text_color', 'edge_width'):
            if key in legend_style:
                legend[key] = legend_style[key]
        if 'loc' in legend_style and legend_style['loc']:
            legend['loc'] = legend_style['loc']
        if 'columns' in legend_style:
            legend['ncols'] = max(1, int(legend_style['columns']))
        if color and legend.get('text_color') in ('auto', '', None) and model.color_alpha(color)[:3] != (0.0, 0.0, 0.0):
            legend['text_color'] = color


def from_plot(doc: dict, plot: dict, name: str, description='') -> dict:
    """The look of one plot as a preset (to save it and reuse it on other figures)."""
    x, y = plot['xaxis'], plot['yaxis']
    curves = [s for s in plot['series'] if _colourable(s)]
    data = [s for s in plot['series'] if _is_data_curve(s) and s.get('style') != 'none']
    preset = {
        'name': name, 'description': description,
        'font': {'family': plot.get('family') or 'DejaVu Sans', 'title': plot['title']['size'],
                 'label': x['label']['size'], 'ticks': x['ticks']['size'], 'text': 9.0},
        'text_color': x['label'].get('color', '#000000'),
        'axes': {'frame': [s for s in SIDES if plot['frame'].get(s)], 'line_width': plot['frame']['width'],
                 'color': plot['frame']['color'], 'background': plot.get('background', '#ffffff'),
                 'tick_direction': x['ticks']['direction'], 'tick_length': x['ticks']['length'],
                 'tick_width': x['ticks']['width'], 'minor_ticks': bool(x['ticks']['minor']),
                 'mirror_ticks': bool(x['ticks']['mirror']), 'grid': bool(plot['grid']['on']),
                 'grid_color': plot['grid']['color'], 'grid_width': plot['grid']['width'],
                 'grid_style': plot['grid']['style'], 'title_loc': plot['title'].get('loc', 'left'),
                 'title_bold': bool(plot['title'].get('bold'))},
        'lines': {}, 'page': {'background': doc['page'].get('background', '#ffffff')},
    }
    if data:
        preset['lines']['width'] = data[0]['width']
    with_marker = [s for s in plot['series'] if _is_data_curve(s) and s.get('marker', 'none') != 'none']
    if with_marker:
        preset['lines']['marker_size'] = with_marker[0]['msize']
    colours = []
    for s in curves:
        c = s.get('edge') if s.get('kind') == 'stairs' else s.get('color')
        if isinstance(c, str) and c.startswith('#') and c not in colours:
            colours.append(c)
    if len(colours) >= 2:
        preset['lines']['colors'] = colours
    if plot['legends']:
        legend = plot['legends'][0]
        preset['font']['legend'] = legend['size']
        preset['legend'] = {'frame': legend['frame'], 'face': legend['face'], 'edge': legend['edge'],
                            'alpha': legend['alpha'], 'text_color': legend['text_color'],
                            'edge_width': legend['edge_width']}
    if plot['texts']:
        preset['font']['text'] = plot['texts'][0]['size']
    letters = [i for i in doc['items'] if i['type'] == 'text' and i.get('role') == 'panel-letter']
    if letters:
        text = str(letters[0].get('text', 'a'))
        style = '(a)' if text.startswith('(') else ('a)' if text.endswith(')') else ('A' if text.isupper() else 'a'))
        preset['panel_letters'] = {'style': style, 'bold': bool(letters[0].get('bold')), 'size': letters[0]['size']}
    bars = [i for i in doc['items'] if i['type'] == 'colorbar']
    if bars:
        preset['colorbar'] = {'outline': bars[0].get('outline', 0.8)}
    return validate(preset)


def export_options(preset: dict | None) -> dict:
    """``{'dpi': int, 'transparent': bool}`` of a preset, with the usual defaults. The formats are not part of a
    preset: they are the ones ticked next to Run."""
    section = (preset or {}).get('export', {})
    return {'dpi': int(min(2400, max(72, section.get('dpi') or 600))), 'transparent': bool(section.get('transparent', False))}
