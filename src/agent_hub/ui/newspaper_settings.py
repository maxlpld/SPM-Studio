"""Settings › Daily Paper in the native window: every option of ``agent_hub.newspaper.settings`` (labels and help from
``settings_layout.NEWSPAPER_SETTINGS``, the same texts as the web page and the search). Values are written to the
data folder when the dialog is saved; the library password goes to the keyring or vault and is never shown."""
from __future__ import annotations

import html

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QGroupBox, QHBoxLayout, QLabel,
                               QLineEdit, QPlainTextEdit, QPushButton, QSpinBox, QVBoxLayout, QWidget)

CHOICES = {
    'fallback': [('chain', 'Another API key, then a local model, then abstracts only'), ('abstract', 'Abstracts only')],
    'library_signin': [('session', 'Session: sign in once in a window'), ('password', 'Username and password')],
    'paper': [('A4', 'A4'), ('Letter', 'Letter')],
    'print_where': [('engine', 'On this computer or server'), ('device', 'On a paired desktop at home')],
    'print_offline': [('later', 'Print when one comes online later today'), ('skip', 'Skip that day')],
}
RANGES = {'papers': (1, 6), 'reading_minutes': (3, 120), 'exploration_max': (0, 2), 'retention_days': (1, 365),
          'focus_half_life_days': (1, 365), 'shortlist_size': (1, 60), 'candidates_max': (20, 2000),
          'daily_token_budget': (0, 10_000_000), 'guard_percent': (0, 100), 'guard_hours': (0, 168),
          'token_cap': (1000, 64000), 'notes_every_days': (1, 60), 'notes_after_comments': (1, 200),
          'library_daily_max': (0, 10), 'copies': (1, 10), 'max_pages': (1, 20)}
DAYS = ('Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun')


def _hint(text: str) -> QLabel:
    label = QLabel(html.escape(text))
    label.setWordWrap(True)
    label.setObjectName('hubHint')
    return label


class NewspaperSettings(QWidget):
    def __init__(self, root, backends=None, parent=None):
        super().__init__(parent)
        from .. import settings_layout
        from ..newspaper import settings
        self.root = root
        self.conf = settings.load(root)
        self.fields = {}
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.addWidget(_hint('Papers are found and ranked on this computer; only the writing uses a cloud model, within '
                          'your budget.'))
        sections: dict[str, QFormLayout] = {}
        for key, (section, label, help_) in settings_layout.NEWSPAPER_SETTINGS.items():
            form = sections.get(section)
            if form is None:
                box = QGroupBox(section.replace('&', '&&'))
                box.setObjectName('hubSection')
                box.setFlat(True)
                form = sections[section] = QFormLayout(box)
                v.addWidget(box)
                if section == 'Library access':
                    form.addRow(_hint("Your institution's terms of use for e-resources apply. Only for chosen papers, "
                                      'after open access.'))
                if section == 'Printing':
                    form.addRow(_hint('Printing on a schedule is a local action you set up once: no daily approval.'))
            widget = self._widget(key, backends or [])
            widget.setToolTip(help_)
            widget.setAccessibleName(label)
            self.fields[key] = widget
            form.addRow(label, widget)
            if key == 'library_username':
                self.password = QLineEdit()
                self.password.setEchoMode(QLineEdit.EchoMode.Password)
                self.password.setPlaceholderText('Saved (type to replace)' if settings.secret_get('library_password')
                                                 else 'Password (kept in the keyring)')
                self.password.setAccessibleName('Library password')
                form.addRow('Password', self.password)
        notes = QGroupBox('Writing notes')
        notes.setObjectName('hubSection')
        notes.setFlat(True)
        nv = QVBoxLayout(notes)
        from ..newspaper.feedback import Feedback
        self.notes = QPlainTextEdit(Feedback(root).notes())
        self.notes.setPlaceholderText('Nothing yet: the notes are written from your comments on articles.')
        self.notes.setAccessibleName('Writing notes')
        nv.addWidget(_hint('What the writer learned from your comments (300 words at most). You can edit it.'))
        nv.addWidget(self.notes)
        v.addWidget(notes)
        row = QHBoxLayout()
        test = QPushButton('Print a test page')
        test.clicked.connect(self._test_page)
        row.addWidget(test)
        row.addStretch(1)
        v.addLayout(row)

    def _widget(self, key, backends):
        from ..newspaper import settings
        value = self.conf[key]
        default = settings.DEFAULTS[key]
        if key in CHOICES:
            w = QComboBox()
            for data, text in CHOICES[key]:
                w.addItem(text, data)
            w.setCurrentIndex(max(0, w.findData(value)))
            return w
        if key == 'writing_backend':
            w = QComboBox()
            w.addItem('Automatic: the first API key', '')
            for b in backends:
                if not b.get('tools') or b.get('kind') in ('claude-code', 'codex'):
                    w.addItem(b.get('label', b.get('key', '')), b.get('key', ''))
            if value and w.findData(value) < 0:
                w.addItem(f'{value} (not available now)', value)
            w.setCurrentIndex(max(0, w.findData(value)))
            return w
        if key == 'days':
            w = QWidget()
            lay = QHBoxLayout(w)
            lay.setContentsMargins(0, 0, 0, 0)
            w.boxes = []
            for i, name in enumerate(DAYS):
                box = QCheckBox(name)
                box.setChecked(i in value)
                lay.addWidget(box)
                w.boxes.append(box)
            return w
        if isinstance(default, bool):
            w = QCheckBox()
            w.setChecked(bool(value))
            return w
        if isinstance(default, int):
            w = QSpinBox()
            lo, hi = RANGES.get(key, (0, 1_000_000))
            w.setRange(lo, hi)
            w.setValue(int(value))
            return w
        if isinstance(default, float):
            w = QDoubleSpinBox()
            w.setRange(0, 1000)
            w.setDecimals(2)
            w.setValue(float(value))
            return w
        if key == 'interests':
            w = QPlainTextEdit('\n'.join(f"{i['text']} | {i['weight']}" for i in value))
            w.setPlaceholderText('One per line: subject | weight from 0 to 1')
            w.setFixedHeight(70)
            return w
        if isinstance(default, list):
            w = QPlainTextEdit('\n'.join(str(x) for x in value))
            w.setPlaceholderText('One per line')
            w.setFixedHeight(64)
            return w
        if key == 'focus':
            w = QPlainTextEdit(value)
            w.setFixedHeight(64)
            return w
        w = QLineEdit(str(value))
        if key == 'library_proxy':
            w.setPlaceholderText('https://library-proxy.example.edu/login?url=')
        return w

    def values(self) -> dict:
        from ..newspaper import settings
        out = {}
        for key, w in self.fields.items():
            default = settings.DEFAULTS[key]
            if isinstance(w, QComboBox):
                out[key] = w.currentData() or ''
            elif key == 'days':
                out[key] = [i for i, b in enumerate(w.boxes) if b.isChecked()]
            elif isinstance(w, QCheckBox):
                out[key] = w.isChecked()
            elif isinstance(w, (QSpinBox, QDoubleSpinBox)):
                out[key] = w.value()
            elif key == 'interests':
                rows = []
                for line in w.toPlainText().splitlines():
                    text, _sep, weight = line.partition('|')
                    if text.strip():
                        try:
                            rows.append({'text': text.strip(), 'weight': float(weight or 0.5)})
                        except ValueError:
                            rows.append({'text': text.strip(), 'weight': 0.5})
                out[key] = rows
            elif isinstance(default, list):
                out[key] = [x.strip() for x in w.toPlainText().splitlines() if x.strip()]
            elif isinstance(w, QPlainTextEdit):
                out[key] = w.toPlainText()
            else:
                out[key] = w.text().strip()
        return out

    def save(self, _conf=None):
        from ..newspaper.feedback import Feedback
        from ..newspaper.job import Newspaper
        changes = self.values()
        if self.password.text():
            changes['library_password'] = self.password.text()
        Newspaper(self.root).save_settings(changes)
        fb = Feedback(self.root)
        if self.notes.toPlainText().strip() != fb.notes().strip():
            fb.set_notes(self.notes.toPlainText())

    def _test_page(self):
        from PySide6.QtWidgets import QMessageBox
        from ..newspaper import printing
        res = printing.test_page(dict(self.conf, **self.values()))
        QMessageBox.information(self, 'Daily Paper', 'Test page sent.' if res.get('ok') else
                                'Not printed: ' + (res.get('output') or 'no printer'))
