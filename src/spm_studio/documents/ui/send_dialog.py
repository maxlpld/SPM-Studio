"""Where an export goes: a folder and/or an Overleaf project."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QGroupBox, QLabel, QComboBox, QLineEdit,
                               QDialogButtonBox, QPushButton, QListWidget, QListWidgetItem, QFormLayout)

from spm_studio.documents import settings as doc_settings, overleaf
from spm_studio.shared.dialogs import MessageDialog
from .common import run_in_thread


def _hint(text):
    label = QLabel(text)
    label.setObjectName('hint')
    label.setWordWrap(True)
    return label


class SendDialog(QDialog):
    """Choose the destinations of a figure; ``targets()`` returns them."""

    def __init__(self, hub, parent=None, *, files=None, allow_folder=True, preset=None, only=None,
                 title='Send the figure to…'):
        super().__init__(parent)
        self.hub = hub
        self.conf = doc_settings.load()
        self.preset = preset or {}
        self.setWindowTitle(title)
        self.setMinimumWidth(560)
        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        if files:
            layout.addWidget(_hint('Files: ' + ', '.join(Path(f).name for f in files)))
        remembered = set(self.conf.get('export_targets', ['folder']))
        if self.preset:
            remembered = {k for k in ('overleaf',) if self.preset.get(k)} | (
                {'folder'} if self.preset.get('folder') else set())
        self.folder_box = self.overleaf_box = None
        if allow_folder and only in (None, 'folder'):
            self.folder_box = QGroupBox('Save in a folder')
            self.folder_box.setCheckable(True)
            self.folder_box.setChecked('folder' in remembered or not self.preset)
            v = QVBoxLayout(self.folder_box)
            v.addWidget(_hint('You choose the folder and the file name next (as before).'))
            layout.addWidget(self.folder_box)
        projects = self.conf.get('overleaf_projects') or []
        if only in (None, 'overleaf') and (projects or only == 'overleaf'):
            self.overleaf_box = QGroupBox('Upload to Overleaf')
            self.overleaf_box.setCheckable(True)
            self.overleaf_box.setChecked('overleaf' in remembered or only == 'overleaf')
            form = QFormLayout(self.overleaf_box)
            row = QHBoxLayout()
            self.overleaf_project = QComboBox()
            for entry in projects:
                self.overleaf_project.addItem(entry.get('name') or entry['id'], entry['id'])
            last = self.conf.get('overleaf_last_project')
            if last and self.overleaf_project.findData(last) >= 0:
                self.overleaf_project.setCurrentIndex(self.overleaf_project.findData(last))
            add = QPushButton('Add…')
            add.clicked.connect(self._add_project)
            row.addWidget(self.overleaf_project, 1)
            row.addWidget(add)
            form.addRow('Project', row)
            row = QHBoxLayout()
            self.overleaf_folder = QComboBox()
            self.overleaf_folder.setEditable(True)
            self.overleaf_folder.addItem(self.conf.get('overleaf_last_folder', 'figures') or '')
            self.refresh = QPushButton('List folders')
            self.refresh.setToolTip('Read the folders of the Overleaf project')
            self.refresh.clicked.connect(self._list_folders)
            row.addWidget(self.overleaf_folder, 1)
            row.addWidget(self.refresh)
            form.addRow('Folder', row)
            self.overleaf_status = _hint('Type a folder (it is created if needed) or list the existing ones.')
            form.addRow(self.overleaf_status)
            layout.addWidget(self.overleaf_box)
        if not any((self.folder_box, self.overleaf_box)):
            layout.addWidget(_hint('Nothing to send to: add an Overleaf project in Settings › Documents.'))
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        box.button(QDialogButtonBox.StandardButton.Ok).setText('Continue')
        box.button(QDialogButtonBox.StandardButton.Ok).setProperty('primary', True)
        box.accepted.connect(self._accept)
        box.rejected.connect(self.reject)
        layout.addWidget(box)

    def _add_project(self):
        project_id = add_overleaf_project(self)
        if project_id:
            self.conf = doc_settings.load()
            entry = next((p for p in self.conf['overleaf_projects'] if p['id'] == project_id), None)
            if self.overleaf_project.findData(project_id) < 0:
                self.overleaf_project.addItem((entry or {}).get('name') or project_id, project_id)
            self.overleaf_project.setCurrentIndex(self.overleaf_project.findData(project_id))

    def _list_folders(self):
        project_id = self.overleaf_project.currentData()
        if not project_id:
            return
        self.refresh.setEnabled(False)
        self.overleaf_status.setText('Reading the Overleaf project…')

        def done(folders, error):
            self.refresh.setEnabled(True)
            if error:
                self.overleaf_status.setText(error)
                return
            current = self.overleaf_folder.currentText()
            self.overleaf_folder.clear()
            for folder in folders:
                self.overleaf_folder.addItem(folder or '(project root)', folder)
            index = self.overleaf_folder.findText(current)
            self.overleaf_folder.setCurrentIndex(index if index >= 0 else 0)
            self.overleaf_status.setText(f'{len(folders)} folder(s). Type a new name to create one.')
        run_in_thread(lambda: overleaf.OverleafClient().folders(project_id), done, self)

    def _accept(self):
        chosen = self.targets()
        if not any(chosen.get(k) for k in ('folder', 'overleaf')):
            MessageDialog.information(self, 'Send to', 'Choose at least one destination.')
            return
        if self.overleaf_box is not None and self.overleaf_box.isChecked() and not overleaf.get_token():
            MessageDialog.warning(self, 'Overleaf', 'Add your Overleaf Git token in Settings › Documents first.')
            return
        keep = [k for k in ('folder', 'overleaf') if chosen.get(k)]
        changes = {'export_targets': keep}
        if chosen.get('overleaf'):
            changes['overleaf_last_project'] = chosen['overleaf']['project']
            changes['overleaf_last_folder'] = chosen['overleaf']['folder']
        doc_settings.save(changes)
        self.accept()

    def targets(self) -> dict:
        out = {'folder': bool(self.folder_box is not None and self.folder_box.isChecked())}
        if self.overleaf_box is not None and self.overleaf_box.isChecked() and self.overleaf_project.currentData():
            folder = self.overleaf_folder.currentData()
            if folder is None or self.overleaf_folder.currentText() not in (folder, '(project root)'):
                folder = self.overleaf_folder.currentText().strip()
                if folder == '(project root)':
                    folder = ''
            out['overleaf'] = {'project': self.overleaf_project.currentData(), 'folder': folder}
        return out


# ---------------------------------------------------------------------------- Overleaf
def add_overleaf_project(parent) -> str | None:
    """Ask for a project address and a name; store it in the settings. Returns its id."""
    dialog = QDialog(parent)
    dialog.setWindowTitle('Add an Overleaf project')
    form = QFormLayout(dialog)
    url = QLineEdit()
    url.setPlaceholderText('https://www.overleaf.com/project/…')
    name = QLineEdit()
    name.setPlaceholderText('Name shown in SPM Studio')
    form.addRow(_hint('Open the project on Overleaf and copy the address from the browser.'))
    form.addRow('Address', url)
    form.addRow('Name', name)
    box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
    box.accepted.connect(dialog.accept)
    box.rejected.connect(dialog.reject)
    form.addRow(box)
    while dialog.exec() == QDialog.DialogCode.Accepted:
        try:
            project_id = overleaf.project_id_from_url(url.text())
        except overleaf.OverleafError as exc:
            MessageDialog.warning(parent, 'Overleaf', str(exc))
            continue
        conf = doc_settings.load()
        projects = [p for p in conf['overleaf_projects'] if p.get('id') != project_id]
        projects.append({'id': project_id, 'name': name.text().strip() or project_id,
                         'url': overleaf.project_page(project_id, conf)})
        doc_settings.save({'overleaf_projects': projects})
        return project_id
    return None


def choose_overleaf_project(parent) -> str | None:
    conf = doc_settings.load()
    dialog = QDialog(parent)
    dialog.setWindowTitle('Overleaf project')
    dialog.setMinimumWidth(460)
    layout = QVBoxLayout(dialog)
    layout.addWidget(_hint('Choose the Overleaf project, or add one by its address.'))
    items = QListWidget()
    for entry in conf['overleaf_projects']:
        item = QListWidgetItem(f"{entry.get('name') or entry['id']}   —   {entry['id']}")
        item.setData(Qt.ItemDataRole.UserRole, entry['id'])
        items.addItem(item)
    if items.count():
        items.setCurrentRow(0)
    layout.addWidget(items, 1)
    add = QPushButton('Add a project…')
    layout.addWidget(add)
    box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
    box.accepted.connect(dialog.accept)
    box.rejected.connect(dialog.reject)
    layout.addWidget(box)
    chosen = {}

    def added():
        project_id = add_overleaf_project(dialog)
        if project_id:
            chosen['id'] = project_id
            dialog.accept()
    add.clicked.connect(added)
    items.itemDoubleClicked.connect(lambda _i: dialog.accept())
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    if chosen.get('id'):
        return chosen['id']
    item = items.currentItem()
    return item.data(Qt.ItemDataRole.UserRole) if item else None
