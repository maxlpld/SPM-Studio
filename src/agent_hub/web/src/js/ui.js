// Small DOM helpers: h() builds elements, icon() returns a line icon, plus toasts, dialogs, menus and a safe
// Markdown subset for replies (text is escaped first; no HTML from the model is ever inserted).
import { ICONS } from './icons.js';

export function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === undefined || v === null || v === false) continue;
    if (k === 'class') el.className = v;
    else if (k === 'style' && typeof v === 'object') Object.assign(el.style, v);
    else if (k.startsWith('on') && typeof v === 'function') el.addEventListener(k.slice(2).toLowerCase(), v);
    else if (k === 'html') el.innerHTML = v;
    else if (v === true) el.setAttribute(k, '');
    else el.setAttribute(k, v);
  }
  for (const c of children.flat(Infinity)) {
    if (c === null || c === undefined || c === false) continue;
    el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return el;
}

export function icon(name, cls = '') {
  const span = document.createElement('span');
  span.className = 'icon ' + cls;
  span.setAttribute('aria-hidden', 'true');
  span.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" ' +
    'stroke-linecap="round" stroke-linejoin="round">' + (ICONS[name] || ICONS.circle) + '</svg>';
  return span;
}

export function button(label, opts = {}) {
  const b = h('button', { class: 'btn ' + (opts.kind || ''), type: 'button', title: opts.title || (opts.iconOnly ? label : null),
    'aria-label': opts.iconOnly ? label : null, onclick: opts.onclick, disabled: opts.disabled, 'data-key': opts.key });
  if (opts.icon) b.append(icon(opts.icon));
  if (!opts.iconOnly) b.append(h('span', {}, label));
  return b;
}

export function clear(el) { while (el.firstChild) el.removeChild(el.firstChild); return el; }

// Replace the content of ``el`` (arrays are flattened, null / false skipped).
export function put(el, ...children) {
  clear(el);
  for (const c of children.flat(Infinity)) {
    if (c === null || c === undefined || c === false) continue;
    el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return el;
}

export function toast(text, kind = '') {
  const box = document.getElementById('toasts');
  const t = h('div', { class: 'toast ' + kind, role: 'status' }, text);
  box.append(t);
  setTimeout(() => t.classList.add('out'), 3800);
  setTimeout(() => t.remove(), 4400);
}

export function dialog(title, body, actions = []) {
  return new Promise((resolve) => {
    const prev = document.activeElement;
    const close = (value) => { overlay.remove(); if (prev && prev.focus) prev.focus(); resolve(value); };
    const box = h('div', { class: 'dialog', role: 'dialog', 'aria-modal': 'true', 'aria-label': title },
      h('div', { class: 'dialog-head' }, h('h2', {}, title),
        button('Close', { icon: 'close', iconOnly: true, kind: 'ghost', onclick: () => close(null) })),
      h('div', { class: 'dialog-body' }, body),
      actions.length ? h('div', { class: 'dialog-actions' }, actions.map((a) =>
        button(a.label, { kind: a.kind || '', icon: a.icon, onclick: async () => {
          const v = a.value ? await a.value() : a.label;
          if (v !== false) close(v);
        } }))) : null);
    const overlay = h('div', { class: 'overlay', onclick: (e) => { if (e.target === overlay) close(null); } }, box);
    overlay.addEventListener('keydown', (e) => { if (e.key === 'Escape') { e.stopPropagation(); close(null); } });
    document.body.append(overlay);
    const first = box.querySelector('input, textarea, select, .dialog-actions .btn.primary') || box.querySelector('button');
    if (first) first.focus();
  });
}

export async function confirmDialog(title, text, okLabel = 'OK', kind = 'primary') {
  return (await dialog(title, h('p', {}, text), [{ label: 'Cancel' }, { label: okLabel, kind, value: () => 'ok' }])) === 'ok';
}

export async function promptDialog(title, label, value = '') {
  const input = h('input', { type: 'text', value, 'aria-label': label });
  const res = await dialog(title, h('label', { class: 'field' }, h('span', {}, label), input),
    [{ label: 'Cancel' }, { label: 'OK', kind: 'primary', value: () => input.value }]);
  return res === null || res === 'Cancel' ? null : res;
}

export function menu(anchor, items) {
  document.querySelectorAll('.menu').forEach((m) => m.remove());
  const m = h('div', { class: 'menu', role: 'menu' }, items.filter(Boolean).map((it) => it === '-' ? h('hr') :
    h('button', { class: 'menu-item' + (it.danger ? ' danger' : ''), role: 'menuitem', type: 'button',
      onclick: () => { m.remove(); it.onclick(); } }, it.icon ? icon(it.icon) : null, h('span', {}, it.label),
      it.hint ? h('kbd', {}, it.hint) : null)));
  document.body.append(m);
  const r = anchor.getBoundingClientRect();
  const w = m.offsetWidth, hgt = m.offsetHeight;
  m.style.left = Math.max(8, Math.min(r.left, innerWidth - w - 8)) + 'px';
  m.style.top = (r.bottom + hgt + 8 > innerHeight ? Math.max(8, r.top - hgt - 4) : r.bottom + 4) + 'px';
  const away = (e) => { if (!m.contains(e.target)) { m.remove(); document.removeEventListener('pointerdown', away, true); } };
  setTimeout(() => document.addEventListener('pointerdown', away, true));
  m.addEventListener('keydown', (e) => {
    const items = [...m.querySelectorAll('.menu-item')];
    const i = items.indexOf(document.activeElement);
    if (e.key === 'ArrowDown') { items[(i + 1) % items.length].focus(); e.preventDefault(); }
    if (e.key === 'ArrowUp') { items[(i - 1 + items.length) % items.length].focus(); e.preventDefault(); }
    if (e.key === 'Escape') { m.remove(); anchor.focus(); }
  });
  const first = m.querySelector('.menu-item');
  if (first) first.focus();
  return m;
}

export function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

// Safe Markdown subset: fenced code, inline code, bold, italic, headings, lists, links (http/https only).
export function markdown(text) {
  const blocks = String(text || '').split(/```/);
  let out = '';
  blocks.forEach((part, i) => {
    if (i % 2 === 1) {
      const nl = part.indexOf('\n');
      const lang = nl > 0 ? part.slice(0, nl).trim() : '';
      const code = nl > 0 ? part.slice(nl + 1) : part;
      out += `<pre class="code"><div class="code-head"><span>${escapeHtml(lang)}</span><button type="button" class="copy-code">Copy</button></div><code>${escapeHtml(code.replace(/\n$/, ''))}</code></pre>`;
      return;
    }
    const lines = escapeHtml(part).split('\n');
    let list = '';
    for (let line of lines) {
      const li = line.match(/^\s*(?:[-*]|\d+\.)\s+(.*)$/);
      if (li) { if (!list) { out += '<ul>'; list = 'ul'; } out += '<li>' + inline(li[1]) + '</li>'; continue; }
      if (list) { out += '</ul>'; list = ''; }
      const hd = line.match(/^(#{1,4})\s+(.*)$/);
      if (hd) { out += `<h${hd[1].length + 2}>${inline(hd[2])}</h${hd[1].length + 2}>`; continue; }
      out += line.trim() ? '<p>' + inline(line) + '</p>' : '';
    }
    if (list) out += '</ul>';
  });
  return out;
}
function inline(s) {
  return s.replace(/`([^`]+)`/g, '<code>$1</code>')
    .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
    .replace(/(^|[^*])\*([^*\s][^*]*)\*/g, '$1<em>$2</em>')
    .replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>');
}

export function timeAgo(ts) {
  if (!ts) return '';
  const s = (Date.now() / 1000) - ts;
  if (s < 60) return 'just now';
  if (s < 3600) return Math.floor(s / 60) + ' min ago';
  if (s < 86400) return Math.floor(s / 3600) + ' h ago';
  return new Date(ts * 1000).toLocaleDateString();
}

export function field(label, input, hint = '') {
  return h('label', { class: 'field' }, h('span', {}, label), input, hint ? h('small', {}, hint) : null);
}

export function toggle(label, checked, onchange, hint = '') {
  const input = h('input', { type: 'checkbox', role: 'switch', checked, onchange: (e) => onchange(e.target.checked) });
  return h('label', { class: 'toggle' }, input, h('span', { class: 'switch' }), h('span', { class: 'toggle-text' },
    h('span', {}, label), hint ? h('small', {}, hint) : null));
}

export function select(options, value, onchange, label = '') {
  const s = h('select', { onchange: (e) => onchange(e.target.value), 'aria-label': label || null },
    options.map(([v, t]) => h('option', { value: v, selected: v === value }, t)));
  return s;
}
