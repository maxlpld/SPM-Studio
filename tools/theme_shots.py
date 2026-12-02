#!/usr/bin/env python3
"""Screenshots and a fit audit of SPM Studio's main screens under its themes (offscreen, disposable folders).

    python tools/theme_shots.py docs/themes                     # every built-in theme
    python tools/theme_shots.py OUT --themes imperial,rebel [--tag after] [--only main,settings]

Screens: main window (empty and with a scan), scan view, export panel, LaTeX and presentation editors, settings,
Theme Studio, the AI panel (Agent Hub, docked), and Agent Hub's calendar and to-do windows (they follow the theme
through the host bridge). (From the private beta's Clean-theme tool, v0.0.25.)

The audit (``audit.json`` next to the pictures) lists, per screen: labels and buttons whose text does not fit
(clipped), rows whose buttons, fields and lists differ in height, and widgets that reach outside their window.
SPM Studio: ``SPM_STUDIO_SRC=<checkout>/src`` or the installed package.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def setup_env(tmp: Path):
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    for name in ('XDG_CONFIG_HOME', 'XDG_DATA_HOME', 'XDG_CACHE_HOME'):
        os.environ[name] = str(tmp / name.lower())
    os.environ.update(HOME=str(tmp / 'home'), SPM_STUDIO_NO_UPDATE_CHECK='1', SPM_STUDIO_AUTOMATED='1',
                      SPM_STUDIO_NO_ONBOARDING='1', SPM_STUDIO_BETA_API='http://127.0.0.1:9',
                      SPM_STUDIO_USE_GH_CLI='0', AGENT_HUB_DATA=str(tmp / 'agent-hub'),
                      AGENT_HUB_NO_AUTO_REFRESH='1', PYTHON_KEYRING_BACKEND='keyring.backends.fail.Keyring',
                      SPM_STUDIO_NO_STANDALONE_HUB='1')
    (tmp / 'home').mkdir(parents=True, exist_ok=True)
    if os.environ.get('SPM_STUDIO_SRC'):
        sys.path.insert(0, os.environ['SPM_STUDIO_SRC'])
    sys.path.insert(0, str(ROOT / 'src'))


def audit(top) -> dict:
    """Clipped text, uneven rows and overflow inside one top-level widget (visible widgets only)."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import (QAbstractButton, QAbstractSpinBox, QComboBox, QHBoxLayout, QLabel, QLineEdit,
                                   QPushButton, QToolButton, QWidget)
    found = {'clipped': [], 'uneven_rows': [], 'overflow': []}
    win = top.rect()
    for w in top.findChildren(QWidget):
        if not w.isVisible() or w.width() < 4 or w.height() < 4:
            continue
        name = w.objectName() or type(w).__name__
        if isinstance(w, QLabel) and w.text() and not w.wordWrap() and w.pixmap().isNull():
            if w.sizeHint().width() > w.width() + 2:
                found['clipped'].append(f'label {name}: "{w.text()[:50]}" needs {w.sizeHint().width()} px, has '
                                        f'{w.width()}')
        if isinstance(w, QLabel) and w.wordWrap() and w.text():
            need = w.heightForWidth(w.width())
            if need > w.height() + 2:
                found['clipped'].append(f'wrapped label {name}: "{w.text()[:50]}" needs {need} px high, has '
                                        f'{w.height()}')
        icon_only = isinstance(w, QToolButton) and w.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonIconOnly
        if isinstance(w, QAbstractButton) and w.text() and not icon_only and w.sizeHint().width() > w.width() + 2:
            found['clipped'].append(f'button {name}: "{w.text()[:40]}" needs {w.sizeHint().width()} px, has '
                                    f'{w.width()}')
        if isinstance(w, QComboBox) and w.currentText():
            need = w.fontMetrics().horizontalAdvance(w.currentText()) + 34      # text + padding + arrow
            if need > w.width() + 2:
                found['clipped'].append(f'list {name}: "{w.currentText()[:40]}" needs about {need} px, has '
                                        f'{w.width()}')
        if w.objectName() == 'headerScroll':
            inner = w.widget().sizeHint().width() if w.widget() is not None else 0
            if inner > w.viewport().width() + 2:
                found['overflow'].append(f'the header needs {inner} px, has {w.viewport().width()}')
        tl = w.mapTo(top, w.rect().topLeft())
        if tl.x() + w.width() > win.width() + 2 and not w.parentWidget().inherits('QAbstractScrollArea') and \
                not w.parentWidget().inherits('QScrollArea'):
            found['overflow'].append(f'{name} reaches {tl.x() + w.width() - win.width()} px past the right edge')
    controls = (QPushButton, QComboBox, QLineEdit, QAbstractSpinBox)
    for w in [top] + top.findChildren(QWidget):
        lay = w.layout() if w.isVisible() else None
        layouts = [lay] if lay is not None else []
        while layouts:
            lay = layouts.pop()
            items = [lay.itemAt(i) for i in range(lay.count())]
            layouts += [i.layout() for i in items if i.layout() is not None]
            if not isinstance(lay, QHBoxLayout):
                continue
            row = [i.widget() for i in items if i.widget() is not None and i.widget().isVisible() and
                   (isinstance(i.widget(), controls) or (isinstance(i.widget(), QToolButton) and i.widget().text()
                                                         and not i.widget().autoRaise()))]
            heights = sorted({c.height() for c in row})
            if len(row) > 1 and heights[-1] - heights[0] > 2:
                found['uneven_rows'].append(', '.join(f'{c.objectName() or type(c).__name__}={c.height()}'
                                                      for c in row)[:200])
    return found


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    out = Path(argv[0]).resolve()
    sys.path.insert(0, str(ROOT / 'src'))
    from spm_studio.shared.design_system import BUILTIN
    themes = argv[argv.index('--themes') + 1].split(',') if '--themes' in argv else list(BUILTIN)
    tag = argv[argv.index('--tag') + 1] if '--tag' in argv else ''
    only = argv[argv.index('--only') + 1].split(',') if '--only' in argv else []
    out.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix='theme-shots-'))
    setup_env(tmp)
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QMessageBox
    app = QApplication.instance() or QApplication(['theme-shots'])
    app.setApplicationName('SPM Studio')
    app.setOrganizationName('SPM Studio')
    for name in ('question', 'information', 'warning'):
        setattr(QMessageBox, name, staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))
    from spm_studio.ui.main_window import MainWindow
    win = MainWindow()
    win.resize(1440, 900)
    win.show()
    results, failures = {}, []

    def pump(seconds=.3):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            app.processEvents()
            time.sleep(.01)

    def close_modals():
        widget = app.activeModalWidget()
        if widget is not None:
            widget.close()
    watchdog = QTimer()
    watchdog.timeout.connect(close_modals)
    watchdog.start(2000)

    pump(1)

    def use(theme):
        win._apply_theme(theme)
        pump(.5)

    def shot(theme, screen, widget=None):
        pump(.4)
        widget = widget or win
        name = f'{tag + "-" if tag else ""}{screen}-{theme}'
        if widget is win and win.size().width() != 1440:
            win.resize(1440, 900)
            pump(.3)
        widget.grab().save(str(out / f'{name}.png'))
        results[name] = audit(widget)
        print('shot', name, {k: len(v) for k, v in results[name].items()}, flush=True)

    def step(name, fn):
        if only and name not in only:
            return
        try:
            fn()
        except Exception:
            failures.append(name)
            print(f'FAILED {name}\n{traceback.format_exc()}', flush=True)

    def load_scan():
        if win.scan is not None:
            return
        from spm_studio.tutorial import dataset
        folder = dataset.prepare_workspace()
        win._load_file(str(folder / dataset.MAIN))
        end = time.monotonic() + 40
        while win.scan is None and time.monotonic() < end:
            pump(.1)
        pump(1.2)

    for theme in themes:
        def main_empty():
            use(theme)
            shot(theme, '01-main-empty')

        def main_scan():
            load_scan()
            use(theme)
            shot(theme, '02-main-scan')
            shot(theme, '03-scan-view', win.viewer.parentWidget() if hasattr(win, 'viewer') else win)

        def export_panel():
            load_scan()
            from spm_studio.ui.export_dialog import PublicationDialog
            use(theme)
            d = PublicationDialog(win.scan, {}, selected_channel=list(win.scan.channels)[0], parent=win)
            d.resize(1280, 820)
            d.show()
            shot(theme, '04-export', d)
            d.close()

        def editors():
            use(theme)
            from spm_studio.documents import deck, latex_project, templates
            folder = tmp / f'docs-{theme}'
            folder.mkdir(exist_ok=True)
            try:
                project = latex_project.create_project(folder, 'Paper', templates.find('latex', 'Article').path)
            except Exception:
                project = latex_project.create_project(folder, 'Paper')
            for screen, doc in (('05-latex', win.documents.open_latex(project)),
                                ('06-slides', win.documents.open_slides(deck.create_project(folder, 'Talk')))):
                pump(1.5)
                doc.resize(1280, 800)
                shot(theme, screen, doc)
                doc.close()

        def settings():
            use(theme)
            from spm_studio.ui.settings_dialog import SettingsDialog
            d = SettingsDialog(win)
            d.resize(980, 700)
            d.show()
            for key in ('general', 'appearance', 'library'):
                try:
                    d.show_page(key)
                except Exception:
                    continue
                shot(theme, f'07-settings-{key}', d)
            d.close()

        def theme_studio():
            use(theme)
            try:
                from spm_studio import theme_studio as public_studio
                studio = public_studio.instance() or public_studio.install(win)
            except Exception:
                studio = None
            target = studio.open() if studio is not None else None
            if target is not None:
                target.resize(1180, 760)
                shot(theme, '08-theme-studio', target)
                target.close()

        def ai_panel():
            use(theme)
            win.ai_dock.open_panel()
            pump(1.5)
            core = win.ai_dock.core
            if not core.store.chats() if hasattr(core.store, 'chats') else False:
                chat = core.store.new_chat(project='scripts', title='Fit the lattice of scan 0024')
                core.store.add_message(chat['id'], 'user', 'Fit the lattice of scan 0024.')
                core.chatsChanged.emit()
            shot(theme, '09-ai-panel')
            win.ai_dock.close_panel()

        def organizer():
            use(theme)
            from agent_hub.organizer import shared
            from agent_hub.ui.organizer.windows import open_window
            import datetime as dt
            org = shared()
            if not org.calendar.events():
                today = dt.date.today()
                monday = today - dt.timedelta(days=today.weekday())
                org.create_event({'title': 'Group meeting', 'start': f'{monday}T10:00:00', 'end': f'{monday}T11:00:00',
                                  'rrule': 'FREQ=WEEKLY', 'kind': 'meeting',
                                  'conference': 'https://meet.google.com/abc-defg-hij'})
                org.create_event({'title': 'Beamtime', 'start': str(monday + dt.timedelta(days=2)), 'all_day': True,
                                  'end': str(monday + dt.timedelta(days=4))})
                org.add_task({'title': 'Send the STM images', 'due': f'{monday + dt.timedelta(days=1)}T09:00',
                              'tags': ['lab']})
                org.add_task({'title': 'Order tips', 'tags': ['admin']})
            for screen, which in (('10-calendar', 'calendar'), ('11-todo', 'todo')):
                w = open_window(which, parent=win, organizer=org)
                w.resize(1280, 820)
                if which == 'todo':
                    w.select_view('all')
                shot(theme, screen, w)
                w.close()

        for name, fn in (('main', main_empty), ('scan', main_scan), ('export', export_panel), ('editors', editors),
                         ('settings', settings), ('theme-studio', theme_studio), ('ai', ai_panel),
                         ('organizer', organizer)):
            step(name, fn)
    (out / f'audit{"-" + tag if tag else ""}.json').write_text(json.dumps(results, indent=1), encoding='utf8')
    print('FAILED STEPS:', failures or 'none', flush=True)
    sys.stdout.flush()
    os._exit(0)


if __name__ == '__main__':
    raise SystemExit(main())
