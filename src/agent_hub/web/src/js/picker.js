// The model / backend picker of the message box: a clean pill (the provider's icon + short name; full name and model
// in the tooltip) that opens a grouped list (Agents · Cloud models · Local models) with one muted description line
// per entry, the provider's Mona icon (fish: Claude, bowl: ChatGPT, yarn: other clouds) and the current choice
// checked. 0.12: the routing profile used on Auto (Eco · Balanced · Performance · Local only · Manual) is chosen at
// the top of the same list, and a link opens the routing settings.
import { h, icon, popover } from './ui.js';
import { providerIcon } from './usage.js';

const KIND_ICONS = { auto: 'compare', pi: 'ai', 'claude-code': 'code', codex: 'code', ollama: 'laptop', api: 'cloud', fake: 'ai' };
const SECTIONS = [['auto', ''], ['agents', 'Agents'], ['cloud', 'Cloud models'], ['local', 'Local models'], ['other', 'Other']];
export const PROFILES = [['eco', 'Eco', 'Local and low-cost models first'], ['balanced', 'Balanced', 'By the size of the request'],
  ['performance', 'Performance', 'The strongest models first'], ['local', 'Local only', 'Never the cloud'],
  ['manual', 'Manual', 'Only the model you pick']];

function groupOf(b) {
  if (b.kind === 'claude-code') return 'anthropic';
  if (b.kind === 'codex') return 'openai';
  return b.group || '';
}

function describe(b) {
  const section = b.section || (b.tools ? 'agents' : b.group === 'local' ? 'local' : 'cloud');
  const short = b.short || (b.kind === 'ollama' ? String(b.model || b.label).replace(':', ' ') : b.label);
  const local = b.group === 'local' || b.kind === 'ollama';
  return { key: b.key, label: b.label, short, section, tip: b.description || b.note || '',
    icon: KIND_ICONS[b.kind] || (b.tools ? 'ai' : local ? 'laptop' : 'cloud'), local,
    group: groupOf(b), provider: (b.connection && b.connection.provider) || b.provider || '', model: b.model || '' };
}

// the provider's Mona icon (line icon for Auto and local models)
function markOf(it) {
  if (it.key === 'auto' || it.local || !it.group) return icon(it.icon);
  return providerIcon(it.group, it.provider, false);
}

export class ModelPicker {
  // options: { profile() → current routing profile, setProfile(key), openSettings(), autoEngine() → 'mona' | 'pi' }
  constructor(onchange, options = {}) {
    this.onchange = onchange;
    this.options = options;
    this.items = [];
    this.current = 'auto';
    this.el = h('button', { class: 'model-pill', type: 'button', 'aria-haspopup': 'listbox', 'aria-label': 'Model for this chat' });
    this.el.addEventListener('click', () => this.open());
    this.el.addEventListener('keydown', (e) => { if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); this.open(); } });
  }

  get value() { return this.current; }
  set value(v) { this.current = v || 'auto'; this.render(); }

  set(backends, current) {
    const pi = this.options.autoEngine && this.options.autoEngine() === 'pi';
    this.items = [{ key: 'auto', label: 'Auto', short: 'Auto', section: 'auto', icon: 'compare',
      tip: pi ? "Pi's router picks the model (Settings › Routing)" : 'Mona picks the agent and its strength for each message', model: '' }]
      .concat(backends.map(describe));
    const order = { auto: 0, agents: 1, cloud: 2, local: 3, other: 4 };
    this.items.sort((a, b) => order[a.section] - order[b.section]);
    this.current = current || 'auto';
    if (!this.items.some((i) => i.key === this.current)) {
      this.items.push({ key: this.current, label: this.current + ' (not available)', short: this.current, section: 'other',
        icon: 'warning', tip: 'Not available on this computer now; pick another model', model: '' });
    }
    this.render();
  }

  render() {
    const it = this.items.find((i) => i.key === this.current) || this.items[0];
    if (!it) return;
    this.el.replaceChildren(markOf(it), h('span', { class: 'pill-text' }, it.short));
    this.el.title = `${it.label}${it.model && !it.label.includes(it.model) ? ' · ' + it.model : ''}\n${it.tip}\nModel for this chat (Ctrl+Shift+M)`;
  }

  open() {
    if (!this.items.length) return;
    const rows = [];
    if (this.options.profile) rows.push(this.profileRow());
    for (const [sec, title] of SECTIONS) {
      const items = this.items.filter((i) => i.section === sec);
      if (!items.length) continue;
      if (title) rows.push(h('div', { class: 'picker-section', role: 'presentation' }, title));
      for (const it of items) {
        const row = h('button', { class: 'picker-row' + (it.key === this.current ? ' current' : ''), type: 'button', role: 'option',
          'aria-selected': String(it.key === this.current), 'data-key': it.key, title: it.label },
        h('span', { class: 'picker-mark' }, markOf(it)),
        h('span', { class: 'picker-text' }, h('span', { class: 'picker-name' }, it.label), it.tip ? h('small', {}, it.tip) : null),
        it.key === this.current ? icon('check', 'check') : h('span', { class: 'check-space' }));
        row.addEventListener('click', () => { pop.close(); this.choose(it.key); });
        rows.push(row);
      }
    }
    if (this.options.openSettings) {
      const more = h('button', { class: 'picker-link', type: 'button' }, icon('settings'), h('span', {}, 'Routing settings'));
      more.addEventListener('click', () => { pop.close(); this.options.openSettings(); });
      rows.push(more);
    }
    const list = h('div', { class: 'picker', role: 'listbox', 'aria-label': 'Models' }, rows);
    const pop = popover(this.el, list, { label: 'Model for this chat', above: true, role: 'presentation' });
    pop.classList.add('picker-pop');
    list.addEventListener('keydown', (e) => {
      const all = [...list.querySelectorAll('.picker-row')];
      const i = all.indexOf(document.activeElement);
      if (e.key === 'ArrowDown') { all[(i + 1) % all.length].focus(); e.preventDefault(); }
      if (e.key === 'ArrowUp') { all[(i - 1 + all.length) % all.length].focus(); e.preventDefault(); }
    });
    const first = list.querySelector('.picker-row.current') || list.querySelector('.picker-row');
    if (first) first.focus();
    pop.place();
  }

  // 0.12: Eco · Balanced · Performance · Local only · Manual, used when the chat is on Auto
  profileRow() {
    const current = this.options.profile() || 'balanced';
    const chips = PROFILES.map(([key, label, tip]) => {
      const b = h('button', { class: 'profile-chip' + (key === current ? ' on' : ''), type: 'button', 'data-profile': key,
        'aria-pressed': String(key === current), title: tip }, label);
      b.addEventListener('click', async (e) => {
        e.stopPropagation();
        await this.options.setProfile(key);
        b.parentElement.querySelectorAll('.profile-chip').forEach((c) => {
          c.classList.toggle('on', c.dataset.profile === key);
          c.setAttribute('aria-pressed', String(c.dataset.profile === key));
        });
      });
      return b;
    });
    return h('div', { class: 'picker-profile', role: 'group', 'aria-label': 'Routing profile on Auto' },
      h('div', { class: 'picker-section' }, 'On Auto'), h('div', { class: 'profile-chips' }, chips));
  }

  choose(key) {
    this.current = key;
    this.render();
    if (this.onchange) this.onchange(key);
    this.el.focus();
  }
}

// "@claude", "@codex", "@pi", "@local": hand this message to another AI (autocomplete in the message box).
// 0.12: "/" commands too (the list comes from the engine: GET /api/v1/commands).
export const MENTIONS = [['@claude', 'Send this message to Claude Code'], ['@codex', 'Send this message to Codex'],
  ['@pi', 'Send this message to Pi'], ['@local', 'Send this message to a local model']];

let COMMANDS = [];
export function setCommands(list) { COMMANDS = (list || []).map((c) => [c.name, c.description, c.args || '', c.group || '']); }
export function commandList() { return COMMANDS; }

export function mentionPrefix(textarea) {
  const before = textarea.value.slice(0, textarea.selectionStart);
  const c = before.match(/^\s*(\/[\w-]{0,15})$/);               // a command: only at the start of the message
  if (c) return c[1];
  const m = before.match(/(?:^|\s)(@[\w-]{0,11})$/);
  return m ? m[1] : '';
}

export function mentionMenu(textarea, onpick) {
  const prefix = mentionPrefix(textarea).toLowerCase();
  document.querySelectorAll('.mention-pop').forEach((p) => p.close ? p.close() : p.remove());
  if (!prefix) return null;
  const isCommand = prefix.startsWith('/');
  const found = isCommand ? COMMANDS.filter(([m]) => m.startsWith(prefix)).slice(0, 12)
    : MENTIONS.filter(([m]) => m.startsWith(prefix));
  if (!found.length) return null;
  const label = isCommand ? 'Commands' : 'Send to another AI';
  const list = h('div', { class: 'picker' + (isCommand ? ' command-list' : ''), role: 'listbox', 'aria-label': label },
    found.map(([m, d, args], i) => {
      const row = h('button', { class: 'picker-row' + (i === 0 ? ' current' : ''), type: 'button', role: 'option', 'data-mention': m },
        icon(isCommand ? 'prompt' : 'chat'), h('span', { class: 'picker-text' },
          h('span', { class: 'picker-name' }, m, args ? h('span', { class: 'cmd-args' }, ' ' + args) : null), h('small', {}, d)));
      row.addEventListener('mousedown', (e) => { e.preventDefault(); insert(m); });
      return row;
    }));
  const pop = popover(textarea, list, { label, above: true, role: 'presentation' });
  pop.classList.add('mention-pop');
  textarea.focus();
  function insert(m) {
    const start = textarea.selectionStart - prefix.length;
    textarea.value = textarea.value.slice(0, start) + m + ' ' + textarea.value.slice(textarea.selectionStart);
    textarea.selectionStart = textarea.selectionEnd = start + m.length + 1;
    pop.close();
    textarea.focus();
    if (onpick) onpick(m);
  }
  pop.pick = () => { const cur = list.querySelector('.picker-row.current'); if (cur) insert(cur.dataset.mention); };
  pop.move = (step) => {
    const rows = [...list.querySelectorAll('.picker-row')];
    const i = rows.findIndex((r) => r.classList.contains('current'));
    rows.forEach((r) => r.classList.remove('current'));
    rows[(i + step + rows.length) % rows.length].classList.add('current');
  };
  return pop;
}
