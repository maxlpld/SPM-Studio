// Notes (0.11): as many notes as you like — a title, Markdown text, a project, tags and a pin — with a list you
// can search and filter, several notes open at once as tabs, and on the phone the list, then the note. Every note
// saves by itself on the engine (your server when you use one), so you continue on the PC what you wrote on the
// phone; a change saved meanwhile on another device is never overwritten (keep yours, take theirs or keep both).
// Text typed while the connection is lost stays on the device and is saved when you are online again.
import { api } from './api.js';
import { h, icon, button, toast, dialog, confirmDialog, put, markdown, timeAgo, menu } from './ui.js';

const DRAFTS = 'mona-note-drafts';
const OPEN = 'mona-notes-open';

function load(key, fallback) { try { return JSON.parse(localStorage.getItem(key) || 'null') ?? fallback; } catch { return fallback; } }
function store(key, value) { try { value == null ? localStorage.removeItem(key) : localStorage.setItem(key, JSON.stringify(value)); } catch {} }
function phone() { return window.matchMedia && window.matchMedia('(max-width: 760px)').matches; }

export class NotesView {
  constructor(state, hooks) {
    this.state = state;
    this.hooks = hooks;
    this.notes = [];
    this.tags = [];
    this.filter = { q: '', project: '__all', tag: '' };
    this.open = load(OPEN, []);                       // ids of the notes open as tabs (this device)
    this.current = null;                              // the note in the editor: {id, title, body, …, version}
    this.dirty = false;
    this.timer = null;
    this.saving = false;
    this.preview = false;
  }

  // ------------------------------------------------------------------ layout
  async mount(container, arg) {
    this.search = h('input', { type: 'search', class: 'notes-search', placeholder: 'Search notes', 'aria-label': 'Search notes',
      oninput: () => { this.filter.q = this.search.value; this.refreshList(); } });
    this.projectSel = h('select', { 'aria-label': 'Project', onchange: () => { this.filter.project = this.projectSel.value; this.refreshList(); } });
    this.listEl = h('div', { class: 'notes-list', role: 'list' });
    this.tagsEl = h('div', { class: 'notes-tags' });
    this.tabsEl = h('div', { class: 'notes-tabs', role: 'tablist' });
    this.editorEl = h('div', { class: 'notes-editor-pane' });
    this.status = h('span', { class: 'muted small-text', role: 'status' });
    this.root = h('div', { class: 'notes-shell' },
      h('aside', { class: 'notes-side' },
        h('div', { class: 'notes-side-head' }, this.search,
          button('New', { kind: 'primary small', icon: 'plus', onclick: () => this.create() })),
        h('div', { class: 'notes-filters' }, this.projectSel), this.tagsEl, this.listEl),
      h('section', { class: 'notes-main' }, this.tabsEl, this.editorEl));
    container.append(h('div', { class: 'chat' }, h('div', { class: 'topbar' }, this.hooks.menuButton(),
      h('div', { class: 'titles' }, h('h1', {}, 'Notes')), this.status), this.root));
    this.fillProjects();
    await this.refreshList();
    const want = arg || (this.open.length ? this.open[this.open.length - 1] : '');
    if (arg || (want && !phone())) await this.show(want);      // a note asked for opens on the phone too
    else this.renderEditor();
  }

  fillProjects() {
    const projects = this.state.projects || [];
    put(this.projectSel, h('option', { value: '__all' }, 'All projects'), h('option', { value: '' }, 'No project'),
      projects.map((p) => h('option', { value: p.id }, p.name)));
    this.projectSel.value = this.filter.project;
  }

  projectName(id) { return ((this.state.projects || []).find((p) => p.id === id) || {}).name || ''; }

  async refreshList() {
    const params = new URLSearchParams();
    if (this.filter.q) params.set('q', this.filter.q);
    if (this.filter.project !== '__all') params.set('project', this.filter.project);
    if (this.filter.tag) params.set('tag', this.filter.tag);
    let r;
    try { r = await api.get('/api/v1/notes?' + params.toString()); } catch (e) { this.status.textContent = 'Offline: ' + e.message; return; }
    this.notes = r.notes || [];
    this.tags = r.tags || [];
    put(this.tagsEl, this.tags.map((t) => h('button', { class: 'chip' + (this.filter.tag === t ? ' active' : ''), type: 'button',
      onclick: () => { this.filter.tag = this.filter.tag === t ? '' : t; this.refreshList(); } }, '#' + t)));
    put(this.listEl, this.notes.length ? this.notes.map((n) => this.listItem(n))
      : h('div', { class: 'notes-empty' }, h('p', { class: 'muted' }, this.filter.q || this.filter.tag ? 'No note matches.' : 'No notes yet.'),
        button('Write a note', { icon: 'plus', onclick: () => this.create() })));
  }

  listItem(n) {
    const proj = this.projectName(n.project);
    return h('button', { class: 'note-item' + (this.current && this.current.id === n.id ? ' active' : ''), type: 'button',
      role: 'listitem', 'data-note': n.id, onclick: () => this.show(n.id) },
    h('div', { class: 'note-item-head' }, n.pinned ? icon('pin', 'pin') : null, h('strong', {}, n.title || 'Untitled'),
      h('small', { class: 'muted' }, timeAgo(Date.parse(n.updated) / 1000))),
    n.preview ? h('div', { class: 'note-preview' }, n.preview) : null,
    proj || (n.tags || []).length ? h('div', { class: 'note-meta' }, proj ? h('span', { class: 'chip small' }, proj) : null,
      (n.tags || []).slice(0, 4).map((t) => h('span', { class: 'muted' }, '#' + t))) : null);
  }

  renderTabs() {
    put(this.tabsEl, this.open.map((id) => {
      const n = this.notes.find((x) => x.id === id) || (this.current && this.current.id === id ? this.current : null);
      const active = this.current && this.current.id === id;
      return h('div', { class: 'note-tab' + (active ? ' active' : ''), role: 'tab', 'aria-selected': String(!!active) },
        h('button', { type: 'button', class: 'note-tab-title', onclick: () => this.show(id) }, (n && n.title) || 'Note'),
        h('button', { type: 'button', class: 'note-tab-close', 'aria-label': 'Close', onclick: () => this.closeTab(id) }, icon('close')));
    }));
  }

  renderEditor() {
    this.root.classList.toggle('editing', !!this.current);
    this.renderTabs();
    if (!this.current) {
      put(this.editorEl, h('div', { class: 'notes-blank' },
        h('img', { class: 'mona-mascot', src: 'img/mona-mascot.svg', alt: '', width: 64, height: 64 }),
        h('p', { class: 'muted' }, 'Choose a note, or start a new one.'),
        button('New note', { kind: 'primary', icon: 'plus', onclick: () => this.create() })));
      return;
    }
    const n = this.current;
    this.titleIn = h('input', { class: 'note-title', value: n.title || '', placeholder: 'Title', 'aria-label': 'Title',
      oninput: () => this.changed() });
    this.body = h('textarea', { class: 'note-body', placeholder: 'Write… (Markdown: # heading, - list, **bold**)', 'aria-label': 'Note',
      spellcheck: 'true', oninput: () => this.changed() });
    this.body.value = n.body || '';
    this.previewEl = h('div', { class: 'note-rendered body' });
    const proj = h('select', { 'aria-label': 'Project', onchange: () => { this.current.project = proj.value; this.changed(true); } },
      h('option', { value: '' }, 'No project'), (this.state.projects || []).map((p) => h('option', { value: p.id }, p.name)));
    proj.value = n.project || '';
    this.tagsIn = h('input', { class: 'note-tags-in', value: (n.tags || []).map((t) => '#' + t).join(' '), placeholder: '#tags',
      'aria-label': 'Tags', onchange: () => this.changed(true) });
    const pin = button(n.pinned ? 'Pinned' : 'Pin', { kind: 'small' + (n.pinned ? ' active' : ''), icon: 'pin',
      onclick: () => { this.current.pinned = !this.current.pinned; this.changed(true); this.renderEditor(); } });
    const view = button(this.preview ? 'Edit' : 'Preview', { kind: 'small', icon: this.preview ? 'edit' : 'eye',
      onclick: () => { if (!this.preview) this.current.body = this.body.value; this.preview = !this.preview; this.renderEditor(); } });
    const more = button('More', { kind: 'ghost small', icon: 'more', iconOnly: true, onclick: () => this.moreMenu(more) });
    const back = phone() ? button('Notes', { kind: 'ghost small', icon: 'chevron-left', onclick: async () => { await this.flush(); this.current = null; this.renderEditor(); this.refreshList(); } }) : null;
    this.saveState = h('span', {}, '');
    put(this.editorEl, h('div', { class: 'note-editor' },
      h('div', { class: 'note-toolbar' }, back, proj, this.tagsIn, h('span', { class: 'grow' }), pin, view, more),
      this.titleIn, this.preview ? this.previewEl : this.body,
      h('div', { class: 'note-foot muted small-text' }, `Created ${new Date(n.created).toLocaleDateString()}`, this.saveState)));
    if (this.preview) this.previewEl.innerHTML = markdown(n.body || '') || '<p class="muted">Empty</p>';
  }

  moreMenu(anchor) {
    menu(anchor, [
      { label: this.current.archived ? 'Restore from the archive' : 'Archive', icon: 'archive', onclick: () => { this.current.archived = !this.current.archived; this.changed(true); setTimeout(() => this.closeTab(this.current.id), 100); } },
      { label: 'Ask Mona about this note', icon: 'ai', onclick: () => { const text = `About my note "${this.titleIn.value}":\n\n${this.body.value.slice(0, 4000)}`; location.hash = '#/chat'; if (this.hooks.newChat) this.hooks.newChat(text); } },
      { label: 'Delete', icon: 'trash', danger: true, onclick: () => this.remove() },
    ]);
  }

  // ------------------------------------------------------------------ actions
  async create() {
    await this.flush();
    const project = this.filter.project !== '__all' ? this.filter.project : '';
    let n;
    try { n = await api.post('/api/v1/notes', { title: '', body: '', project, tags: this.filter.tag ? [this.filter.tag] : [] }); }
    catch (e) { toast(e.message, 'error'); return; }
    await this.refreshList();
    await this.show(n.id, n);
    if (this.titleIn) { this.titleIn.value = ''; this.titleIn.focus(); }
  }

  async show(id, given = null) {
    await this.flush();
    let n = given;
    if (!n) { try { n = await api.get('/api/v1/notes/' + id); } catch { toast('This note is gone.'); this.closeTab(id); return; } }
    this.current = n;
    this.dirty = false;
    if (!this.open.includes(id)) this.open = this.open.concat(id).slice(-8);
    store(OPEN, this.open);
    const draft = load(DRAFTS, {})[id];
    if (draft && draft.base === n.version && (draft.body !== n.body || draft.title !== n.title)) {
      Object.assign(this.current, { body: draft.body, title: draft.title });
      this.dirty = true;
    }
    this.renderEditor();
    for (const el of this.listEl.querySelectorAll('.note-item')) el.classList.toggle('active', el.dataset.note === id);
    if (this.dirty) this.save();
  }

  closeTab(id) {
    this.open = this.open.filter((x) => x !== id);
    store(OPEN, this.open);
    if (this.current && this.current.id === id) {
      this.current = null;
      const next = this.open[this.open.length - 1];
      if (next && !phone()) { this.show(next); return; }
    }
    this.renderEditor();
  }

  async remove() {
    const n = this.current;
    if (!(await confirmDialog('Delete note', `Delete “${n.title || 'Untitled'}”? It cannot be undone.`, 'Delete', 'danger solid'))) return;
    await api.del('/api/v1/notes/' + n.id);
    this.dirty = false;
    this.closeTab(n.id);
    this.refreshList();
  }

  fields() {
    const tags = (this.tagsIn ? this.tagsIn.value : '').split(/[\s,]+/).map((t) => t.replace(/^#/, '')).filter(Boolean);
    const body = this.preview || !this.body ? this.current.body : this.body.value;
    return { title: this.titleIn ? this.titleIn.value : this.current.title, body,
      project: this.current.project || '', tags, pinned: !!this.current.pinned, archived: !!this.current.archived };
  }

  changed(now = false) {
    if (!this.current) return;
    this.dirty = true;
    if (this.saveState) this.saveState.textContent = ' · editing';
    const drafts = load(DRAFTS, {});
    const f = this.fields();
    drafts[this.current.id] = { base: this.current.version, body: f.body, title: f.title };
    store(DRAFTS, drafts);
    clearTimeout(this.timer);
    this.timer = setTimeout(() => this.save(), now ? 50 : 800);
  }

  async flush() { if (this.dirty) { clearTimeout(this.timer); await this.save(); } }

  async save(force = false) {
    if (!this.current) return;
    if (this.saving) { clearTimeout(this.timer); this.timer = setTimeout(() => this.save(force), 300); return; }
    this.saving = true;
    const id = this.current.id;
    const f = this.fields();
    try {
      const n = await api.put('/api/v1/notes/' + id, force ? f : { ...f, base: this.current.version });
      if (this.current && this.current.id === id) {
        Object.assign(this.current, { version: n.version, updated: n.updated, body: f.body, title: n.title });
        if (JSON.stringify(this.fields()) === JSON.stringify(f)) this.dirty = false;
      }
      const drafts = load(DRAFTS, {});
      delete drafts[id];
      store(DRAFTS, drafts);
      if (this.saveState) this.saveState.textContent = ' · saved';
      const item = this.notes.find((x) => x.id === id);
      if (item) {
        Object.assign(item, { title: n.title, pinned: n.pinned, project: n.project, tags: n.tags, updated: n.updated,
          preview: (f.body || '').replace(/\s+/g, ' ').slice(0, 160) });
        const el = this.listEl.querySelector(`[data-note="${id}"]`);
        if (el) el.replaceWith(this.listItem(item));
      }
      this.renderTabs();
    } catch (e) {
      if (e.status === 409) {
        let theirs = {};
        try { theirs = JSON.parse(e.message); } catch {}
        await this.conflict(theirs, f);
      } else if (this.saveState) {
        this.saveState.textContent = ' · not saved yet (' + e.message + '); kept on this device and saved when you are online again';
      }
    } finally { this.saving = false; }
  }

  async conflict(theirs, mine) {
    const choice = await dialog('Note changed on another device', h('div', {},
      h('p', {}, 'This note was saved on another device while you were writing here. Which version do you keep?'),
      h('pre', { class: 'small-text', style: { maxHeight: '30vh', overflow: 'auto', whiteSpace: 'pre-wrap' } }, String(theirs.body || '').slice(0, 4000))),
    [{ label: 'Take theirs', value: () => 'theirs' }, { label: 'Keep both', value: () => 'both' },
      { label: 'Keep mine', kind: 'primary', value: () => 'mine' }]);
    if (!choice) { this.dirty = true; return; }
    const drafts = load(DRAFTS, {});
    if (choice === 'theirs') {
      delete drafts[theirs.id]; store(DRAFTS, drafts);
      this.current = theirs; this.dirty = false;
      this.renderEditor();
      return;
    }
    this.current.version = theirs.version;
    if (choice === 'both') {
      this.current.body = String(theirs.body || '').replace(/\s*$/, '') + '\n\n---- written on this device ----\n' + mine.body;
      if (this.body) this.body.value = this.current.body;
    }
    this.dirty = true;
    await this.save(true);
    toast(choice === 'both' ? 'Both versions kept' : 'Your version kept');
  }

  // ------------------------------------------------------------------ engine events, keys
  onEvent(e) {
    if (e.type !== 'organizer.changed' || e.kind !== 'notes' || this.state.view !== 'notes') return;
    this.refreshList();
    if (this.current && e.note === this.current.id && !this.dirty && !this.saving) {
      api.get('/api/v1/notes/' + e.note).then((n) => {
        if (this.dirty || !this.current || this.current.id !== n.id || n.version === this.current.version) return;
        this.current = n;
        this.renderEditor();
      }).catch(() => {});
    }
  }

  refresh() { this.fillProjects(); this.refreshList(); }

  onKey(e) {
    const mod = e.ctrlKey || e.metaKey;
    if (mod && e.key === 's') { e.preventDefault(); this.flush(); }
    else if (mod && e.altKey && e.key.toLowerCase() === 'n') { e.preventDefault(); this.create(); }
    else if (mod && e.key.toLowerCase() === 'e' && this.current) { e.preventDefault(); this.preview = !this.preview; this.renderEditor(); }
  }
}

// 0.11: the note of a task or an event — opened when it exists, created (with the title and project) otherwise
export async function openLinkedNote(kind, id, title, project = '') {
  let found = [];
  try { found = (await api.get(`/api/v1/notes?${kind}=${encodeURIComponent(id)}`)).notes || []; } catch {}
  const note = found[0] || await api.post('/api/v1/notes', { title, body: '', project, [kind]: id });
  location.hash = '#/notes/' + note.id;
}
