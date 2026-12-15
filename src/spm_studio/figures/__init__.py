"""Editable figures: what scripts plot, restyled, combined, annotated and exported inside SPM Studio.

* ``model``     the figure document (plain JSON: page, objects back to front, arrays) — no Qt, no Matplotlib
* ``capture``   a Matplotlib figure -> document (runs in the script process)
* ``verify``    is the document the figure? (drawn again and compared; else the figure is kept as a picture)
* ``presets``   named looks (personalisation folder ``figure_presets``)
* ``mplqt``     a Matplotlib renderer that paints with QPainter: one drawing for the screen and for every file
* ``panels``    a plot of the document -> a cached picture + where each of its parts is (for the mouse)
* ``paint``     every object and the whole page with QPainter; export to SVG, PDF, PNG, JPG
* ``layout``    putting things on a page: scans, pictures, other figures, grids, insets, panel letters
* ``pipeline``  after a script run: Auto on (restyle and write) or Auto off (open the editor)
* ``panel``     the Figures row of the script panel (Auto switch, preset)
* ``scene``, ``inspector``, ``studio``   the Figure editor: canvas, properties, window

Lengths are millimetres on the page; text sizes and line widths are points. Guide: ``docs/FIGURES.md``.
"""
