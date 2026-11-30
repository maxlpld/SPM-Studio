// Settings: every AI option lives here (a host app duplicates none of it). The pages, their one-sentence intros and
// the search texts come from the engine (agent_hub.settings_layout, shared with the native window): General, AI
// accounts, Agents, Routing & usage, Permissions, Mode & server, Skills, Calendar · To-do · Email, Voice, Updates,
// About, and the host's own page when running inside a host app. Older page addresses still open the right page.
import { api, Client } from './api.js';
import { h, icon, button, clear, toast, dialog, confirmDialog, toggle, select, field, put } from './ui.js';
import { bridge, call } from './bridge.js';
import { subscribePush, unsubscribePush, pushState } from './push.js';
import { guideView, diagram } from './guide.js';

const FALLBACK_PAGES = [
  ['general', 'General', 'settings'], ['accounts', 'AI accounts', 'key'], ['agents', 'Agents', 'ai'],
  ['routing', 'Routing & usage', 'compare'], ['permissions', 'Permissions', 'shield'], ['mode', 'Mode & server', 'server'],
  ['skills', 'Skills', 'skill'], ['organizer', 'Calendar, To-do, Email', 'calendar'], ['voice', 'Voice', 'mic'],
  ['updates', 'Updates', 'download'], ['about', 'About', 'info'],
].map(([key, title, ic]) => ({ key, title, icon: ic, intro: '' }));
// 0.4 page names → 0.5 pages
const OLD = { models: 'accounts', usage: 'routing', devices: 'mode', notifications: 'general', profile: 'general',
  worktrees: 'agents' };
// each page: [section title ('' = none), builder]
const SECTIONS = {
  general: [['Interface', 'page_general'], ['Start', 'sec_start'], ['Notifications', 'page_notifications'],
    ['Back up and move', 'sec_backup'], ['Share a profile', 'page_profile']],
  accounts: [['Cloud subscriptions', 'sec_subscriptions'], ['API keys and local models', 'page_models']],
  agents: [['', 'sec_agents'], ['Worktrees', 'page_worktrees']],
  routing: [['Profiles and limits', 'page_routing'], ['Usage rings', 'sec_rings'], ['Observed usage', 'page_usage']],
  permissions: [['', 'page_permissions']],
  mode: [['', 'page_mode'], ['Paired devices', 'page_devices']],
  skills: [['', 'page_skills']],
  organizer: [['', 'page_organizer']],
  voice: [['', 'page_voice']],
  updates: [['', 'page_updates']],
  about: [['', 'page_about']],
  host: [['', 'page_host']],
};

export class SettingsView {
  constructor(state, hooks) { this.state = state; this.hooks = hooks; this.layout = null; }

  async loadLayout() {
    if (this.layout) return this.layout;
    let host = { label: '', pages: [] };
    if (bridge()) { try { host = JSON.parse(await call('hostPages')) || host; } catch {} }
    try {
      this.layout = await api.get('/api/v1/settings/layout' + (host.pages && host.pages.length ? '?host=' + encodeURIComponent(host.label) : ''));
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
    for (const [title, name] of SECTIONS[spec.key] || []) {
      const box = h('div', { class: 'settings-section' });
      if (title) box.append(h('h3', { class: 'section-title' }, title));
      const inner = h('div', {});
      box.append(inner);
      page.append(box);
      try {
        await this[name].call(this, inner);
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
        field('Interface', select([['native', 'Native (Qt widgets)'], ['web', 'Web (this one)']], c.interface,
          (v) => this.save({ interface: v })), 'Used by the Agent Hub app and the host app the next time they start.'),
        bridge() ? null : field('Theme on this device', select([['', 'Same as the system'], ['light', 'Light'], ['dark', 'Dark']], theme, (v) => {
          try { v ? localStorage.setItem('agent-hub-theme', v) : localStorage.removeItem('agent-hub-theme'); } catch {}
          if (v) document.documentElement.dataset.theme = v; else delete document.documentElement.dataset.theme;
        })),
        toggle('Enter sends the message', c.send_with_enter !== false, (v) => this.save({ send_with_enter: v }), 'Otherwise Ctrl+Enter.'),
        toggle('Sort new chats into projects', c.auto_sort !== 'off', (v) => this.save({ auto_sort: v ? 'ask' : 'off' }),
          'The assistant may suggest a project; you confirm (unless set to automatic in Permissions).'),
        h('div', { class: 'row' }, button('Keyboard shortcuts (F1)', { icon: 'keyboard', onclick: () => import('./keys.js').then((k) => k.shortcutsHelp()) }))));
  }

  async sec_start(p) {
    const c = this.conf;
    p.append(h('div', { class: 'section' },
      toggle('Keep the engine running in the background', !!c.keep_running, (v) => this.save({ keep_running: v }),
        'Agents keep working after the window closes.'),
      h('div', { class: 'field' }, h('span', {}, 'Start with the system'), await this.serviceRow(),
        h('small', {}, 'A background service of your user (systemd, launchd or a log-on task), on 127.0.0.1 only.')),
      h('div', { class: 'row' }, button('Run the first-run setup again', { icon: 'sparkle', onclick: async () => {
        await this.save({ first_run_done: false }); location.reload(); } }))));
  }

  sec_backup(p) {
    p.append(h('div', { class: 'section' }, h('p', { class: 'muted' }, 'Export chats, projects, settings, skills, calendar and to-do — without ' +
      'any password, key or token — to move them to another computer or a server.'),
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
      h('p', { class: 'muted small-text' }, 'A website subscription (claude.ai, chatgpt.com) is used through its official agent: Claude Code ' +
        'for Claude, Codex for ChatGPT. Signing in happens in that tool, on the computer where the engine runs.'),
      row('Claude subscription', a.lines[0] || '', (acc.claude || {}).signed_in, (acc.claude || {}).installed, 'claude auth login'),
      row('ChatGPT subscription (Codex)', a.lines[1] || '', (acc.codex || {}).signed_in, (acc.codex || {}).installed, 'codex login'),
      h('div', { class: 'row' }, button('Refresh accounts and usage', { icon: 'refresh', onclick: async () => {
        try { await api.post('/api/v1/accounts/refresh'); toast('Looked again'); this.render(); } catch (e) { toast(e.message, 'error'); }
      } }))));
  }

  async sec_agents(p) {
    let a = { lines: [], accounts: {} };
    try { a = await api.get('/api/v1/accounts'); } catch {}
    const box = (title, what, line, install) => h('div', { class: 'section agent-box' }, h('h3', {}, title),
      h('p', {}, what), h('p', { class: 'muted small-text' + (/not installed|not signed in/.test(line) ? ' warn-text' : '') }, line),
      /not installed/.test(line) ? h('p', { class: 'small-text' }, 'Install: ', h('code', {}, install)) : null);
    p.append(
      box('Pi', 'An agent that routes each request to the accounts signed in to Pi (and a router extension if you use one).', a.lines[2] || '',
        'npm install -g @earendil-works/pi-coding-agent, then run pi once to sign in'),
      box('Claude Code', "Anthropic's coding agent; uses your Claude subscription or an API key.", a.lines[0] || '',
        'npm install -g @anthropic-ai/claude-code, then run claude once to sign in'),
      box('Codex', "OpenAI's coding agent; uses your ChatGPT subscription or an API key.", a.lines[1] || '',
        'npm install -g @openai/codex, then run codex login'),
      bridge() && this.host && this.host.pages && this.host.pages.some((x) => x.place === 'agents')
        ? h('div', { class: 'row' }, this.host.pages.filter((x) => x.place === 'agents').map((x) =>
          button(x.title + '…', { icon: 'ai', onclick: () => call('openHostPage', x.title) }))) : null);
  }

  sec_rings(p) {
    const c = this.conf;
    p.append(h('div', { class: 'section' },
      toggle('Usage rings in the sidebar', c.usage_rings !== false, (v) => this.save({ usage_rings: v }),
        'One ring per cloud account (Claude, ChatGPT, API keys), as reported by the provider. Pi has none: its use counts in the account it used.'),
      toggle('Refresh old usage values at start', c.usage_auto_refresh !== false, (v) => this.save({ usage_auto_refresh: v }),
        'When the saved values are older than 3 hours. For Claude this sends one tiny request, which uses a tiny amount of the subscription.')));
  }

  async page_updates(p) {
    let host = null;
    if (bridge()) { try { host = JSON.parse(await call('hostUpdate')); } catch {} }
    const hello = this.state.hello || {};
    if (host && host.label) {
      p.append(h('div', { class: 'section' }, h('p', {}, `Agent Hub ${hello.version || ''}`),
        h('p', { class: 'muted' }, `Agent Hub comes with ${host.host}: it is updated together with ${host.host}, never on its own.`),
        host.action ? button(host.action, { icon: 'download', onclick: () => call('openHostUpdate') }) : null));
      return;
    }
    const status = h('p', { class: 'muted', role: 'status' }, 'Not checked yet.');
    const notes = h('div', { class: 'release-notes' });
    const local = this.state.device && this.state.device.kind === 'local';
    const install = button('Download and install', { kind: 'primary', icon: 'download', disabled: true, onclick: async () => {
      install.disabled = true;
      status.textContent = 'Downloading and checking the SHA-256 checksum…';
      try {
        const r = await api.post('/api/v1/updates/install');
        status.textContent = r.ok ? `Installed Agent Hub ${r.version} (checksum verified). Restart Agent Hub to use it.` : 'Not installed: ' + r.error;
        if (!r.ok) install.disabled = false;
      } catch (e) { status.textContent = 'Not installed: ' + e.message; install.disabled = false; }
    } });
    const check = async () => {
      status.textContent = 'Checking the Agent Hub releases on GitHub…';
      try {
        const r = await api.get('/api/v1/updates/check');
        if (r.error) { status.textContent = r.error; return; }
        status.textContent = r.newer ? `Agent Hub ${r.version} is available (you have ${r.current}).` : `You have the latest version (${r.current}).`;
        install.disabled = !(r.newer && local && r.wheel);
        put(notes, r.notes ? h('div', { class: 'section' }, h('h3', {}, `What's new in ${r.version}`), h('pre', { class: 'notes-text' }, r.notes)) : null);
      } catch (e) { status.textContent = e.message; }
    };
    p.append(h('div', { class: 'section' }, h('p', {}, `Agent Hub ${hello.version || ''}`),
      h('div', { class: 'row' }, button('Check now', { icon: 'refresh', onclick: check }), local ? install : null),
      toggle('Check for updates at start', this.conf.update_check_at_start !== false, (v) => this.save({ update_check_at_start: v }),
        'Looks at the Agent Hub releases on GitHub once when the app opens.'),
      status, local ? null : h('p', { class: 'muted small-text' }, 'Installing happens on the engine computer.')), notes);
  }

  async page_host(p) {
    const host = this.host || { pages: [] };
    p.append(h('div', { class: 'section' }, (host.pages || []).filter((x) => x.place !== 'agents').map((x) =>
      h('div', { class: 'list-row' }, h('div', { class: 'grow' }, x.title, h('small', {}, `Opens ${host.label}'s own settings for this.`)),
        button('Open', { onclick: () => call('openHostPage', x.title) }))),
    (host.integrations || []).map((x) => h('div', { class: 'list-row' }, h('div', { class: 'grow' }, x.label, h('small', {}, x.status))))));
  }

  async page_mode(p) {
    const c = this.conf;
    const card = (key, title, text, ic) => h('button', { class: 'mode-card' + (c.mode === key ? ' active' : ''), type: 'button',
      'aria-pressed': String(c.mode === key), onclick: async () => { await this.save({ mode: key }); this.render(); } },
    icon(ic), h('h4', {}, title), h('p', {}, text));
    p.append(h('h2', {}, 'Mode & server'),
      h('p', { class: 'muted' }, 'Modes 2 and 3 are the same Agent Hub; only the place where the engine runs differs.'),
      h('div', { class: 'modes' },
        card('direct', '1 · Direct', 'Chat with a cloud API or a local model. Simple; no agent tools.', 'chat'),
        card('local', '2 · Local agent', 'Pi, Claude Code and Codex on this computer, with approvals, skills and worktrees.', 'laptop'),
        card('remote', '3 · Remote agent', 'The same, running on your home server or VPS; this app is only a window to it.', 'server')),
      await diagram('modes'));
    // ---- this engine as a server
    const hosts = h('input', { type: 'text', value: (c.serve_hosts || []).join(', '), placeholder: 'myserver.tail1234.ts.net' });
    p.append(h('h3', {}, 'This engine'),
      h('div', { class: 'section' },
        h('p', {}, `Answering on ${location.host || 'this computer'} · version ${this.state.hello ? this.state.hello.version : ''}.`),
        field('Tailscale names allowed', hosts, 'The address of this machine on your tailnet (shown by "tailscale status"). Only these names and this computer are accepted.'),
        button('Save names', { onclick: () => this.save({ serve_hosts: hosts.value.split(',').map((s) => s.trim()).filter(Boolean) }) }),
        h('h3', {}, 'Keep running after I close the window'),
        h('p', { class: 'muted small-text' }, 'A background service of your user (systemd on Linux, launchd on macOS, a log-on task on Windows), on 127.0.0.1 only.'),
        await this.serviceRow(),
        h('h3', {}, 'Network'),
        h('p', { class: 'muted small-text' }, 'The engine listens on 127.0.0.1 only. Phones and other computers reach it through Tailscale Serve ' +
          '(private to your tailnet). Tailscale Funnel is never used.'),
        toggle('Listen on every network interface (not recommended)', !!c.listen_everywhere, async (v) => {
          if (v) {
            const ok = await confirmDialog('Expose the engine to the network?', 'Every device on your local network (and the internet, if a port is ' +
              'forwarded) could then reach the engine. Paired-device tokens still protect it, but Tailscale Serve is safer. Continue?', 'I understand', 'danger solid');
            if (!ok) { this.render(); return; }
            await this.save({ listen_everywhere: true, listen_everywhere_acknowledged: true });
          } else await this.save({ listen_everywhere: false, listen_everywhere_acknowledged: false });
        }, 'Takes effect when the engine starts next time.')));
    // ---- connecting this app to a server (mode 3)
    if (bridge() || c.mode === 'remote') p.append(await this.connectSection());
    p.append(h('h3', {}, 'Server guide'), await guideView(), h('h3', {}, 'Move my local setup to a server'),
      h('div', { class: 'section' }, h('p', { class: 'muted' }, 'Exports chats, projects, settings, skills, calendar and to-do — without ' +
        'any password, key or token, and without this machine\'s devices or addresses. On the server you sign into Claude, Codex and Pi again.'),
      h('div', { class: 'row' }, button('Export setup (.zip)', { icon: 'export', onclick: () => this.exportSetup() }),
        this.state.device && this.state.device.kind === 'local' ? button('Import a setup…', { icon: 'import', onclick: () => this.importSetup() }) : null)));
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

  async connectSection() {
    const url = h('input', { type: 'url', value: this.conf.remote_url || '', placeholder: 'https://myserver.tail1234.ts.net' });
    const out = h('div', {});
    const test = async () => {
      put(out, h('p', { class: 'muted' }, 'Testing…'));
      const rows = await testConnection(url.value);
      put(out, rows.map((r) => h('div', { class: 'check-row ' + (r.ok ? 'ok' : 'bad') }, icon(r.ok ? 'check' : 'warning'),
        h('div', {}, h('b', {}, r.name), ' — ', r.text, r.fix ? h('div', { class: 'small-text muted' }, r.fix) : null))));
    };
    return h('div', {}, h('h3', {}, 'Connect to an Agent Hub server'), h('div', { class: 'section' },
      h('p', { class: 'muted small-text' }, 'Mode 3: this app shows the server\'s chats. Pair it once with a code from the server.'),
      field('Server address', url),
      h('div', { class: 'row' }, button('Test connection', { icon: 'refresh', onclick: test }),
        bridge() ? button('Connect', { kind: 'primary', icon: 'link', onclick: async () => {
          await this.save({ remote_url: url.value, mode: 'remote' });
          const ok = await call('connectTo', url.value);
          if (!ok) toast('Use the pairing code from the server in the window that opens.');
        } }) : null,
        bridge() && this.conf.remote_url ? button('Use this computer again', { onclick: async () => { await this.save({ remote_url: '' }); call('connectTo', ''); } }) : null),
      out));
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
      h('p', { class: 'muted' }, 'Claude Code, Codex and Pi use their own sign-in on the computer where the engine runs ' +
        '(run "claude", "codex login" or "pi" there once). API keys are stored in the system keyring, or the encrypted file on a server.'),
      h('div', { class: 'section' }, h('div', { class: 'row' }, h('h3', { style: { flex: 1 } }, 'Available now'),
        button('Detect again', { icon: 'refresh', kind: 'small', onclick: async () => { await api.post('/api/v1/backends/refresh'); this.render(); } })),
      b.backends.length ? b.backends.map((x) => h('div', { class: 'list-row' }, icon(x.tools ? 'ai' : x.group === 'local' ? 'laptop' : 'cloud'),
        h('div', { class: 'grow' }, x.label, h('small', {}, `${x.note || ''}${x.tools ? ' · agent with tools' : ' · chat only'}`)))) :
        h('p', { class: 'muted' }, 'Nothing found yet. Install an agent, start Ollama, or add an API key below.')));
    const providerSel = h('select', {}, Object.entries(prov.catalog).map(([k, v]) => h('option', { value: k }, v.label || k)));
    const model = h('input', { type: 'text', placeholder: 'model name, e.g. gpt-4.1-mini or llama3.2' });
    const base = h('input', { type: 'url', placeholder: 'only for custom / local endpoints' });
    const key = h('input', { type: 'password', placeholder: 'API key (not needed for local models)', autocomplete: 'off' });
    p.append(h('h3', {}, 'Direct connections'), h('div', { class: 'section' },
      prov.connections.map((c) => h('div', { class: 'list-row' }, h('div', { class: 'grow' }, `${c.label || c.provider} · ${c.model}`,
        h('small', {}, `${c.provider}${c.base ? ' · ' + c.base : ''}${c.has_key ? ' · key stored' : ''}`)),
      button('Remove', { icon: 'trash', iconOnly: true, kind: 'ghost', onclick: async () => {
        if (await confirmDialog('Remove connection', `Remove ${c.label || c.provider}?`, 'Remove', 'danger solid')) {
          await api.del('/api/v1/providers/' + c.id); this.render();
        }
      } }))),
      h('div', { class: 'row' }, h('div', { style: { flex: 1, minWidth: '160px' } }, field('Provider', providerSel)),
        h('div', { style: { flex: 1, minWidth: '160px' } }, field('Model', model))),
      field('Address', base), field('API key', key),
      button('Add connection', { kind: 'primary', icon: 'plus', onclick: async () => {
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
        field('Profile', select([['eco', 'Eco — cheapest that works'], ['balanced', 'Balanced'], ['performance', 'Performance'],
          ['local', 'Local only (never the cloud)'], ['manual', 'Manual (always the chosen model)']], c.routing_profile, (v) => this.save({ routing_profile: v }))),
        field('New chats use', select([['auto', 'Auto (by task and free capacity)']].concat((this.state.backends || []).map((x) => [x.key, x.label])),
          c.default_backend, (v) => this.save({ default_backend: v }))),
        field('When the chosen model is busy', select([['ask', 'Ask me'], ['auto', 'Choose another automatically'], ['queue', 'Wait in the queue']],
          c.when_busy, (v) => this.save({ when_busy: v }))),
        toggle('Prefer a local model for small requests', c.local_for_small, (v) => this.save({ local_for_small: v })),
        h('h3', {}, 'Parallel requests per account'),
        Object.entries(c.limits || {}).map(([g, n]) => h('div', { class: 'list-row' }, h('div', { class: 'grow' },
          { anthropic: 'Claude subscription', openai: 'ChatGPT subscription', pi: 'Pi accounts', local: 'This computer', api: 'API keys' }[g] || g),
        h('input', { type: 'number', min: 1, max: 8, value: n, style: { width: '80px' }, 'aria-label': 'Parallel requests',
          onchange: (e) => this.save({ limits: { ...c.limits, [g]: Number(e.target.value) } }) })))),
      h('h3', {}, 'Brainstorming'), h('div', { class: 'section' },
        toggle('Allow bounded read-only research', c.brainstorm_research, (v) => this.save({ brainstorm_research: v })),
        field('Token budget per brainstorming', h('input', { type: 'number', min: 0, step: 1000, value: c.brainstorm_budget_tokens,
          onchange: (e) => this.save({ brainstorm_budget_tokens: Number(e.target.value) }) }))));
  }

  page_permissions(p) {
    const c = this.conf;
    const folders = h('textarea', { rows: 3 }, (c.extra_folders || []).join('\n'));
    p.append(h('h2', {}, 'Permissions'),
      h('div', { class: 'section' },
        field('Agents may change files without asking in', select([['app', 'The project folders and the app folders'],
          ['folders', 'Also the folders below'], ['everywhere', 'Everywhere in my home folder']], c.access_mode, (v) => this.save({ access_mode: v }))),
        field('Extra folders (one per line, on the engine computer)', folders),
        button('Save folders', { onclick: () => this.save({ extra_folders: folders.value.split('\n').map((s) => s.trim()).filter(Boolean) }) }),
        toggle('Full access', c.full_access, async (v) => {
          if (v && !await confirmDialog('Turn on full access?', 'Agents then run commands and change files without asking. Anything that ' +
            'sends something away (e-mail, git push, uploads, posting) still always asks.', 'Turn on', 'danger solid')) { this.render(); return; }
          await this.save({ full_access: v });
        }, 'Sending e-mail and other outbound actions always ask, whatever this setting.')),
      h('h3', {}, '“Always allow” answers'), h('div', { class: 'section' },
        (c.always_rules || []).length ? c.always_rules.map((r, i) => h('div', { class: 'list-row' }, h('div', { class: 'grow' },
          r.tool + (r.prefix ? ': ' + r.prefix : r.path ? ': ' + r.path : '')),
        button('Remove', { icon: 'trash', iconOnly: true, kind: 'ghost', onclick: () => this.save({ always_rules: c.always_rules.filter((_, j) => j !== i) }).then(() => this.render()) })))
          : h('p', { class: 'muted' }, 'None.')));
  }

  async page_skills(p) {
    const s = await api.get('/api/v1/skills');
    const src = h('input', { type: 'text', placeholder: 'https://github.com/owner/repo  ·  …/tree/main/skills/name  ·  a folder on the engine' });
    const status = h('div', { class: 'muted small-text', role: 'status' });
    const prepare = async (body, raw) => {
      status.textContent = 'Fetching for review…';
      try {
        if (raw) await api.request('POST', '/api/v1/skills/prepare?name=' + encodeURIComponent(raw.name), raw.data, { type: 'application/zip' });
        else await api.post('/api/v1/skills/prepare', body);
        status.textContent = 'Review the approval card below.';
        this.render();
      } catch (e) { status.textContent = e.message; }
    };
    const upload = h('input', { type: 'file', accept: '.zip,.skill', class: 'sr-only', onchange: async () => {
      const f = upload.files[0];
      if (f) prepare(null, { name: f.name, data: new Uint8Array(await f.arrayBuffer()) });
    } });
    p.append(h('h2', {}, 'Skills & tools'),
      h('p', { class: 'muted' }, 'One library for every agent (Agent Skills format: a folder with SKILL.md). Installed skills are linked into ' +
        'Claude Code, Codex and Pi; chat-only models get a matching skill\'s instructions. Nothing is installed before you approve the ' +
        'exact files, and updates ask again. You can also ask in a chat: “install the skill from …”.'),
      h('div', { class: 'section' }, field('Add from GitHub or a folder', src),
        h('div', { class: 'row' }, button('Fetch for review', { kind: 'primary', icon: 'download', onclick: () => prepare({ source: src.value }) }),
          button('Import a .zip / .skill file', { icon: 'import', onclick: () => upload.click() }), upload), status));
    for (const card of s.pending) {
      const view = await import('./chat.js');
      const tmp = new view.ChatView(this.state, {});
      p.append(tmp.skillCard(card));
    }
    p.append(h('h3', {}, 'Installed skills'), h('div', { class: 'section' },
      s.skills.length ? s.skills.map((k) => h('div', { class: 'list-row' }, icon('skill'), h('div', { class: 'grow' }, k.name,
        h('small', {}, `${k.description || ''}${k.commit ? ' · ' + k.commit.slice(0, 10) : ''} · ${k.origin || k.source}`)),
      toggle('', k.enabled, async (v) => { await api.patch('/api/v1/skills/' + encodeURIComponent(k.name), { enabled: v }); }),
      button('Check for update', { icon: 'refresh', iconOnly: true, kind: 'ghost', onclick: async () => {
        const r = await api.post(`/api/v1/skills/${encodeURIComponent(k.name)}/update`);
        toast(r.up_to_date ? 'Up to date' : r.changed_locally ? 'Changed on disk since it was installed' : 'An update is waiting for your approval');
        this.render();
      } }),
      button('Uninstall', { icon: 'trash', iconOnly: true, kind: 'ghost', onclick: async () => {
        if (await confirmDialog('Uninstall skill', `Uninstall ${k.name}?`, 'Uninstall', 'danger solid')) { await api.del('/api/v1/skills/' + encodeURIComponent(k.name)); this.render(); }
      } }))) : h('p', { class: 'muted' }, 'No skill yet.'),
      h('p', { class: 'muted small-text' }, 'Linked into: ' + (Object.keys(s.targets).join(', ') || 'no agent folder found on the engine computer'))),
      h('h3', {}, 'Tool servers (MCP)'), h('div', { class: 'section' },
        (s.mcp_servers || []).length ? s.mcp_servers.map((m, i) => h('div', { class: 'list-row' }, icon('plug'), h('div', { class: 'grow' }, m.name,
          h('small', {}, `${m.runtime || ''} · ${m.source} ${m.commit ? '· ' + m.commit.slice(0, 10) : ''}`)),
        toggle('', m.enabled, (v) => this.save({ mcp_servers: s.mcp_servers.map((x, j) => (j === i ? { ...x, enabled: v } : x)) }))))
          : h('p', { class: 'muted' }, 'None.')));
  }

  async page_worktrees(p) {
    const c = this.conf;
    const w = await api.get('/api/v1/worktrees');
    const root = h('input', { type: 'text', value: c.worktrees_root || '', placeholder: '~/github/.worktrees' });
    const ci = h('input', { type: 'text', value: c.ci_command || '', placeholder: '~/github/tools/local-ci when present' });
    p.append(h('h2', {}, 'Worktrees'),
      h('p', { class: 'muted' }, 'Each chat that works in a git repository gets its own worktree and branch (agent/<chat>), so several agents ' +
        'work at the same time without touching each other\'s files. "Review changes" in the chat shows the diff and the CI result; Merge ' +
        'is possible only when CI is green on that exact commit.'),
      h('div', { class: 'section' }, toggle('One worktree per chat in a repository', c.worktrees !== false, (v) => this.save({ worktrees: v })),
        field('Worktrees folder', root), field('CI command (runs in the worktree)', ci),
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
      h('p', { class: 'muted' }, 'Every phone, browser or computer must be paired once. It then holds a long random token; the engine keeps only its hash. Revoke a device to cut it off at once.'),
      h('div', { class: 'section' }, d.devices.map((x) => h('div', { class: 'list-row' }, icon(x.kind === 'local' ? 'laptop' : /phone|iphone|android/i.test(x.name) ? 'phone' : 'devices'),
        h('div', { class: 'grow' }, x.name + (this.state.device && x.id === this.state.device.id ? ' (this device)' : ''),
          h('small', {}, `paired ${new Date(x.created * 1000).toLocaleDateString()} · last seen ${x.last_seen ? new Date(x.last_seen * 1000).toLocaleString() : 'never'}`)),
        local && x.kind !== 'local' ? button('Revoke', { kind: 'danger small', onclick: async () => {
          if (await confirmDialog('Revoke device', `Revoke ${x.name}? It must be paired again to connect.`, 'Revoke', 'danger solid')) { await api.del('/api/v1/devices/' + x.id); this.render(); }
        } }) : null))),
      local ? h('div', {}, button('Pair a new device', { kind: 'primary', icon: 'qr', onclick: async () => {
        const r = await api.post('/api/v1/devices/pairing', { base: this.conf.serve_hosts && this.conf.serve_hosts[0] ? 'https://' + this.conf.serve_hosts[0] : '' });
        put(pairBox, h('div', { class: 'section' }, h('div', { class: 'row', style: { alignItems: 'flex-start' } },
          r.qr ? h('div', { class: 'qr', html: r.qr, 'aria-label': 'Pairing QR code' }) : null,
          h('div', {}, h('p', {}, 'Scan with the phone camera, or open the address and type the code:'),
            h('div', { class: 'code-big' }, r.code), h('p', { class: 'small-text muted' }, r.link),
            h('p', { class: 'small-text muted' }, 'Valid for 5 minutes, once. On the iPhone, then use Share › Add to Home Screen.')))));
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
        toggle('Approval cards', c.push_approval, (v) => this.save({ push_approval: v })),
        toggle('Finished runs', c.push_run_finished, (v) => this.save({ push_run_finished: v })),
        toggle('Calendar reminders and to-do deadlines', c.push_reminder, (v) => this.save({ push_reminder: v })),
        h('p', { class: 'muted small-text' }, 'The notification text is encrypted for your device; the push service of your browser cannot read it.')));
  }

  async page_voice(p) {
    const c = this.conf;
    let st = {};
    try { st = await api.get('/api/v1/voice/status'); } catch {}
    p.append(h('h2', {}, 'Voice'),
      h('p', { class: 'muted' }, 'Hold F11 (or Ctrl+Space, or the microphone button). In a browser the microphone of this device records; the ' +
        'engine transcribes. On the iPhone this needs the HTTPS address (Tailscale Serve).'),
      h('div', { class: 'section' },
        field('Recognition', select([['vosk', 'Offline on the engine (Vosk)'], ['cloud', 'Cloud transcription (OpenAI-compatible)']], c.voice_backend, (v) => this.save({ voice_backend: v }))),
        field('Language', select([['en', 'English'], ['fr', 'Français'], ['de', 'Deutsch']], c.voice_language, (v) => this.save({ voice_language: v }))),
        toggle('I agree that recordings are sent to the cloud service', c.voice_cloud_consent, (v) => this.save({ voice_cloud_consent: v })),
        h('p', { class: 'muted small-text' }, `Offline engine: ${st.vosk ? 'installed' : 'not installed'} · model ${st.model ? 'present' : 'missing'} (install in the desktop app's voice settings).`)));
  }

  page_organizer(p) {
    const c = this.conf;
    p.append(h('h2', {}, 'Calendar · to-do · e-mail'),
      h('div', { class: 'section' }, h('h3', {}, 'The assistant'),
        toggle('May use the calendar and the to-do list', c.assistant_organizer, (v) => this.save({ assistant_organizer: v })),
        toggle('May read e-mail (sending always needs your click)', c.assistant_mail, (v) => this.save({ assistant_mail: v })),
        toggle('May suggest reminders on its own', c.assistant_reminders, (v) => this.save({ assistant_reminders: v })),
        toggle('Administrative e-mails become a to-do with a form card', c.admin_mail_detection, (v) => this.save({ admin_mail_detection: v }))),
      h('div', { class: 'section' }, h('h3', {}, 'Calendar'),
        field('Week starts on', select([['0', 'Monday'], ['6', 'Sunday']], String(c.calendar_week_start), (v) => this.save({ calendar_week_start: Number(v) }))),
        field('Default view', select([['day', 'Day'], ['week', 'Week'], ['month', 'Month'], ['schedule', 'Schedule']], c.calendar_default_view, (v) => this.save({ calendar_default_view: v }))),
        field('Default reminder (minutes before, -1 = none)', h('input', { type: 'number', value: c.calendar_default_reminder, onchange: (e) => this.save({ calendar_default_reminder: Number(e.target.value) }) })),
        toggle('Notifications for reminders', c.calendar_notifications, (v) => this.save({ calendar_notifications: v })),
        toggle('To-dos with a deadline appear in the calendar', c.todo_on_calendar, (v) => this.save({ todo_on_calendar: v }))),
      h('div', { class: 'section' }, h('h3', {}, 'E-mail accounts'),
        h('p', { class: 'muted small-text' }, 'Accounts (IMAP / SMTP with an app password, Gmail and Microsoft 365 with your own OAuth client) are set up in the ' +
          'desktop app\'s settings, where the password goes straight to the keyring. They then work from every device.'),
        toggle('Check for new mail in the background', c.mail_poll, (v) => this.save({ mail_poll: v }))));
  }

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
      h('p', { class: 'muted' }, 'Share your routing profile, skill list and project templates — opt-in. Secrets, addresses, e-mail addresses and ' +
        'home paths are removed automatically.'),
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
      h('p', { class: 'muted' }, 'MIT licence. Your data stays in your data folder on the engine computer; secrets in the keyring.'),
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
