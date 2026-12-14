"""Settings › Documents: Overleaf (figures sent straight from Export) and the document templates."""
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
    page, layout = dialog._page('Documents', 'Send exported figures straight to your Overleaf projects, and keep '
                                             'your document templates.')

    def changed(**values):
        doc_settings.save(values)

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
            state.setText(result if not error else ('Not connected: ' + error))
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
