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
        action_row(v, 'Interface', 'Native (Qt widgets) or the web interface; used the next time Agent Hub or the '
                   'host app starts.', self.interface_combo)
        self.enter = QCheckBox('On')
        self.enter.setChecked(self.conf['send_with_enter'])
        action_row(v, 'Enter sends the message', 'Shift+Enter makes a new line. Off: Ctrl+Enter sends.', self.enter)
        keys = QPushButton('Show shortcuts (F1)')
        keys.clicked.connect(self._show_shortcuts)
        action_row(v, 'Keyboard shortcuts', 'Every action has a shortcut; F1 lists them.', keys)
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
            self.open_group = self._radios(v, [('panel', f'Open as a panel in the {self.host.label} window '
                                                         '(default)'), ('window', 'Open in its own window')],
                                           self.conf['open_mode'], self)
            self.close_group = self._radios(v, [('hide', 'Closing the detached window hides it (chats keep '
                                                         'running)'),
                                                ('redock', 'Closing the detached window docks it back')],
                                            self.conf['detached_close'], self)
        self.keep_running = QCheckBox('On')
        self.keep_running.setChecked(bool(self.conf.get('keep_running')))
        action_row(v, 'Keep the engine running in the background', 'Agents keep working after the window closes '
                   '(web interface).', self.keep_running)
        from ..engine import service
        try:
            st = service.status()
        except Exception:
            st = {}
        self.service_btn = QPushButton('Remove' if st.get('installed') else 'Install')
        self.service_btn.clicked.connect(self._toggle_service)
        action_row(v, 'Start with the system', 'A background service starts the engine when you log in (systemd, '
                   'launchd or a log-on task).' + (' Installed.' if st.get('installed') else ''), self.service_btn)
        if self.host.name == 'standalone':
            launcher = QPushButton('Create')
            launcher.clicked.connect(self._launcher)
            action_row(v, 'Applications menu entry', 'Adds Agent Hub to your applications menu and the agent-hub '
                       'command.', launcher)
        rerun = QPushButton('Run again')
        rerun.clicked.connect(self._rerun_setup)
        action_row(v, 'First-run setup', 'Mode, accounts and models, step by step.', rerun)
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
        for key, title, text in (('push_approval', 'Approvals waiting', 'When an agent waits for your answer.'),
                                 ('push_run_finished', 'Finished replies', 'When a reply is ready.'),
                                 ('push_reminder', 'Reminders and deadlines', 'Calendar reminders and to-do '
                                                                              'deadlines.')):
            box = QCheckBox('On')
            box.setChecked(bool(self.conf.get(key, True)))
            action_row(v, title, text + ' On paired phones and browsers (web push) and as desktop notifications.',
                       box)
            self.push_boxes[key] = box
        return page

    # ------------------------------------------------------------------ AI accounts
    def _sec_subscriptions(self):
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        v.addWidget(hint('A website subscription (claude.ai, chatgpt.com) is used through its official agent: Claude '
                         'Code for Claude, Codex for ChatGPT. Signing in happens in that tool.'))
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
            connect = QPushButton('Disconnect' if info.get('signed_in') else 'Connect')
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
        action_row(v, 'Refresh accounts and usage', 'Look again for agents, sign-ins and local models, and refresh '
                   'the usage rings.', refresh)
        return page

    def _account_terminal(self, key: str, args: list[str]):
        from ..agents import platform_util as pu
        exe = next((b.get('executable') for b in self.core.backends
                    if b['key'] == ('claude-code' if key == 'claude' else 'codex')), '') or key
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
        v.addWidget(hint('Local models run on this computer, free and private, for chat (no file tools). Ollama is '
                         'found automatically; LM Studio and llama.cpp servers are added with Add… under API keys '
                         '(choose the local server).'))
        v.addWidget(status_line(bool(local), 'Running now: ' + (', '.join(b['label'] for b in local) if local else
                                                                'none (start Ollama, LM Studio or a llama.cpp '
                                                                'server)') + '.'))
        local_btn = QPushButton('Suggest…')
        local_btn.clicked.connect(self._suggest_local)
        action_row(v, 'Suggest a local model for this computer', 'From its memory and graphics card; downloaded '
                   'with Ollama after you confirm.', local_btn)
        from PySide6.QtWidgets import QProgressBar
        self.local_bar = QProgressBar()
        self.local_bar.hide()
        self.local_status = hint('')
        v.addWidget(self.local_bar)
        v.addWidget(self.local_status)
        return page

    # ------------------------------------------------------------------ Agents
    def _sec_agents(self):
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        acc = setup_info.cached() or setup_info.accounts(self.core.backends, self.core.ai_conf)
        lines = setup_info.summary_lines(acc)
        rows = (('Pi', 'An agent that routes each request to the accounts signed in to Pi (and a router extension '
                       'if you use one).', lines[2], 'npm install -g @earendil-works/pi-coding-agent, then run pi '
                                                     'once to sign in.'),
                ('Claude Code', "Anthropic's coding agent; uses your Claude subscription or an API key.", lines[0],
                 'npm install -g @anthropic-ai/claude-code, then run claude once to sign in.'),
                ('Codex', "OpenAI's coding agent; uses your ChatGPT subscription or an API key.", lines[1],
                 'npm install -g @openai/codex, then run codex login.'))
        for title, what, state, install in rows:
            box = QGroupBox(title)
            box.setObjectName('hubSection')
            b = QVBoxLayout(box)
            b.addWidget(QLabel(what))
            b.addWidget(status_line('not installed' not in state, state))
            if 'not installed' in state:
                b.addWidget(hint('Install: <code>' + html.escape(install) + '</code>'))
            if title == 'Pi':
                b.addWidget(strip_stretch(self._pi()))
                for page_title, widget in getattr(self, 'host_agent_pages', []):
                    sub = QGroupBox(page_title)
                    QVBoxLayout(sub).addWidget(widget)
                    b.addWidget(sub)
            v.addWidget(box)
        return page

    def _sec_worktrees(self):
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        self.worktrees_box = QCheckBox('On')
        self.worktrees_box.setChecked(bool(self.conf.get('worktrees', True)))
        action_row(v, 'One git worktree per chat', 'A chat that works in a repository gets its own branch and folder; '
                   'merged after CI passes.', self.worktrees_box)
        self.wt_fields = {}
        for key, title, help_text in (('worktrees_root', 'Worktrees folder', 'Empty: ~/github/.worktrees.'),
                                      ('repos_root', 'Repositories folder', 'Where a repository cloned from a GitHub '
                                                                            'URL goes; empty: ~/github.'),
                                      ('ci_command', 'CI command', 'Run before a merge; empty: ~/github/tools/'
                                                                   'local-ci when present.')):
            edit = QLineEdit(str(self.conf.get(key, '')))
            edit.setPlaceholderText('default')
            action_row(v, title, help_text, edit)
            self.wt_fields[key] = edit
        return page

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
        action_row(rl, 'Refresh old usage values at start', 'When the saved values are older than 3 hours. For Claude '
                   'this sends one tiny request, which uses a tiny amount of the subscription.', self.auto_refresh)
        lay.insertWidget(2, row)
        return page

    # ------------------------------------------------------------------ Mode & server
    def _sec_mode(self):
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        self.mode_combo = QComboBox()
        for key, label in (('', 'Not chosen yet (Direct)'), ('direct', 'Direct: the engine runs in this app'),
                           ('local', 'Local agent: a background engine on this computer'),
                           ('remote', 'Remote agent: your own server')):
            self.mode_combo.addItem(label, key)
        self.mode_combo.setCurrentIndex(max(0, self.mode_combo.findData(self.conf.get('mode', ''))))
        action_row(v, 'Mode', 'Modes 2 and 3 are the same Agent Hub; only the place where the engine runs differs.',
                   self.mode_combo)
        self.remote_url = QLineEdit(self.conf.get('remote_url', ''))
        self.remote_url.setPlaceholderText('https://your-server.tailnet.ts.net')
        action_row(v, 'Server address', 'For the remote agent mode (through Tailscale; never exposed to the '
                   'internet). Pairing and the connection test are in the web interface.', self.remote_url)
        self.server_port = QLineEdit(str(self.conf.get('server_port', 8765)))
        action_row(v, 'Engine port', 'Port of the background engine on 127.0.0.1.', self.server_port)
        return page

    def _sec_guide(self):
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        here = Path(__file__).resolve().parents[1] / 'web'
        guide_file = next((p for p in (here / 'dist' / 'guide' / 'server-guide.json',
                                       here / 'src' / 'guide' / 'server-guide.json') if p.exists()), None)
        svg = next((p for p in (here / 'dist' / 'img' / 'server-overview.svg',
                                here / 'src' / 'img' / 'server-overview.svg') if p.exists()), None)
        if svg is not None:
            try:
                import re
                from PySide6.QtCore import QByteArray
                from PySide6.QtSvgWidgets import QSvgWidget
                from . import theme
                t = theme.tokens()
                text = svg.read_text(encoding='utf8')
                # Qt's SVG renderer knows no CSS variables or media queries: the theme's colours are written in
                text = re.sub(r'@media[^{]*\{(?:[^{}]*\{[^{}]*\})*[^{}]*\}', '', text)
                text = re.sub(r'var\(--([a-z-]+),\s*(#[0-9A-Fa-f]{3,8})\)',
                              lambda m: str(t.get(m.group(1).replace('-', '_')) or m.group(2)), text)
                pic = QSvgWidget()
                pic.load(QByteArray(text.encode('utf8')))
                ratio = pic.renderer().defaultSize()
                pic.setMinimumHeight(220)
                pic.setMaximumHeight(int(560 * ratio.height() / max(1, ratio.width())) + 40)
                pic.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
                pic.setAccessibleName('How the server setup fits together')
                v.addWidget(pic)
            except Exception:
                pass
        if guide_file is not None:
            try:
                guide = json.loads(guide_file.read_text(encoding='utf8'))
                v.addWidget(QLabel('<b>' + html.escape(guide.get('title', '')) + '</b>'))
                for line in guide.get('summary', []):
                    v.addWidget(hint(html.escape(line)))
            except (OSError, ValueError):
                pass
        v.addWidget(hint('The full guide, pairing a phone and the paired devices are in the web interface '
                         '(Settings › Mode & server), and in docs/SERVER_MODE.md.'))
        return page

    def _sec_devices(self):
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        try:
            from ..engine.devices import Devices
            found = Devices(Path(self.core.root) / 'engine').list()
        except Exception:
            found = []
        lst = QListWidget()
        for d in found:
            lst.addItem(f"{d.get('name', 'device')} — paired {d.get('created_text', '') or ''}".strip(' —'))
        if not found:
            lst.addItem('No paired device yet.')
        lst.setMaximumHeight(110)
        v.addWidget(lst)
        v.addWidget(hint('Pair or revoke devices in the web interface (a code or a QR code, valid five minutes).'))
        return page

    # ------------------------------------------------------------------ Skills
    def _sec_skills(self):
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        try:
            index = json.loads((Path(self.core.root) / 'skills' / 'skills.json').read_text(encoding='utf8'))
        except (OSError, ValueError):
            index = {}
        self.skill_list = QListWidget()
        for name, meta in sorted(index.items()):
            item = QListWidgetItem(f"{name} — {meta.get('description', '')}".strip(' —'))
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if meta.get('enabled', True) else Qt.CheckState.Unchecked)
            item.setData(Qt.ItemDataRole.UserRole, name)
            self.skill_list.addItem(item)
        if not index:
            self.skill_list.addItem('No skill installed yet.')
        v.addWidget(self.skill_list)
        v.addWidget(hint('Ask in a chat ("install the skill at …") or use the web interface to install one from a '
                         'folder, a zip or a git URL; Agent Hub shows what it contains and its checksum first. A '
                         'skill is linked into Claude Code, Codex and Pi when their folders exist.'))
        mcp = self.conf.get('mcp_servers') or []
        v.addWidget(QLabel('<b>Tool servers (MCP)</b>'))
        v.addWidget(hint('<br>'.join(f"{html.escape(m.get('name', ''))} — "
                                     f"{'enabled' if m.get('enabled') else 'disabled'}" for m in mcp) or
                         'None added. A tool server is added from an approval card and stays disabled until you '
                         'enable it.'))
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
    def _sec_organizer(self):
        from .organizer.settings_pages import PAGES as ORGANIZER_PAGES
        tabs = QTabWidget()
        tabs.setObjectName('hubOrganizerTabs')
        tabs.setDocumentMode(True)
        self.organizer_tabs = tabs
        for cls in ORGANIZER_PAGES:
            page = self._extra(cls.title, lambda parent, c=cls: c(self.core.organizer, self.conf, parent))
            tabs.addTab(page, {'E-mail accounts': 'Email', 'Assistant & Organizer': 'Assistant'}.get(cls.title,
                                                                                                    cls.title))
        return tabs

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
        v.addWidget(hint('One assistant for your AI accounts and agents, in its own window, in a host app and on your '
                         'phone. MIT licence. <a href="https://github.com/maxlpld/Agent-Hub">Project page</a>.'))
        v.addWidget(hint('Data folder: <code>' + html.escape(str(self.core.root)) + '</code> (chats, projects, '
                         'settings, usage). Keys stay in the system keyring.'))
        return page

    # ------------------------------------------------------------------ host page
    def _sec_host(self, title, factory, saver):
        return strip_stretch(self._extra(title, factory, saver))

    def _sec_host_integrations(self):
        return strip_stretch(self._connections(integrations_only=True))
