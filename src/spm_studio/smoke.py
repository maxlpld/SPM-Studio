"""Installer self-test (``python -m spm_studio --smoke-test``), offscreen, disposable dirs.

Exercises the parts most likely to break on a new machine: every bundled theme,
the main menus, the AI panel and its Connections window, the Results options, the
Export-panel renderer used by the lattice / molecule figures (SVG, PDF, PNG) and the
figure system (capture, preset, export, Figure editor).
Nothing touches the user's data; no network, no hardware, no AI provider.
"""
from __future__ import annotations
import sys
import tempfile
import traceback
from pathlib import Path

import numpy as np


def _check(name, fn, failures):
    try:
        fn()
        print(f'SMOKE ok    {name}', flush=True)
    except Exception:
        failures.append(name)
        print(f'SMOKE FAIL  {name}\n{traceback.format_exc()}', file=sys.stderr, flush=True)


def run(win) -> int:
    from PySide6.QtWidgets import QApplication
    failures = []
    app = QApplication.instance()

    def themes():
        from spm_studio.core import paths
        names = [p.stem for p in sorted((paths.customization_dir() / 'themes').glob('*.json'))]
        assert 'the_grid' in names and 'porcelain' in names, names
        for name in names + ['the_grid']:
            win._apply_theme(name)
            app.processEvents()

    def menus():
        titles = [a.text().replace('&', '') for a in win.menuBar().actions()]
        for wanted in ('File', 'Scan', 'Selection', 'Analysis', 'View', 'Settings', 'Help'):
            assert wanted in titles, titles
        assert win._theme_menu.actions(), 'theme menu empty'
        # v0.0.5: the menus only carry the shortcuts; the bar itself is hidden.
        assert not win.menuBar().isVisible(), 'menu bar should be hidden'
        assert win.windowTitle() == 'SPM Studio', win.windowTitle()
        assert not win.settings_button.icon().isNull(), 'gear button has no icon'

    def settings():
        from spm_studio.ui.settings_dialog import SettingsDialog, PAGES
        from spm_studio.core import paths
        dialog = SettingsDialog(win)
        for key, _label, _icon in PAGES:
            dialog.show_page(key); app.processEvents()
        for index in range(dialog.kind_combo.count()):
            dialog.kind_combo.setCurrentIndex(index); app.processEvents()
            assert dialog.items.count() > 0, dialog.kind_combo.itemData(index)
        dialog.close(); dialog.deleteLater()
        for folder in ('profiles', 'export_presets', 'themes', 'colormaps', 'plot_styles', 'shortcuts',
                       'figure_presets'):
            assert (paths.customization_dir() / folder / 'README.md').is_file(), folder
        assert (paths.scripts_dir() / 'README.md').is_file()
        assert not (paths.customization_dir() / 'profiles' / 'KPFM_v7.json').exists()
        win.log_dock.show(); app.processEvents()
        assert win.log_dock.spm_close_button.width() >= 26
        win.log_dock.hide()

    def live_tools():
        from spm_studio.core import paths
        folder = paths.scripts_dir() / 'smoke_hello_tool'
        folder.mkdir(exist_ok=True)
        (folder / 'module.json').write_text('{"api_version":"1.0","id":"smoke_hello_tool","name":"Smoke hello",'
            '"version":"1.0.0","description":"self-test","category":"Examples","mode":"analysis",'
            '"status":"experimental","entrypoint":"module:run","interaction":"none",'
            '"snapshot_channels":"selected","requires":[],"parameters":{}}')
        (folder / 'module.py').write_text('def run(ctx):\n    ctx.log("hello")\n')
        win._check_scripts_folder(); win._check_scripts_folder()
        assert 'smoke_hello_tool' in win.modules, 'new tool not detected live'
        import shutil
        shutil.rmtree(folder)
        from spm_studio.ai import platform_util
        from spm_studio.ui.update_dialog import UpdateDialog
        upd = UpdateDialog(win, {'repository': 'owner/repo', 'current': '0.0.1', 'latest': '9.9.9', 'tag': 'v9.9.9',
                                 'update': True, 'url': '', 'archive': '', 'source': 'releases',
                                 'notes': [{'version': '9.9.9', 'notes': '- smoke', 'published': ''}]})
        upd._set_progress(40, 'Installing'); upd._toggle_details(True); upd._toggle_details(False)
        app.processEvents()
        upd.close(); upd.deleteLater()
        assert platform_util.hardware()['os']

    def options():
        from spm_studio.ui.plot_options import PlotOptions, script_formats
        dialog = PlotOptions(win, win.settings)
        dialog.close(); dialog.deleteLater()
        assert script_formats(win.settings)

    def script_figures():
        from spm_studio.core.script_figures import export_scan_figure, scan_display_style
        rng = np.random.default_rng(1)
        data = rng.normal(size=(80, 96))
        cfg = {'schema_version': 1, 'viewer_config': {'enabled': True, 'channels': {'Z': {
            'colormap': 'viridis', 'range_mode': 'percentile', 'low': 1., 'high': 99., 'gamma': 1.,
            'scale_bar': True, 'colorbar': True, 'title': 'Z'}}}}
        style = scan_display_style(cfg, 'Z')
        assert style.colormap == 'viridis'
        lattice = {'basis_local_nm': [[1.0, 0.5], [0.0, 0.86]], 'gamma_deg': 60.0,
                   'roi_geometry': {'size_nm': [9.6, 8.0]}, 'vector_colors': ['#16d8f5', '#fbb748'],
                   'vector_legend_corner': 'top_left'}

        def decorate(painter, rect):
            from PySide6.QtGui import QColor
            painter.fillRect(rect.adjusted(rect.width() * .45, rect.height() * .45,
                                           -rect.width() * .45, -rect.height() * .45), QColor('#ff3355'))
        with tempfile.TemporaryDirectory() as tmp:
            scan = Path(tmp) / 'synthetic.sxm'
            scan.write_bytes(b'smoke')
            out = export_scan_figure(Path(tmp) / 'figure', scan_path=scan, data=data, size_nm=(9.6, 8.0),
                                     channel='Z', unit='m', plot_config=cfg, formats=('svg', 'pdf', 'png'),
                                     style=style, lattice=lattice, decorate=decorate)
            assert [p.suffix for p in out] == ['.svg', '.pdf', '.png'], out
            assert all(p.is_file() and p.stat().st_size > 500 for p in out)
            assert '<svg' in out[0].read_text(encoding='utf8', errors='replace')[:2000]

    def results_view():
        from spm_studio.ui.result_view import _render_svg
        with tempfile.TemporaryDirectory() as tmp:
            svg = Path(tmp) / 'x.svg'
            svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 10"><rect width="20" height="10" fill="red"/></svg>')
            image = _render_svg(svg, 200)
            assert image.width() == 200

    def documents():
        # Exported figures can go straight to an Overleaf project; the templates are part of the personalisation
        from spm_studio.core import paths
        from spm_studio.documents import templates
        assert templates.find('latex', 'Article') is not None and templates.find('slides', 'Clean_Light') is not None
        for folder in ('latex_templates', 'presentation_templates'):
            assert (paths.customization_dir() / folder / 'README.md').is_file(), folder
        assert win.documents.windows() == [] and win.documents.close_all()
        from spm_studio.documents.ui.send_dialog import SendDialog
        dialog = SendDialog(win.documents, win)
        assert dialog.folder_box is not None and dialog.overleaf_box is None     # no Overleaf project in the smoke test
        dialog.close(); dialog.deleteLater()

    def spectroscopy_composer():
        # v0.0.10: one composer for every spectroscopy method, polylines, parameter box.
        from spm_studio.ui.bias_figure_composer import create_tool
        from spm_studio.core import spectroscopy_methods as sm
        composer = create_tool(win, {'root': Path.home(), 'output_dir': Path(tempfile.gettempdir())})
        composer.show(); app.processEvents()
        for key in sm.METHODS:
            composer.method.setCurrentIndex(composer.method.findData(key)); app.processEvents()
            assert composer.project['options']['method'] == key, key
        composer.redraw_timer.stop()
        composer.close(); composer.deleteLater(); app.processEvents()
        from spm_studio.ui.image_view import ImageView
        from spm_studio.core.models import ROI
        view = ImageView(); view.tool = 'line'
        view.extra_rois = [ROI('line', ((1., 1.), (5., 1.)))]
        assert view.segment_angles([(0, 0), (1, 0), (1, 1)]) == (-90.0, -90.0)
        from spm_studio.ui.parameter_box_dialog import ParameterBoxDialog
        from types import SimpleNamespace
        dialog = ParameterBoxDialog(SimpleNamespace(path=Path('x.sxm'), metadata={'header': {'BIAS': '1'}},
                                                    channels={'Z': None}), 'Z', None, win)
        assert dialog.state()['keys'] == ['bias']
        dialog.close(); dialog.deleteLater()

    def tutorial_and_beta():
        # v0.0.13: the guided tour starts, Esc-equivalent stop releases it; the new Settings pages build.
        from spm_studio.tutorial import dataset
        assert all(dataset.verify().values()), 'bundled tutorial scans damaged'
        win.start_tutorial(0)
        app.processEvents()
        assert win.tutorial.active and win.tutorial.callout.isVisible()
        win.tutorial.stop('escape')
        app.processEvents()
        assert not win.tutorial.active
        from spm_studio.ui.settings_dialog import SettingsDialog
        dialog = SettingsDialog(win, 'beta')
        for key in ('updates', 'tutorials', 'beta'):
            assert key in dialog._page_keys
        dialog.close(); dialog.deleteLater()

    def print3d():
        # v0.0.12: the 3D print tool opens and closes cleanly.
        win.open_print3d()
        app.processEvents()
        dialog = win._print3d_dialog
        assert dialog is not None
        dialog.update_preview()            # no scan open: a message, no exception
        dialog.close()
        app.processEvents()

    def ai_panel():
        # The AI panel is SPM Studio's own: the button shows the stars only, nothing of the panel is loaded before the
        # first click, and nothing is connected until the user connects an AI (no network here).
        import os
        os.environ['SPM_ASSISTANT_NO_AUTO_REFRESH'] = '1'
        from spm_studio.core import paths
        button = win.ai_toolbar_button
        assert button.isVisibleTo(win) and button.text() == '' and not button.icon().isNull()
        assert win.ai_dock is None
        dock = win.open_ai_assistant()
        app.processEvents()
        assert dock.is_open() and button.isChecked()
        core = win.ai_core
        assert [p['name'] for p in core.store.projects()] == ['Scripts', 'Personalisation']
        from spm_studio.assistant import projects
        scripts = core.store.project_by_name('Scripts')
        assert projects.folder_of(scripts) == paths.scripts_dir()
        # The instructions are UTF-8 text. Without an explicit encoding, Windows users with a cp1252 locale would
        # fail on perfectly valid Unicode punctuation.
        told = projects.instructions(scripts, True, 'Test')
        assert str(paths.scripts_dir()) in told and told.encode('utf-8')
        chat = dock.assistant.new_chat(project='scripts')
        panel = dock.assistant.panels[chat['id']]
        panel.input.setPlainText('hello')
        app.processEvents()
        from spm_studio.assistant.ui.dialogs import ConnectionsDialog
        dialog = ConnectionsDialog(core, win)
        dialog.show(); app.processEvents()
        dialog.close(); dialog.deleteLater()
        win.toggle_ai_assistant()
        app.processEvents()
        assert not dock.is_open() and not button.isChecked()

    def figures():
        # v0.0.39: a plot is captured, checked against itself, restyled with a preset, written and opened in the
        # Figure editor; the Figures row is at the top of the script panel.
        assert win.module_panel.layout().itemAt(0).widget() is win.module_panel.figures
        try:
            import matplotlib
        except ImportError:                      # installed without the analysis extra: scripts draw no plots then
            return
        matplotlib.use('Agg')
        from matplotlib.figure import Figure
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from spm_studio.figures import capture, layout, model, paint, pipeline, presets, studio, verify
        fig = Figure(figsize=(4, 3))
        FigureCanvasAgg(fig)
        ax = fig.add_subplot()
        ax.plot([0, 1, 2], [0, 1, 4], label='curve')
        ax.set_xlabel('x (nm)')
        ax.legend()
        document = capture.from_figure(fig, 'smoke')
        assert verify.check(fig, document) == '', verify.check(fig, document)
        assert 'Paper' in presets.names() and (presets.folder() / 'thesis.json').is_file()
        layout.apply_preset(document, presets.load('Presentation'))
        with tempfile.TemporaryDirectory() as folder:
            written = paint.export_formats(document, Path(folder) / 'smoke', ['svg', 'pdf', 'png'], dpi=150)
            assert all(f.stat().st_size > 500 for f in written), written
            path = model.save(document, Path(folder) / 'smoke.spmfig')
            assert pipeline.is_editable(model.load(path))
            window = studio.FigureStudio()
            tab = window.open_file(path)
            app.processEvents()
            assert tab is not None and len(tab.scene.gfx) == len(document['items'])
            tab.scene.select([document['items'][0]['id']])
            app.processEvents()
            assert window.inspector.forms
            window.close(); window.deleteLater()
        app.processEvents()

    def data_and_workspace():
        # v0.0.39: Import reads a data file into a table; a formula, a fit and a plot work; a changed table and a
        # figure are kept in the workspace with their earlier state; Import and Resume are in the top bar.
        import json
        from spm_studio.core import datatable, workspace
        assert win.open_button.accessibleName() == 'Import' and win.resume_tool.accessibleName() == 'Resume'   # v0.0.42: icons only
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / 'spectrum.csv'
            source.write_text('Bias (V),Current (nA)\n' + '\n'.join(f'{i / 10},{2 * i / 10 + 1}' for i in range(30)))
            table = datatable.read_table(source)
            assert table.names() == ['Bias', 'Current'] and table.column('Current').unit == 'nA' and table.rows == 30
            table.add_column('G')
            table.set_formula('G', 'Current / max(Current)')
            assert abs(float(table.column('G').values[-1]) - 1.0) < 1e-12
            result = datatable.fit(table.column('Bias').values, table.column('Current').values, 'linear')
            assert abs(result['values'][0] - 2.0) < 1e-9 and abs(result['values'][1] - 1.0) < 1e-9
            store = workspace.Store(Path(folder) / 'Workspace')
            item = store.add('table', 'spectrum', datatable.dumps(datatable.read_table(source)))
            store.write(item['id'], datatable.dumps(table))
            workspace.writer().flush()
            again = datatable.from_document(json.loads(store.read(item['id'])))
            assert again.names() == ['Bias', 'Current', 'G'] and len(store.versions(item['id'])) == 1
            assert source.read_text().startswith('Bias (V)'), 'the imported file is never changed'
            try:
                import matplotlib  # noqa: F401
            except ImportError:
                return
            from spm_studio.figures import dataplot, verify
            fig, _notes = dataplot.figure(table, {'kind': 'line', 'x': 'Bias', 'y': ['Current'], 'fit': 'linear'})
            document, _notes = dataplot.build(table, {'kind': 'line', 'x': 'Bias', 'y': ['Current'], 'fit': 'linear'})
            assert verify.check(fig, document) == '', verify.check(fig, document)
            before = len(win.workbench.items)
            win.import_paths([str(source)])
            app.processEvents()
            assert len(win.workbench.items) == before + 1 and win.workbench.showing_data
            win.workbench.show_scans()
            win.workbench.items = win.workbench.items[:before]
            win.workbench.current_id = None
            win.workbench.refresh_list()
        app.processEvents()

    for name, fn in (('AI panel', ai_panel), ('figures', figures), ('data tables and workspace', data_and_workspace),
                     ('themes', themes), ('menus', menus), ('settings window', settings),
                     ('3D print', print3d), ('tutorial and beta', tutorial_and_beta),
                     ('spectroscopy composer', spectroscopy_composer),
                     ('results options', options), ('live tool detection', live_tools), ('export-panel figures', script_figures),
                     ('svg result preview', results_view), ('documents (Overleaf)', documents)):
        _check(name, fn, failures)
    print('SMOKE ' + ('FAILED: ' + ', '.join(failures) if failures else 'PASSED'), flush=True)
    _wait_for_threads(app)
    return 1 if failures else 0


def _wait_for_threads(app, timeout_ms=20000):
    """Let background QThreads (network checks started by the windows) finish before the app quits.

    Qt aborts the process ("QThread: Destroyed while thread is still running") when a running thread is
    deleted at exit; that crash says nothing about the app, so the smoke test waits for them first.
    """
    import gc
    from PySide6.QtCore import QThread
    threads = set()
    for widget in app.topLevelWidgets():
        threads.update(widget.findChildren(QThread))
    for obj in gc.get_objects():
        try:
            if isinstance(obj, QThread):
                threads.add(obj)
        except Exception:
            pass
    for thread in threads:
        try:
            if thread is not app.thread() and thread.isRunning():
                thread.wait(timeout_ms)
        except RuntimeError:          # already deleted on the C++ side
            pass
    app.processEvents()
