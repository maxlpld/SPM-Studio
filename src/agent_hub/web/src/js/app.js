// Agent Hub web interface: one page for the app window, SPM Studio's panel, browsers and the iPhone web app.
import { api, ApiError } from './api.js';
import { h, icon, button, clear, toast, menu, promptDialog, confirmDialog, dialog, put, plain, statusMark } from './ui.js';
import { initBridge, bridge, call, applyHostTheme } from './bridge.js';
import { ChatView } from './chat.js';
import { CalendarView, meetingPopup } from './calendar.js';
import { TodoView } from './todo.js';
import { NotesView } from './notes.js';
import { WORDMARK, MODULE_ICONS } from './mona.js';
import { applyTheme, applyCachedTheme } from './themes.js';
import { MailView } from './mail.js';
import { SettingsView } from './settings.js';
import { ProjectView, importProject } from './project.js';
import { NewspaperView, startPrintAgent } from './newspaper.js';
import { runWizard } from './onboarding.js';
import { usageRings } from './usage.js';
import { shortcutsHelp } from './keys.js';

export const state = {
  projects: [], chats: [], runs: {}, backends: [], settings: {}, device: null, hello: null,
  view: 'chat', chatId: '', page: '', query: '', collapsed: {}, connected: false, unread: {}, badges: {},
};
const views = {};
let reloadTimer = null;

// ---------------------------------------------------------------- boot
async function boot() {
  const theme = safeGet('agent-hub-theme');
  if (theme) document.documentElement.dataset.theme = theme;
  await initBridge();
  const b = bridge();
  applyCachedTheme(!!b);                 // 0.10: the theme chosen in Settings › Personalisation
  let hostToken = '';
  if (b) {
    hostToken = await call('token');
    if (hostToken) api.setToken(hostToken);
    applyHostTheme(await call('theme'));
    if (b.themeChanged) b.themeChanged.connect(applyHostTheme);
    // the host (an editor, the to-do list …) asks: a new chat with the text, sent when asked to
    if (b.askAssistant) b.askAssistant.connect((text, send) => newChat('', '', { text, send }));
    document.documentElement.classList.add('in-host');
  }
  const pairCode = (location.hash.match(/pair=([A-Za-z0-9-]+)/) || [])[1];
  if (pairCode) { history.replaceState(null, '', location.pathname); return pairScreen(pairCode); }
  // 0.10: pair once. A browser or a home-screen app that lost its storage gets the token back from this site's
  // sign-in cookie instead of asking for a new pairing code
  if (!api.token && !b) {
    try { const r = await api.get('/api/v1/session'); if (r.token) api.setToken(r.token); } catch {}
  }
  if (!api.token) return pairScreen('');
  try {
    state.hello = await api.get('/api/v1/hello');
    state.device = await api.get('/api/v1/me');
  } catch (err) {
    if (err.status === 401) { forgetSignIn(b); return pairScreen(''); }
    return offlineScreen(err);
  }
  if (!b) api.post('/api/v1/session').catch(() => {});          // keep the sign-in cookie fresh (about a year)
  // 0.9.2: a server pairing made in this window before is shared with every window on this computer (the app
  // and the SPM Studio panel), so the other one connects by itself
  if (b && b.rememberToken && !hostToken && state.device && state.device.kind !== 'local') call('rememberToken', api.token);
  await loadAll();
  applyTheme(state.settings.theme_name || '', !!b);
  if (!state.settings.first_run_done && state.device.kind === 'local') {
    await runWizard(document.getElementById('root'), state);
    await loadAll();
  }
  layout();
  api.addEventListener('event', (e) => onEvent(e.detail));
  api.addEventListener('status', (e) => onStatus(e.detail));
  api.addEventListener('unauthorized', () => { forgetSignIn(b); pairScreen(''); });
  api.connect();
  startPrintAgent();                 // the app window prints the Daily Paper when the engine asks (Settings › Daily Paper)
  window.addEventListener('hashchange', route);
  route();
  registerServiceWorker();
  if (b) call('ready');
}

// Mona (0.10): the sidebar uses the module icons of the brand board (in the text colour); the line icons elsewhere
const NAV_ICONS = { chat: 'chat', calendar: 'calendar', todo: 'tasks', notes: 'docs', mail: 'mail', newspaper: 'research',
  settings: 'settings' };
function navIcon(name) {
  const mona = MODULE_ICONS[NAV_ICONS[name]];
  return mona ? h('span', { class: 'icon mona-icon', 'aria-hidden': 'true', html: mona }) : icon(name);
}

// Mona (0.10): the wordmark — the logo, a thin rule and the name — in the current text colour
export function brandMark() {
  return h('span', { class: 'mona-wordmark', role: 'img', 'aria-label': 'Mona', html: WORDMARK });
}

function forgetSignIn(b) {
  api.setToken('');
  if (b && b.rememberToken) call('rememberToken', '');
  if (!b) api.del('/api/v1/session').catch(() => {});
}

function safeGet(k) { try { return localStorage.getItem(k) || ''; } catch { return ''; } }

export async function loadAll() {
  const seen = { ...(state.runSeq || {}) };
  const [projects, chats, settings, backends, st] = await Promise.all([
    api.get('/api/v1/projects'), api.get('/api/v1/chats?archived=all'), api.get('/api/v1/settings'),
    api.get('/api/v1/backends'), api.get('/api/v1/state')]);
  state.projects = projects.projects;
  state.chats = chats.chats;
  state.settings = settings;
  state.backends = backends.backends;
  // 0.11.1: a chat whose live events came in during these requests keeps the newer state they brought
  const runs = st.runs || {};
  for (const [chat, run] of Object.entries(state.runs || {})) {
    if (((state.runSeq || {})[chat] || 0) !== (seen[chat] || 0)) runs[chat] = run;
  }
  state.runs = runs;
  loadBadges();
}

// Calendar, To-do and Email badges: events left today, tasks due today or overdue, unread mail + waiting drafts.
async function loadBadges() {
  try { state.badges = await api.get('/api/v1/badges'); } catch { state.badges = {}; }
  if (els.nav) renderNav();
}

// ---------------------------------------------------------------- screens without the main layout
function pairScreen(code) {
  const root = clear(document.getElementById('root'));
  const codeInput = h('input', { type: 'text', value: code, placeholder: 'ABCD2345', autocomplete: 'one-time-code',
    'aria-label': 'Pairing code', style: { textTransform: 'uppercase', letterSpacing: '.1em' } });
  const nameInput = h('input', { type: 'text', value: guessDevice(), 'aria-label': 'Device name' });
  const status = h('p', { class: 'muted', role: 'status' });
  const go = async () => {
    status.textContent = 'Pairing…';
    try {
      const r = await api.post('/api/v1/pair', { code: codeInput.value, name: nameInput.value });
      api.setToken(r.token);
      if (bridge() && bridge().rememberToken) await call('rememberToken', r.token);   // for every window here
      if (!bridge()) await api.post('/api/v1/session').catch(() => {});             // and in this browser
      location.hash = '';
      location.reload();
    } catch (err) {
      status.textContent = err.message;
    }
  };
  root.append(h('div', { class: 'center-page' }, h('div', { class: 'panel' },
    h('div', { class: 'brand' }, brandMark()),
    h('h1', {}, 'Pair this device'),
    h('p', { class: 'muted' }, 'On the computer or server where Mona runs, open Settings › Devices › Pair a new ' +
      'device (or run "agent-hub pair"). Scan the QR code, or type the code shown there.'),
    h('label', { class: 'field' }, h('span', {}, 'Pairing code'), codeInput),
    h('label', { class: 'field' }, h('span', {}, 'Name of this device'), nameInput),
    h('div', { class: 'row' }, button('Pair', { kind: 'primary', icon: 'key', onclick: go })), status)));
  codeInput.addEventListener('keydown', (e) => { if (e.key === 'Enter') go(); });
  if (code) go(); else codeInput.focus();
}

function guessDevice() {
  const ua = navigator.userAgent;
  if (/iPhone/.test(ua)) return 'iPhone';
  if (/iPad/.test(ua)) return 'iPad';
  if (/Android/.test(ua)) return 'Android phone';
  if (/Mac/.test(ua)) return 'Mac browser';
  if (/Windows/.test(ua)) return 'Windows browser';
  return 'Browser';
}

function offlineScreen(err) {
  const root = clear(document.getElementById('root'));
  root.append(h('div', { class: 'center-page' }, h('div', { class: 'panel' },
    h('div', { class: 'brand' }, icon('wifi-off'), 'Mona'),
    h('h1', {}, 'The engine cannot be reached'),
    h('p', { class: 'muted' }, err.message + ' If it runs on a server, check that this device is connected to ' +
      'Tailscale and that the server is on.'),
    button('Try again', { kind: 'primary', icon: 'refresh', onclick: () => location.reload() }))));
}

// ---------------------------------------------------------------- main layout
let els = {};
function layout() {
  const root = clear(document.getElementById('root'));
  els.search = h('input', { type: 'search', placeholder: 'Search chats', 'aria-label': 'Search chats',
    oninput: (e) => { state.query = e.target.value.toLowerCase(); renderChatList(); } });
  els.chatList = h('nav', { class: 'chat-list', 'aria-label': 'Chats' });
  els.nav = h('div', { class: 'nav' });
  els.rings = h('div', { class: 'rings', 'aria-label': 'Usage' });
  els.conn = h('div', { class: 'conn', role: 'status' });
  els.banner = h('div');
  els.sidebar = h('aside', { class: 'sidebar' },
    h('div', { class: 'side-top' },
      h('div', { class: 'brand' }, brandMark()),
      button('New chat (Ctrl+N)', { icon: 'chat-new', iconOnly: true, kind: 'ghost', onclick: () => newChat() }),
      button('Hide sidebar', { icon: 'sidebar', iconOnly: true, kind: 'ghost hide-phone', onclick: toggleSidebar })),
    els.nav, h('div', { class: 'side-search' }, els.search),
    h('div', { class: 'side-section' }, 'Projects',
      button('Import a shared project (.zip)', { icon: 'import', iconOnly: true, kind: 'ghost small', onclick: pickProjectZip }),
      button('New project', { icon: 'plus', iconOnly: true, kind: 'ghost small', onclick: newProject })),
    els.chatList, h('div', { class: 'side-bottom' }, els.rings, els.conn));
  els.view = h('section', { class: 'view', id: 'view' });
  els.main = h('main', { class: 'main' }, els.banner, els.view);
  els.app = h('div', { id: 'app', class: state.settings.sidebar === false ? 'no-sidebar' : '' }, els.sidebar, els.main);
  els.app.addEventListener('click', (e) => {
    if (els.app.classList.contains('drawer') && !els.sidebar.contains(e.target) && !e.target.closest('.menu-toggle')) {
      els.app.classList.remove('drawer');
    }
  });
  root.append(els.app);
  renderNav();
  renderChatList();
  renderRings();
  onStatus({ connected: api.connected });
  views.chat = new ChatView(state, { openChat, newChat, refreshList: renderChatList, menuButton });
  views.calendar = new CalendarView(state, { menuButton });
  views.todo = new TodoView(state, { menuButton });
  views.notes = new NotesView(state, { menuButton, newChat: (text) => newChat('', '', { text, send: false }) });
  views.mail = new MailView(state, { menuButton });
  views.project = new ProjectView(state, { menuButton, newChat });
  views.paper = new NewspaperView(state, { menuButton, refreshBadges: loadBadges });
  views.settings = new SettingsView(state, { menuButton, reload: async () => { await loadAll(); renderNav(); renderChatList(); } });
  document.addEventListener('keydown', globalKeys);
  renderBanner();
  setTimeout(checkUpdates, 3000);
}

export function menuButton() {
  return button('Menu', { icon: 'menu', iconOnly: true, kind: 'ghost only-phone menu-toggle', onclick: (e) => {
    e.stopPropagation();
    // 0.9.1: on a wide window this button only shows while the sidebar is hidden, and brings it back
    if (els.app.classList.contains('no-sidebar')) {          // the side panel was closed: this button brings it back
      toggleSidebar();
      if (!window.matchMedia('(max-width: 760px)').matches) return;
    }
    els.app.classList.add('drawer');
    const first = els.sidebar.querySelector('.nav-item');
    if (first) first.focus();
  } });
}

function toggleSidebar() {
  els.app.classList.toggle('no-sidebar');
  api.put('/api/v1/settings', { sidebar: !els.app.classList.contains('no-sidebar') }).catch(() => {});
}

function renderNav() {
  const counts = state.badges || {};
  const tips = { calendar: 'event(s) left today', todo: 'task(s) due today or overdue', mail: 'unread message(s) and draft(s) waiting' };
  // the Daily Paper shows a dot (not a number) while an edition is unread
  const paper = h('button', { class: 'nav-item' + (state.view === 'paper' ? ' active' : ''), type: 'button', 'data-view': 'paper',
    title: 'Daily Paper (Ctrl+5)' + (counts.paper ? ' — a new edition' : ''), onclick: () => { location.hash = '#/paper'; } },
  navIcon('newspaper'), h('span', {}, 'Daily Paper'), counts.paper ? h('span', { class: 'dot unread-dot', 'aria-label': 'New edition' }) : null);
  const item = (view, label, ic, key, count) => h('button', { class: 'nav-item' + (state.view === view ? ' active' : ''),
    type: 'button', title: `${label} (${key})`, onclick: () => { location.hash = '#/' + view; } },
    navIcon(ic), h('span', {}, label), count ? h('span', { class: 'badge', title: `${count} ${tips[view] || ''}` }, count > 99 ? '99+' : count) : null);
  put(els.nav,
    item('chat', 'Chats', 'chat', 'Ctrl+1'), item('calendar', 'Calendar', 'calendar', 'Ctrl+2', counts.calendar || 0),
    item('todo', 'To-do', 'todo', 'Ctrl+3', counts.todo || 0), item('notes', 'Notes', 'notes', 'Ctrl+6'),
    item('mail', 'Email', 'mail', 'Ctrl+4', counts.mail || 0),
    paper, item('settings', 'Settings', 'settings', 'Ctrl+,'));
}

export function renderChatList() {
  if (!els.chatList) return;
  const q = state.query;
  const chats = state.chats.filter((c) => !c.archived && (!q || (c.title || '').toLowerCase().includes(q)));
  const byProject = {};
  for (const c of chats) (byProject[c.project || ''] ||= []).push(c);
  const list = clear(els.chatList);
  const pinned = chats.filter((c) => c.pinned);
  if (pinned.length) list.append(h('div', { class: 'side-section' }, 'Pinned'), ...pinned.map(chatItem));
  const projects = [{ id: '', name: 'General' }, ...state.projects.filter((p) => !p.archived)];
  for (const p of projects) {
    const items = (byProject[p.id] || []).filter((c) => !c.pinned);
    if (!items.length && (q || p.id === '')) continue;
    const collapsed = state.collapsed[p.id];
    const head = h('button', { class: 'project-head', type: 'button', 'aria-expanded': String(!collapsed),
      onclick: () => { state.collapsed[p.id] = !collapsed; renderChatList(); },
      oncontextmenu: (e) => { e.preventDefault(); projectMenu(head, p); } },
      icon(collapsed ? 'folder-closed' : 'folder-open'), h('span', { class: 'title' }, p.name),
      h('span', { class: 'spacer' }), h('span', { class: 'small-text' }, items.length || ''),
      h('span', { class: 'project-files-btn', role: 'button', tabindex: '0', title: 'Project files: instructions, playbooks, templates',
        'aria-label': `Project files of ${p.name}`,
        onclick: (e) => { e.stopPropagation(); location.hash = '#/project/' + (p.id || 'general'); },
        onkeydown: (e) => { if (e.key === 'Enter') { e.stopPropagation(); e.preventDefault(); location.hash = '#/project/' + (p.id || 'general'); } } },
      icon('playbook')));
    list.append(h('div', { class: 'project' }, head, collapsed ? null : items.slice(0, 60).map(chatItem)));
  }
}

function chatItem(c) {
  const run = state.runs[c.id];
  const st = (run && run.state) || c.state || 'idle';
  const el = h('button', { class: 'chat-item' + (state.chatId === c.id && state.view === 'chat' ? ' active' : ''),
    type: 'button', 'data-chat': c.id, title: c.title,
    onclick: () => openChat(c.id), oncontextmenu: (e) => { e.preventDefault(); chatMenu(el, c); } },
    statusMark(st, !!state.unread[c.id]), c.mode === 'brainstorm' ? icon('brainstorm') : null,
    h('span', { class: 'title' }, c.title || 'New chat'));
  return el;
}

function chatMenu(anchor, c) {
  menu(anchor, [
    { label: 'Rename', icon: 'rename', onclick: async () => {
      const t = await promptDialog('Rename chat', 'Title', c.title || '');
      if (t !== null) await api.patch(`/api/v1/chats/${c.id}`, { title: t });
    } },
    { label: c.pinned ? 'Unpin' : 'Pin', icon: 'pin', onclick: () => api.patch(`/api/v1/chats/${c.id}`, { pinned: !c.pinned }) },
    { label: 'Move to project…', icon: 'folder', onclick: () => moveDialog(c) },
    { label: 'Archive', icon: 'archive', onclick: () => api.patch(`/api/v1/chats/${c.id}`, { archived: true }) },
    '-',
    { label: 'Delete', icon: 'trash', danger: true, onclick: async () => {
      if (await confirmDialog('Delete chat', `Delete “${c.title}”? This cannot be undone.`, 'Delete', 'danger solid')) {
        await api.del(`/api/v1/chats/${c.id}`).catch((e) => toast(e.message, 'error'));
        if (state.chatId === c.id) location.hash = '#/chat';
      }
    } },
  ]);
}

async function moveDialog(c) {
  const sel = h('select', {}, [{ id: '', name: 'General' }, ...state.projects].map((p) =>
    h('option', { value: p.id, selected: p.id === (c.project || '') }, p.name)));
  const r = await dialog('Move chat', h('label', { class: 'field' }, h('span', {}, 'Project'), sel),
    [{ label: 'Cancel' }, { label: 'Move', kind: 'primary', value: () => sel.value }]);
  if (r !== null && r !== 'Cancel') await api.patch(`/api/v1/chats/${c.id}`, { project: r });
}

function projectMenu(anchor, p) {
  if (!p.id) return;
  menu(anchor, [
    { label: 'New chat here', icon: 'chat-new', onclick: () => newChat(p.id) },
    { label: 'New brainstorming here', icon: 'brainstorm', onclick: () => newChat(p.id, 'brainstorm') },
    { label: 'Project files…', icon: 'playbook', onclick: () => { location.hash = '#/project/' + p.id; } },
    { label: 'Edit project…', icon: 'edit', onclick: () => editProject(p) },
    '-',
    { label: 'Delete project', icon: 'trash', danger: true, onclick: async () => {
      if (await confirmDialog('Delete project', `Delete “${p.name}”? Its chats move to General.`, 'Delete', 'danger solid')) {
        await api.del(`/api/v1/projects/${p.id}`);
      }
    } },
  ]);
}

function pickProjectZip() {
  const input = h('input', { type: 'file', accept: '.zip', class: 'sr-only', onchange: async (e) => {
    const file = e.target.files[0];
    input.remove();
    if (!file) return;
    try {
      const r = await importProject(file);
      toast(`Imported “${r.project.name}” (${r.files} file(s))` + (r.missing.length ? ` — fill in your values: ${r.missing.join(', ')}` : ''));
      await loadAll();
      renderChatList();
      location.hash = '#/project/' + r.project.id;
    } catch (err) { toast(err.message, 'error'); }
  } });
  document.body.append(input);
  input.click();
}

async function newProject() {
  const name = await promptDialog('New project', 'Name');
  if (name) { await api.post('/api/v1/projects', { name }); }
}

async function editProject(p) {
  const name = h('input', { type: 'text', value: p.name });
  const folder = h('input', { type: 'text', value: p.folder || '', placeholder: 'A folder on the engine computer (a git repository gets one worktree per chat)' });
  const instr = h('textarea', { rows: 6 }, p.instructions || '');
  const r = await dialog('Edit project', h('div', {}, h('label', { class: 'field' }, h('span', {}, 'Name'), name),
    h('label', { class: 'field' }, h('span', {}, 'Folder'), folder),
    h('label', { class: 'field' }, h('span', {}, 'Instructions for every chat'), instr)),
  [{ label: 'Cancel' }, { label: 'Save', kind: 'primary', value: () => 'save' }]);
  if (r === 'save') await api.patch(`/api/v1/projects/${p.id}`, { name: name.value, folder: folder.value, instructions: instr.value });
}

export async function newChat(project = '', mode = '', ask = null) {
  const chat = await api.post('/api/v1/chats', { project, mode, backend: state.settings.default_backend || 'auto' });
  state.chats.unshift(chat);
  // a question from the host belongs to this new chat only (another chat's view still loading must not take it)
  if (ask) state.pendingAsk = { chat: chat.id, text: ask.text, send: ask.send };
  openChat(chat.id);
}

export function openChat(id) {
  if (location.hash !== '#/chat/' + id) location.hash = '#/chat/' + id; else route();
}

function route() {
  const parts = location.hash.replace(/^#\/?/, '').split('/');
  const view = ['chat', 'calendar', 'todo', 'notes', 'mail', 'settings', 'project', 'paper'].includes(parts[0]) ? parts[0] : 'chat';
  state.view = view;
  if (view === 'chat') state.chatId = parts[1] || state.chatId || (state.chats.find((c) => !c.archived) || {}).id || '';
  if (view === 'chat' && state.chatId) delete state.unread[state.chatId];
  state.page = view === 'settings' || view === 'project' ? (parts[1] || '') : view === 'paper' || view === 'notes' ? (parts[1] || '') : '';
  els.app.classList.remove('drawer');
  document.querySelectorAll('.popover, .menu').forEach((p) => (p.close ? p.close() : p.remove()));   // nothing stays over the new page
  renderNav();
  renderChatList();
  clear(els.view);
  views[view].mount(els.view, view === 'chat' ? state.chatId : state.page);
}

// ---------------------------------------------------------------- live events
function onStatus(s) {
  state.connected = !!s.connected;
  if (!els.conn) return;
  put(els.conn, icon(s.connected ? 'check' : 'wifi-off'),
    h('span', {}, s.connected ? (state.hello && state.device && state.device.kind !== 'local' ? 'Connected to the server' : 'Connected')
      : 'Reconnecting…'));
  if (s.resync) { reloadIfUpdated(); scheduleReload(); }
}

// 0.9.1: after an update the engine restarts; when it comes back with another version, load the new pages
async function reloadIfUpdated() {
  try {
    const hello = await api.get('/api/v1/hello');
    if (state.hello && hello.version && state.hello.version && hello.version !== state.hello.version) location.reload();
  } catch {}
}

function scheduleReload(ms = 150) {
  clearTimeout(reloadTimer);
  reloadTimer = setTimeout(async () => {
    try { await loadAll(); } catch { return; }
    renderChatList();
    renderRings();
    if (views[state.view] && views[state.view].refresh) views[state.view].refresh();
  }, ms);
}

function onEvent(e) {
  const chat = e.chat;
  if (chat && (e.type.startsWith('run.') || e.type.startsWith('chat.') || e.type.startsWith('approval.')))
    (state.runSeq ||= {})[chat] = (state.runSeq[chat] || 0) + 1;     // chat.js fetches again when these came in meanwhile
  if (chat && e.type.startsWith('run.')) {
    const run = state.runs[chat] ||= { chat, state: 'idle', partial: '', approvals: [], tool_approvals: [], cards: [] };
    if (e.type === 'run.state') {
      run.state = e.state;
      if (e.state === 'running') run.partial = '';
      updateDot(chat, e.state);
      if (bridge()) call('assistantState', e.state);
    } else if (e.type === 'run.delta') run.partial = e.reset ? (e.text || '') : (run.partial || '') + e.text;
    else if (e.type === 'run.info') run.info = plain(e.text);
    else if (e.type === 'run.model') run.model = plain(e.label);
    else if (e.type === 'run.activity') (run.activity ||= []).push(plain(e.text));
  }
  if (['chats.changed'].includes(e.type)) {
    clearTimeout(state._chatsTimer);
    state._chatsTimer = setTimeout(async () => {
      const r = await api.get('/api/v1/chats?archived=all').catch(() => null);
      if (r) { state.chats = r.chats; renderChatList(); }
      const p = await api.get('/api/v1/projects').catch(() => null);
      if (p) { state.projects = p.projects; renderChatList(); }
    }, 120);
  }
  if (e.type === 'settings.changed') api.get('/api/v1/settings').then((s) => { state.settings = s; renderBanner(); applyTheme(s.theme_name || '', !!bridge()); renderRings(); });
  if (e.type === 'backends.changed') api.get('/api/v1/backends').then((b) => { state.backends = b.backends; });
  if (['usage.changed', 'limits.changed'].includes(e.type)) renderRings();
  if (['organizer.changed', 'calendar.changed', 'todo.changed', 'mail.changed', 'outbox.changed', 'newspaper.ready'].includes(e.type)) loadBadges();
  const shown = e.data && e.data.chat && e.data.chat === state.chatId && state.view === 'chat';
  if (e.type === 'notify' && e.kind === 'meeting') {
    if (!bridge()) meetingPopup(e, () => { location.hash = '#/calendar'; });       // inside the app window the native popup shows
  } else if (e.type === 'notify' && document.visibilityState === 'visible' && e.kind !== 'run_finished' && !shown) {
    toast(e.title + (e.text ? ' — ' + e.text : ''));
  }
  if (e.type === 'notify' && bridge()) call('notify', e.title, e.text || '');
  if (e.type === 'overall' && bridge()) call('assistantState', e.state);
  for (const v of Object.values(views)) if (v && v.onEvent) v.onEvent(e);
}

function updateDot(chatId, st) {
  if (st === 'done' && !(state.view === 'chat' && state.chatId === chatId && document.hasFocus())) state.unread[chatId] = true;
  const mark = els.chatList && els.chatList.querySelector(`[data-chat="${chatId}"] .mark`);
  if (mark) mark.replaceWith(statusMark(st, !!state.unread[chatId]));
}

async function renderRings() {
  if (!els.rings || state.settings.usage_rings === false) return;
  try {
    const u = await api.get('/api/v1/usage');
    put(els.rings, usageRings(u, state.backends, state.settings.usage_icons || 'mona'));
  } catch {}
}

// Settings › Updates › Check at start (standalone, on the engine computer): once a day, a banner when newer.
async function checkUpdates() {
  if (state.settings.update_check_at_start === false || !(state.device && state.device.kind === 'local')) return;
  if (bridge()) { try { const hu = JSON.parse(await call('hostUpdate')); if (hu && hu.host) return; } catch {} }
  const today = new Date().toISOString().slice(0, 10);
  if (safeGet('agent-hub-update-check') === today) return;
  try { localStorage.setItem('agent-hub-update-check', today); } catch {}
  try {
    const r = await api.get('/api/v1/updates/check?auto=1');
    if (r.newer) els.banner.append(h('div', { class: 'banner' }, icon('download'), h('span', {}, `Mona ${r.version} is available. `),
      h('a', { href: '#/settings/updates' }, 'See what is new')));
  } catch {}
}

function renderBanner() {
  clear(els.banner);
  if (state.settings.full_access) {
    els.banner.append(h('div', { class: 'banner' }, icon('full'), h('span', {}, 'Full access is on: agents act without ' +
      'asking, except anything that sends something away (e-mail, pushes, uploads) — that always asks.'),
      h('span', { class: 'spacer' }), button('Turn off', { kind: 'small', onclick: () => api.put('/api/v1/settings', { full_access: false }) })));
  }
}

// ---------------------------------------------------------------- keyboard
function globalKeys(e) {
  if (document.querySelector('.overlay')) return;
  const mod = e.ctrlKey || e.metaKey;
  if (mod && e.key.toLowerCase() === 'n' && !e.shiftKey) { e.preventDefault(); newChat(); }
  else if (mod && e.shiftKey && e.key.toLowerCase() === 'n') { e.preventDefault(); newChat('', 'brainstorm'); }
  else if (mod && e.key.toLowerCase() === 'k') { e.preventDefault(); els.search.focus(); }
  else if (mod && ['1', '2', '3', '4', '5', '6'].includes(e.key)) { e.preventDefault(); location.hash = '#/' + ['chat', 'calendar', 'todo', 'mail', 'paper', 'notes'][+e.key - 1]; }
  else if (mod && e.key === ',') { e.preventDefault(); location.hash = '#/settings'; }
  else if (mod && e.key.toLowerCase() === 'b') { e.preventDefault(); toggleSidebar(); }
  else if (mod && e.shiftKey && e.key.toLowerCase() === 'm') { e.preventDefault(); const p = document.querySelector('.composer .model-pill'); if (p) p.click(); }
  else if (mod && e.shiftKey && e.key.toLowerCase() === 'f') { e.preventDefault(); const f = document.querySelector('.topbar .full-access'); if (f) f.click(); }
  else if (e.altKey && (e.key === 'ArrowDown' || e.key === 'ArrowUp')) {
    e.preventDefault();
    const items = [...els.chatList.querySelectorAll('.chat-item')];
    const i = items.findIndex((x) => x.dataset.chat === state.chatId);
    const next = items[Math.max(0, Math.min(items.length - 1, i + (e.key === 'ArrowDown' ? 1 : -1)))];
    if (next) openChat(next.dataset.chat);
  } else if (e.key === 'F1') { e.preventDefault(); shortcutsHelp(); }
  else if (views[state.view] && views[state.view].onKey) views[state.view].onKey(e);
}

// ---------------------------------------------------------------- offline shell, notifications
function registerServiceWorker() {
  if (!('serviceWorker' in navigator) || bridge()) return;
  navigator.serviceWorker.register('/sw.js', { scope: '/' }).catch(() => {});
  navigator.serviceWorker.addEventListener('message', (e) => {
    if (e.data && e.data.open) location.hash = e.data.open;
  });
}

boot().catch((err) => {
  console.error(err);
  offlineScreen(err instanceof ApiError ? err : new Error(String(err)));
});
