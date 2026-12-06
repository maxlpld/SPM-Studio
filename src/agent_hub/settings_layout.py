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
     'intro': 'How Agent Hub looks, starts and notifies you.'},
    {'key': 'accounts', 'title': 'AI accounts', 'icon': 'key',
     'intro': 'The AI subscriptions, API keys and local models you can use.'},
    {'key': 'agents', 'title': 'Agents', 'icon': 'ai',
     'intro': 'Agents are AI programs that use tools and work on your files.'},
    {'key': 'routing', 'title': 'Routing & usage', 'icon': 'compare',
     'intro': 'Which model answers on Auto, and how much you have used.'},
    {'key': 'permissions', 'title': 'Permissions', 'icon': 'shield',
     'intro': 'What agents may do without asking for your approval.'},
    {'key': 'mode', 'title': 'Mode & server', 'icon': 'server',
     'intro': 'Where the AI runs, and which devices can reach it.'},
    {'key': 'skills', 'title': 'Skills', 'icon': 'skill',
     'intro': 'Extra abilities for every agent, checked before they are installed.'},
    {'key': 'calendar', 'title': 'Calendar', 'icon': 'calendar',
     'intro': 'How your calendar looks, reminds you and syncs.'},
    {'key': 'todo', 'title': 'To-do', 'icon': 'todo',
     'intro': 'How your to-do list files, shows and links tasks.'},
    {'key': 'email', 'title': 'Email', 'icon': 'mail',
     'intro': 'Your mail accounts and what the assistant may do with mail.'},
    {'key': 'voice', 'title': 'Voice', 'icon': 'mic',
     'intro': 'Dictate messages with your microphone, offline by default.'},
    {'key': 'updates', 'title': 'Updates', 'icon': 'download',
     'intro': 'Your Agent Hub version and new releases.'},
    {'key': 'about', 'title': 'About', 'icon': 'info',
     'intro': 'Version, data folder, diagnostics and licence.'},
]
OLD_PAGE_KEYS = {'organizer': 'calendar'}     # before 0.7 the calendar, to-do and email shared one page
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
    'interface': ('general', 'Interface', 'Interface', 'Native window or web pages; applies the next time Agent Hub '
                                                       'starts.'),
    'standalone_theme': ('general', 'Interface', 'Theme', 'Light, dark or a theme file. Inside a host app, its theme '
                                                          'is used.'),
    'font_scale': ('general', 'Interface', 'Text size', 'Size of all text in Agent Hub, in percent.'),
    'send_with_enter': ('general', 'Interface', 'Enter sends', 'Shift+Enter adds a line. When off, Ctrl+Enter sends.'),
    'layout': ('general', 'Interface', 'Chat layout', 'One chat, columns or a grid. Also on the toolbar.', 'toolbar'),
    'sidebar': ('general', 'Interface', 'Chat list', 'Show or hide the chat list. Also Ctrl+B.', 'toolbar'),
    'open_mode': ('general', 'Start', 'Open as', "A panel in the host app's window, or a window of its own."),
    'detached_close': ('general', 'Start', 'Closing the window', 'Hide it (chats keep running) or dock it back.'),
    'keep_running': ('general', 'Start', 'Run in background', 'Chats keep running after you close the window.'),
    'attach_paths': ('general', 'Files', 'Attach file paths', 'A file path written in a message is attached to it.'),
    'file_search_roots': ('general', 'Files', 'Search folders', 'Where the assistant looks for a file you name. Empty: '
                                                               'Downloads, Desktop, Documents, then your home folder.'),
    'first_run_done': ('general', 'Start', 'First-run setup', 'Walk through mode, accounts and models again.'),
    'replace_classic': ('general', 'Start', 'Replace old assistant',
                        'In a host app with its own assistant panel, Agent Hub takes its place.'),
    'auto_sort': ('general', 'Chats and projects', 'Sort new chats', 'Suggest a project for a new chat, move it there, '
                                                                     'or never.'),
    'monitor': ('general', 'Local monitoring', 'Local model monitor',
                'Speed, GPU, CPU and memory while a local model runs. Nothing leaves this computer.'),
    'monitor_interval_ms': ('general', 'Advanced', 'Monitor refresh', 'How often the monitor updates, in milliseconds.'),
    'push_approval': ('general', 'Notifications', 'Approvals waiting', 'Notify you when an agent waits for your '
                                                                       'approval.'),
    'push_run_finished': ('general', 'Notifications', 'Replies ready', 'Notify you when a reply is finished.'),
    'push_reminder': ('general', 'Notifications', 'Reminders', 'Calendar reminders and to-do deadlines.'),
    'push_meeting': ('general', 'Notifications', 'Meetings', 'Phone notification before a meeting, with Join.'),
    # ---- Routing & usage
    'default_backend': ('routing', 'Profiles', 'New chats use', 'Auto picks a model for each request, or choose one '
                                                                'model.'),
    'routing_profile': ('routing', 'Profiles', 'Routing profile',
                        'Eco saves money, Balanced fits the task, Performance tries strong models first, Local never '
                        'uses the cloud.'),
    'preference': ('routing', 'Profiles', 'Agent order', 'The order Auto tries agents in for large tasks.'),
    'local_for_small': ('routing', 'Profiles', 'Local for short questions',
                        'Use a local model for short questions when one is installed. Saves tokens.'),
    'limits': ('routing', 'At the same time', 'Requests at once',
               'Per account. One long run at a time is safest for a Pro or Plus subscription.'),
    'when_busy': ('routing', 'At the same time', 'Busy model',
                  'Ask which model to use, switch automatically, or wait. A model named with @ is always waited for.'),
    'brainstorm_backend': ('routing', 'Brainstorming', 'Brainstorming model',
                           'Auto: a local model, else a low-cost API, else an agent in read-only mode.'),
    'brainstorm_research': ('routing', 'Brainstorming', 'Web research', 'Let brainstorming search the web, read-only.'),
    'brainstorm_max_tool_calls': ('routing', 'Brainstorming', 'Tool calls per question',
                                  'Read-only tool calls brainstorming may make for one question.'),
    'brainstorm_budget_tokens': ('routing', 'Brainstorming', 'Token budget',
                                 'Per brainstorming chat; you are asked before going over it.'),
    'usage_rings': ('routing', 'Usage rings', 'Usage rings', 'One ring per cloud account in the sidebar, as reported '
                                                             'by the provider.'),
    'usage_auto_refresh': ('routing', 'Usage rings', 'Refresh at start',
                           'Update values older than 3 hours. For Claude this sends one tiny request.'),
    'usage_warn_tokens_5h': ('routing', 'Usage rings', 'Token warning (5 h)',
                             'Warn above this many tokens in 5 hours, per account. 0 turns it off.'),
    # ---- Permissions
    'access_mode': ('permissions', 'Folders', 'Where agents edit freely',
                    "Only the app's folders, or also the folders you add below."),
    'extra_folders': ('permissions', 'Folders', 'Extra folders', 'Agents may create and change files here without '
                                                                 'approval.'),
    'full_access': ('permissions', 'Full access', 'Full access',
                    'Agents run file and shell tools without approval. Sending anything still asks.'),
    'always_rules': ('permissions', 'Approvals', '"Always allow" answers',
                     'Actions you allowed for good. Remove one to be asked again.'),
    # ---- Mode & server
    'mode': ('mode', 'Where the AI runs', 'Where the AI runs', 'Cloud only (no agents), this computer, or your own '
                                                               'server.'),
    'remote_url': ('mode', 'Where the AI runs', 'Server address', 'The https address of your server on Tailscale.'),
    'serve_hosts': ('mode', 'Advanced', 'Tailscale names', "This server's Tailscale names; other names are refused."),
    'server_port': ('mode', 'Advanced', 'Port', 'The engine listens on 127.0.0.1 at this port. Default 8765.'),
    'listen_everywhere': ('mode', 'Advanced', 'Listen on all networks', 'Only after the warning. Tailscale Serve is '
                                                                        'the safe way.'),
    'listen_everywhere_acknowledged': ('mode', 'Advanced', 'Warning accepted', 'Set together with the option above.'),
    # ---- Agents
    'worktrees': ('agents', 'Advanced', 'Worktree per chat',
                  'A chat working in a repository gets its own branch and folder, merged after CI.'),
    'worktrees_root': ('agents', 'Advanced', 'Worktrees folder', 'Empty: ~/github/.worktrees.'),
    'repos_root': ('agents', 'Advanced', 'Repositories folder', 'Where repositories cloned from GitHub go. Empty: '
                                                                '~/github.'),
    'ci_command': ('agents', 'Advanced', 'CI command', 'Runs before a merge. Empty: ~/github/tools/local-ci when '
                                                       'present.'),
    # ---- Skills
    'mcp_servers': ('skills', 'Tool servers', 'Tool servers (MCP)', 'Added from a preview card; off until you turn '
                                                                    'them on.'),
    # ---- Calendar
    'assistant_organizer': ('calendar', 'Assistant', 'Assistant uses calendar',
                            'It reads your calendar and to-do list; changing your own items needs approval.'),
    'assistant_reminders': ('calendar', 'Assistant', 'Assistant reminders', 'The assistant may add reminders you can '
                                                                            'dismiss.'),
    'assistant_event_tasks': ('calendar', 'Assistant', 'Prep and follow-up tasks',
                              'The assistant may add to-dos linked to an event.'),
    'calendar_week_start': ('calendar', 'Display', 'Week starts on', 'Monday or Sunday.'),
    'calendar_day_start': ('calendar', 'Display', 'Day view scrolls to', 'The first hour shown in day and week views.'),
    'calendar_work_start': ('calendar', 'Display', 'Working hours start', 'Used to find free time and plan.'),
    'calendar_work_end': ('calendar', 'Display', 'Working hours end', 'Used to find free time and plan.'),
    'calendar_default_view': ('calendar', 'Display', 'Opens in', 'Day, week, month or schedule.'),
    'calendar_default_reminder': ('calendar', 'Reminders', 'Default notification',
                                  'Added to new events; each event can change it.'),
    'calendar_notifications': ('calendar', 'Reminders', 'Desktop notifications', 'Show reminders while Agent Hub '
                                                                                 'runs.'),
    'calendar_start_summary': ('calendar', 'Reminders', 'Summary at start', 'Missed and upcoming reminders when Agent '
                                                                            'Hub opens.'),
    'meeting_reminders': ('calendar', 'Meeting reminders', 'Remind me before meetings',
                          'A small window with Join appears on top before each meeting.'),
    'meeting_reminder_minutes': ('calendar', 'Meeting reminders', 'When', 'Minutes before; each event can set its '
                                                                          'own.'),
    'meeting_reminder_all_events': ('calendar', 'Meeting reminders', 'Also without a link',
                                    'Timed events without a video call get the reminder too.'),
    'meeting_reminder_sound': ('calendar', 'Meeting reminders', 'Play a sound', 'A short sound when the reminder '
                                                                                'appears.'),
    # ---- To-do
    'todo_default_list': ('todo', 'Tasks', 'Default list', 'Where new tasks go when no list is chosen.'),
    'todo_show_completed': ('todo', 'Tasks', 'Show completed tasks', 'Done tasks stay in their list, crossed out.'),
    'todo_on_calendar': ('todo', 'Tasks', 'Tasks on the calendar',
                         'A task with a deadline appears in the calendar, linked both ways.'),
    'todo_panel_width': ('todo', 'Tasks', 'Detail panel width', 'Drag the edge of the detail panel to change it.',
                         'window'),
    # ---- Email
    'assistant_mail': ('email', 'Assistant', 'Assistant drafts mail', 'Drafts wait in the outbox; nothing is sent '
                                                                      'without your click.'),
    'admin_mail_detection': ('email', 'Assistant', 'Spot admin e-mails',
                             'A form or deadline in an e-mail becomes a to-do with a form card.'),
    'mail_poll': ('email', 'Accounts', 'Check in background', 'Look for new mail while an account is connected.'),
    'mail_watches': ('email', 'Assistant', 'Wait for answers',
                     'A chat waiting for an e-mail (a signed form, an offer) goes on by itself when it arrives.'),
    # ---- Voice
    'voice_backend': ('voice', 'Voice', 'Transcription', 'Offline keeps audio on this computer; cloud uses one of '
                                                         'your accounts.'),
    'voice_language': ('voice', 'Voice', 'Language', 'English, French or German.'),
    'voice_device': ('voice', 'Voice', 'Microphone', 'The input used for dictation.'),
    'voice_shortcut': ('voice', 'Voice', 'Push-to-talk key', 'Hold it to talk.'),
    'voice_cloud_connection': ('voice', 'Voice', 'Cloud account', 'The account that transcribes when Transcription is '
                                                                  'cloud.'),
    'voice_cloud_consent': ('voice', 'Voice', 'Allow cloud audio', 'Recordings are sent to that account for '
                                                                   'transcription.'),
    # ---- Updates
    'update_check_at_start': ('updates', 'Updates', 'Check at start', 'Look for a new release once when the app '
                                                                      'opens.'),
}

# Actions (not stored settings) that the search also finds.
ACTIONS = [
    ('general', 'Start', 'Add to applications menu', 'A launcher and the agent-hub command.'),
    ('general', 'Start', 'Start with the system', 'Starts the engine when you log in.'),
    ('general', 'Interface', 'Keyboard shortcuts', 'F1 lists every shortcut.'),
    ('general', 'Chats and projects', 'Restore built-in projects', 'Brings back the projects Agent Hub starts with.'),
    ('general', 'Chats and projects', 'Export chats', 'All chats and projects as JSON, without keys.'),
    ('general', 'Back up and move', 'Export or import setup', 'Move your settings to another computer, without '
                                                              'secrets.'),
    ('accounts', 'Cloud subscriptions', 'Claude subscription', 'Through Claude Code: sign in, sign out, test.'),
    ('accounts', 'Cloud subscriptions', 'ChatGPT subscription', 'Through Codex: sign in, sign out, test.'),
    ('accounts', 'API keys', 'API keys', 'Anthropic, OpenAI, Gemini, Mistral, OpenRouter, DeepSeek or any '
                                         'OpenAI-compatible service. Kept in the keyring.'),
    ('accounts', 'Local models', 'Local models', 'Ollama, LM Studio, llama.cpp: add and test.'),
    ('accounts', 'Local models', 'Suggest a local model', "Picked for this computer's memory and graphics card."),
    ('accounts', 'Cloud subscriptions', 'Refresh accounts', 'Look again for agents and models, and refresh usage.'),
    ('agents', 'Pi', 'Pi', 'Install, sign in, and its own options.'),
    ('agents', 'Claude Code', 'Claude Code', 'Install and sign in.'),
    ('agents', 'Codex', 'Codex', 'Install and sign in.'),
    ('agents', 'GitHub', 'GitHub', 'Sign in with the GitHub CLI.'),
    ('mode', 'Server guide', 'Server guide', 'Set up your own server, step by step.'),
    ('mode', 'Devices', 'Pair a device', 'Pair a phone or PC with a code or QR code, or revoke one.'),
    ('mode', 'Where the AI runs', 'Test connection', 'Checks the address, the engine and Tailscale.'),
    ('skills', 'Skills', 'Add a skill', 'From a link, a folder or a zip; checked first.'),
    ('calendar', 'Import and sync', 'Import or subscribe', 'Add an .ics file, subscribe to a link, or sync two ways.'),
    ('email', 'Accounts', 'Add a mail account', 'IMAP with an app password, Gmail or Microsoft 365.'),
    ('updates', 'Updates', 'Check for updates', 'Look for a new release now.'),
    ('about', 'Diagnostics', 'Copy diagnostics', 'No keys, tokens or chat contents.'),
]


def page(key: str) -> dict | None:
    key = OLD_PAGE_KEYS.get(key, key)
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
