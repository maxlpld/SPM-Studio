"""Line icons of the image tools and of the processing steps (v0.0.42).

Each icon draws what the tool does, in the 24 × 24 stroke style of the app's other icons (``appearance.ICONS``), so
it reads without its name: a crosshair reads a value, bars are a histogram, a bell curve is a Gaussian smoothing …
They are registered as ``tool-<identifier>`` and ``proc-<operation>`` in ``appearance.ICONS``.
"""
from __future__ import annotations

# A small scan frame used by several icons (rows of a scan).
_FRAME = '<rect x="3.5" y="3.5" width="17" height="17" rx="2"/>'

TOOL_ICONS = {
    # move the view: four arrows
    'navigate': '<path d="M12 3.5v17M3.5 12h17"/><path d="M9.5 6 12 3.5 14.5 6M9.5 18l2.5 2.5 2.5-2.5'
                'M6 9.5 3.5 12 6 14.5M18 9.5l2.5 2.5-2.5 2.5"/>',
    # read one value: crosshair on a pixel
    'read_value': '<circle cx="12" cy="12" r="5.5"/><path d="M12 3v4M12 17v4M3 12h4M17 12h4"/>'
                  '<circle cx="12" cy="12" r="1" fill="currentColor"/>',
    # distance and angle: two points, the segment and the angle arc
    'distance': '<path d="M5 18.5 18.5 6"/><circle cx="5" cy="18.5" r="1.6"/><circle cx="18.5" cy="6" r="1.6"/>'
                '<path d="M5 18.5h14"/><path d="M11 18.5a6 6 0 0 0-1.6-4.1"/>',
    # line profile: a plot of a profile (the icon of the image toolbar)
    'profile': '<path d="M4 4v16h16"/><path d="M7 15l4-5 3 3 5-6"/>',
    # radial profile: rings and a radius
    'radial': '<circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="4.5"/><path d="M12 12l6 -6"/>'
              '<circle cx="12" cy="12" r="1" fill="currentColor"/>',
    # same pixel on every channel: stacked layers pierced by a pin
    'channel_values': '<path d="M12 4 3.5 8 12 12l8.5-4z"/><path d="M3.5 12 12 16l8.5-4"/><path d="M3.5 16 12 20l8.5-4"/>'
                      '<path d="M12 8v13" stroke-dasharray="1.6 1.8"/>',
    # area statistics: a selected area and a sigma
    'statistics': '<rect x="3.5" y="3.5" width="17" height="17" rx="2" stroke-dasharray="2.4 2"/>'
                  '<path d="M15.5 8h-7l4 4-4 4h7"/>',
    # height distribution: histogram bars
    'distribution': '<path d="M3.5 20.5h17"/><path d="M6 20.5v-5M9.5 20.5V10M13 20.5V5.5M16.5 20.5V11M20 20.5v-4"/>',
    # row / column statistics: rows of a scan and their mean, left
    'row_stats': '<rect x="7.5" y="4" width="13" height="16" rx="1.5"/><path d="M7.5 8h13M7.5 12h13M7.5 16h13"/>'
                 '<path d="M3.5 5.5c1.5 2 1.5 4 0 6s-1.5 4 0 6"/>',
    # correlation length: a decaying oscillation on axes
    'correlation': '<path d="M3.5 4v16.5H21"/><path d="M5 6c2 0 2.5 10 4.5 10S12 8.5 14 8.5s2.3 5.5 3.8 5.5 1.8-2 3.2-2"/>',
    # line roughness: a rough line around its mean
    'roughness': '<path d="M3 13l2-4 2 6 2-7 2 8 2-5 2 4 2-6 2 5 2-2"/><path d="M3 12h18" stroke-dasharray="1.6 1.8"/>',
    # three-point level: a triangle of picked points over a level line
    'three_point': '<path d="M6 16 12 5l6 11z"/><circle cx="6" cy="16" r="1.7" fill="currentColor"/>'
                   '<circle cx="12" cy="5" r="1.7" fill="currentColor"/><circle cx="18" cy="16" r="1.7" fill="currentColor"/>'
                   '<path d="M3.5 20.5h17"/>',
    # path level: a tilted path made level
    'path_level': '<path d="M4 14 20 6" stroke-dasharray="2 2"/><path d="M4 18.5h16"/><path d="M16.5 10.5 15.5 16l3-2.5"/>',
    # crop: the crop marks
    'crop': '<path d="M7 3v13.5A.5.5 0 0 0 7.5 17H21"/><path d="M3 7h13.5a.5.5 0 0 1 .5.5V21"/>',
    # mask: an area painted with hatching
    'mask': _FRAME + '<path d="M7 17 17 7M7 12.5l5.5-5.5M11.5 17l5.5-5.5"/>',
    # grains: islands, one being measured
    'grain_measure': '<path d="M5 11c-1-3 2-6 5-5s4 4 2 6-6 2-7-1z"/><circle cx="16.5" cy="16" r="3"/>'
                     '<path d="M3.5 20.5h7M3.5 19v3M10.5 19v3"/>',
    # remove a grain: an island with a minus
    'grain_remove': '<path d="M4 10c-1-4 3-7 7-6s5 5 2.5 7.5S5 14 4 10z"/><circle cx="17" cy="17" r="4"/>'
                    '<path d="M15 17h4"/>',
    # spot remover: an eraser
    'spot_remove': '<path d="M14.5 4.5 20 10 11 19H6l-2.5-2.5z"/><path d="M9.5 9.5l5.5 5.5"/><path d="M11 19h9.5"/>',
    # colour range: a colour bar and the chosen limits
    'color_range': '<rect x="9" y="3.5" width="6" height="17" rx="1.5"/><path d="M9 9h6M9 15h6"/>'
                   '<path d="M4 9h3M4 15h3M17 9h3M17 15h3"/>',
    # filter preview: a funnel
    'filter': '<path d="M3.5 5h17l-6.5 7.5v6l-4 2v-8z"/>',
    # selection manager: a selection and a list
    'selection_manager': '<rect x="3.5" y="3.5" width="10" height="10" rx="1.5" stroke-dasharray="2.2 1.8"/>'
                         '<path d="M16 7h4.5M16 11h4.5M8 17h12.5M8 20.5h12.5"/>',
    # FFT: the spots of a periodic lattice around the centre
    'fft': _FRAME + '<circle cx="12" cy="12" r="1.2" fill="currentColor"/><circle cx="8" cy="9" r="1"/>'
           '<circle cx="16" cy="15" r="1"/><circle cx="16" cy="9" r="1"/><circle cx="8" cy="15" r="1"/>'
           '<circle cx="12" cy="6.5" r=".8"/><circle cx="12" cy="17.5" r=".8"/>',
    # the Hand of the image tools: moves lines and regions
    'hand': None,
    # molecules: a small ball-and-stick molecule
    'molecules': '<circle cx="6" cy="16.5" r="2.5"/><circle cx="12" cy="7" r="2.5"/><circle cx="18" cy="16.5" r="2.5"/>'
                 '<path d="M7.3 14.3 10.7 9.2M13.3 9.2l3.4 5.1M8.5 16.5h7"/>',
}

PROCESS_ICONS = {
    # --- level
    'plane': '<path d="M3.5 15.5 20.5 7" stroke-dasharray="2 2"/><path d="M3.5 18.5h17"/><path d="M12 10.5v5.5"/>'
             '<path d="M10 14l2 2 2-2"/>',
    'row_median': '<path d="M4 6h9M7 10h12M3.5 14h10M6 18h11" stroke-dasharray="0"/><path d="M20.5 4v16"'
                  ' stroke-dasharray="1.6 1.8"/>',
    'fix_zero': '<path d="M8 19h12.5"/><ellipse cx="4.5" cy="16.5" rx="1.6" ry="2.5"/>'
                '<path d="M8 17c2-9 4-12 6-12s3 8 6.5 4"/>',
    'zero_mean': '<path d="M3.5 12h17" stroke-dasharray="1.6 1.8"/><path d="M3.5 12c2-6 4-6 5.5 0s4 6 5.5 0 4-6 6 0"/>',
    'subtract_median': '<path d="M3.5 13h17" stroke-dasharray="1.6 1.8"/>'
                       '<path d="M3.5 15l3-5 3 6 3-8 3 7 2-3 2.5 3"/><path d="M4 4.5h4"/>',
    'row_mean': '<path d="M3.5 6h11M3.5 10h11M3.5 14h11M3.5 18h11"/><path d="M17 12h4M19.5 9.5 21 12l-1.5 2.5"/>',
    'column_median': '<path d="M6 3.5v11M10 3.5v11M14 3.5v11M18 3.5v11"/><path d="M12 17v4" stroke-dasharray="1.4 1.4"/>'
                     '<path d="M8 19h8"/>',
    'column_mean': '<path d="M6 3.5v11M10 3.5v11M14 3.5v11M18 3.5v11"/><path d="M12 17v4M9.5 19.5 12 21l2.5-1.5"/>',
    'line_poly': '<circle cx="5" cy="15" r="1"/><circle cx="9" cy="9" r="1"/><circle cx="14" cy="8" r="1"/>'
                 '<circle cx="19" cy="13" r="1"/><path d="M3.5 18c3-11 13-12 17-3"/>',
    'polynomial_2d': '<path d="M3.5 8c5-3 12-3 17 0M3.5 13c5-3 12-3 17 0M3.5 18c5-3 12-3 17 0"/>'
                     '<path d="M7 6.5v10M12 5v10M17 6.5v10"/>',
    # --- correct scan lines
    'median_scar': '<path d="M3.5 6h17M3.5 10h17M3.5 18h17"/><path d="M3.5 14h5M15.5 14h5"/>'
                   '<path d="M8.5 15.5h7" stroke-dasharray="1.6 1.6"/><path d="M10.5 12.5l3 0"/>',
    'median_difference': '<path d="M3.5 7h17M3.5 17h17"/><path d="M8 9.5v5M6.5 13 8 14.5 9.5 13M16 14.5v-5'
                         'M14.5 11 16 9.5l1.5 1.5"/>',
    'median_difference_columns': '<path d="M7 3.5v17M17 3.5v17"/><path d="M9.5 8h5M13 6.5l1.5 1.5-1.5 1.5'
                                 'M14.5 16h-5M11 14.5 9.5 16l1.5 1.5"/>',
    'despike': '<path d="M3 15h6l1.5-10 1.5 10h9"/><path d="M8 4l8 8" />',
    'remove_stripes': '<path d="M3.5 7h17M3.5 12h17M3.5 17h17"/><path d="M5 20.5 19 3.5"/>',
    # --- filters
    'gaussian': '<path d="M3.5 19.5h17"/><path d="M3.5 19c3.5 0 4.5-13 8.5-13s5 13 8.5 13"/>',
    'median_filter': '<rect x="4" y="4" width="16" height="16" rx="1.5"/><path d="M9.3 4v16M14.7 4v16M4 9.3h16M4 14.7h16"/>'
                     '<path d="M10.8 12h2.4"/>',
    'mean_filter': '<rect x="4" y="4" width="16" height="16" rx="1.5"/><path d="M9.3 4v16M14.7 4v16M4 9.3h16M4 14.7h16"/>'
                   '<path d="M10.8 11h2.4M10.8 13h2.4"/>',
    'minimum_filter': '<rect x="4" y="4" width="16" height="16" rx="1.5"/><path d="M9.3 4v16M14.7 4v16M4 9.3h16M4 14.7h16"/>'
                      '<path d="M10.6 11.3 12 13l1.4-1.7"/>',
    'maximum_filter': '<rect x="4" y="4" width="16" height="16" rx="1.5"/><path d="M9.3 4v16M14.7 4v16M4 9.3h16M4 14.7h16"/>'
                      '<path d="M10.6 12.7 12 11l1.4 1.7"/>',
    'highpass': '<path d="M3.5 20.5V4M3.5 20.5h17"/><path d="M5 18c4 0 4-11 8-11h7"/>',
    'unsharp': '<path d="M3.5 17h6l1-2 1.5 0V7.5l1.5-1h7"/><path d="M3.5 19.5h17" stroke-dasharray="1.6 1.8"/>',
    'dog': '<path d="M3.5 19.5h17"/><path d="M3.5 19c3.5 0 4.5-13 8.5-13s5 13 8.5 13"/>'
           '<path d="M3.5 19c5 0 5-6 8.5-6s3.5 6 8.5 6" stroke-dasharray="1.6 1.6"/>',
    'laplace': '<path d="M4 6h16L12 19.5z"/><path d="M12 6l0 0"/>',
    'sobel': '<rect x="3.5" y="3.5" width="17" height="17" rx="2"/><path d="M12 3.5v17"/>'
             '<path d="M6 8h3M6 12h3M6 16h3" />',
    # --- transforms / arithmetic
    'invert': '<path d="M3.5 12h17" stroke-dasharray="1.6 1.8"/><path d="M4 8c3-4 6-4 8 0s5 4 8 0"/>'
              '<path d="M4 16c3 4 6 4 8 0s5-4 8 0"/>',
    'absolute': '<path d="M3.5 12h17" stroke-dasharray="1.6 1.8"/><path d="M4 5l8 7 8-7"/>',
    'square': '<path d="M3.5 20.5h17"/><path d="M4 5c2.5 9 4.5 15.5 8 15.5S17.5 14 20 5"/>',
    'sqrt': '<path d="M3.5 20.5V4M3.5 20.5h17"/><path d="M3.5 20.5C4.5 12 9 8.5 20 7"/>',
    'multiply': '<path d="M6 6l12 12M18 6 6 18"/>',
    'add': '<path d="M12 5v14M5 12h14"/>',
    'clip': '<path d="M3.5 6h17M3.5 18h17" stroke-dasharray="1.6 1.8"/><path d="M3.5 12l2.5-6h4l2 6 2 6h4l2.5-6"/>',
    'threshold': '<path d="M3.5 20.5V4M3.5 20.5h17"/><path d="M3.5 17h8V7h9"/>',
}


def register():
    """Add the icons to the app's icon set (idempotent)."""
    from . import appearance
    for key, path in TOOL_ICONS.items():
        if path:
            appearance.ICONS.setdefault(f'tool-{key}', path)
    for key, path in PROCESS_ICONS.items():
        appearance.ICONS.setdefault(f'proc-{key}', path)
    # The molecule button uses the new molecule drawing too.
    appearance.ICONS['molecule'] = TOOL_ICONS['molecules']


def tool_icon_name(identifier: str) -> str:
    if identifier == 'hand':
        return 'hand'
    return f'tool-{identifier}'


def process_icon_name(operation: str) -> str:
    return f'proc-{operation}'
