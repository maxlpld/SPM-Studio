"""Publisher figure rules and the four journal export profiles (v0.0.41).

The figure guidelines of six publishers, as published by them (checked December 2026):

==========  ======================================  ==============================  =================================
Publisher   Widths (printed)                        Text in figures                 Other
==========  ======================================  ==============================  =================================
ACS         1 column up to 3.33 in (≈ 84 mm),       not smaller than 4.5 pt,        line art 1200 dpi, colour 300 dpi
            2 columns 4.167–7 in (106–178 mm)       Helvetica or Arial              depth ≤ 9.167 in incl. caption
Nature      89 mm (1 col.), 120–136 mm (1.5),       5–7 pt, Arial or Helvetica;     lines 0.25–1 pt; height ≤ 170 mm
            183 mm (2 col.)                         panel letters 8 pt bold a, b    for a figure with its legend
Science     5.7 cm (1 col.), 12.1 cm (2 col.),      sans-serif, Helvetica           panel letters A, B upper case
            18.4 cm (3 col.)                        preferred; about 7 pt, ≥ 5 pt
Beilstein   8.0 cm (single), 16.0 cm (double)       Arial (8 pt in schemes)         ≥ 300 dpi colour, height ≤ 23 cm
(BJNANO)                                                                            incl. legend; SVG preferred
Wiley       80–180 mm                               large enough to read            300–600 dpi
Small       8.5 cm (1 col.), 17.8 cm (2 col.)       axis labels 10–12 pt at         ≥ 300 dpi
(Wiley)                                             one-column width
==========  ======================================  ==============================  =================================

Sources: pubs.acs.org author guidelines (graphics appendix); nature.com/nature/for-authors/final-submission and
research-figure-guide.nature.com; science.org instructions for preparing initial / revised manuscripts;
beilstein-journals.org/bjnano/authorInstructions (section 6); authors.wiley.com figure preparation;
onlinelibrary.wiley.com Small graphics FAQ. Rules change: check the journal before submitting.

**Four profiles** (each exists once per publisher, chosen in the *Journal* list of Export):

* *Single column — scan*: one image at the journal's single-column width.
* *Square — scan*: one square image at single-column width.
* *Scan + plot — double column*: a scan beside a plot or a result, at the double-column width.
* *Multi-panel — double column*: a grid of images at the double-column width, with panel letters.

Each sets the page size, the text size (within the journal's range), the panel letter style and a resolution that
meets the journal's minimum (1200 dpi: line art at ACS).
"""
from __future__ import annotations

PUBLISHERS = {
    'acs': {'label': 'ACS', 'single_mm': 82.5, 'double_mm': 178.0, 'max_height_mm': 233.0, 'font_pt': 7.0,
            'min_pt': 4.5, 'max_pt': None, 'letters': 'lower', 'letter_pt': 8.0, 'family': 'Arial',
            'dpi': 1200, 'note': 'ACS: 1 column ≤ 3.33 in, 2 columns 4.167–7 in; text ≥ 4.5 pt (Helvetica or Arial).'},
    'nature': {'label': 'Nature', 'single_mm': 89.0, 'double_mm': 183.0, 'max_height_mm': 170.0, 'font_pt': 7.0,
               'min_pt': 5.0, 'max_pt': 7.0, 'letters': 'lower', 'letter_pt': 8.0, 'family': 'Arial',
               'dpi': 1200, 'note': 'Nature: 89 / 183 mm wide; text 5–7 pt; panel letters 8 pt bold, lower case.'},
    'science': {'label': 'Science', 'single_mm': 57.0, 'double_mm': 121.0, 'max_height_mm': 230.0, 'font_pt': 7.0,
                'min_pt': 5.0, 'max_pt': None, 'letters': 'upper', 'letter_pt': 10.0, 'family': 'Helvetica',
                'dpi': 1200, 'note': 'Science: 5.7 / 12.1 / 18.4 cm wide; text about 7 pt, never below 5 pt; '
                                     'panel letters A, B upper case.'},
    'beilstein': {'label': 'Beilstein', 'single_mm': 80.0, 'double_mm': 160.0, 'max_height_mm': 230.0,
                  'font_pt': 8.0, 'min_pt': 6.0, 'max_pt': None, 'letters': 'lower', 'letter_pt': 9.0,
                  'family': 'Arial', 'dpi': 1200,
                  'note': 'Beilstein J. Nanotechnol.: 8.0 / 16.0 cm wide; height ≤ 23 cm with the legend; SVG preferred.'},
    'wiley': {'label': 'Wiley', 'single_mm': 80.0, 'double_mm': 180.0, 'max_height_mm': 230.0, 'font_pt': 8.0,
              'min_pt': 6.0, 'max_pt': None, 'letters': 'lower', 'letter_pt': 9.0, 'family': 'Arial',
              'dpi': 1200, 'note': 'Wiley: figures 80–180 mm wide, 300–600 dpi; text large enough to read.'},
    'small': {'label': 'Small (Wiley)', 'single_mm': 85.0, 'double_mm': 178.0, 'max_height_mm': 230.0,
              'font_pt': 10.0, 'min_pt': 10.0, 'max_pt': 12.0, 'letters': 'lower', 'letter_pt': 12.0,
              'family': 'Arial', 'dpi': 1200,
              'note': 'Small: 8.5 / 17.8 cm wide; axis labels and symbols 10–12 pt at one-column width.'},
}
LAYOUTS = {
    'single': {'label': 'Single column — scan', 'width': 'single', 'aspect': 0.92, 'panels': 1,
               'arrangement': 'row'},
    'square': {'label': 'Square — scan', 'width': 'single', 'aspect': 1.0, 'panels': 1, 'arrangement': 'row'},
    'scan_plot': {'label': 'Scan + plot — double column', 'width': 'double', 'aspect': 0.46, 'panels': 2,
                  'arrangement': 'row'},
    'multi': {'label': 'Multi-panel — double column', 'width': 'double', 'aspect': 0.72, 'panels': 4,
              'arrangement': 'grid'},
}
PREFIX = 'journal'


def key(publisher: str, layout: str) -> str:
    return f'{PREFIX}_{publisher}_{layout}'


def parse(name: str):
    """``(publisher, layout)`` of a journal profile key, else ``None``."""
    parts = str(name or '').split('_', 2)
    if len(parts) == 3 and parts[0] == PREFIX and parts[1] in PUBLISHERS and parts[2] in LAYOUTS:
        return parts[1], parts[2]
    return None


def profile(publisher: str, layout: str) -> dict:
    """An export preset (``validate_export`` format) with its figure layout."""
    rules, shape = PUBLISHERS[publisher], LAYOUTS[layout]
    width = rules['single_mm'] if shape['width'] == 'single' else rules['double_mm']
    height = min(rules['max_height_mm'], round(width * shape['aspect'], 1))
    letters = shape['panels'] > 1
    fonts = {'scalebar': {'family': rules['family'], 'size_pt': rules['font_pt']},
             'colorbar': {'family': rules['family'], 'size_pt': rules['font_pt']},
             'params': {'family': rules['family'], 'size_pt': max(rules['min_pt'], rules['font_pt'] - 1)},
             'title': {'family': rules['family'], 'size_pt': rules['font_pt']},
             'letter': {'family': rules['family'], 'size_pt': rules['letter_pt'], 'bold': True,
                        **({'upper': True} if rules['letters'] == 'upper' else {})}}
    panels = [{'source': 'channel', 'scan': 'current', 'show_colorbar': True,
               'colorbar_position': 'right' if shape['width'] == 'single' else 'below'}
              for _ in range(shape['panels'])]
    if layout == 'scan_plot':
        panels[1] = {'source': 'result', 'scan': 'current', 'show_colorbar': False, 'colorbar_position': 'none'}
    return {'schema_version': 1, 'name': key(publisher, layout), 'width_mm': float(width),
            'height_mm': float(height), 'dpi': int(rules['dpi']), 'font_family': rules['family'],
            'font_size_pt': float(rules['font_pt']), 'margin_mm': 1.5,
            'layout': {'arrangement': shape['arrangement'], 'columns': 2 if layout == 'multi' else 0,
                       'panel_letters': letters, 'transparent': False, 'formats': ['svg', 'pdf'],
                       'panels': panels, 'journal': publisher,
                       'options': {'gap_mm': 3.0 if shape['width'] == 'double' else 2.0,
                                   'colorbar_gap_mm': 0.0, 'offsets': {}, 'fonts': fonts}}}


def label(name: str) -> str:
    found = parse(name)
    if not found:
        return ''
    publisher, layout = found
    return f'{PUBLISHERS[publisher]["label"]} · {LAYOUTS[layout]["label"]}'


def all_profiles() -> dict:
    """Every journal profile, keyed by its name (publisher × layout)."""
    return {key(p, l): profile(p, l) for p in PUBLISHERS for l in LAYOUTS}


def check(preset: dict, publisher: str) -> list[str]:
    """What in an export preset does not meet the publisher's rules (empty: compliant)."""
    rules = PUBLISHERS[publisher]
    problems = []
    width = float(preset.get('width_mm', 0))
    if width > rules['double_mm'] + 0.5:
        problems.append(f'Wider than {rules["double_mm"]:g} mm, the widest figure of {rules["label"]}.')
    if float(preset.get('height_mm', 0)) > rules['max_height_mm'] + 0.5:
        problems.append(f'Taller than {rules["max_height_mm"]:g} mm.')
    size = float(preset.get('font_size_pt', 0))
    if size < rules['min_pt'] - 1e-6:
        problems.append(f'Text {size:g} pt is smaller than the {rules["min_pt"]:g} pt minimum.')
    if rules['max_pt'] and size > rules['max_pt'] + 1e-6:
        problems.append(f'Text {size:g} pt is larger than the {rules["max_pt"]:g} pt maximum.')
    if int(preset.get('dpi', 0)) < 300:
        problems.append('Resolution under 300 dpi.')
    return problems
