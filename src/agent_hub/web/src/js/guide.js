// The server guide (Settings › Mode & server): the same text as docs/SERVER_MODE.md, which is generated from
// guide/server-guide.json by tools/build_docs.py. Diagrams are inline SVG so they follow the theme.
import { h, clear, icon } from './ui.js';

let cached = null;

async function load() {
  if (!cached) cached = await (await fetch('guide/server-guide.json', { cache: 'no-cache' })).json();
  return cached;
}

export async function diagram(name) {
  const box = h('div', { class: 'diagram', role: 'img', 'aria-label': name === 'modes' ? 'The three modes side by side' : 'How the server setup fits together' });
  try {
    const text = await (await fetch(`img/${name === 'modes' ? 'modes' : 'server-overview'}.svg`, { cache: 'no-cache' })).text();
    box.innerHTML = text.replace(/<\?xml[^>]*>/, '');
  } catch {}
  return box;
}

function paragraph(text) {
  // `code` spans only; the guide is our own text
  const p = h('p');
  String(text).split(/(`[^`]+`)/).forEach((part) => p.append(part.startsWith('`') ? h('code', {}, part.slice(1, -1)) : part));
  return p;
}

export async function guideView() {
  const g = await load();
  const root = h('div', { class: 'guide' });
  root.append(await diagram('overview'), h('div', {}, g.summary.map(paragraph)));
  const tabs = h('div', { class: 'tabs', role: 'tablist' });
  const body = h('div', { role: 'tabpanel' });
  const show = (key) => {
    tabs.querySelectorAll('.tab').forEach((t) => t.classList.toggle('active', t.dataset.key === key));
    clear(body);
    for (const step of g.tabs[key].steps) {
      body.append(h('h4', {}, step.title));
      for (const item of step.body) {
        if (item.code) body.append(h('pre', {}, item.code));
        else body.append(paragraph(item.text));
      }
    }
  };
  for (const [key, tab] of Object.entries(g.tabs)) {
    tabs.append(h('button', { class: 'tab', type: 'button', role: 'tab', 'data-key': key, onclick: () => show(key) }, tab.title));
  }
  root.append(h('h4', {}, g.files_title), h('div', {}, g.files.map(paragraph)), tabs, body);
  show(Object.keys(g.tabs)[0]);
  return root;
}

export { icon };
