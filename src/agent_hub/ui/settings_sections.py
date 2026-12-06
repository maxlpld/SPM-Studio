"""New sections of the native settings window (0.5): General › Interface / Start / Notifications, AI accounts,
Agents, Mode & server, Skills, Calendar · To-do · Email (tabs), Updates, About, and the host's page.

The pages and their order come from ``settings_layout`` (shared with the web interface); the older page builders
of ``settings_dialog`` are reused as sections, so every option keeps its widget and its stored value.
"""
from __future__ import annotations

import html
import json
from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFormLayout, QFrame, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMessageBox, QPushButton, QSizePolicy, QTabWidget,
                               QVBoxLayout, QWidget)

from .. import setup_info


GUIDE_URL = 'https://github.com/maxlpld/Agent-Hub/blob/main/docs/SERVER_MODE.md'
GUIDE_SUMMARY = (
    'Your server runs the agents, so they keep working when your PC is off.',
    'Your phone and PC reach it through Tailscale, a private network.',
    'Nothing is open to the internet.',
)


def themed_svg(text: str) -> str:
    """Qt's SVG renderer knows no CSS variables or media queries: the live theme colours are written in."""
    import re
    from . import theme
    t = theme.tokens()
    text = re.sub(r'@media[^{]*\{(?:[^{}]*\{[^{}]*\})*[^{}]*\}', '', text)
    return re.sub(r'var\(--([a-z-]+),\s*(#[0-9A-Fa-f]{3,8})\)',
                  lambda m: str(t.get(m.group(1).replace('-', '_')) or m.group(2)), text)


def server_check(url: str, timeout: float = 6.0) -> list[dict]:
    """Test connection: the address, then the engine answering at it ({name, ok, text} rows)."""
    import urllib.error
    import urllib.request
    rows = [{'name': 'Address', 'ok': url.startswith('https://') or '127.0.0.1' in url or 'localhost' in url,
             'text': url if url.startswith('https://') else url + ' (use the https address of Tailscale Serve)'}]
    try:
        with urllib.request.urlopen(url.rstrip('/') + '/api/v1/hello', timeout=timeout) as resp:
            hello = json.loads(resp.read().decode('utf8', 'replace') or '{}')
        rows.append({'name': 'Engine', 'ok': True, 'text': f"Agent Hub {hello.get('version', '?')} answers"})
    except (urllib.error.URLError, OSError, ValueError) as exc:
        reason = getattr(exc, 'reason', exc)
        rows.append({'name': 'Engine', 'ok': False, 'text': f'No answer ({reason}). Is this computer on Tailscale, '
                                                           'and the server on?'})
    return rows


def hint(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName('hubHint')
    label.setWordWrap(True)
    label.setTextFormat(Qt.TextFormat.RichText)
    label.setOpenExternalLinks(True)
    return label


def action_row(layout, title: str, help_text: str, widget, tooltip: str = ''):
    """One setting, SPM Studio style: its name and one line of explanation on the left, the control on the right."""
    row = QWidget()
    row.setObjectName('hubSettingRow')
    h = QHBoxLayout(row)
    h.setContentsMargins(0, 2, 0, 2)
    h.setSpacing(12)
    text = QVBoxLayout()
    text.setSpacing(1)
    name = QLabel(title)
    name.setWordWrap(True)
    text.addWidget(name)
    if help_text:
        text.addWidget(hint(help_text))
    h.addLayout(text, 1)
    if widget is not None:
        widget.setMinimumWidth(min(190, max(widget.minimumSizeHint().width(), 120)))
        if tooltip or help_text:
            widget.setToolTip(tooltip or help_text)
        h.addWidget(widget, 0, Qt.AlignmentFlag.AlignVCenter)
    layout.addWidget(row)
    return row


def status_line(ok: bool | None, text: str) -> QLabel:
    """A status line in words (no coloured glyph): the state is written, errors in the error colour."""
    label = QLabel(text)
    label.setWordWrap(True)
    label.setObjectName('hubHint' if ok is not False else 'hubError')
    return label


def strip_stretch(widget: QWidget) -> QWidget:
    """An older page reused as a section: its trailing stretch is removed so sections stack tightly."""
    lay = widget.layout()
    if lay is not None and lay.count():
        item = lay.itemAt(lay.count() - 1)
        if item is not None and item.spacerItem() is not None:
            lay.takeAt(lay.count() - 1)
        lay.setContentsMargins(0, 0, 0, 0)
    return widget


class SectionsMixin:
    """Builders of the new sections; ``self`` is the SettingsDialog (``core``, ``conf``, ``host``, ``_job``)."""

    # ------------------------------------------------------------------ General
    def _sec_interface(self):
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        self.interface_combo = QComboBox()
        self.interface_combo.addItem('Native', 'native')
        self.interface_combo.addItem('Web', 'web')
        self.interface_combo.setCurrentIndex(max(0, self.interface_combo.findData(self.conf.get('interface',
                                                                                               'native'))))
        action_row(v, 'Interface', 'Native window or web pages; applies the next time Agent Hub starts.',
                   self.interface_combo)
        self.enter = QCheckBox('On')
        self.enter.setChecked(self.conf['send_with_enter'])
        action_row(v, 'Enter sends', 'Shift+Enter adds a line. When off, Ctrl+Enter sends.', self.enter)
        keys = QPushButton('Show (F1)')
        keys.clicked.connect(self._show_shortcuts)
        action_row(v, 'Keyboard shortcuts', 'F1 lists every shortcut.', keys)
        v.addWidget(strip_stretch(self._appearance()))
        return page

    def _show_shortcuts(self):
        parent = self.parent()
        while parent is not None and not hasattr(parent, 'show_shortcuts'):
            parent = parent.parent()
        if parent is not None:
            parent.show_shortcuts()

    def _sec_start(self):
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        if self.host.name != 'standalone':
            v.addWidget(QLabel('Open as'))
            self.open_group = self._radios(v, [('panel', f'A panel in {self.host.label} (default)'),
                                               ('window', 'A window of its own')],
                                           self.conf['open_mode'], self)
            v.addWidget(QLabel('Closing the window'))
            self.close_group = self._radios(v, [('hide', 'Hides it; chats keep running'),
                                                ('redock', 'Docks it back')],
                                            self.conf['detached_close'], self)
        self.keep_running = QCheckBox('On')
        self.keep_running.setChecked(bool(self.conf.get('keep_running')))
        action_row(v, 'Run in background', 'Chats keep running after you close the window.', self.keep_running)
        from ..engine import service
        try:
            st = service.status()
        except Exception:
            st = {}
        self.service_btn = QPushButton('Remove' if st.get('installed') else 'Install')
        self.service_btn.clicked.connect(self._toggle_service)
        action_row(v, 'Start with the system', 'Starts the engine when you log in.' +
                   (' Installed.' if st.get('installed') else ''), self.service_btn)
        if self.host.name == 'standalone':
            launcher = QPushButton('Add')
            launcher.clicked.connect(self._launcher)
            action_row(v, 'Add to applications menu', 'A launcher and the agent-hub command.', launcher)
        rerun = QPushButton('Run again')
        rerun.clicked.connect(self._rerun_setup)
        action_row(v, 'First-run setup', 'Walk through mode, accounts and models again.', rerun)
        return page

    def _toggle_service(self):
        from ..engine import service
        try:
            if service.status().get('installed'):
                service.uninstall()
                self.service_btn.setText('Install')
            else:
                service.install(int(self.conf.get('server_port', 8765)))
                self.service_btn.setText('Remove')
        except Exception as exc:
            QMessageBox.warning(self, 'Background service', str(exc))

    def _rerun_setup(self):
        self.conf['first_run_done'] = False
        self.core.save_settings({**self.core.conf, 'first_run_done': False})
        QMessageBox.information(self, 'First-run setup', 'The setup opens the next time Agent Hub starts.')

    def _sec_notifications(self):
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        self.push_boxes = {}
        from .. import settings_layout
        for key in ('push_approval', 'push_run_finished', 'push_reminder', 'push_meeting'):
            _page, _section, title, text = settings_layout.SETTINGS[key][:4]
            box = QCheckBox('On')
            box.setChecked(bool(self.conf.get(key, True)))
            action_row(v, title, text, box)
            self.push_boxes[key] = box
        v.addWidget(hint('Shown on paired devices and as desktop notifications.'))
        return page

    # ------------------------------------------------------------------ AI accounts
    def _sec_subscriptions(self):
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        v.addWidget(hint('A claude.ai or chatgpt.com subscription works through its agent: Claude Code or Codex.'))
        acc = setup_info.cached() or setup_info.accounts(self.core.backends, self.core.ai_conf)
        self.sub_rows = {}
        for key, title, tool, login, logout in (
                ('claude', 'Claude subscription', 'claude-code', ['auth', 'login'], ['auth', 'logout']),
                ('codex', 'ChatGPT subscription (Codex)', 'codex', ['login'], ['logout'])):
            info = acc.get(key) or {}
            line = setup_info.summary_lines({key: info, 'pi': {'installed': True}})[0 if key == 'claude' else 1]
            box = QWidget()
            h = QHBoxLayout(box)
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(6)
            connect = QPushButton('Sign out' if info.get('signed_in') else 'Sign in')
            connect.setEnabled(bool(info.get('installed')))
            connect.clicked.connect(lambda _=False, k=key, a=(logout if info.get('signed_in') else login):
                                    self._account_terminal(k, a))
            test = QPushButton('Test')
            test.setEnabled(bool(info.get('signed_in')))
            test.clicked.connect(lambda _=False, t=tool: self._test_backend(t))
            h.addWidget(connect)
            h.addWidget(test)
            row = action_row(v, title, line, box)
            self.sub_rows[key] = row
        self.accounts_status = hint('')
        v.addWidget(self.accounts_status)
        refresh = QPushButton('Refresh')
        refresh.clicked.connect(self._refresh_accounts)
        action_row(v, 'Refresh accounts', 'Look again for agents and models, and refresh usage.', refresh)
        return page

    def _account_terminal(self, key: str, args: list[str]):
        from ..agents import platform_util as pu
        tool = {'claude': 'claude-code', 'codex': 'codex', 'pi': 'pi'}.get(key, key)
        exe = next((b.get('executable') for b in self.core.backends if b['key'] == tool), '') or \
            {'claude': 'claude'}.get(key, key)
        script = Path(self.core.root) / 'launchers' / f'{key}-account.sh'
        script.parent.mkdir(parents=True, exist_ok=True)
        script.write_text('#!/bin/sh\n' + ' '.join([json.dumps(exe)] + args) + '\necho\necho "Done. You can close '
                          'this window and press Refresh in Agent Hub."\nread _\n', encoding='utf8')
        script.chmod(0o700)
        manual = pu.open_terminal(script)
        if manual:
            QMessageBox.information(self, 'Account', 'Run this in a terminal:\n\n' + manual)

    def _test_backend(self, key: str):
        self.accounts_status.setText('Testing…')

        def work(log, progress):
            from .. import setup_info as si
            si.reset_cache()
            acc = si.accounts(self.core.backends, self.core.ai_conf, refresh=True)
            info = acc.get('claude' if key == 'claude-code' else 'codex') or {}
            return ('Signed in and working.' if info.get('signed_in') else 'Not signed in.') if info.get('installed') \
                else 'Not installed.'
        self._job(work, lambda text: self.accounts_status.setText(html.escape(str(text))))

    def _refresh_accounts(self):
        self.accounts_status.setText('Looking again…')
        setup_info.reset_cache()
        self.core.refresh_backends()
        for group in ('anthropic', 'openai'):
            try:
                self.core.refresh_usage(group)
            except Exception:
                pass
        self._fill_connections()
        self.accounts_status.setText('Done: ' + ', '.join(b['label'] for b in self.core.backends) + '.')

    def _sec_api_keys(self):
        page = strip_stretch(self._providers())
        return page

    def _sec_local_models(self):
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        local = [b for b in self.core.backends if b.get('group') == 'local']
        v.addWidget(hint('Free and private, for chat only. Ollama is found by itself; add LM Studio or llama.cpp '
                         'with Add account.'))
        v.addWidget(status_line(bool(local), 'Running now: ' + (', '.join(b['label'] for b in local) if local else
                                                                'none') + '.'))
        local_btn = QPushButton('Suggest…')
        local_btn.clicked.connect(self._suggest_local)
        action_row(v, 'Suggest a local model', "Picked for this computer's memory and graphics card.", local_btn)
        from PySide6.QtWidgets import QProgressBar
        self.local_bar = QProgressBar()
        self.local_bar.hide()
        self.local_status = hint('')
        v.addWidget(self.local_bar)
        v.addWidget(self.local_status)
        return page

    # ------------------------------------------------------------------ Agents
    AGENT_CARDS = (
        ('pi', 'Pi', 'ai', 'Routes each request to the best model and splits big tasks.',
         'npm install -g @earendil-works/pi-coding-agent', ['pi']),
        ('claude', 'Claude Code', 'prompt', "Anthropic's coding agent, uses your Claude subscription.",
         'npm install -g @anthropic-ai/claude-code', ['auth', 'login']),
        ('codex', 'Codex', 'run', "OpenAI's agent, uses your ChatGPT subscription.",
         'npm install -g @openai/codex', ['login']),
    )

    @staticmethod
    def agent_state(key: str, acc: dict) -> tuple[str, str]:
        """('missing' | 'signed-out' | 'ready', the status line) of one agent."""
        info = acc.get(key) or {}
        if key == 'pi':
            installed = bool(info.get('installed') or info.get('managed'))
            signed = bool(info.get('managed') or info.get('accounts'))
        else:
            installed, signed = bool(info.get('installed')), bool(info.get('signed_in'))
        if not installed:
            return 'missing', 'Not installed'
        if not signed:
            return 'signed-out', 'Installed, not signed in'
        return 'ready', 'Installed and signed in'

    def _sec_agents(self):
        """One card per agent: icon, name, purpose, status and one button that fits the status (Install help,
        Sign in, Test). Paths, the host's Pi setup, Pi's router and the rest are in each card's Advanced part
        (collapsed); worktrees and GitHub, shared by every agent, below."""
        from .collapsible import Collapsible
        from .svg_icons import icon as line_icon
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        acc = setup_info.cached() or setup_info.accounts(self.core.backends, self.core.ai_conf)
        self.agent_cards = {}
        for key, title, icon_name, purpose, install, login in self.AGENT_CARDS:
            state, line = self.agent_state(key, acc)
            card = QFrame()
            card.setObjectName('hubCard')
            c = QVBoxLayout(card)
            c.setContentsMargins(14, 12, 14, 12)
            c.setSpacing(6)
            top = QHBoxLayout()
            top.setSpacing(10)
            pic = QLabel()
            pic.setPixmap(line_icon(icon_name).pixmap(22, 22))
            pic.setAlignment(Qt.AlignmentFlag.AlignTop)
            top.addWidget(pic)
            text = QVBoxLayout()
            text.setSpacing(2)
            name = QLabel(title)
            name.setObjectName('hubCardTitle')
            text.addWidget(name)
            what = QLabel(purpose)
            what.setWordWrap(True)
            text.addWidget(what)
            status = status_line(state == 'ready' if state != 'missing' else None, line)
            status.setObjectName('hubStatus' if state == 'ready' else 'hubHint')
            text.addWidget(status)
            top.addLayout(text, 1)
            label = {'missing': 'Install help', 'signed-out': 'Sign in', 'ready': 'Test'}[state]
            primary = QPushButton(label)
            primary.setProperty('primary', True)
            primary.setObjectName(f'hubAgentPrimary_{key}')
            primary.clicked.connect(lambda _=False, k=key, st=state, i=install, a=login: self._agent_action(k, st, i, a))
            top.addWidget(primary, 0, Qt.AlignmentFlag.AlignTop)
            c.addLayout(top)
            adv = Collapsible('Advanced')
            adv.setObjectName(f'hubAgentAdvanced_{key}')
            self._agent_advanced(key, adv, acc, install)
            c.addWidget(adv)
            self.agent_cards[key] = {'card': card, 'status': status, 'primary': primary, 'advanced': adv,
                                     'state': state}
            v.addWidget(card)
        self.agent_result = hint('')
        self.agent_result.hide()
        v.addWidget(self.agent_result)
        return page

    def _agent_advanced(self, key: str, adv, acc: dict, install: str):
        tool = {'pi': 'pi', 'claude': 'claude-code', 'codex': 'codex'}[key]
        backend = next((b for b in self.core.backends if b['key'] == tool), None)
        exe = (backend or {}).get('executable', '')
        adv.addWidget(hint('Program: <code>' + html.escape(exe or 'not found on this computer') + '</code>'))
        adv.addWidget(hint('Install command: <code>' + html.escape(install) + '</code>'))
        if key == 'pi':
            adv.addWidget(strip_stretch(self._pi()))
            for page_title, widget in getattr(self, 'host_agent_pages', []):
                head = QLabel(page_title)
                head.setObjectName('hubSectionTitle')
                head.setTextFormat(Qt.TextFormat.PlainText)
                adv.addWidget(head)
                adv.addWidget(widget)
            return
        info = acc.get(key) or {}
        line = setup_info.summary_lines({key: info, 'pi': {'installed': True}})[0 if key == 'claude' else 1]
        adv.addWidget(hint(html.escape(line)))
        row = QHBoxLayout()
        out = QPushButton('Sign out')
        out.setEnabled(bool(info.get('signed_in')))
        out.clicked.connect(lambda _=False, k=key: self._account_terminal(k, ['auth', 'logout'] if k == 'claude'
                                                                          else ['logout']))
        again = QPushButton('Look again')
        again.clicked.connect(self._refresh_agents)
        row.addWidget(out)
        row.addWidget(again)
        row.addStretch(1)
        adv.addLayout(row)

    def _agent_action(self, key: str, state: str, install: str, login: list[str]):
        if state == 'missing':
            QMessageBox.information(self, 'Install', f'Install it with npm (Node.js 20 or later):\n\n  {install}\n\n'
                                    'Then sign in, and press Look again under Advanced.')
            return
        if state == 'signed-out':
            if key == 'pi':
                self._account_terminal('pi', [])
            else:
                self._account_terminal(key, login)
            return
        self._test_agent(key)

    def _test_agent(self, key: str):
        self.agent_result.setText('Testing…')
        self.agent_result.show()

        def work(log, progress):
            from .. import setup_info as si
            si.reset_cache()
            acc = si.accounts(self.core.backends, self.core.ai_conf, refresh=True)
            return self.agent_state(key, acc)[1]
        name = {'pi': 'Pi', 'claude': 'Claude Code', 'codex': 'Codex'}[key]
        self._job(work, lambda text: self.agent_result.setText(html.escape(f'{name}: {text}.')))

    def _refresh_agents(self):
        setup_info.reset_cache()
        self.core.refresh_backends()
        self._fill_connections()

    def _sec_worktrees(self):
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        self.worktrees_box = QCheckBox('On')
        self.worktrees_box.setChecked(bool(self.conf.get('worktrees', True)))
        from .. import settings_layout
        action_row(v, 'Worktree per chat', settings_layout.SETTINGS['worktrees'][3], self.worktrees_box)
        self.wt_fields = {}
        for key in ('worktrees_root', 'repos_root', 'ci_command'):
            title, help_text = settings_layout.SETTINGS[key][2:4]
            edit = QLineEdit(str(self.conf.get(key, '')))
            edit.setPlaceholderText('default')
            action_row(v, title, help_text, edit)
            self.wt_fields[key] = edit
        return page

    def _sec_worktrees_advanced(self):
        """Worktrees (used by every agent) in a collapsed Advanced section."""
        from .collapsible import Collapsible
        adv = Collapsible('Advanced: worktrees')
        adv.setObjectName('hubWorktreesAdvanced')
        adv.addWidget(self._sec_worktrees())
        return adv

    def _sec_github(self):
        page = strip_stretch(self._connections(github_only=True))
        return page

    # ------------------------------------------------------------------ Routing & usage
    def _sec_usage(self):
        page = strip_stretch(self._usage())
        lay = page.layout()
        self.auto_refresh = QCheckBox('On')
        self.auto_refresh.setChecked(bool(self.conf.get('usage_auto_refresh', True)))
        row = QWidget()
        rl = QVBoxLayout(row)
        rl.setContentsMargins(0, 0, 0, 0)
        action_row(rl, 'Refresh at start', 'Update values older than 3 hours. For Claude this sends one tiny request.',
                   self.auto_refresh)
        lay.insertWidget(2, row)
        return page

    # ------------------------------------------------------------------ Mode & server
    MODE_CHOICES = (
        ('direct', 'Cloud only (no agents)', 'Chat with cloud or local models. No agents, no file tools.'),
        ('local', 'This computer', 'Agents run here in the background, also when the window is closed.'),
        ('remote', 'My server', 'Agents run on your own server; this app is one of its devices.'),
    )

    def _sec_mode(self):
        """Where the AI runs (three plain choices), the server address with its test beside it, the port under
        Advanced."""
        from .collapsible import Collapsible
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        self.mode_combo = QComboBox()
        self.mode_combo.setObjectName('hubModeCombo')
        for key, label, _text in self.MODE_CHOICES:
            self.mode_combo.addItem(label, key)
        self._mode_stored = self.conf.get('mode', '')
        self.mode_combo.setCurrentIndex(max(0, self.mode_combo.findData(self._mode_stored or 'direct')))
        self.mode_text = hint('')
        row = action_row(v, 'Where the AI runs', '', self.mode_combo)
        row.layout().itemAt(0).layout().addWidget(self.mode_text)
        self.mode_combo.currentIndexChanged.connect(self._mode_changed)
        self._mode_changed()
        head = QLabel('Server address')
        v.addWidget(head)
        addr = QHBoxLayout()
        addr.setSpacing(8)
        self.remote_url = QLineEdit(self.conf.get('remote_url', ''))
        self.remote_url.setPlaceholderText('https://your-server.tailnet.ts.net')
        self.remote_url.setToolTip('The https address of your server on Tailscale.')
        self.remote_url.setAccessibleName('Server address')
        addr.addWidget(self.remote_url, 1)
        self.test_button = QPushButton('Test connection')
        self.test_button.setObjectName('hubTestConnection')
        self.test_button.clicked.connect(self._test_server)
        addr.addWidget(self.test_button)
        v.addLayout(addr)
        self.server_status = hint('')
        self.server_status.hide()
        v.addWidget(self.server_status)
        adv = Collapsible('Advanced')
        adv.setObjectName('hubModeAdvanced')
        from PySide6.QtWidgets import QSpinBox
        self.server_port = QSpinBox()
        self.server_port.setRange(1, 65535)
        self.server_port.setValue(int(self.conf.get('server_port', 8765) or 8765))
        self.server_port.setAccessibleName('Port')
        box = QWidget()
        bl = QVBoxLayout(box)
        bl.setContentsMargins(0, 0, 0, 0)
        action_row(bl, 'Port', 'The engine listens on 127.0.0.1 at this port. Default 8765.', self.server_port)
        names = ', '.join(self.conf.get('serve_hosts') or []) or 'none'
        bl.addWidget(hint('Tailscale names: ' + html.escape(names) + '. Change them in the web interface.'))
        adv.addWidget(box)
        v.addWidget(adv)
        return page

    def _mode_changed(self, *_):
        key = self.mode_combo.currentData()
        self.mode_text.setText(next(text for k, _l, text in self.MODE_CHOICES if k == key))

    def mode_value(self) -> str:
        """The stored mode: '' (first run not done) stays '' unless another choice was made."""
        key = self.mode_combo.currentData() or 'direct'
        return '' if key == 'direct' and self._mode_stored == '' else key

    def _test_server(self):
        url = self.remote_url.text().strip().rstrip('/')
        self.server_status.show()
        if not url.startswith(('https://', 'http://')):
            self.server_status.setText('Give the full address, for example https://myserver.tail1234.ts.net')
            return
        self.server_status.setText('Testing…')

        def work(log, progress):
            return server_check(url)
        self._job(work, lambda rows: self.server_status.setText(
            html.escape(str(rows)) if isinstance(rows, Exception) else '<br>'.join(
                f"<b>{html.escape(r['name'])}</b>: {html.escape(r['text'])}" for r in rows)))

    def _sec_guide(self):
        """The diagram, three short sentences and a link to the full guide (no long text in the settings)."""
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        here = Path(__file__).resolve().parents[1] / 'web'
        svg = next((p for p in (here / 'dist' / 'img' / 'server-overview.svg',
                                here / 'src' / 'img' / 'server-overview.svg') if p.exists()), None)
        if svg is not None:
            try:
                from PySide6.QtCore import QByteArray
                from PySide6.QtSvgWidgets import QSvgWidget
                pic = QSvgWidget()
                pic.load(QByteArray(themed_svg(svg.read_text(encoding='utf8')).encode('utf8')))
                ratio = pic.renderer().defaultSize()
                pic.setMinimumHeight(200)
                pic.setMaximumHeight(int(620 * ratio.height() / max(1, ratio.width())) + 30)
                pic.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
                pic.setAccessibleName('Your devices reach your server through Tailscale; the server runs the agents')
                pic.setObjectName('hubServerDiagram')
                v.addWidget(pic)
            except Exception:
                pass
        for line in GUIDE_SUMMARY:
            v.addWidget(hint(html.escape(line)))
        v.addWidget(hint(f'<a href="{GUIDE_URL}">Read the full guide</a>'))
        return page

    def _sec_devices(self):
        """Pair a device right here (code and QR code) and revoke paired ones; the web interface does the same."""
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        pair = QPushButton('Pair a device')
        pair.setObjectName('hubPairDevice')
        pair.setProperty('primary', True)
        pair.clicked.connect(self._pair_device)
        row.addWidget(pair)
        row.addStretch(1)
        v.addLayout(row)
        self.device_box = QVBoxLayout()
        self.device_box.setSpacing(4)
        v.addLayout(self.device_box)
        self._fill_devices()
        v.addWidget(hint('A code works once, for five minutes. You can also pair from the web interface.'))
        return page

    def _devices_store(self):
        from ..engine.devices import Devices
        return Devices(Path(self.core.root) / 'engine')

    def _fill_devices(self):
        while self.device_box.count():
            item = self.device_box.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        try:
            found = self._devices_store().list()
        except Exception:
            found = []
        found = [d for d in found if d.get('kind') != 'local']
        self.device_rows = {}
        if not found:
            empty = hint('No paired device yet.')
            self.device_box.addWidget(empty)
            return
        import datetime as _dt
        for d in found:
            row = QWidget()
            row.setObjectName('hubDeviceRow')
            h = QHBoxLayout(row)
            h.setContentsMargins(0, 0, 0, 0)
            when = _dt.datetime.fromtimestamp(d.get('created') or 0).strftime('%d %b %Y') if d.get('created') else ''
            name = QLabel(html.escape(d.get('name', 'Device')) + (f' · paired {when}' if when else ''))
            h.addWidget(name, 1)
            revoke = QPushButton('Revoke')
            revoke.setToolTip('This device can no longer reach the engine')
            revoke.clicked.connect(lambda _=False, i=d['id'], n=d.get('name', 'Device'): self._revoke_device(i, n))
            h.addWidget(revoke)
            self.device_box.addWidget(row)
            self.device_rows[d['id']] = row

    def _revoke_device(self, device_id: str, name: str = ''):
        if getattr(self, '_confirm_revoke', True) and QMessageBox.question(
                self, 'Revoke device', f'Revoke {name}? It can no longer reach this engine.') != \
                QMessageBox.StandardButton.Yes:
            return
        self._devices_store().revoke(device_id)
        self._fill_devices()

    def _pair_device(self):
        from PySide6.QtWidgets import QDialog, QDialogButtonBox
        store = self._devices_store()
        code = store.new_code('')
        hosts = self.conf.get('serve_hosts') or []
        base = ('https://' + hosts[0]) if hosts else f"http://127.0.0.1:{int(self.conf.get('server_port', 8765))}"
        link = f"{base}/#pair={code['code']}"
        dialog = QDialog(self)
        dialog.setWindowTitle('Pair a device')
        dialog.setObjectName('hubPairDialog')
        lay = QVBoxLayout(dialog)
        lay.addWidget(hint('On the phone or PC, open the address and type the code, or scan the QR code.'))
        big = QLabel(code['code'][:4] + ' ' + code['code'][4:])
        big.setObjectName('hubPairCode')
        big.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        f = big.font()
        f.setPointSizeF(f.pointSizeF() * 2.2)
        f.setBold(True)
        f.setLetterSpacing(f.SpacingType.AbsoluteSpacing, 3)
        big.setFont(f)
        big.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(big)
        from ..engine.devices import qr_svg
        svg = qr_svg(link)
        if svg:
            from PySide6.QtCore import QByteArray
            from PySide6.QtSvgWidgets import QSvgWidget
            qr = QSvgWidget()
            qr.load(QByteArray(svg.encode('utf8')))
            qr.setFixedSize(220, 220)
            qr.setObjectName('hubPairQr')
            qr.setAccessibleName('QR code with the pairing link')
            lay.addWidget(qr, 0, Qt.AlignmentFlag.AlignCenter)
        addr = QLabel(html.escape(link))
        addr.setObjectName('hubHint')
        addr.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        addr.setWordWrap(True)
        addr.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(addr)
        lay.addWidget(hint('Valid once, for five minutes.'))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(dialog.reject)
        lay.addWidget(buttons)
        dialog.finished.connect(lambda _r: self._fill_devices())
        self.pair_dialog = dialog
        self.pair_code = code['code']
        dialog.open()
        return dialog

    # ------------------------------------------------------------------ Skills
    def _sec_skills(self):
        """Add a skill (field, file, folder, drop) with a preview card first, then the installed skills; the tool
        servers (MCP) below."""
        from .skills_page import SkillsPage
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        self.skills_page = SkillsPage(self.core, page)
        v.addWidget(self.skills_page)
        mcp = self.conf.get('mcp_servers') or []
        title = QLabel('Tool servers (MCP)')
        title.setObjectName('hubSectionTitle')
        v.addWidget(title)
        v.addWidget(hint('<br>'.join(f"{html.escape(m.get('name', ''))}: "
                                     f"{'on' if m.get('enabled') else 'off'}" for m in mcp) or
                         'None yet. Tool servers come from a preview card and stay off until you turn them on.'))
        return page

    def _save_skills(self):
        if not hasattr(self, 'skill_list'):
            return
        try:
            path = Path(self.core.root) / 'skills' / 'skills.json'
            index = json.loads(path.read_text(encoding='utf8'))
        except (OSError, ValueError):
            return
        changed = False
        for i in range(self.skill_list.count()):
            item = self.skill_list.item(i)
            name = item.data(Qt.ItemDataRole.UserRole)
            if name in index:
                on = item.checkState() == Qt.CheckState.Checked
                if bool(index[name].get('enabled', True)) != on:
                    index[name]['enabled'] = on
                    changed = True
        if changed:
            from ..agents.security import atomic_json
            atomic_json(path, index)

    # ------------------------------------------------------------------ Calendar, To-do, Email
    def _sec_organizer_page(self, key: str):
        """The Calendar, To-do or Email page (0.7: one page each; the assistant's options are on them)."""
        from .organizer.settings_pages import PAGE_KEYS
        cls = PAGE_KEYS[key]
        return self._extra(cls.title, lambda parent, c=cls: c(self.core.organizer, self.conf, parent))

    # ------------------------------------------------------------------ Updates
    def _sec_updates(self):
        from .updates_page import UpdatesPage
        self.updates_page = UpdatesPage(self.core, self.conf, self)
        return self.updates_page

    # ------------------------------------------------------------------ About
    def _sec_about(self):
        from .. import __version__
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        v.addWidget(QLabel(f'<b>Agent Hub {html.escape(__version__)}</b>'))
        v.addWidget(hint('One assistant for your AI accounts and agents. MIT licence. '
                         '<a href="https://github.com/maxlpld/Agent-Hub">Project page</a>'))
        v.addWidget(hint('Your chats and settings are stored in this folder. Keys stay in the system keyring.'))
        row = QHBoxLayout()
        path = QLineEdit(str(self.core.root))
        path.setObjectName('hubPath')                 # a value, not a description: shown whole, scrollable, copyable
        path.setReadOnly(True)
        path.setAccessibleName('Data folder')
        path.setCursorPosition(0)
        row.addWidget(path, 1)
        open_folder = QPushButton('Open folder')
        from .svg_icons import set_icon
        set_icon(open_folder, 'folder')

        def _open():
            from PySide6.QtCore import QUrl
            from PySide6.QtGui import QDesktopServices
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.core.root)))
        open_folder.clicked.connect(_open)
        row.addWidget(open_folder)
        v.addLayout(row)
        return page

    # ------------------------------------------------------------------ host page
    def _sec_host(self, title, factory, saver):
        return strip_stretch(self._extra(title, factory, saver))
