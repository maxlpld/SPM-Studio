// The model / backend picker of the message box: a clean pill (line icon + short name; full name and model in the
// tooltip) that opens a grouped list (Agents · Cloud models · Local models) with one muted description line per
// entry, the provider colour as a small marker and the current choice checked with the line "check" icon.
import { h, icon, popover } from './ui.js';
import { providerColor } from './usage.js';

const KIND_ICONS = { auto: 'compare', pi: 'ai', 'claude-code': 'code', codex: 'code', ollama: 'laptop', api: 'cloud', fake: 'ai' };
const SECTIONS = [['auto', ''], ['agents', 'Agents'], ['cloud', 'Cloud models'], ['local', 'Local models'], ['other', 'Other']];

function describe(b) {
  const section = b.section || (b.tools ? 'agents' : b.group === 'local' ? 'local' : 'cloud');
  const short = b.short || (b.kind === 'ollama' ? String(b.model || b.label).replace(':', ' ') : b.label);
  return { key: b.key, label: b.label, short, section, tip: b.description || b.note || '',
    icon: KIND_ICONS[b.kind] || (b.tools ? 'ai' : b.group === 'local' ? 'laptop' : 'cloud'),
    color: providerColor(b.group, (b.connection && b.connection.provider) || b.provider || ''), model: b.model || '' };
}

export class ModelPicker {
  constructor(onchange) {
    this.onchange = onchange;
    this.items = [];
    this.current = 'auto';
    this.el = h('button', { class: 'model-pill', type: 'button', 'aria-haspopup': 'listbox', 'aria-label': 'Model for this chat' });
    this.el.addEventListener('click', () => this.open());
    this.el.addEventListener('keydown', (e) => { if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); this.open(); } });
  }

  get value() { return this.current; }
  set value(v) { this.current = v || 'auto'; this.render(); }

  set(backends, current) {
    this.items = [{ key: 'auto', label: 'Auto', short: 'Auto', section: 'auto', icon: 'compare', color: '',
      tip: 'Chosen by task size, routing profile and free capacity', model: '' }]
      .concat(backends.map(describe));
    const order = { auto: 0, agents: 1, cloud: 2, local: 3, other: 4 };
    this.items.sort((a, b) => order[a.section] - order[b.section]);
    this.current = current || 'auto';
    if (!this.items.some((i) => i.key === this.current)) {
      this.items.push({ key: this.current, label: this.current + ' (not available)', short: this.current, section: 'other',
        icon: 'warning', color: '', tip: 'Not available on this computer now; pick another model', model: '' });
    }
    this.render();
  }

  render() {
    const it = this.items.find((i) => i.key === this.current) || this.items[0];
    if (!it) return;
    this.el.replaceChildren(icon(it.icon), h('span', { class: 'pill-text' }, it.short));
    this.el.title = `${it.label}${it.model && !it.label.includes(it.model) ? ' · ' + it.model : ''}\n${it.tip}\nModel for this chat (Ctrl+Shift+M)`;
  }

  open() {
    if (!this.items.length) return;
    const rows = [];
    for (const [sec, title] of SECTIONS) {
      const items = this.items.filter((i) => i.section === sec);
      if (!items.length) continue;
      if (title) rows.push(h('div', { class: 'picker-section', role: 'presentation' }, title));
      for (const it of items) {
        const row = h('button', { class: 'picker-row' + (it.key === this.current ? ' current' : ''), type: 'button', role: 'option',
          'aria-selected': String(it.key === this.current), 'data-key': it.key, title: it.label },
        h('span', { class: 'marker', style: it.color ? { background: it.color } : {} }), icon(it.icon),
        h('span', { class: 'picker-text' }, h('span', { class: 'picker-name' }, it.label), it.tip ? h('small', {}, it.tip) : null),
        it.key === this.current ? icon('check', 'check') : h('span', { class: 'check-space' }));
        row.addEventListener('click', () => { pop.close(); this.choose(it.key); });
        rows.push(row);
      }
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

  choose(key) {
    this.current = key;
    this.render();
    if (this.onchange) this.onchange(key);
    this.el.focus();
  }
}

// "@claude", "@codex", "@pi", "@local": hand this message to another AI (autocomplete in the message box).
export const MENTIONS = [['@claude', 'Send this message to Claude Code'], ['@codex', 'Send this message to Codex'],
  ['@pi', 'Send this message to Pi'], ['@local', 'Send this message to a local model']];

export function mentionPrefix(textarea) {
  const before = textarea.value.slice(0, textarea.selectionStart);
  const m = before.match(/(?:^|\s)(@[\w-]{0,11})$/);
  return m ? m[1] : '';
}

export function mentionMenu(textarea, onpick) {
  const prefix = mentionPrefix(textarea).toLowerCase();
  document.querySelectorAll('.mention-pop').forEach((p) => p.close ? p.close() : p.remove());
  if (!prefix) return null;
  const found = MENTIONS.filter(([m]) => m.startsWith(prefix));
  if (!found.length) return null;
  const list = h('div', { class: 'picker', role: 'listbox', 'aria-label': 'Send to another AI' },
    found.map(([m, d], i) => {
      const row = h('button', { class: 'picker-row' + (i === 0 ? ' current' : ''), type: 'button', role: 'option', 'data-mention': m },
        icon('chat'), h('span', { class: 'picker-text' }, h('span', { class: 'picker-name' }, m), h('small', {}, d)));
      row.addEventListener('mousedown', (e) => { e.preventDefault(); insert(m); });
      return row;
    }));
  const pop = popover(textarea, list, { label: 'Send to another AI', above: true, role: 'presentation' });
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
