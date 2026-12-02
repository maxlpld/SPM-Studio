"""Event editor: the type at the top (Event, Task, Meeting, Out of office, Focus time), title, all-day, start / end,
time zone, recurrence (daily, weekly, monthly, yearly, custom with exceptions), video call (any meeting link, the
provider recognised), location, description, colour, calendar, several reminders and the meeting popup time.

A new *Task* is saved as a to-do with that date (``result_fields['kind'] == 'task'``): the to-do and its calendar
entry stay linked both ways."""
from __future__ import annotations

from ..theme import scale_font

import datetime as dt

from PySide6.QtCore import QDate, QDateTime, QSize, QTime, Qt
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QDateEdit, QDateTimeEdit, QDialog,
                               QDialogButtonBox, QFormLayout, QGridLayout, QHBoxLayout, QInputDialog, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit, QPushButton,
                               QRadioButton, QSpinBox, QToolButton, QVBoxLayout, QWidget)

from ...organizer import meetings, rrule
from ...organizer.calendar import KIND_ICONS, KIND_LABELS, KINDS, PALETTE, iso, local_zone_name, parse_time
from ...organizer.reminders import MEETING_CHOICES
from .. import theme
from ..svg_icons import icon, set_icon

COMMON_ZONES = ['', 'UTC', 'Europe/London', 'Europe/Paris', 'Europe/Zurich', 'Europe/Berlin', 'Europe/Rome',
                'Europe/Madrid', 'Europe/Amsterdam', 'Europe/Stockholm', 'Europe/Athens', 'Europe/Moscow',
                'America/New_York', 'America/Chicago', 'America/Denver', 'America/Los_Angeles', 'America/Sao_Paulo',
                'Asia/Tokyo', 'Asia/Shanghai', 'Asia/Kolkata', 'Asia/Singapore', 'Asia/Dubai', 'Australia/Sydney',
                'Pacific/Auckland', 'Africa/Johannesburg']
DAYS = ['MO', 'TU', 'WE', 'TH', 'FR', 'SA', 'SU']
DAY_NAMES = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
ORD = {1: 'first', 2: 'second', 3: 'third', 4: 'fourth', -1: 'last'}


def repeat_choices(day: dt.date) -> list[tuple[str, str]]:
    n = (day.day - 1) // 7 + 1
    last = (day + dt.timedelta(days=7)).month != day.month
    nth = -1 if last and n >= 4 else n
    wd = DAY_NAMES[day.weekday()]
    return [('Does not repeat', ''), ('Daily', 'FREQ=DAILY'),
            (f'Weekly on {wd}', f'FREQ=WEEKLY;BYDAY={DAYS[day.weekday()]}'),
            ('Every weekday (Monday to Friday)', 'FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR'),
            (f'Monthly on day {day.day}', f'FREQ=MONTHLY;BYMONTHDAY={day.day}'),
            (f'Monthly on the {ORD.get(nth, str(nth))} {wd}', f'FREQ=MONTHLY;BYDAY={nth}{DAYS[day.weekday()]}'),
            (f'Annually on {day:%d %B}'.replace(' 0', ' '), 'FREQ=YEARLY'), ('Custom…', '__custom__')]


class CustomRepeat(QDialog):
    def __init__(self, text: str, start: dt.date, parent=None):
        super().__init__(parent)
        self.setWindowTitle('Custom recurrence')
        try:
            r = rrule.parse(text) if text else {'freq': 'WEEKLY', 'interval': 1, 'count': None, 'until': None,
                                                'byday': [(0, start.weekday())], 'bymonthday': [], 'bymonth': [],
                                                'bysetpos': [], 'wkst': 'MO'}
        except rrule.RRuleError:
            r = rrule.parse('FREQ=WEEKLY')
        self.rule = r
        lay = QVBoxLayout(self)
        row = QHBoxLayout()
        row.addWidget(QLabel('Repeat every'))
        self.interval = QSpinBox()
        self.interval.setRange(1, 99)
        self.interval.setValue(r['interval'])
        self.freq = QComboBox()
        for label, key in (('day(s)', 'DAILY'), ('week(s)', 'WEEKLY'), ('month(s)', 'MONTHLY'), ('year(s)', 'YEARLY')):
            self.freq.addItem(label, key)
        self.freq.setCurrentIndex(max(0, self.freq.findData(r['freq'])))
        row.addWidget(self.interval)
        row.addWidget(self.freq)
        row.addStretch(1)
        lay.addLayout(row)
        self.days_box = QWidget()
        dl = QHBoxLayout(self.days_box)
        dl.setContentsMargins(0, 0, 0, 0)
        dl.addWidget(QLabel('On'))
        self.days = []
        chosen = {d for _n, d in r['byday']} or {start.weekday()}
        for i, name in enumerate(['M', 'T', 'W', 'T', 'F', 'S', 'S']):
            b = QToolButton()
            b.setText(name)
            b.setCheckable(True)
            b.setChecked(i in chosen)
            b.setToolTip(DAY_NAMES[i])
            b.setFixedSize(30, 30)
            dl.addWidget(b)
            self.days.append(b)
        dl.addStretch(1)
        lay.addWidget(self.days_box)
        self.monthly = QComboBox()
        n = (start.day - 1) // 7 + 1
        self.monthly.addItem(f'Monthly on day {start.day}', f'BYMONTHDAY={start.day}')
        self.monthly.addItem(f'Monthly on the {ORD.get(n, str(n))} {DAY_NAMES[start.weekday()]}',
                             f'BYDAY={n}{DAYS[start.weekday()]}')
        self.monthly.addItem(f'Monthly on the last {DAY_NAMES[start.weekday()]}', f'BYDAY=-1{DAYS[start.weekday()]}')
        if r['byday'] and r['byday'][0][0]:
            self.monthly.setCurrentIndex(2 if r['byday'][0][0] < 0 else 1)
        lay.addWidget(self.monthly)
        lay.addWidget(QLabel('Ends'))
        self.never = QRadioButton('Never')
        self.on = QRadioButton('On')
        self.after = QRadioButton('After')
        self.until = QDateEdit(QDate(start.year, start.month, start.day).addMonths(3))
        self.until.setCalendarPopup(True)
        self.count = QSpinBox()
        self.count.setRange(1, 999)
        self.count.setValue(r['count'] or 10)
        self.count.setSuffix(' occurrences')
        g = QGridLayout()
        g.addWidget(self.never, 0, 0)
        g.addWidget(self.on, 1, 0)
        g.addWidget(self.until, 1, 1)
        g.addWidget(self.after, 2, 0)
        g.addWidget(self.count, 2, 1)
        lay.addLayout(g)
        if r['count']:
            self.after.setChecked(True)
        elif r['until']:
            self.on.setChecked(True)
            u = r['until'] if not isinstance(r['until'], dt.datetime) else r['until'].date()
            self.until.setDate(QDate(u.year, u.month, u.day))
        else:
            self.never.setChecked(True)
        self.freq.currentIndexChanged.connect(self._mode)
        self._mode()
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def _mode(self):
        f = self.freq.currentData()
        self.days_box.setVisible(f == 'WEEKLY')
        self.monthly.setVisible(f == 'MONTHLY')

    def text(self) -> str:
        f = self.freq.currentData()
        parts = [f'FREQ={f}']
        if self.interval.value() > 1:
            parts.append(f'INTERVAL={self.interval.value()}')
        if f == 'WEEKLY':
            days = [DAYS[i] for i, b in enumerate(self.days) if b.isChecked()]
            if days:
                parts.append('BYDAY=' + ','.join(days))
        if f == 'MONTHLY':
            parts.append(self.monthly.currentData())
        if self.after.isChecked():
            parts.append(f'COUNT={self.count.value()}')
        elif self.on.isChecked():
            d = self.until.date()
            parts.append(f'UNTIL={d.year():04d}{d.month():02d}{d.day():02d}T235959')
        return ';'.join(parts)


class EventEditor(QDialog):
    """``result_fields`` after Save; ``deleted`` after Delete."""

    def __init__(self, organizer, event: dict | None = None, start=None, end=None, all_day=False, parent=None,
                 calendar_id: str = '', kind: str = ''):
        super().__init__(parent)
        self.org = organizer
        self.source = event                       # never ``self.event``: that would hide QWidget.event()
        self.deleted = False
        self.result_fields = None
        self.setObjectName('hubEventEditor')
        self.setPalette(theme.palette())
        r = int(theme.tokens().get('hub_radius', 12))
        tk = theme.tokens()
        self.setStyleSheet(theme.stylesheet() + f"""
QDialog#hubEventEditor {{ background: {tk.get('window')}; color: {tk.get('text')}; }}
QToolButton#hubKind {{ border: 1px solid {tk.get('border')}; border-radius: {r}px; padding: 4px 10px;
    background: {tk.get('surface')}; color: {tk.get('text')}; }}
QToolButton#hubKind:checked {{ background: {tk.get('selection')}; font-weight: 600; }}
QToolButton#hubKind:disabled {{ color: {tk.get('subtle')}; }}
""")
        self.setWindowTitle('Edit event' if event else 'New event')
        self.resize(580, 680)
        ev = dict(event or {})
        s = parse_time(ev['start']) if ev.get('start') else (start or dt.datetime.now().replace(minute=0, second=0,
                                                                                                microsecond=0)
                                                             + dt.timedelta(hours=1))
        e = parse_time(ev['end']) if ev.get('end') else (end or (s + (dt.timedelta(days=1) if all_day else
                                                                       dt.timedelta(hours=1))))
        all_day = ev.get('all_day', all_day)
        self.linked_task = bool((ev.get('links') or {}).get('todo'))
        kind = 'task' if self.linked_task else (ev.get('kind') or kind or 'event')
        lay = QVBoxLayout(self)
        # ---- the type, at the top
        self.kind_buttons = {}
        type_row = QHBoxLayout()
        type_row.setSpacing(4)
        group = QButtonGroup(self)
        group.setExclusive(True)
        for key in KINDS:
            b = QToolButton()
            b.setObjectName('hubKind')
            b.setText(KIND_LABELS[key])
            b.setIcon(icon(KIND_ICONS[key]))
            b.setIconSize(QSize(16, 16))
            b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            b.setCheckable(True)
            b.setAccessibleName(KIND_LABELS[key])
            if event and (key == 'task') != self.linked_task:
                b.setEnabled(False)               # an event and a to-do are different things: no switching
                b.setToolTip('A task is a to-do: create a new one instead' if key == 'task' else
                             'This entry is a to-do: edit it in the To-do list to change that')
            group.addButton(b)
            type_row.addWidget(b)
            self.kind_buttons[key] = b
        type_row.addStretch(1)
        lay.addLayout(type_row)
        self.title = QLineEdit(ev.get('title', ''))
        self.title.setPlaceholderText('Add title')
        self.title.setAccessibleName('Title')
        f = self.title.font()
        scale_font(f, 1.35)
        self.title.setFont(f)
        lay.addWidget(self.title)
        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.form = form
        lay.addLayout(form)
        self.all_day = QCheckBox('All day')
        self.all_day.setChecked(bool(all_day))
        form.addRow('', self.all_day)
        self.start = QDateTimeEdit()
        self.end = QDateTimeEdit()
        for w in (self.start, self.end):
            w.setCalendarPopup(True)
        self._set(self.start, s)
        self._set(self.end, (e - dt.timedelta(days=1)) if all_day and not isinstance(e, dt.datetime) else e)
        form.addRow('Starts', self.start)
        form.addRow('Ends', self.end)
        self.tz = QComboBox()
        self.tz.setEditable(True)
        local = local_zone_name()
        for z in COMMON_ZONES:
            self.tz.addItem(z or f'This computer ({local or "local time"})', z)
        current = ev.get('tz', '')
        if current and self.tz.findData(current) < 0:
            self.tz.addItem(current, current)
        self.tz.setCurrentIndex(max(0, self.tz.findData(current)))
        self.tz.setToolTip('Time zone of the start and end times (shown in this computer\'s zone in the calendar)')
        form.addRow('Time zone', self.tz)
        self.repeat = QComboBox()
        self.custom_rule = ev.get('rrule', '')
        self._fill_repeat(s.date() if isinstance(s, dt.datetime) else s)
        form.addRow('Repeat', self.repeat)
        self.exdates = QListWidget()
        self.exdates.setMaximumHeight(70)
        for x in ev.get('exdates', []):
            self.exdates.addItem(x)
        exrow = QHBoxLayout()
        self.exdate_edit = QDateEdit(QDate.currentDate())
        self.exdate_edit.setCalendarPopup(True)
        add_ex = QPushButton('Skip this date')
        rem_ex = QPushButton('Remove')
        add_ex.clicked.connect(self._add_exception)
        rem_ex.clicked.connect(lambda: [self.exdates.takeItem(self.exdates.row(i)) for i in self.exdates.selectedItems()])
        exrow.addWidget(self.exdate_edit)
        exrow.addWidget(add_ex)
        exrow.addWidget(rem_ex)
        self.ex_box = QWidget()
        exl = QVBoxLayout(self.ex_box)
        exl.setContentsMargins(0, 0, 0, 0)
        exl.addWidget(self.exdates)
        exl.addLayout(exrow)
        form.addRow('Exceptions', self.ex_box)
        self.ex_box.setVisible(bool(self.custom_rule))
        # ---- video call: any meeting link; the provider is recognised and named
        self.conference = QLineEdit(ev.get('conference', ''))
        self.conference.setPlaceholderText('Paste a meeting link')
        self.conference.setAccessibleName('Video call')
        self.conference.setClearButtonEnabled(True)
        self.conf_icon = QLabel()
        self.conf_icon.setFixedSize(18, 18)
        self.conf_label = QLabel('')
        self.conf_label.setObjectName('hubHint')
        conf_box = QWidget()
        cl = QVBoxLayout(conf_box)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(2)
        cl.addWidget(self.conference)
        info = QHBoxLayout()
        info.setSpacing(6)
        info.addWidget(self.conf_icon)
        info.addWidget(self.conf_label, 1)
        cl.addLayout(info)
        self.conference_row = conf_box
        form.addRow('Video call', conf_box)
        self.location = QLineEdit(ev.get('location', ''))
        self.location.setPlaceholderText('Add location')
        form.addRow('Location', self.location)
        self.calendar = QComboBox()
        for c in organizer.calendar.calendars():
            if c.get('readonly') and c['id'] != ev.get('calendar'):
                continue
            if c.get('kind') == 'tasks' and not self.linked_task and c['id'] != ev.get('calendar'):
                continue                         # the Tasks calendar holds to-dos: a Task goes there by itself
            self.calendar.addItem(theme.dot_icon(c['color']), c['name'], c['id'])
        cid = ev.get('calendar') or calendar_id
        self.calendar.setCurrentIndex(max(0, self.calendar.findData(cid)))
        form.addRow('Calendar', self.calendar)
        self.color = QComboBox()
        self.color.addItem('Calendar colour', '')
        for c in PALETTE:
            self.color.addItem(theme.dot_icon(c), c, c)
        self.color.setCurrentIndex(max(0, self.color.findData(ev.get('color', ''))))
        form.addRow('Colour', self.color)
        # reminders
        self.reminders = QListWidget()
        self.reminders.setMaximumHeight(80)
        default = int(organizer_default_reminder(organizer))
        for m in (ev.get('reminders') if event else ([default] if default >= 0 else [])):
            self._add_reminder_item(int(m))
        rrow = QHBoxLayout()
        self.r_value = QSpinBox()
        self.r_value.setRange(0, 999)
        self.r_value.setValue(10)
        self.r_unit = QComboBox()
        for label, mult in (('minutes before', 1), ('hours before', 60), ('days before', 1440), ('weeks before', 10080)):
            self.r_unit.addItem(label, mult)
        add_r = QPushButton()
        set_icon(add_r, 'plus')
        add_r.setToolTip('Add this reminder (notification)')
        add_r.setAccessibleName('Add reminder')
        add_r.clicked.connect(lambda: self._add_reminder_item(self.r_value.value() * self.r_unit.currentData()))
        rem_r = QPushButton()
        set_icon(rem_r, 'minus')
        rem_r.setToolTip('Remove the selected reminder')
        rem_r.setAccessibleName('Remove reminder')
        rem_r.clicked.connect(lambda: [self.reminders.takeItem(self.reminders.row(i))
                                       for i in self.reminders.selectedItems()])
        for w in (self.r_value, self.r_unit, add_r, rem_r):
            rrow.addWidget(w)
        rbox = QWidget()
        rl = QVBoxLayout(rbox)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.addWidget(self.reminders)
        rl.addLayout(rrow)
        self.notifications_row = rbox
        form.addRow('Notifications', rbox)
        # meeting popup: the setting's time, or this event's own
        self.meeting_reminder = QComboBox()
        self.meeting_reminder.setAccessibleName('Meeting popup')
        self._fill_meeting_reminder(ev.get('meeting_reminder'))
        self.meeting_reminder.activated.connect(self._meeting_reminder_chosen)
        form.addRow('Meeting popup', self.meeting_reminder)
        self.description = QPlainTextEdit(ev.get('description', ''))
        self.description.setPlaceholderText('Add description')
        self.description.setMaximumHeight(110)
        form.addRow('Description', self.description)
        if self.linked_task:
            form.addRow('', QLabel('Linked to a to-do: editing the title or time updates it as well.'))
        buttons = QDialogButtonBox()
        save = buttons.addButton(QDialogButtonBox.StandardButton.Save)
        buttons.addButton(QDialogButtonBox.StandardButton.Cancel)
        if event:
            delete = buttons.addButton('Delete', QDialogButtonBox.ButtonRole.DestructiveRole)
            delete.clicked.connect(self._delete)
        save.clicked.connect(self._save)
        buttons.rejected.connect(self.reject)
        self.buttons = buttons
        lay.addWidget(buttons)
        self.all_day.toggled.connect(self._all_day)
        self.repeat.activated.connect(self._repeat_chosen)
        self.start.dateTimeChanged.connect(self._start_moved)
        for w in (self.conference, self.location):
            w.textChanged.connect(self._show_link)
        self.description.textChanged.connect(self._show_link)
        for key, b in self.kind_buttons.items():
            b.toggled.connect(lambda on, k=key: self.set_kind(k) if on else None)
        self._all_day(self.all_day.isChecked())
        self._last_start = self.start.dateTime()
        self.kind = ''
        self.kind_buttons[kind if kind in KINDS else 'event'].setChecked(True)
        self.set_kind(kind if kind in KINDS else 'event')
        self._show_link()
        self.title.setFocus()

    # ---- type
    def set_kind(self, kind: str):
        """Show the fields that make sense for the type (hidden fields keep their values)."""
        if kind not in KINDS:
            kind = 'event'
        first = not self.kind
        self.kind = kind
        if not self.kind_buttons[kind].isChecked():
            self.kind_buttons[kind].setChecked(True)
        task, ooo = kind == 'task', kind == 'ooo'
        rows = {self.tz: not task, self.repeat: not task, self.conference_row: kind in ('event', 'meeting'),
                self.location: not (task or ooo), self.calendar: not task, self.color: not task,
                self.notifications_row: True, self.meeting_reminder: kind in ('event', 'meeting', 'focus')}
        for widget, shown in rows.items():
            self.form.setRowVisible(widget, shown)
        self.form.setRowVisible(self.ex_box, bool(self.custom_rule) and not task)
        self.form.labelForField(self.description).setText('Notes' if task else 'Description')
        if not first and self.source is None:
            if ooo and not self.all_day.isChecked():
                self.all_day.setChecked(True)
            if kind == 'focus' and not self.title.text().strip():
                self.title.setPlaceholderText('Focus time')
            elif kind == 'ooo':
                self.title.setPlaceholderText('Out of office')
            else:
                self.title.setPlaceholderText('Add title')
        self.setWindowTitle(('Edit ' if self.source else 'New ') + KIND_LABELS[kind].lower())

    # ---- video call
    def _show_link(self):
        fields = {'conference': self.conference.text(), 'location': self.location.text(),
                  'description': self.description.toPlainText()}
        found = meetings.event_link(fields)
        if found is None:
            self.conf_icon.clear()
            self.conf_label.setText('Zoom, Teams, Meet, Webex and other links are recognised')
            return
        self.conf_icon.setPixmap(icon(found['icon'], theme.tokens().get('muted')).pixmap(QSize(16, 16)))
        where = {'conference': '', 'url': ' (from the event address)', 'location': ' (found in the location)',
                 'description': ' (found in the description)'}[found['source']]
        self.conf_label.setText(found['label'] + where)

    def detected_link(self) -> dict | None:
        return meetings.event_link({'conference': self.conference.text(), 'location': self.location.text(),
                                    'description': self.description.toPlainText()})

    # ---- meeting popup time
    def _fill_meeting_reminder(self, value):
        from ...organizer.reminders import meeting_settings
        try:
            from ... import settings as hubsettings
            from ...host import current
            conf = hubsettings.load(current().data_dir())
        except Exception:
            conf = {}
        default = meeting_settings(conf)['minutes']
        box = self.meeting_reminder
        box.clear()
        box.addItem(f'Default ({_minutes_text(default)})', None)
        box.addItem('Off for this event', -1)
        for m in MEETING_CHOICES:
            box.addItem(_minutes_text(m), m)
        if value is not None and box.findData(value) < 0:
            box.insertItem(box.count(), _minutes_text(int(value)), int(value))
        box.addItem('Custom…', '__custom__')
        box.setCurrentIndex(0 if value is None else max(0, box.findData(value)))
        self._meeting_value = value

    def _meeting_reminder_chosen(self, _i):
        value = self.meeting_reminder.currentData()
        if value == '__custom__':
            minutes, ok = QInputDialog.getInt(self, 'Meeting popup', 'Minutes before the start:',
                                              int(self._meeting_value or 5) if (self._meeting_value or 0) > 0 else 5,
                                              0, 10080)
            self._fill_meeting_reminder(minutes if ok else self._meeting_value)
            return
        self._meeting_value = value

    @staticmethod
    def _set(widget, value):
        if isinstance(value, dt.datetime):
            widget.setDateTime(QDateTime(QDate(value.year, value.month, value.day), QTime(value.hour, value.minute)))
        else:
            widget.setDateTime(QDateTime(QDate(value.year, value.month, value.day), QTime(9, 0)))

    @staticmethod
    def _get(widget) -> dt.datetime:
        d = widget.dateTime()
        return dt.datetime(d.date().year(), d.date().month(), d.date().day(), d.time().hour(), d.time().minute())

    def _fill_repeat(self, day: dt.date):
        self.repeat.blockSignals(True)
        self.repeat.clear()
        found = False
        for label, value in repeat_choices(day):
            self.repeat.addItem(label, value)
            if value == self.custom_rule:
                found = True
        if self.custom_rule and not found:
            self.repeat.insertItem(self.repeat.count() - 1, rrule.describe(self.custom_rule), self.custom_rule)
        self.repeat.setCurrentIndex(max(0, self.repeat.findData(self.custom_rule)))
        self.repeat.blockSignals(False)
        if hasattr(self, 'ex_box') and hasattr(self, 'form'):
            self.form.setRowVisible(self.ex_box, bool(self.custom_rule) and getattr(self, 'kind', '') != 'task')

    def _repeat_chosen(self, _i):
        value = self.repeat.currentData()
        if value == '__custom__':
            dialog = CustomRepeat(self.custom_rule, self._get(self.start).date(), self)
            if dialog.exec() == QDialog.DialogCode.Accepted:
                self.custom_rule = dialog.text()
            self._fill_repeat(self._get(self.start).date())
        else:
            self.custom_rule = value
        self.form.setRowVisible(self.ex_box, bool(self.custom_rule))

    def _start_moved(self, value):
        delta = self._last_start.secsTo(value)
        self.end.setDateTime(self.end.dateTime().addSecs(delta))
        self._last_start = value
        if not self.custom_rule or self.custom_rule in [v for _l, v in repeat_choices(self._get(self.start).date())]:
            pass

    def _all_day(self, on):
        fmt = 'ddd d MMM yyyy' if on else 'ddd d MMM yyyy  HH:mm'
        self.start.setDisplayFormat(fmt)
        self.end.setDisplayFormat(fmt)
        self.tz.setEnabled(not on)

    def _add_exception(self):
        d = self.exdate_edit.date()
        day = dt.date(d.year(), d.month(), d.day())
        s = self._get(self.start)
        value = day.isoformat() if self.all_day.isChecked() else iso(dt.datetime.combine(day, s.time()))
        if not self.exdates.findItems(value, Qt.MatchFlag.MatchExactly):
            self.exdates.addItem(value)

    def _add_reminder_item(self, minutes: int):
        for i in range(self.reminders.count()):
            if self.reminders.item(i).data(Qt.ItemDataRole.UserRole) == minutes:
                return
        if minutes == 0:
            text = 'At the start'
        elif minutes % 10080 == 0:
            text = f'{minutes // 10080} week(s) before'
        elif minutes % 1440 == 0:
            text = f'{minutes // 1440} day(s) before'
        elif minutes % 60 == 0:
            text = f'{minutes // 60} hour(s) before'
        else:
            text = f'{minutes} minutes before'
        item = QListWidgetItem(icon('bell'), text)
        item.setData(Qt.ItemDataRole.UserRole, minutes)
        self.reminders.addItem(item)

    def _save(self):
        s, e = self._get(self.start), self._get(self.end)
        if self.all_day.isChecked():
            start, end = s.date(), e.date() + dt.timedelta(days=1)
            if end <= start:
                end = start + dt.timedelta(days=1)
        else:
            start, end = s, e
            if end <= start:
                QMessageBox.warning(self, 'Event', 'The end must be after the start.')
                return
        if self.custom_rule:
            try:
                rrule.parse(self.custom_rule)
            except rrule.RRuleError as exc:
                QMessageBox.warning(self, 'Repeat', str(exc))
                return
        self.result_fields = {
            'title': self.title.text().strip() or '(no title)', 'all_day': self.all_day.isChecked(),
            'start': iso(start), 'end': iso(end), 'tz': '' if self.all_day.isChecked() else (self.tz.currentData() or
                                                                                            self.tz.currentText()
                                                                                            if 'This computer' not in
                                                                                            self.tz.currentText() else ''),
            'rrule': self.custom_rule, 'exdates': [self.exdates.item(i).text() for i in range(self.exdates.count())],
            'location': self.location.text().strip(), 'description': self.description.toPlainText(),
            'calendar': self.calendar.currentData() or '', 'color': self.color.currentData() or '',
            'reminders': [self.reminders.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.reminders.count())],
            'kind': self.kind or 'event', 'conference': self.conference.text().strip(),
            'meeting_reminder': self._meeting_value}
        if self.kind == 'task':
            self.result_fields['rrule'] = ''
        self.accept()

    def _delete(self):
        self.deleted = True
        self.accept()


def _minutes_text(m: int) -> str:
    m = int(m)
    if m == 0:
        return 'At the start'
    if m % 1440 == 0:
        return f'{m // 1440} day' + ('s' if m // 1440 > 1 else '') + ' before'
    if m % 60 == 0:
        return f'{m // 60} h before'
    return f'{m} min before'


def organizer_default_reminder(organizer) -> int:
    try:
        from ... import settings as hubsettings
        from ...host import current
        return int(hubsettings.load(current().data_dir()).get('calendar_default_reminder', 10))
    except Exception:
        return 10
