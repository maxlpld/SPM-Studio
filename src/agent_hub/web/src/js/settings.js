// Settings: every AI option lives here (a host app duplicates none of it). The pages, their one-sentence intros and
// the search texts come from the engine (agent_hub.settings_layout, shared with the native window): General, AI
// accounts, Agents, Routing & usage, Permissions, Mode & server, Skills, Calendar · To-do · Email, Voice, Updates,
// About, and the host app's own pages (named by what they contain, e.g. Literature) when running inside a host app.
// Older page addresses still open the right page.
import { api, Client } from './api.js';
import { h, icon, button, clear, toast, dialog, confirmDialog, toggle, select, field, put } from './ui.js';
import { bridge, call } from './bridge.js';
import { subscribePush, unsubscribePush, pushState } from './push.js';
import { guideView, diagram } from './guide.js';

const FALLBACK_PAGES = [
  ['general', 'General', 'settings'], ['accounts', 'AI accounts', 'key'], ['agents', 'Agents', 'ai'],
  ['routing', 'Routing & usage', 'compare'], ['permissions', 'Permissions', 'shield'], ['mode', 'Mode & server', 'server'],
  ['skills', 'Skills', 'skill'], ['calendar', 'Calendar', 'calendar'], ['todo', 'To-do', 'todo'], ['email', 'Email', 'mail'],
  ['voice', 'Voice', 'mic'],
  ['updates', 'Updates', 'download'], ['about', 'About', 'info'],
].map(([key, title, ic]) => ({ key, title, icon: ic, intro: '' }));
// 0.4 page names → 0.5 pages
const OLD = { models: 'accounts', usage: 'routing', devices: 'mode', notifications: 'general', profile: 'general',
  worktrees: 'agents', organizer: 'calendar', mail: 'email' };
const SERVER_SUMMARY = ['Your server runs the agents, so they keep working when your PC is off.',
  'Your phone and PC reach it through Tailscale, a private network.', 'Nothing is open to the internet.'];
// each page: [section title ('' = none), builder]
const SECTIONS = {
  general: [['Interface', 'page_general'], ['Start', 'sec_start'], ['Files', 'sec_files'], ['Notifications', 'page_notifications'],
    ['Back up and move', 'sec_backup'], ['Share a profile', 'page_profile']],
  accounts: [['Cloud subscriptions', 'sec_subscriptions'], ['API keys and local models', 'page_models']],
  agents: [['', 'sec_agents'], ['', 'sec_worktrees_advanced']],
  routing: [['Profiles and limits', 'page_routing'], ['Usage rings', 'sec_rings'], ['Observed usage', 'page_usage']],
  permissions: [['', 'page_permissions']],
  mode: [['', 'page_mode'], ['Server guide', 'sec_guide'], ['Devices', 'page_devices']],
  skills: [['', 'page_skills']],
  calendar: [['', 'page_calendar']],
  todo: [['', 'page_todo']],
  email: [['', 'page_email']],
  voice: [['', 'page_voice']],
  updates: [['', 'page_updates']],
  about: [['', 'page_about']],
};
const AGENT_CARDS = [
  ['pi', 'Pi', 'ai', 'Routes each request to the best model and splits big tasks.', 'npm install -g @earendil-works/pi-coding-agent', 'pi'],
  ['claude', 'Claude Code', 'prompt', "Anthropic's coding agent, uses your Claude subscription.", 'npm install -g @anthropic-ai/claude-code', 'claude auth login'],
  ['codex', 'Codex', 'run', "OpenAI's agent, uses your ChatGPT subscription.", 'npm install -g @openai/codex', 'codex login'],
];
// the same three states as the native window (settings_sections.agent_state)
export function agentState(key, acc) {
  const info = acc[key] || {};
  const installed = key === 'pi' ? !!(info.installed || info.managed) : !!info.installed;
  const signed = key === 'pi' ? !!(info.managed || (info.accounts && info.accounts.length)) : !!info.signed_in;
  if (!installed) return ['missing', 'Not installed'];
  if (!signed) return ['signed-out', 'Installed, not signed in'];
  return ['ready', 'Installed and signed in'];
}
// a collapsed "Advanced" part with the line chevron icon
export function collapsible(title, ...children) {
  return h('details', { class: 'collapsible' }, h('summary', {}, icon('chevron-down', 'chev'), h('span', {}, title)),
    h('div', { class: 'collapsible-body' }, ...children));
}

export class SettingsView {
  constructor(state, hooks) { this.state = state; this.hooks = hooks; this.layout = null; }

  async loadLayout() {
    if (this.layout) return this.layout;
    let host = { label: '', pages: [] };
    if (bridge()) { try { host = JSON.parse(await call('hostPages')) || host; } catch {} }
    try {
      const pages = (host.pages || []).map((x) => ({ title: x.title, icon: x.icon || '', intro: x.intro || '', place: x.place || 'page' }));
      this.layout = await api.get('/api/v1/settings/layout' + (pages.length ? '?pages=' + encodeURIComponent(JSON.stringify(pages)) : ''));
    } catch { this.layout = { pages: FALLBACK_PAGES, entries: [] }; }
    this.host = host;
    return this.layout;
  }

  async mount(container, page) {
    const layout = await this.loadLayout();
    const keys = layout.pages.map((p) => p.key);
    page = OLD[page] || page;
    this.page = keys.includes(page) ? page : 'general';
    this.search = h('input', { type: 'search', class: 'settings-search', placeholder: 'Search settings', 'aria-label': 'Search settings',
      oninput: () => this.filter() });
    this.navItems = layout.pages.map((p) => h('button', { class: 'nav-item' + (p.key === this.page ? ' active' : ''), type: 'button',
      'data-page': p.key, title: p.intro, onclick: () => { location.hash = '#/settings/' + p.key; } }, icon(p.icon), h('span', {}, p.title)));
    this.nav = h('nav', { class: 'settings-nav', 'aria-label': 'Settings pages' }, h('div', { class: 'side-section' }, 'Settings'),
      h('div', { class: 'settings-search-row' }, this.search), this.navItems);
    this.body = h('div', { class: 'settings-page' });
    container.append(h('div', { class: 'chat' }, h('div', { class: 'topbar' }, this.hooks.menuButton(), h('div', { class: 'titles' },
      h('h1', {}, 'Settings'))), h('div', { class: 'settings', style: { flex: 1, minHeight: 0 } }, this.nav, this.body)));
    this.render();
  }

  // Search every option: labels, help texts (tooltips), sections and page names. Pages without a match are hidden and
  // the matching options are listed; choosing one opens its page.
  filter() {
    const words = this.search.value.toLowerCase().split(/\s+/).filter(Boolean);
    const titles = Object.fromEntries(this.layout.pages.map((p) => [p.key, p.title]));
    const hits = words.length ? this.layout.entries.filter((e) => titles[e.page] &&
      words.every((w) => [e.label, e.help, e.section, titles[e.page], e.key].join(' ').toLowerCase().includes(w))) : [];
    const pagesHit = new Set(hits.map((e) => e.page));
    for (const b of this.navItems) b.hidden = words.length > 0 && !pagesHit.has(b.dataset.page);
    if (!words.length) { this.render(); return; }
    put(this.body, h('div', {}, h('h2', {}, 'Search'),
      hits.length ? h('div', { class: 'section search-results' }, hits.map((e) => h('button', { class: 'list-row result', type: 'button',
        onclick: () => { this.search.value = ''; for (const b of this.navItems) b.hidden = false; location.hash = '#/settings/' + e.page; if (this.page === e.page) this.render(); } },
        h('div', { class: 'grow' }, e.label, h('small', {}, `${titles[e.page]} › ${e.section}${e.help ? ' — ' + e.help : ''}`)))))
        : h('p', { class: 'muted' }, 'No setting matches.')));
  }

  refresh() { this.render(); }
  onEvent(e) { if (['devices.changed', 'skills.changed'].includes(e.type) && this.state.view === 'settings') this.render(); }

  get conf() { return this.state.settings; }

  async save(fields) {
    try {
      this.state.settings = await api.put('/api/v1/settings', fields);
      toast('Saved');
    } catch (e) { toast(e.message, 'error'); }
    return this.state.settings;
  }

  async render() {
    const spec = this.layout.pages.find((p) => p.key === this.page) || this.layout.pages[0];
    const page = clear(this.body).appendChild(h('div', {}));
    page.append(h('h2', {}, spec.title), spec.intro ? h('p', { class: 'muted page-intro' }, spec.intro) : null);
    for (const [title, name] of (spec.host ? [['', 'page_host']] : SECTIONS[spec.key]) || []) {
      const box = h('div', { class: 'settings-section' });
      if (title) box.append(h('h3', { class: 'section-title' }, title));
      const inner = h('div', {});
      box.append(inner);
      page.append(box);
      try {
        await this[name].call(this, inner, spec);
        inner.querySelectorAll(':scope > h2').forEach((x) => x.remove());          // older pages had their own title
      } catch (e) { inner.append(h('p', { class: 'muted' }, e.message)); }
    }
  }

  // ------------------------------------------------------------ pages and sections
  page_general(p) {
    const c = this.conf;
    let theme = '';
    try { theme = localStorage.getItem('agent-hub-theme') || ''; } catch {}
    p.append(
      h('div', { class: 'section' },
        field('Interface', select([['native', 'Native window'], ['web', 'Web pages (this one)']], c.interface,
          (v) => this.save({ interface: v })), 'Applies the next time Agent Hub starts.'),
        bridge() ? null : field('Theme', select([['', 'Same as the system'], ['light', 'Light'], ['dark', 'Dark']], theme, (v) => {
          try { v ? localStorage.setItem('agent-hub-theme', v) : localStorage.removeItem('agent-hub-theme'); } catch {}
          if (v) document.documentElement.dataset.theme = v; else delete document.documentElement.dataset.theme;
        })),
        toggle('Enter sends', c.send_with_enter !== false, (v) => this.save({ send_with_enter: v }), 'Shift+Enter adds a line. When off, Ctrl+Enter sends.'),
        toggle('Sort new chats', c.auto_sort !== 'off', (v) => this.save({ auto_sort: v ? 'ask' : 'off' }),
          'Suggest a project for a new chat that clearly fits one.'),
        h('div', { class: 'row' }, button('Keyboard shortcuts (F1)', { icon: 'keyboard', onclick: () => import('./keys.js').then((k) => k.shortcutsHelp()) }))));
  }

  async sec_start(p) {
    const c = this.conf;
    p.append(h('div', { class: 'section' },
      toggle('Run in background', !!c.keep_running, (v) => this.save({ keep_running: v }),
        'Chats keep running after you close the window.'),
      h('div', { class: 'field' }, h('span', {}, 'Start with the system'), await this.serviceRow(),
        h('small', {}, 'Starts the engine when you log in.')),
      h('div', { class: 'row' }, button('Run first-run setup again', { icon: 'sparkle', onclick: async () => {
        await this.save({ first_run_done: false }); location.reload(); } }))));
  }

  sec_files(p) {
    const c = this.conf;
    const roots = h('textarea', { rows: 3, placeholder: 'One folder per line, e.g. ~/Downloads' }, (c.file_search_roots || []).join('\n'));
    p.append(h('div', { class: 'section' },
      toggle('Attach file paths', c.attach_paths !== false, (v) => this.save({ attach_paths: v }),
        'A file path written in a message is attached to it.'),
      h('label', { class: 'field' }, h('span', {}, 'Search folders'), roots,
        h('small', {}, 'Where the assistant looks for a file you name. Empty: Downloads, Desktop, Documents, then your home folder. Key and password files are never read.')),
      h('div', { class: 'row' }, button('Save folders', { onclick: () => this.save({ file_search_roots: roots.value.split('\n').map((s) => s.trim()).filter(Boolean) }) }))));
  }

  sec_backup(p) {
    p.append(h('div', { class: 'section' }, h('p', { class: 'muted' }, 'Move your chats and settings to another computer, without secrets.'),
    h('div', { class: 'row' }, button('Export setup (.zip)', { icon: 'export', onclick: () => this.exportSetup() }),
      this.state.device && this.state.device.kind === 'local' ? button('Import a setup…', { icon: 'import', onclick: () => this.importSetup() }) : null)));
  }

  async sec_subscriptions(p) {
    let a = { lines: [], accounts: {} };
    try { a = await api.get('/api/v1/accounts'); } catch {}
    const row = (title, line, signed, installed, cmd) => h('div', { class: 'list-row' },
      h('div', { class: 'grow' }, title, h('small', {}, line)),
      installed && !signed ? h('code', { class: 'small-text' }, cmd) : null);
    const acc = a.accounts || {};
    p.append(h('div', { class: 'section' },
      h('p', { class: 'muted small-text' }, 'A claude.ai or chatgpt.com subscription works through its agent: Claude Code or Codex.'),
      row('Claude subscription', a.lines[0] || '', (acc.claude || {}).signed_in, (acc.claude || {}).installed, 'claude auth login'),
      row('ChatGPT subscription (Codex)', a.lines[1] || '', (acc.codex || {}).signed_in, (acc.codex || {}).installed, 'codex login'),
      h('div', { class: 'row' }, button('Refresh accounts', { icon: 'refresh', onclick: async () => {
        try { await api.post('/api/v1/accounts/refresh'); toast('Looked again'); this.render(); } catch (e) { toast(e.message, 'error'); }
      } }))));
  }

  async sec_agents(p) {
    let a = { lines: [], accounts: {} };
    try { a = await api.get('/api/v1/accounts'); } catch {}
    const acc = a.accounts || {};
    const result = h('p', { class: 'muted small-text', role: 'status' });
    for (const [key, title, ic, purpose, install, login] of AGENT_CARDS) {
      const [state, line] = agentState(key, acc);
      const label = { missing: 'Install help', 'signed-out': 'Sign in', ready: 'Test' }[state];
      const act = async () => {
        if (state === 'missing') { dialog('Install ' + title, h('div', {}, h('p', {}, 'Install it with npm (Node.js 20 or later) on the computer where the engine runs:'),
          h('pre', { class: 'notes-text' }, install), h('p', { class: 'muted' }, 'Then sign in, and press Look again under Advanced.')), [{ label: 'Close' }]); return; }
        if (state === 'signed-out') { dialog('Sign in to ' + title, h('div', {}, h('p', {}, 'Run this in a terminal on the computer where the engine runs:'),
          h('pre', { class: 'notes-text' }, login), h('p', { class: 'muted' }, 'Then press Look again under Advanced.')), [{ label: 'Close' }]); return; }
        result.textContent = 'Testing…';
        try { const r = await api.post('/api/v1/accounts/refresh'); result.textContent = `${title}: ${agentState(key, r.accounts || {})[1]}.`; }
        catch (e) { result.textContent = e.message; }
      };
      const idx = { claude: 0, codex: 1, pi: 2 }[key];
      const adv = collapsible('Advanced',
        h('p', { class: 'muted small-text' }, a.lines[idx] || ''),
        h('p', { class: 'small-text' }, 'Install command: ', h('code', {}, install)),
        h('p', { class: 'small-text' }, 'Sign in: ', h('code', {}, login)),
        key === 'pi' && bridge() && this.host && (this.host.pages || []).some((x) => x.place === 'agents')
          ? h('div', { class: 'row' }, this.host.pages.filter((x) => x.place === 'agents').map((x) =>
            button(x.title + '…', { icon: 'ai', onclick: () => call('openHostPage', x.title) }))) : null,
        h('div', { class: 'row' }, button('Look again', { icon: 'refresh', onclick: async () => {
          try { await api.post('/api/v1/accounts/refresh'); this.render(); } catch (e) { toast(e.message, 'error'); } } })));
      p.append(h('div', { class: 'section agent-card', 'data-agent': key },
        h('div', { class: 'agent-head' }, icon(ic, 'agent-icon'), h('div', { class: 'grow' }, h('h3', {}, title), h('p', {}, purpose),
          h('p', { class: 'agent-status' + (state === 'ready' ? '' : ' muted') }, line)),
        button(label, { kind: 'primary', onclick: act })), adv));
    }
    p.append(result);
  }

  async sec_worktrees_advanced(p) {
    const inner = h('div', {});
    p.append(collapsible('Advanced: worktrees', inner));
    await this.page_worktrees(inner);
  }

  sec_rings(p) {
    const c = this.conf;
    p.append(h('div', { class: 'section' },
      toggle('Usage rings', c.usage_rings !== false, (v) => this.save({ usage_rings: v }),
        'One ring per cloud account in the sidebar, as reported by the provider.'),
      toggle('Refresh at start', c.usage_auto_refresh !== false, (v) => this.save({ usage_auto_refresh: v }),
        'Update values older than 3 hours. For Claude this sends one tiny request.')));
  }

  async page_updates(p) {
    let host = null;
    if (bridge()) { try { host = JSON.parse(await call('hostUpdate')); } catch {} }
    const hello = this.state.hello || {};
    const hostButton = host && host.action ? h('div', { class: 'row' }, button(host.action, { icon: 'download', onclick: () => call('openHostUpdate') })) : null;
    const hosted = host && host.versions ? host.versions : null;
    if (host && host.label && !hosted) {
      p.append(h('div', { class: 'section' }, h('p', {}, `Agent Hub ${hello.version || ''}`),
        h('p', { class: 'muted' }, `Agent Hub comes with ${host.host}: it is updated together with ${host.host}.`), hostButton));
      return;
    }
    const status = h('p', { class: 'muted', role: 'status' }, 'Not checked yet.');
    const notes = h('div', { class: 'release-notes' });
    const local = this.state.device && this.state.device.kind === 'local';
    const install = button('Download and install', { kind: 'primary', icon: 'download', disabled: true, onclick: async () => {
      install.disabled = true;
      status.textContent = 'Downloading and checking the SHA-256 checksum…';
      try {
        const r = await api.post('/api/v1/updates/install', hosted ? { hosted: true, needs: hosted.needs } : {});
        status.textContent = !r.ok ? 'Not installed: ' + r.error : hosted
          ? `Installed Agent Hub ${r.version} (checksum, wheel and files verified) in your user folder. ${host.host} uses it from its next start.`
          : `Installed Agent Hub ${r.version} (checksum verified). Restart Agent Hub to use it.`;
        if (!r.ok) install.disabled = false;
      } catch (e) { status.textContent = 'Not installed: ' + e.message; install.disabled = false; }
    } });
    const check = async () => {
      status.textContent = 'Checking the Agent Hub releases on GitHub…';
      try {
        const r = await api.get('/api/v1/updates/check');
        if (r.error) { status.textContent = r.error; return; }
        status.textContent = r.newer ? `Agent Hub ${r.version} is available (you have ${r.current}).` : `You have the latest version (${r.current}).`;
        install.disabled = !(r.newer && (local || hosted) && r.wheel);
        put(notes, r.notes ? h('div', { class: 'section' }, h('h3', {}, `What's new in ${r.version}`), h('pre', { class: 'notes-text' }, r.notes)) : null);
      } catch (e) { status.textContent = e.message; }
    };
    const source = hosted ? { bundled: `the version that comes with ${host.host}`, user: 'installed from the Updates page',
      standalone: 'from the Agent Hub app on this computer' }[hosted.source] || '' : '';
    const back = hosted ? h('div', { class: 'row' },
      button('Return to the bundled version', { onclick: async () => {
        await call('useAgentHubVersion', 'bundled'); status.textContent = `${host.host} uses the Agent Hub that comes with it from its next start. The installed versions are kept.`; } }),
      hosted.previous && hosted.source === 'user' ? button(`Use the previous version (${hosted.previous})`, { onclick: async () => {
        await call('useAgentHubVersion', hosted.previous); status.textContent = `${host.host} uses Agent Hub ${hosted.previous} from its next start.`; } }) : null) : null;
    p.append(h('div', { class: 'section' }, h('p', {}, h('strong', {}, `Agent Hub ${hosted ? hosted.active : hello.version || ''}`), source ? ' — ' + source : ''),
      hosted ? h('p', { class: 'muted small-text' }, `Comes with ${host.host} ${hosted.host_version || ''}: Agent Hub ${hosted.bundled}. Agent Hub can also be updated on its own; ${host.host} then uses the newest version that fits it.`) : null,
      hosted && hosted.note ? h('p', { class: 'warn-text small-text' }, hosted.note) : null,
      h('div', { class: 'row' }, button(hosted ? 'Check for Agent Hub updates' : 'Check now', { icon: 'refresh', onclick: check }), local || hosted ? install : null),
      back,
      toggle('Check at start', this.conf.update_check_at_start !== false, (v) => this.save({ update_check_at_start: v }),
        'Look for a new release once when the app opens.'),
      status, local || hosted ? null : h('p', { class: 'muted small-text' }, 'Installing happens on the engine computer.')), notes, hostButton);
  }

  // one of the host app's own pages (its widgets are Qt: they open in their own window)
  async page_host(p, spec) {
    p.append(h('div', { class: 'section' }, h('div', { class: 'list-row' }, icon(spec.icon || 'plug'),
      h('div', { class: 'grow' }, spec.title, h('small', {}, 'Opens in its own window.')),
      button('Open', { kind: 'primary', onclick: () => call('openHostPage', spec.title) }))));
  }

  async page_mode(p) {
    const c = this.conf;
    const stored = c.mode || '';
    const current = stored || 'direct';
    const choices = [['direct', 'Cloud only (no agents)', 'Chat with cloud or local models. No agents, no file tools.', 'cloud'],
      ['local', 'This computer', 'Agents run here in the background, also when the window is closed.', 'laptop'],
      ['remote', 'My server', 'Agents run on your own server; this app is one of its devices.', 'server']];
    const card = ([key, title, text, ic]) => h('button', { class: 'mode-card' + (current === key ? ' active' : ''), type: 'button',
      'aria-pressed': String(current === key), onclick: async () => { await this.save({ mode: key }); this.render(); } },
    icon(ic), h('h4', {}, title), h('p', {}, text));
    p.append(h('div', { class: 'modes' }, choices.map(card)));
    // the server address with its test beside it; Connect when this window can switch engines
    const url = h('input', { type: 'url', value: c.remote_url || '', placeholder: 'https://your-server.tailnet.ts.net', 'aria-label': 'Server address' });
    const out = h('div', { role: 'status' });
    const test = async () => {
      put(out, h('p', { class: 'muted' }, 'Testing…'));
      const rows = await testConnection(url.value);
      put(out, rows.map((r) => h('div', { class: 'check-row ' + (r.ok ? 'ok' : 'bad') }, icon(r.ok ? 'check' : 'warning'),
        h('div', {}, h('b', {}, r.name), ' — ', r.text, r.fix ? h('div', { class: 'small-text muted' }, r.fix) : null))));
    };
    p.append(h('div', { class: 'field' }, h('span', {}, 'Server address'),
      h('div', { class: 'row address-row' }, url, button('Test connection', { icon: 'refresh', onclick: test }),
        bridge() ? button('Connect', { kind: 'primary', icon: 'link', onclick: async () => {
          await this.save({ remote_url: url.value, mode: 'remote' });
          const ok = await call('connectTo', url.value);
          if (!ok) toast('Type the pairing code from the server in the window that opens.');
        } }) : null,
        bridge() && c.remote_url ? button('Use this computer again', { onclick: async () => { await this.save({ remote_url: '' }); call('connectTo', ''); } }) : null),
      h('small', {}, 'The https address of your server on Tailscale.')), out);
    // technical options: collapsed
    const hosts = h('input', { type: 'text', value: (c.serve_hosts || []).join(', '), placeholder: 'myserver.tail1234.ts.net' });
    const port = h('input', { type: 'number', min: 1, max: 65535, value: c.server_port || 8765, style: { width: '120px' } });
    p.append(collapsible('Advanced',
      h('p', { class: 'muted small-text' }, `This engine answers on ${location.host || 'this computer'} · version ${this.state.hello ? this.state.hello.version : ''}.`),
      field('Tailscale names', hosts, "This server's Tailscale names; other names are refused."),
      field('Port', port, 'The engine listens on 127.0.0.1 at this port. Default 8765.'),
      h('div', { class: 'row' }, button('Save', { onclick: () => this.save({ serve_hosts: hosts.value.split(',').map((x) => x.trim()).filter(Boolean),
        server_port: Math.max(1, Math.min(65535, Number(port.value) || 8765)) }) })),
      toggle('Listen on all networks', !!c.listen_everywhere, async (v) => {
        if (v) {
          const ok = await confirmDialog('Open the engine to your network?', 'Every device on your network could then reach the engine. ' +
            'Paired-device tokens still protect it, but Tailscale Serve is safer. Continue?', 'I understand', 'danger solid');
          if (!ok) { this.render(); return; }
          await this.save({ listen_everywhere: true, listen_everywhere_acknowledged: true });
        } else await this.save({ listen_everywhere: false, listen_everywhere_acknowledged: false });
      }, 'Only after the warning. Tailscale Serve is the safe way.'),
      h('div', { class: 'row' }, button('Move my setup to a server (.zip)', { icon: 'export', onclick: () => this.exportSetup() }))));
    if (stored === '') p.append(h('p', { class: 'muted small-text' }, 'Not chosen yet: Agent Hub works as Cloud only until you pick.'));
  }

  async sec_guide(p) {
    p.append(await diagram('overview'),
      ...SERVER_SUMMARY.map((x) => h('p', {}, x)),
      h('p', {}, h('a', { href: '#', onclick: async (e) => { e.preventDefault(); dialog('Server guide', await guideView(), [{ label: 'Close' }]); } },
        'Read the full guide')));
  }

  async serviceRow() {
    let st = {};
    try { st = await api.get('/api/v1/service'); } catch {}
    const local = this.state.device && this.state.device.kind === 'local';
    return h('div', { class: 'row' }, h('span', { class: 'pill ' + (st.installed ? 'ok' : '') }, st.installed ? 'Installed' : 'Not installed'),
      local ? button(st.installed ? 'Remove the service' : 'Install the service', { onclick: async () => {
        try { await api.post('/api/v1/service', { enable: !st.installed }); this.render(); } catch (e) { toast(e.message, 'error'); }
      } }) : h('span', { class: 'muted small-text' }, 'Change it on the engine computer.'));
  }

  async exportSetup() {
    const resp = await api.request('GET', '/api/v1/export', undefined, { raw: true });
    const a = h('a', { href: URL.createObjectURL(await resp.blob()), download: 'agent-hub-setup.zip' });
    document.body.append(a); a.click(); a.remove();
  }

  importSetup() {
    const input = h('input', { type: 'file', accept: '.zip', onchange: async () => {
      const f = input.files[0];
      if (!f) return;
      try {
        const r = await api.request('POST', '/api/v1/import', new Uint8Array(await f.arrayBuffer()), { type: 'application/zip' });
        toast(`Imported: ${r.chats} chats, ${r.projects} projects, ${r.skills} skills (existing ones kept)`);
      } catch (e) { toast(e.message, 'error'); }
    } });
    input.click();
  }

  async page_models(p) {
    const [b, prov] = await Promise.all([api.get('/api/v1/backends'), api.get('/api/v1/providers')]);
    this.state.backends = b.backends;
    p.append(h('h2', {}, 'Models & accounts'),
      h('p', { class: 'muted' }, 'API keys stay in the system keyring, or in the encrypted file on a server.'),
      h('div', { class: 'section' }, h('div', { class: 'row' }, h('h3', { style: { flex: 1 } }, 'Available now'),
        button('Detect again', { icon: 'refresh', kind: 'small', onclick: async () => { await api.post('/api/v1/backends/refresh'); this.render(); } })),
      b.backends.length ? b.backends.map((x) => h('div', { class: 'list-row' }, icon(x.tools ? 'ai' : x.group === 'local' ? 'laptop' : 'cloud'),
        h('div', { class: 'grow' }, x.label, h('small', {}, `${x.note || ''}${x.tools ? ' · agent with tools' : ' · chat only'}`)))) :
        h('p', { class: 'muted' }, 'Nothing found yet. Install an agent, start Ollama, or add an API key below.')));
    const providerSel = h('select', {}, Object.entries(prov.catalog).map(([k, v]) => h('option', { value: k }, v.label || k)));
    const model = h('input', { type: 'text', placeholder: 'model name, e.g. gpt-4.1-mini or llama3.2' });
    const base = h('input', { type: 'url', placeholder: 'only for custom / local endpoints' });
    const key = h('input', { type: 'password', placeholder: 'API key (not needed for local models)', autocomplete: 'off' });
    p.append(h('h3', {}, 'API keys and local models'), h('div', { class: 'section' },
      prov.connections.map((c) => h('div', { class: 'list-row' }, h('div', { class: 'grow' }, `${c.label || c.provider} · ${c.model}`,
        h('small', {}, `${c.provider}${c.base ? ' · ' + c.base : ''}${c.has_key ? ' · key stored' : ''}`)),
      button('Remove', { icon: 'trash', iconOnly: true, kind: 'ghost', onclick: async () => {
        if (await confirmDialog('Remove account', `Remove ${c.label || c.provider}?`, 'Remove', 'danger solid')) {
          await api.del('/api/v1/providers/' + c.id); this.render();
        }
      } }))),
      h('div', { class: 'row' }, h('div', { style: { flex: 1, minWidth: '160px' } }, field('Provider', providerSel)),
        h('div', { style: { flex: 1, minWidth: '160px' } }, field('Model', model))),
      field('Address', base), field('API key', key),
      button('Add account', { kind: 'primary', icon: 'plus', onclick: async () => {
        try {
          await api.post('/api/v1/providers', { provider: providerSel.value, model: model.value, base: base.value, api_key: key.value });
          key.value = '';
          this.render();
        } catch (e) { toast(e.message, 'error'); }
      } })));
  }

  page_routing(p) {
    const c = this.conf;
    p.append(h('h2', {}, 'Routing'),
      h('div', { class: 'section' },
        field('Routing profile', select([['eco', 'Eco: local or low-cost first'], ['balanced', 'Balanced: by task size'], ['performance', 'Performance: strong models first'],
          ['local', 'Local only: never the cloud'], ['manual', 'Manual: only the model you pick']], c.routing_profile, (v) => this.save({ routing_profile: v }))),
        field('New chats use', select([['auto', 'Auto: by task and free capacity']].concat((this.state.backends || []).map((x) => [x.key, x.label])),
          c.default_backend, (v) => this.save({ default_backend: v }))),
        field('Busy model', select([['ask', 'Ask me which model to use'], ['auto', 'Switch to a free model'], ['queue', 'Wait until it is free']],
          c.when_busy, (v) => this.save({ when_busy: v }))),
        toggle('Local for short questions', c.local_for_small, (v) => this.save({ local_for_small: v }), 'Use a local model for short questions when one is installed. Saves tokens.'),
        h('h3', {}, 'Requests at once, per account'),
        Object.entries(c.limits || {}).map(([g, n]) => h('div', { class: 'list-row' }, h('div', { class: 'grow' },
          { anthropic: 'Claude subscription', openai: 'ChatGPT subscription', pi: 'Pi accounts', local: 'This computer', api: 'API keys' }[g] || g),
        h('input', { type: 'number', min: 1, max: 8, value: n, style: { width: '80px' }, 'aria-label': 'Parallel requests',
          onchange: (e) => this.save({ limits: { ...c.limits, [g]: Number(e.target.value) } }) })))),
      h('h3', {}, 'Brainstorming'), h('div', { class: 'section' },
        toggle('Web research (read-only)', c.brainstorm_research, (v) => this.save({ brainstorm_research: v })),
        field('Token budget (0 = no limit)', h('input', { type: 'number', min: 0, step: 1000, value: c.brainstorm_budget_tokens,
          onchange: (e) => this.save({ brainstorm_budget_tokens: Number(e.target.value) }) }))));
  }

  page_permissions(p) {
    const c = this.conf;
    const folders = h('textarea', { rows: 3 }, (c.extra_folders || []).join('\n'));
    p.append(h('h2', {}, 'Permissions'),
      h('div', { class: 'section' },
        field('Where agents edit freely', select([['app', 'App folders only'],
          ['folders', 'App folders and the folders below'], ['everywhere', 'Anywhere in my home folder']], c.access_mode, (v) => this.save({ access_mode: v }))),
        field('Extra folders (one per line)', folders),
        button('Save folders', { onclick: () => this.save({ extra_folders: folders.value.split('\n').map((s) => s.trim()).filter(Boolean) }) }),
        toggle('Full access', c.full_access, async (v) => {
          if (v && !await confirmDialog('Turn on Full access?', 'Agents will run commands and change files without approval. ' +
            'Sending anything still asks.', 'Turn on', 'danger solid')) { this.render(); return; }
          await this.save({ full_access: v });
        }, 'Agents run file and shell tools without approval. Sending anything still asks.')),
      h('h3', {}, '“Always allow” answers'), h('div', { class: 'section' },
        (c.always_rules || []).length ? c.always_rules.map((r, i) => h('div', { class: 'list-row' }, h('div', { class: 'grow' },
          r.tool + (r.prefix ? ': ' + r.prefix : r.path ? ': ' + r.path : '')),
        button('Remove', { icon: 'trash', iconOnly: true, kind: 'ghost', onclick: () => this.save({ always_rules: c.always_rules.filter((_, j) => j !== i) }).then(() => this.render()) })))
          : h('p', { class: 'muted' }, 'None.')));
  }

  async page_skills(p) {
    const s = await api.get('/api/v1/skills');
    const src = h('textarea', { class: 'skill-input', rows: 3, 'aria-label': 'Add a skill',
      placeholder: 'https://github.com/owner/repo  ·  owner/repo  ·  npx skills add owner/repo --skill name  ·  /plugin marketplace add owner/repo  ·  a pasted SKILL.md' });
    const status = h('div', { class: 'muted small-text', role: 'status' });
    const preview = h('div', { class: 'skill-preview' });
    const view = await import('./chat.js');
    const cards = new view.ChatView(this.state, {});
    const show = (card) => put(preview, cards.skillCard(card, () => { put(preview); this.render(); }));
    const prepare = async (body, raw) => {
      status.textContent = 'Fetching it to show what it contains…';
      try {
        const card = raw ? await api.request('POST', '/api/v1/skills/prepare?name=' + encodeURIComponent(raw.name), raw.data, { type: 'application/zip' })
          : await api.post('/api/v1/skills/prepare', body);
        status.textContent = '';
        show(card);
      } catch (e) { status.textContent = e.message; }
    };
    const fromFile = async (f) => prepare(null, { name: f.name, data: new Uint8Array(await f.arrayBuffer()) });
    const upload = h('input', { type: 'file', accept: '.zip,.skill', class: 'sr-only', onchange: () => { if (upload.files[0]) fromFile(upload.files[0]); } });
    const folder = h('input', { type: 'file', class: 'sr-only', webkitdirectory: true, multiple: true, onchange: async () => {
      const files = [];
      for (const f of folder.files) {
        const bytes = new Uint8Array(await f.arrayBuffer());
        let bin = '';
        for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
        files.push({ path: f.webkitRelativePath || f.name, data: btoa(bin) });
      }
      if (files.length) prepare({ files });
    } });
    folder.setAttribute('webkitdirectory', '');
    const drop = h('div', { class: 'section skill-add' }, field('Add a skill', src, 'A GitHub link, owner/repo, an install command (read, never run) or a SKILL.md. You see it before it installs.'),
      h('div', { class: 'row' }, button('Preview', { kind: 'primary', icon: 'search', onclick: () => prepare({ input: src.value }) }),
        button('Import file', { icon: 'import', onclick: () => upload.click() }), upload,
        button('Import folder', { icon: 'folder', onclick: () => folder.click() }), folder,
        h('span', { class: 'muted small-text' }, 'or drop a .zip here')), status);
    drop.addEventListener('dragover', (e) => { e.preventDefault(); drop.classList.add('drop'); });
    drop.addEventListener('dragleave', () => drop.classList.remove('drop'));
    drop.addEventListener('drop', (e) => {
      e.preventDefault(); drop.classList.remove('drop');
      const f = e.dataTransfer.files[0];
      if (f && /\.(zip|skill)$/i.test(f.name)) fromFile(f); else status.textContent = 'Drop a .zip or .skill file (use Import folder for a folder).';
    });
    p.append(drop, preview);
    for (const card of s.pending) if (!card.chat) preview.append(cards.skillCard(card, () => this.render()));
    p.append(h('h3', { class: 'section-title' }, 'Installed skills'), h('div', { class: 'section' },
      s.skills.length ? s.skills.map((k) => h('div', { class: 'list-row skill-row' }, icon('skill'), h('div', { class: 'grow' }, h('strong', {}, k.name),
        k.description ? h('div', { class: 'one-line', title: k.description }, k.description.split('\n')[0]) : null,
        h('small', {}, `${k.origin || k.source}${k.pin ? ' · ' + k.pin : k.commit ? ' · commit ' + k.commit.slice(0, 12) : ''}`)),
      toggle('Enabled', k.enabled, async (v) => { await api.patch('/api/v1/skills/' + encodeURIComponent(k.name), { enabled: v }); }),
      button('Check for update', { icon: 'refresh', onclick: async () => {
        status.textContent = `Checking ${k.name}…`;
        try {
          const r = await api.post(`/api/v1/skills/${encodeURIComponent(k.name)}/update`);
          if (r.up_to_date) status.textContent = `${k.name} is up to date.`;
          else if (r.changed_locally) status.textContent = `${k.name} was changed on this computer since it was installed; the source has not changed.`;
          else { status.textContent = `A new version of ${k.name} is available: check it before updating.`; show(r); }
        } catch (e) { status.textContent = e.message; }
      } }),
      button('Remove', { icon: 'trash', onclick: async () => {
        if (await confirmDialog('Remove skill', `Remove the skill "${k.name}"? It is unlinked from every agent and deleted from the library.`, 'Remove', 'danger solid')) { await api.del('/api/v1/skills/' + encodeURIComponent(k.name)); this.render(); }
      } }))) : h('p', { class: 'muted' }, 'No skill installed yet.'),
      h('p', { class: 'muted small-text' }, 'Linked into: ' + (Object.keys(s.targets).join(', ') || 'no agent folder found on the engine computer'))),
      h('h3', {}, 'Tool servers (MCP)'), h('div', { class: 'section' },
        (s.mcp_servers || []).length ? s.mcp_servers.map((m, i) => h('div', { class: 'list-row' }, icon('plug'), h('div', { class: 'grow' }, m.name,
          h('small', {}, `${m.runtime || ''} · ${m.source} ${m.commit ? '· ' + m.commit.slice(0, 10) : ''}`)),
        toggle('', m.enabled, (v) => this.save({ mcp_servers: s.mcp_servers.map((x, j) => (j === i ? { ...x, enabled: v } : x)) }))))
          : h('p', { class: 'muted' }, 'None yet. Tool servers come from a preview card and stay off until you turn them on.')));
  }

  async page_worktrees(p) {
    const c = this.conf;
    const w = await api.get('/api/v1/worktrees');
    const root = h('input', { type: 'text', value: c.worktrees_root || '', placeholder: '~/github/.worktrees' });
    const ci = h('input', { type: 'text', value: c.ci_command || '', placeholder: '~/github/tools/local-ci when present' });
    p.append(h('h2', {}, 'Worktrees'),
      h('div', { class: 'section' }, toggle('Worktree per chat', c.worktrees !== false, (v) => this.save({ worktrees: v }),
        'A chat working in a repository gets its own branch and folder, merged after CI.'),
        field('Worktrees folder', root), field('CI command', ci),
        button('Save', { onclick: () => this.save({ worktrees_root: root.value.trim(), ci_command: ci.value.trim() }) })),
      h('h3', {}, 'Worktrees'), h('div', { class: 'section' }, w.worktrees.length ? w.worktrees.map((x) => h('div', { class: 'list-row' },
        icon('branch'), h('div', { class: 'grow' }, `${x.title} · ${x.branch}`, h('small', {}, `${x.state}${x.path ? ' · ' + x.path : ''}`)),
        x.path ? button('Open chat', { kind: 'small', onclick: () => { location.hash = '#/chat/' + x.chat; } }) : null))
        : h('p', { class: 'muted' }, 'None yet.')));
  }

  async page_devices(p) {
    const d = await api.get('/api/v1/devices');
    const local = this.state.device && this.state.device.kind === 'local';
    const pairBox = h('div', {});
    p.append(h('h2', {}, 'Devices'),
      h('p', { class: 'muted' }, 'Pair a phone or PC once; revoke it to cut it off at once.'),
      h('div', { class: 'section' }, d.devices.map((x) => h('div', { class: 'list-row' }, icon(x.kind === 'local' ? 'laptop' : /phone|iphone|android/i.test(x.name) ? 'phone' : 'devices'),
        h('div', { class: 'grow' }, x.name + (this.state.device && x.id === this.state.device.id ? ' (this device)' : ''),
          h('small', {}, `paired ${new Date(x.created * 1000).toLocaleDateString()} · last seen ${x.last_seen ? new Date(x.last_seen * 1000).toLocaleString() : 'never'}`)),
        local && x.kind !== 'local' ? button('Revoke', { kind: 'danger small', onclick: async () => {
          if (await confirmDialog('Revoke device', `Revoke ${x.name}? It must be paired again to connect.`, 'Revoke', 'danger solid')) { await api.del('/api/v1/devices/' + x.id); this.render(); }
        } }) : null))),
      local ? h('div', {}, button('Pair a device', { kind: 'primary', icon: 'qr', onclick: async () => {
        const r = await api.post('/api/v1/devices/pairing', { base: this.conf.serve_hosts && this.conf.serve_hosts[0] ? 'https://' + this.conf.serve_hosts[0] : '' });
        put(pairBox, h('div', { class: 'section' }, h('div', { class: 'row', style: { alignItems: 'flex-start' } },
          r.qr ? h('div', { class: 'qr', html: r.qr, 'aria-label': 'Pairing QR code' }) : null,
          h('div', {}, h('p', {}, 'Scan with the phone camera, or open the address and type the code:'),
            h('div', { class: 'code-big' }, r.code), h('p', { class: 'small-text muted' }, r.link),
            h('p', { class: 'small-text muted' }, 'Valid once, for five minutes. On the iPhone, then Share › Add to Home Screen.')))));
      } }), pairBox) : h('p', { class: 'muted' }, 'New devices are paired from the engine computer.'));
  }

  async page_notifications(p) {
    const c = this.conf;
    const st = await pushState();
    p.append(h('h2', {}, 'Notifications'),
      h('div', { class: 'section' }, h('h3', {}, 'On this device'),
        h('p', { class: 'muted small-text' }, st.text),
        st.supported ? h('div', { class: 'row' }, st.subscribed ? button('Turn off on this device', { onclick: async () => { await unsubscribePush(); this.render(); } })
          : button('Turn on for this device', { kind: 'primary', icon: 'bell', onclick: async () => {
            try { await subscribePush(); toast('Notifications are on'); } catch (e) { toast(e.message, 'error'); }
            this.render();
          } }), st.subscribed ? button('Send a test', { onclick: () => api.post('/api/v1/push/test').then((r) => toast(r.accepted ? 'Sent' : 'The push service did not accept it')) }) : null) : null),
      h('div', { class: 'section' }, h('h3', {}, 'What is sent'),
        toggle('Approvals waiting', c.push_approval, (v) => this.save({ push_approval: v }), 'Notify you when an agent waits for your approval.'),
        toggle('Replies ready', c.push_run_finished, (v) => this.save({ push_run_finished: v }), 'Notify you when a reply is finished.'),
        toggle('Reminders', c.push_reminder, (v) => this.save({ push_reminder: v }), 'Calendar reminders and to-do deadlines.'),
        toggle('Meetings', c.push_meeting !== false, (v) => this.save({ push_meeting: v }), 'Phone notification before a meeting, with Join.'),
        h('p', { class: 'muted small-text' }, 'Encrypted for your device; the push service cannot read it.')));
  }

  async page_voice(p) {
    const c = this.conf;
    let st = {};
    try { st = await api.get('/api/v1/voice/status'); } catch {}
    p.append(h('h2', {}, 'Voice'),
      h('p', { class: 'muted' }, 'Hold F11 or press the microphone; the text is inserted, never sent.'),
      h('div', { class: 'section' },
        field('Transcription', select([['vosk', 'Offline (Vosk): audio stays on the engine'], ['cloud', 'Cloud: one of your accounts']], c.voice_backend, (v) => this.save({ voice_backend: v }))),
        field('Language', select([['en', 'English'], ['fr', 'Français'], ['de', 'Deutsch']], c.voice_language, (v) => this.save({ voice_language: v }))),
        toggle('Allow cloud audio', c.voice_cloud_consent, (v) => this.save({ voice_cloud_consent: v }), 'Recordings are sent to that account for transcription.'),
        h('p', { class: 'muted small-text' }, `Vosk: ${st.vosk ? 'installed' : 'not installed'} · language model ${st.model ? 'present' : 'missing'}.`)));
  }

  page_calendar(p) {
    const c = this.conf;
    const sec = (title, ...kids) => h('div', { class: 'section' }, h('h3', {}, title), ...kids);
    const m = c.meeting_reminder_minutes ?? 5;
    p.append(
      sec('Display',
        field('Week starts on', select([['0', 'Monday'], ['6', 'Sunday']], String(c.calendar_week_start), (v) => this.save({ calendar_week_start: Number(v) }))),
        field('Opens in', select([['day', 'Day'], ['week', 'Week'], ['month', 'Month'], ['schedule', 'Schedule']], c.calendar_default_view, (v) => this.save({ calendar_default_view: v })))),
      sec('Reminders',
        field('Default notification', select([['-1', 'None'], ['0', 'At the start'], ['5', '5 min before'], ['10', '10 min before'], ['30', '30 min before'],
          ['60', '1 h before'], ['1440', '1 day before'], ...([-1, 0, 5, 10, 30, 60, 1440].includes(c.calendar_default_reminder ?? 10) ? [] : [[String(c.calendar_default_reminder), `${c.calendar_default_reminder} min before`]])],
        String(c.calendar_default_reminder ?? 10), (v) => this.save({ calendar_default_reminder: Number(v) })), 'Added to new events; each event can change it.'),
        toggle('Desktop notifications', c.calendar_notifications !== false, (v) => this.save({ calendar_notifications: v }), 'Show reminders while Agent Hub runs.')),
      sec('Meeting reminders',
        toggle('Remind me before meetings', c.meeting_reminders !== false, (v) => this.save({ meeting_reminders: v }), 'A small window with Join appears before each meeting.'),
        field('When', select([['0', 'At the start'], ['1', '1 min before'], ['5', '5 min before'], ['10', '10 min before'], ['15', '15 min before'],
          ['30', '30 min before'], ...([0, 1, 5, 10, 15, 30].includes(m) ? [] : [[String(m), `${m} min before`]])], String(m),
        (v) => this.save({ meeting_reminder_minutes: Number(v) })), 'Each event can set its own time.'),
        field('Custom (minutes before)', h('input', { type: 'number', min: 0, max: 1440, value: m,
          onchange: (e) => this.save({ meeting_reminder_minutes: Math.max(0, Number(e.target.value) || 0) }) })),
        toggle('Also without a link', !!c.meeting_reminder_all_events, (v) => this.save({ meeting_reminder_all_events: v }), 'Timed events without a video call get the reminder too.'),
        toggle('Play a sound', c.meeting_reminder_sound !== false, (v) => this.save({ meeting_reminder_sound: v }))),
      sec('Assistant',
        toggle('Assistant uses calendar', c.assistant_organizer !== false, (v) => this.save({ assistant_organizer: v }), 'It reads your calendar and to-do list; changing your own items needs approval.'),
        toggle('Assistant reminders', c.assistant_reminders !== false, (v) => this.save({ assistant_reminders: v }), 'The assistant may add reminders you can dismiss.'),
        toggle('Prep and follow-up tasks', c.assistant_event_tasks !== false, (v) => this.save({ assistant_event_tasks: v }), 'The assistant may add to-dos linked to an event.')));
  }

  page_todo(p) {
    const c = this.conf;
    p.append(h('div', { class: 'section' }, h('h3', {}, 'Tasks'),
      toggle('Show completed tasks', c.todo_show_completed !== false, (v) => this.save({ todo_show_completed: v }), 'Done tasks stay in their list, crossed out.'),
      toggle('Tasks on the calendar', c.todo_on_calendar !== false, (v) => this.save({ todo_on_calendar: v }), 'A task with a deadline appears in the calendar, linked both ways.')),
    h('p', { class: 'muted small-text' }, 'Quick add understands dates, #tags, !priority and @List.'));
  }

  page_email(p) {
    const c = this.conf;
    p.append(h('div', { class: 'section' }, h('h3', {}, 'Accounts'),
      h('p', { class: 'muted small-text' }, 'Add mail accounts in the desktop app, where the password goes straight to the keyring.'),
      toggle('Check in background', c.mail_poll !== false, (v) => this.save({ mail_poll: v }), 'Look for new mail while an account is connected.')),
    h('div', { class: 'section' }, h('h3', {}, 'Assistant'),
      toggle('Assistant drafts mail', c.assistant_mail !== false, (v) => this.save({ assistant_mail: v }), 'Drafts wait in the outbox; nothing is sent without your click.'),
      toggle('Spot admin e-mails', c.admin_mail_detection !== false, (v) => this.save({ admin_mail_detection: v }), 'A form or deadline in an e-mail becomes a to-do with a form card.'),
      toggle('Wait for answers', c.mail_watches !== false, (v) => this.save({ mail_watches: v }), 'A chat waiting for an e-mail (a signed form, an offer) goes on by itself when it arrives.')));
  }

  // before 0.7 one page held the calendar, the to-do list and e-mail
  page_organizer(p) { this.page_calendar(p); this.page_todo(p); this.page_email(p); }

  async page_usage(p) {
    const u = await api.get('/api/v1/usage');
    p.append(h('h2', {}, 'Usage'),
      h('p', { class: 'muted' }, 'Limits are shown only as reported by each provider (Claude Code rate-limit events, the Codex session log, API ' +
        'rate-limit headers). Without a report: “not reported yet”, with the reason and a Refresh button. Token counts are those observed in Agent Hub.'),
      h('div', { class: 'section' }, u.usage.length ? u.usage.map((r) => h('div', { class: 'list-row' }, h('div', { class: 'grow' },
        `${r.account || r.group}`, h('small', {}, `5 h: ${r.tokens_5h.toLocaleString()} tokens (${r.turns_5h} replies) · 7 days: ${r.tokens_week.toLocaleString()} tokens` +
          (r.estimated ? ` · ${Math.round(r.estimated_share * 100)} % estimated` : '') + (r.cost_usd_week !== null ? ` · $${r.cost_usd_week}` : ''))),
        r.official_page ? h('a', { href: r.official_page, target: '_blank', rel: 'noopener noreferrer' }, 'Provider page') : null)) : h('p', { class: 'muted' }, 'No use recorded yet.')),
      field('Warn above this many tokens in 5 hours (per account; 0 = off)', h('input', { type: 'number', min: 0, step: 50000,
        value: this.conf.usage_warn_tokens_5h, onchange: (e) => this.save({ usage_warn_tokens_5h: Number(e.target.value) }) })));
  }

  async page_profile(p) {
    p.append(h('h2', {}, 'Profile'),
      h('p', { class: 'muted' }, 'Share your routing profile, skills and project templates; secrets and paths are removed.'),
      h('div', { class: 'row' }, button('Export profile', { icon: 'export', onclick: async () => {
        const prof = await api.get('/api/v1/profile');
        const a = h('a', { href: URL.createObjectURL(new Blob([JSON.stringify(prof, null, 1)], { type: 'application/json' })), download: 'agent-hub-profile.json' });
        document.body.append(a); a.click(); a.remove();
      } }), button('Import a profile…', { icon: 'import', onclick: () => {
        const input = h('input', { type: 'file', accept: '.json', onchange: async () => {
          try {
            const r = await api.post('/api/v1/profile', JSON.parse(await input.files[0].text()));
            toast(`Applied: ${r.settings.length} settings, ${r.projects_added} projects. Skills listed: ${r.skills_to_install.length} (install them in Skills & tools).`);
          } catch (e) { toast(e.message, 'error'); }
        } });
        input.click();
      } })));
  }

  page_about(p) {
    const hello = this.state.hello || {};
    p.append(h('h2', {}, 'About'), h('div', { class: 'section' },
      h('p', {}, `Agent Hub ${hello.version || ''} · API v${hello.api || 1} · host contract ${(hello.contract || []).join('.')}`),
      h('p', { class: 'muted' }, 'MIT licence. Your data stays in the data folder of the engine; secrets in the keyring.'),
      h('p', {}, h('a', { href: 'https://github.com/maxlpld/Agent-Hub', target: '_blank', rel: 'noopener noreferrer' }, 'Project page')),
      button('Keyboard shortcuts (F1)', { icon: 'keyboard', onclick: () => import('./keys.js').then((k) => k.shortcutsHelp()) }),
      this.state.device && this.state.device.kind !== 'local' ? button('Forget this device', { kind: 'danger', onclick: () => {
        api.setToken(''); location.reload();
      } }) : null));
  }
}

// "Test connection": each step of reaching a server, with what to fix.
export async function testConnection(url) {
  const rows = [];
  const add = (name, ok, text, fix = '') => rows.push({ name, ok, text, fix });
  let base = String(url || '').trim().replace(/\/$/, '');
  if (!/^https?:\/\//.test(base)) { add('Address', false, 'Give the full address, e.g. https://myserver.tail1234.ts.net'); return rows; }
  add('Address', base.startsWith('https://') || /127\.0\.0\.1|localhost/.test(base), base,
    base.startsWith('https://') ? '' : 'Use the HTTPS address of Tailscale Serve (needed for the iPhone, notifications and the microphone).');
  const c = new Client(base);
  try {
    const hello = await c.get('/api/v1/hello');
    add('Engine', true, `Agent Hub ${hello.version}`);
  } catch (e) {
    add('Engine', false, e.message, 'Is this device on Tailscale? Is the server on, and "tailscale serve" set up? (Server guide, step 4.)');
    return rows;
  }
  if (base === location.origin) {
    try { const d = await api.get('/api/v1/diagnose'); d.checks.forEach((x) => add(x.name, x.ok, x.text, x.fix)); } catch {}
  } else add('Pairing', false, 'Not paired with this server yet', 'Connect, then type the code shown by "agent-hub pair" on the server.');
  return rows;
}
