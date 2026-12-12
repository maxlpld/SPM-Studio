"""Settings › Documents: Overleaf, templates, and where the LaTeX and presentation editors went (Mona, v0.0.36)."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QGroupBox, QVBoxLayout, QHBoxLayout, QLineEdit, QPushButton, QListWidget,
                               QListWidgetItem, QLabel, QWidget)

from spm_studio.documents import settings as doc_settings, overleaf
from .common import run_in_thread


def build_page(dialog):
    """Return the page widget; ``dialog`` is the SettingsDialog (for its helpers and main window)."""
    window = dialog.window_
    conf = doc_settings.load()
    page, layout = dialog._page('Documents', 'Write papers and talks next to your scans: in Mona (LaTeX and '
                                             'Presentations pages), which receives figures directly from Export, '
                                             'and on Overleaf.')

    def changed(**values):
        doc_settings.save(values)
        try:
            window.refresh_document_buttons()
        except Exception:
            pass
        # v0.0.21: the assistant reads the editors' instructions with every new message (nothing to restart)

    # ---------------------------------------------------------------- v0.0.36: in Mona
    box = QGroupBox('LaTeX, presentations, to-do list')
    v = QVBoxLayout(box)
    moved = QLabel('The LaTeX editor, the presentation editor (with the same options as before), the calendar and '
                   'the to-do list are pages of Mona, the AI assistant app: they work on every device, also your '
                   'phone, and Mona can write and correct your documents. Export sends figures straight into them, '
                   'and your projects of SPM Studio were copied there the first time both were linked (the '
                   'originals are unchanged). Your LaTeX and presentation templates (Settings › Library) are '
                   'Mona\'s templates too.')
    moved.setObjectName('hint')
    moved.setWordWrap(True)
    v.addWidget(moved)
    open_mona = QPushButton('Open Mona')
    open_mona.setObjectName('DocumentsOpenMonaV0036')
    open_mona.clicked.connect(lambda: getattr(window, 'open_mona', lambda: None)())
    dialog._action_row(v, 'Mona', 'Its LaTeX, Presentations, Calendar and To-do pages.', open_mona)
    layout.addWidget(box)

    # ---------------------------------------------------------------- Overleaf
    box = QGroupBox('Overleaf')
    v = QVBoxLayout(box)
    intro = QLabel('SPM Studio sends figures to Overleaf and syncs whole projects through Overleaf\'s Git '
                   'integration. Create a token on Overleaf: Account Settings › Git integration › Generate token '
                   '(needs an Overleaf plan with Git integration — many universities provide one — or Overleaf '
                   'Server Pro). Git must be installed' + ('' if overleaf.git_executable() else
                                                          ' (not found on this computer: https://git-scm.com)') + '.')
    intro.setObjectName('hint')
    intro.setWordWrap(True)
    v.addWidget(intro)
    server = QLineEdit(conf['overleaf_server'])
    server.editingFinished.connect(lambda: changed(overleaf_server=server.text().strip() or overleaf.DEFAULT_SERVER))
    dialog._action_row(v, 'Server', 'https://www.overleaf.com, or the address of your institution\'s Overleaf.', server)
    token_row = QWidget()
    th = QHBoxLayout(token_row)
    th.setContentsMargins(0, 0, 0, 0)
    token = QLineEdit()
    token.setEchoMode(QLineEdit.EchoMode.Password)
    token.setPlaceholderText('olp_…' if not overleaf.get_token() else 'saved — paste a new one to replace it')
    save_token = QPushButton('Save')
    forget = QPushButton('Remove')
    forget.setProperty('destructive', True)
    th.addWidget(token, 1)
    th.addWidget(save_token)
    th.addWidget(forget)
    dialog._action_row(v, 'Git token', 'Kept in the system keyring (or a private file of your account).', token_row)
    state = QLabel('Token saved.' if overleaf.get_token() else 'No token yet.')
    state.setObjectName('hint')
    state.setWordWrap(True)
    v.addWidget(state)

    def store():
        if not token.text().strip():
            return
        where = overleaf.set_token(token.text().strip())
        token.clear()
        token.setPlaceholderText('saved — paste a new one to replace it')
        state.setText('Token ' + where + '.')

    def remove():
        overleaf.set_token('')
        state.setText('Token removed.')
        token.setPlaceholderText('olp_…')
    save_token.clicked.connect(store)
    forget.clicked.connect(remove)

    projects = QListWidget()
    projects.setObjectName('OverleafProjectsV008')
    projects.setMaximumHeight(140)

    def fill():
        projects.clear()
        for entry in doc_settings.load()['overleaf_projects']:
            item = QListWidgetItem(f"{entry.get('name') or entry['id']}   —   {entry.get('url', entry['id'])}")
            item.setData(Qt.ItemDataRole.UserRole, entry['id'])
            projects.addItem(item)
    fill()
    v.addWidget(QLabel('Projects'))
    v.addWidget(projects)
    row = QHBoxLayout()
    add = QPushButton('Add project…')
    rem = QPushButton('Remove')
    test = QPushButton('Test connection')
    row.addWidget(add)
    row.addWidget(rem)
    row.addStretch(1)
    row.addWidget(test)
    v.addLayout(row)

    def add_project():
        from .send_dialog import add_overleaf_project
        if add_overleaf_project(dialog):
            fill()
            try:
                window.refresh_document_buttons()
            except Exception:
                pass

    def remove_project():
        item = projects.currentItem()
        if item is None:
            return
        key = item.data(Qt.ItemDataRole.UserRole)
        doc_settings.save({'overleaf_projects': [p for p in doc_settings.load()['overleaf_projects'] if p['id'] != key]})
        fill()

    def test_connection():
        item = projects.currentItem() or (projects.item(0) if projects.count() else None)
        if item is None:
            state.setText('Add a project first.')
            return
        if not overleaf.get_token():
            state.setText('Save a Git token first.')
            return
        key = item.data(Qt.ItemDataRole.UserRole)
        state.setText('Testing…')
        test.setEnabled(False)

        def done(result, error):
            test.setEnabled(True)
            state.setText(('✓ ' + result) if not error else ('✗ ' + error))
        run_in_thread(lambda: overleaf.OverleafClient().test(key), done, dialog)
    add.clicked.connect(add_project)
    rem.clicked.connect(remove_project)
    test.clicked.connect(test_connection)
    layout.addWidget(box)

    # ---------------------------------------------------------------- guides
    box = QGroupBox('Templates')
    v = QVBoxLayout(box)
    b = QPushButton('LaTeX templates…')
    b.clicked.connect(lambda: (dialog.show_page('library'), _select_kind(dialog, 'latex_templates')))
    dialog._action_row(v, 'LaTeX templates', 'Import, create, edit and share — Settings › Library.', b)
    b = QPushButton('Presentation templates…')
    b.clicked.connect(lambda: (dialog.show_page('library'), _select_kind(dialog, 'slide_templates')))
    dialog._action_row(v, 'Presentation templates', 'Import, create, edit and share — Settings › Library.', b)
    layout.addWidget(box)
    layout.addStretch(1)
    return page


def _select_kind(dialog, kind):
    index = dialog.kind_combo.findData(kind)
    if index >= 0:
        dialog.kind_combo.setCurrentIndex(index)
