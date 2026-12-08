// Notes (0.9.2): the to-do list's free notes page, on every device. Saved by itself on the engine (your server when
// you use one), so you continue on the PC what you wrote on the phone. A change saved meanwhile on another device is
// never overwritten: you choose to keep yours, take theirs or keep both. Unsaved text survives a lost connection.
import { api } from './api.js';
import { h, button, toast, dialog, put } from './ui.js';

const DRAFT_KEY = 'agent-hub-notes-draft';

function draftGet() { try { return JSON.parse(localStorage.getItem(DRAFT_KEY) || 'null'); } catch { return null; } }
function draftSet(v) { try { v ? localStorage.setItem(DRAFT_KEY, JSON.stringify(v)) : localStorage.removeItem(DRAFT_KEY); } catch {} }

export class NotesView {
  constructor(state, hooks) {
    this.state = state;
    this.hooks = hooks;
    this.version = '';
    this.dirty = false;
    this.timer = null;
    this.saving = false;
  }

  async mount(container) {
    this.area = h('textarea', { class: 'notes-editor', 'aria-label': 'Notes', spellcheck: 'true',
      placeholder: 'Write anything: ideas, meeting notes, things to look up. Saved by itself, on every device.',
      oninput: () => this.changed() });
    this.status = h('span', { class: 'muted small-text', role: 'status' });
    this.banner = h('div');
    container.append(h('div', { class: 'chat' }, h('div', { class: 'topbar' }, this.hooks.menuButton(),
      h('div', { class: 'titles' }, h('h1', {}, 'Notes')), this.status),
    h('div', { class: 'notes-page' }, this.banner, this.area)));
    await this.load();
  }

  async load(force = false) {
    if (this.dirty && !force) return;
    let r;
    try { r = await api.get('/api/v1/todo/notes'); } catch (e) { this.status.textContent = 'Offline: ' + e.message; this.restoreDraft(); return; }
    this.version = r.version;
    if (this.dirty && !force) return;                  // typed while the notes were loading: keep it (it saves itself)
    const draft = draftGet();
    if (draft && draft.base === r.version && draft.text !== r.notes) {
      this.area.value = draft.text;                       // unsaved text from a lost connection: saved now
      this.dirty = true;
      this.save();
      return;
    }
    if (draft && draft.base !== r.version && draft.text !== r.notes) {
      this.area.value = r.notes;
      this.conflict(r.notes, r.version, draft.text);
      return;
    }
    draftSet(null);
    this.area.value = r.notes || '';
    this.dirty = false;
    this.status.textContent = r.updated ? 'Saved ' + r.updated.replace('T', ' ') : '';
  }

  restoreDraft() {
    const draft = draftGet();
    if (draft && !this.area.value) { this.area.value = draft.text; this.dirty = true; }
  }

  changed() {
    this.dirty = true;
    this.status.textContent = 'Editing…';
    draftSet({ base: this.version, text: this.area.value });
    clearTimeout(this.timer);
    this.timer = setTimeout(() => this.save(), 900);
  }

  async save(force = false) {
    if (this.saving) { clearTimeout(this.timer); this.timer = setTimeout(() => this.save(force), 400); return; }
    this.saving = true;
    const text = this.area.value;
    try {
      const r = await api.put('/api/v1/todo/notes', force ? { notes: text } : { notes: text, base: this.version });
      this.version = r.version;
      if (this.area.value === text) { this.dirty = false; draftSet(null); }
      this.status.textContent = 'Saved';
      put(this.banner);
    } catch (e) {
      if (e.status === 409) {
        let cur = {};
        try { cur = JSON.parse(e.message); } catch {}
        this.conflict(cur.notes || '', cur.version || '', text);
      } else {
        this.status.textContent = 'Not saved yet (' + e.message + '); kept on this device and saved when you are online again.';
      }
    } finally { this.saving = false; }
  }

  async conflict(theirs, version, mine) {
    this.version = version;
    const choice = await dialog('Notes changed on another device', h('div', {},
      h('p', {}, 'The notes were saved on another device while you were writing here. Which version do you keep?'),
      h('pre', { class: 'small-text', style: { maxHeight: '30vh', overflow: 'auto', whiteSpace: 'pre-wrap' } }, theirs.slice(0, 4000))),
    [{ label: 'Take theirs', value: () => 'theirs' }, { label: 'Keep both', value: () => 'both' },
      { label: 'Keep mine', kind: 'primary', value: () => 'mine' }]);
    if (!choice) { this.dirty = true; this.status.textContent = 'Not saved: your text is kept here.'; return; }
    if (choice === 'theirs') {
      this.area.value = theirs; this.dirty = false; draftSet(null); this.status.textContent = 'Saved';
      return;
    }
    this.area.value = choice === 'both' ? theirs.replace(/\s*$/, '') + '\n\n---- written on this device ----\n' + mine : mine;
    this.dirty = true;
    await this.save(true);
    toast(choice === 'both' ? 'Both versions kept' : 'Your version kept');
  }

  onEvent(e) {
    if (e.type !== 'organizer.changed' || e.kind !== 'notes' || this.state.view !== 'notes') return;
    if (!this.dirty) this.load();
    else put(this.banner, h('div', { class: 'banner' }, 'The notes changed on another device; your text is kept and you choose when it is saved.'));
  }

  refresh() { if (!this.dirty) this.load(); }

  onKey(e) {
    if ((e.ctrlKey || e.metaKey) && e.key === 's') { e.preventDefault(); clearTimeout(this.timer); this.save(); }
  }
}
