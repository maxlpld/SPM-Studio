"""The structure of Agent Hub's settings, shared by the native window and the web interface (Qt-free).

A few clear pages, each explained by one plain sentence at its top, with the same order, names and icons in both
interfaces. Every stored setting (``settings.DEFAULTS``) is listed here with the page and section where it is
changed, its label and its help text; both interfaces search these texts (help = tooltip), and a test checks that
no stored key is left out, so the reorganisation lost no option.

A host app can add pages through the host contract (``Host.settings_pages()``). Each one is named by what it
contains, with the title, icon and intro the host gives (for example "Literature" with the book icon); it is shown
only while running inside that host, and never named after the host. No host name is written here.
"""
from __future__ import annotations

PAGES = [
    {'key': 'general', 'title': 'General', 'icon': 'settings',
     'intro': 'How Agent Hub looks, starts and behaves on this computer.'},
    {'key': 'accounts', 'title': 'AI accounts', 'icon': 'key',
     'intro': 'The cloud subscriptions, API keys and local models Agent Hub can use, with their status.'},
    {'key': 'agents', 'title': 'Agents', 'icon': 'ai',
     'intro': 'Agents are AI programs that can use tools and work on your files. Agent Hub can use these:'},
    {'key': 'routing', 'title': 'Routing & usage', 'icon': 'compare',
     'intro': 'Which model answers when you choose Auto, how many requests run at once, and the usage rings.'},
    {'key': 'permissions', 'title': 'Permissions', 'icon': 'shield',
     'intro': 'Where agents may work without asking you; sending anything always asks.'},
    {'key': 'mode', 'title': 'Mode & server', 'icon': 'server',
     'intro': 'Where the Agent Hub engine runs: in this app, as a background service, or on your own server.'},
    {'key': 'skills', 'title': 'Skills', 'icon': 'skill',
     'intro': 'Extra abilities and tool servers you add to every agent, checked before they are installed.'},
    {'key': 'organizer', 'title': 'Calendar, To-do, Email', 'icon': 'calendar',
     'intro': 'Your calendar, to-do list and e-mail accounts, and what the assistant may do with them.'},
    {'key': 'voice', 'title': 'Voice', 'icon': 'mic',
     'intro': 'Dictate messages with your microphone, offline by default.'},
    {'key': 'updates', 'title': 'Updates', 'icon': 'download',
     'intro': 'Your Agent Hub version and new releases.'},
    {'key': 'about', 'title': 'About', 'icon': 'info',
     'intro': 'Version, data folder, diagnostics and licence.'},
]
HOST_PAGE_ICON = 'plug'           # a host page without an icon of its own


def host_page_specs(host_pages) -> list[dict]:
    """The host's pages as page specs. ``host_pages``: (title, factory, saver, place, icon, intro) tuples from
    ``Host.settings_pages()`` or dicts with ``title`` / ``icon`` / ``intro`` / ``place``. Pages placed under
    Agents (``place == 'agents'``) are not separate pages."""
    specs = []
    for entry in host_pages or []:
        if isinstance(entry, dict):
            title, place = str(entry.get('title', '')), entry.get('place', 'page')
            icon, intro = entry.get('icon') or '', entry.get('intro') or ''
        else:
            title = str(entry[0])
            place = entry[3] if len(entry) > 3 else 'page'
            icon = entry[4] if len(entry) > 4 else ''
            intro = entry[5] if len(entry) > 5 else ''
        if place == 'agents' or not title:
            continue
        specs.append({'key': f'host-{len(specs) + 1}', 'title': title, 'icon': icon or HOST_PAGE_ICON,
                      'intro': intro or '', 'host': True})
    return specs


# key: (page, section, label, help). 'where' (5th, optional): 'toolbar' when it is changed from the main window.
SETTINGS = {
    # ---- General
    'interface': ('general', 'Interface', 'Interface',
                  'Native (Qt widgets) or web interface; used by the Agent Hub app and the host app when they '
                  'start next time.'),
    'standalone_theme': ('general', 'Interface', 'Theme', 'Light, dark or an imported theme file for the '
                                                          'standalone window (the host app uses its own theme).'),
    'font_scale': ('general', 'Interface', 'Text size', 'Size of the text in Agent Hub, in percent.'),
    'send_with_enter': ('general', 'Interface', 'Enter sends the message', 'Shift+Enter makes a new line. Off: '
                                                                           'Ctrl+Enter sends.'),
    'layout': ('general', 'Interface', 'Chat layout', 'One chat, columns or a grid; changed with the layout button '
                                                      'of the toolbar.', 'toolbar'),
    'sidebar': ('general', 'Interface', 'Sidebar', 'Shows or hides the chat list; changed with the sidebar button '
                                                   'or Ctrl+B.', 'toolbar'),
    'open_mode': ('general', 'Start', 'Open inside the host app as', 'A panel in its main window, or its own '
                                                                    'window.'),
    'detached_close': ('general', 'Start', 'Closing the detached window', 'Hides it (chats keep running) or docks '
                                                                          'it back.'),
    'keep_running': ('general', 'Start', 'Keep the engine running in the background',
                     'Runs continue after the window closes; the background service also starts with the system.'),
    'first_run_done': ('general', 'Start', 'First-run setup', 'Run the setup again: mode, accounts and models.'),
    'replace_classic': ('general', 'Start', 'Replace the classic assistant panel',
                        "Inside a host app that had its own assistant panel, Agent Hub takes its place."),
    'auto_sort': ('general', 'Chats and projects', 'Sort new chats into projects',
                  'Propose to move a new chat into the project it clearly belongs to, move it automatically, or '
                  'never.'),
    'monitor': ('general', 'Local monitoring', 'Local monitoring strip',
                'Model, tokens per second, GPU, CPU and memory while a local model runs. Nothing is sent anywhere.'),
    'monitor_interval_ms': ('general', 'Local monitoring', 'Monitoring refresh interval', 'In milliseconds.'),
    'push_approval': ('general', 'Notifications', 'Notify: approvals waiting', 'Phone or browser notification '
                                                                              'when an agent waits for you.'),
    'push_run_finished': ('general', 'Notifications', 'Notify: finished replies', 'Notification when a reply is '
                                                                                  'ready.'),
    'push_reminder': ('general', 'Notifications', 'Notify: reminders and deadlines',
                      'Calendar reminders and to-do deadlines.'),
    # ---- AI accounts
    'default_backend': ('routing', 'Profiles', 'New chats use', 'Auto, or a fixed model for every new chat.'),
    # ---- Routing & usage
    'routing_profile': ('routing', 'Profiles', 'Routing profile',
                        'Eco (local or low-cost first), Balanced (by task size), Performance (stronger models first), '
                        'Local only (never the cloud) or Manual (only the model you pick).'),
    'preference': ('routing', 'Profiles', 'Agent order for large tasks', 'Order tried by Auto: pi, claude-code, '
                                                                         'codex.'),
    'local_for_small': ('routing', 'Profiles', 'Local model for small requests',
                        'Use a local model for short questions when one is installed (saves tokens).'),
    'limits': ('routing', 'At the same time', 'Requests at the same time, per account',
               'A Pro / Plus subscription shares one limit between the website and the agents: one long run at a '
               'time is the safe default.'),
    'when_busy': ('routing', 'At the same time', 'When the chosen model is busy',
                  'Ask which free model to use, use another one automatically, or wait. A model you name with '
                  '@claude is always waited for.'),
    'brainstorm_backend': ('routing', 'Brainstorming', 'Brainstorming model', 'Auto: a local conversational '
                                                                             'model, else a cheap API, else an agent '
                                                                             'read-only.'),
    'brainstorm_research': ('routing', 'Brainstorming', 'Web research while brainstorming',
                            'Allow searching the web (read-only) during brainstorming.'),
    'brainstorm_max_tool_calls': ('routing', 'Brainstorming', 'Read-only tool calls per question', ''),
    'brainstorm_budget_tokens': ('routing', 'Brainstorming', 'Token budget per brainstorming chat',
                                 'Asked before going over it.'),
    'usage_rings': ('routing', 'Usage rings', 'Usage rings in the sidebar',
                    'One ring per cloud account (Claude, ChatGPT, API keys), as reported by the provider.'),
    'usage_auto_refresh': ('routing', 'Usage rings', 'Refresh old usage values at start',
                           'When the saved values are older than 3 hours, refresh them when Agent Hub opens. For '
                           'Claude this sends one tiny request, which uses a tiny amount of the subscription.'),
    'usage_warn_tokens_5h': ('routing', 'Usage rings', 'Warn above this many tokens in 5 hours',
                             'Observed in Agent Hub, per account; 0 turns the warning off.'),
    # ---- Permissions
    'access_mode': ('permissions', 'Folders', 'Where agents may change files without asking',
                    "The app's own folders, or also the folders you add."),
    'extra_folders': ('permissions', 'Folders', 'Extra folders', 'Folders where agents may create and change files '
                                                                 'without asking.'),
    'full_access': ('permissions', 'Full access', 'Full access (octopus)',
                    'Agents run file and shell tools without asking. Sending anything (push, e-mail, upload) still '
                    'asks.'),
    'always_rules': ('permissions', 'Approvals', '"Always allow" answers', 'The requests you allowed for good; '
                                                                         'remove one to be asked again.'),
    # ---- Mode & server
    'mode': ('mode', 'Mode', 'Mode', 'Direct (this app), Local agent (a background engine on this computer) or '
                                     'Remote agent (your own server).'),
    'remote_url': ('mode', 'Remote agent', 'Server address', 'The https address of your Agent Hub server '
                                                             '(Tailscale).'),
    'serve_hosts': ('mode', 'Server', 'Names this engine answers to', 'Your Tailscale names (Host / Origin check).'),
    'server_port': ('mode', 'Server', 'Port', 'Port of the engine (127.0.0.1 by default).'),
    'listen_everywhere': ('mode', 'Server', 'Listen on every network interface',
                          'Only with the warning acknowledged; Tailscale Serve is the safe way.'),
    'listen_everywhere_acknowledged': ('mode', 'Server', 'Warning acknowledged', 'Set together with the option '
                                                                                 'above.'),
    # ---- Agents
    'worktrees': ('agents', 'Worktrees', 'One git worktree per chat', 'A chat working in a repository gets its own '
                                                                       'branch and folder; merged after CI.'),
    'worktrees_root': ('agents', 'Worktrees', 'Worktrees folder', 'Empty: ~/github/.worktrees.'),
    'repos_root': ('agents', 'Worktrees', 'Repositories folder', 'Where a repository cloned from a GitHub URL goes; '
                                                                 'empty: ~/github.'),
    'ci_command': ('agents', 'Worktrees', 'CI command', 'Run before a merge; empty: ~/github/tools/local-ci when '
                                                        'present.'),
    # ---- Skills
    'mcp_servers': ('skills', 'Tool servers', 'Tool servers (MCP)', 'Added from an approval card; disabled until '
                                                                    'you enable them.'),
    # ---- Calendar, To-do, Email
    'assistant_organizer': ('organizer', 'Assistant', 'The assistant may use the calendar and to-do list',
                            'It reads them and proposes changes; changes to your own items ask first.'),
    'assistant_mail': ('organizer', 'Assistant', 'The assistant may prepare e-mails', 'Drafts go to the outbox; '
                                                                                     'sending always asks.'),
    'assistant_reminders': ('organizer', 'Assistant', 'Reminders from the assistant', ''),
    'assistant_event_tasks': ('organizer', 'Assistant', 'To-dos linked to events', ''),
    'admin_mail_detection': ('organizer', 'Assistant', 'Recognise administrative e-mails', ''),
    'calendar_week_start': ('organizer', 'Calendar', 'Week starts on', 'Monday or Sunday.'),
    'calendar_day_start': ('organizer', 'Calendar', 'Day view starts at', ''),
    'calendar_work_start': ('organizer', 'Calendar', 'Working hours start', ''),
    'calendar_work_end': ('organizer', 'Calendar', 'Working hours end', ''),
    'calendar_default_view': ('organizer', 'Calendar', 'Default view', 'Day, week, month or schedule.'),
    'calendar_default_reminder': ('organizer', 'Calendar', 'Default reminder', 'Minutes before an event.'),
    'calendar_notifications': ('organizer', 'Calendar', 'Desktop notifications for reminders', ''),
    'calendar_start_summary': ('organizer', 'Calendar', 'Summary at start', 'Missed and upcoming reminders when '
                                                                            'Agent Hub opens.'),
    'todo_default_list': ('organizer', 'To-do', 'Default list', ''),
    'todo_show_completed': ('organizer', 'To-do', 'Show completed tasks', ''),
    'todo_on_calendar': ('organizer', 'To-do', 'Tasks with a date on the calendar', ''),
    'mail_poll': ('organizer', 'Email', 'Check for new e-mail in the background', 'Only when an account is '
                                                                                  'connected.'),
    # ---- Voice
    'voice_backend': ('voice', 'Voice', 'Transcription', 'Offline (Vosk, audio never leaves this computer) or '
                                                         'cloud (one of your connections).'),
    'voice_language': ('voice', 'Voice', 'Language', 'English, French or German.'),
    'voice_device': ('voice', 'Voice', 'Microphone', ''),
    'voice_shortcut': ('voice', 'Voice', 'Push-to-talk key', 'Hold it to talk.'),
    'voice_cloud_connection': ('voice', 'Voice', 'Cloud transcription connection', ''),
    'voice_cloud_consent': ('voice', 'Voice', 'Allow sending audio to the cloud connection', ''),
    # ---- Updates
    'update_check_at_start': ('updates', 'Updates', 'Check for updates at start',
                              'Looks at the Agent Hub releases on GitHub once when the app opens.'),
}

# Actions (not stored settings) that the search also finds.
ACTIONS = [
    ('general', 'Start', 'Add Agent Hub to the applications menu', 'Launcher in the menu and the agent-hub '
                                                                   'command (standalone app).'),
    ('general', 'Start', 'Start with the system', 'Install the background service (systemd, launchd or a log-on '
                                                  'task).'),
    ('general', 'Interface', 'Keyboard shortcuts', 'Every shortcut is listed in F1.'),
    ('general', 'Chats and projects', 'Restore the built-in projects', ''),
    ('general', 'Chats and projects', 'Export all chats and projects', 'JSON, no keys.'),
    ('general', 'Back up and move', 'Export or import the setup', 'Move your settings to another computer; no '
                                                                  'secrets.'),
    ('accounts', 'Cloud subscriptions', 'Claude subscription', 'Through Claude Code: sign in, sign out, test.'),
    ('accounts', 'Cloud subscriptions', 'ChatGPT subscription', 'Through Codex: sign in, sign out, test.'),
    ('accounts', 'API keys', 'API keys', 'Anthropic, OpenAI, Gemini, Mistral, OpenRouter, DeepSeek or another '
                                         'OpenAI-compatible endpoint; keys stay in the system keyring.'),
    ('accounts', 'Local models', 'Local models', 'Ollama, LM Studio, llama.cpp: connect and test.'),
    ('accounts', 'Local models', 'Suggest a local model for this computer', ''),
    ('accounts', 'Cloud subscriptions', 'Refresh accounts and usage', 'Look again for agents and models, and '
                                                                      'refresh the usage rings.'),
    ('agents', 'Pi', 'Pi', 'Install, sign in and its own options (router, Judge).'),
    ('agents', 'Claude Code', 'Claude Code', 'Install and sign in.'),
    ('agents', 'Codex', 'Codex', 'Install and sign in.'),
    ('agents', 'GitHub', 'GitHub', 'Sign in with the official GitHub CLI.'),
    ('mode', 'Server', 'Server guide', 'Step by step, with the diagram.'),
    ('mode', 'Devices', 'Paired devices', 'Pair a phone or browser with a code; revoke a device.'),
    ('skills', 'Skills', 'Install a skill', 'From a folder, a zip or a git URL; checked before it is installed.'),
    ('updates', 'Updates', 'Check for updates now', ''),
    ('about', 'Diagnostics', 'Copy diagnostics', 'No keys, tokens or chat contents.'),
]


def page(key: str) -> dict | None:
    return next((p for p in PAGES if p['key'] == key), None)


def entries(host_label: str = '') -> list[dict]:
    """Everything the settings search can find: stored settings and actions, with page, section, label and help."""
    out = []
    for key, spec in SETTINGS.items():
        out.append({'key': key, 'page': spec[0], 'section': spec[1], 'label': spec[2], 'help': spec[3],
                    'where': spec[4] if len(spec) > 4 else 'settings'})
    for page_key, section, label, help_ in ACTIONS:
        out.append({'key': '', 'page': page_key, 'section': section, 'label': label, 'help': help_,
                    'where': 'settings'})
    return out


def search(text: str, host_label: str = '') -> list[dict]:
    """Entries whose label, help text (tooltip), section or page title contain every word of ``text``."""
    words = [w for w in str(text or '').lower().split() if w]
    titles = {p['key']: p['title'] for p in PAGES}
    found = []
    for e in entries(host_label):
        hay = ' '.join((e['label'], e['help'], e['section'], titles.get(e['page'], ''), e['key'])).lower()
        if all(w in hay for w in words):
            found.append(e)
    return found


def layout(host_label: str = '', host_page: bool = False, host_pages=None) -> dict:
    """The structure for an interface: Agent Hub's pages, plus the host's own pages (``host_pages``, see
    ``host_page_specs``) before Updates when running inside a host. ``host_label`` / ``host_page`` are accepted for
    older callers; a page is never named after the host."""
    pages = [dict(p) for p in PAGES]
    extra = host_page_specs(host_pages)
    at = next(i for i, p in enumerate(pages) if p['key'] == 'updates')
    pages[at:at] = extra
    return {'pages': pages, 'entries': entries(host_label)}
