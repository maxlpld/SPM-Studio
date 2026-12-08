// The Daily Paper: the editions the engine prepared (newest first) and one edition at a time — masthead, front page,
// the articles (TL;DR, the question, what they did, main results with their place in the paper, key figure with the
// original caption, why it matters to you — marked as the assistant's commentary —, limits, glossary, read next),
// the sources and the tokens used. Per article: Open PDF, Discuss in chat, Get full text (abstract only), two
// ratings, quick tags, a comment and a star. Everything is rendered from the engine's JSON (text only; nothing is
// inserted as HTML).
import { api } from './api.js';
import { h, icon, button, clear, toast, put, confirmDialog } from './ui.js';
import { bridge, call } from './bridge.js';

const TAGS = ['Too long', 'Too technical', 'Unclear figure explanation', 'Great pick', 'Not my field'];
const STAGES = { collect: 'Collecting new papers', rank: 'Ranking', shortlist: 'Shortlisting', slots: 'Choosing',
  fulltext: 'Getting full texts', write: 'Writing', verify: 'Checking every number', publish: 'Publishing' };
const SECTIONS = [['tldr', 'TL;DR'], ['question', 'The question'], ['approach', 'What they did']];

export class NewspaperView {
  constructor(state, hooks) { this.state = state; this.hooks = hooks; this.editions = []; this.current = ''; this.progress = null; }

  async mount(container, page) {
    this.listEl = h('nav', { class: 'paper-list', 'aria-label': 'Editions' });
    this.mainEl = h('div', { class: 'paper-main', tabindex: '-1' });
    this.progressEl = h('div', { class: 'paper-progress', role: 'status', hidden: true });
    this.titleEl = h('h1', {}, 'Daily Paper');
    this.runBtn = button('Prepare an edition now', { icon: 'refresh', kind: 'small', onclick: () => this.run() });
    this.printBtn = button('Print this edition', { icon: 'newspaper', kind: 'small', onclick: () => this.print() });
    container.append(h('div', { class: 'chat paper-view' }, h('div', { class: 'topbar' }, this.hooks.menuButton(),
      h('div', { class: 'titles' }, this.titleEl), h('div', { class: 'row paper-actions' }, this.runBtn, this.printBtn)),
    this.progressEl, h('div', { class: 'paper', style: { flex: 1, minHeight: 0 } }, this.listEl, this.mainEl)));
    this.current = page || '';
    await this.refresh();
  }

  async refresh() {
    if (!this.listEl) return;
    let st = {};
    try {
      const r = await api.get('/api/v1/newspaper/editions');
      this.editions = r.editions || [];
      st = await api.get('/api/v1/newspaper/status');
    } catch (e) { put(this.mainEl, h('p', { class: 'muted' }, e.message)); return; }
    this.renderList();
    this.showProgress(st.running ? st.progress : null);
    if (!this.current && this.editions.length) this.current = this.editions[0].id;
    if (this.current) await this.open(this.current); else this.empty(st);
  }

  onEvent(e) {
    if (!this.listEl || this.state.view !== 'paper') return;
    if (e.type === 'newspaper.progress') this.showProgress(e);
    else if (e.type === 'newspaper.ready' || e.type === 'newspaper.failed') {
      this.showProgress(null);
      if (e.type === 'newspaper.failed') toast('The edition could not be prepared: ' + (e.error || ''), 'error');
      if (!this.current || this.current === e.edition || e.type === 'newspaper.ready') this.current = e.edition;
      this.refresh();
    }
  }

  showProgress(p) {
    if (!this.progressEl) return;
    this.progressEl.hidden = !p;
    this.runBtn.disabled = !!p;
    if (!p) return;
    const pct = Math.round(100 * ((p.index || 0) + (p.total ? (p.done || 0) / p.total : 0)) / (p.stages || 8));
    put(this.progressEl, h('span', {}, (STAGES[p.stage] || 'Preparing') + (p.total ? ` (${p.done || 0} of ${p.total})` : '') + '…'),
      h('progress', { max: '100', value: String(pct), 'aria-label': 'Preparing the edition' }));
  }

  renderList() {
    put(this.listEl, h('div', { class: 'side-section' }, 'Editions'),
      this.editions.length ? this.editions.map((e) => h('button', { class: 'nav-item' + (e.id === this.current ? ' active' : ''), type: 'button',
        'data-edition': e.id, onclick: () => { location.hash = '#/paper/' + e.id; } },
      icon(e.status === 'failed' ? 'warning' : 'newspaper'),
      h('span', { class: 'grow' }, formatDate(e.date) + (e.id.length > 10 ? ' (' + e.id.slice(11) + ')' : ''),
        h('small', {}, e.status === 'ready' ? `${e.titles.length} paper(s)` : e.status === 'failed' ? 'Failed' : 'Preparing…')),
      !e.read && e.status === 'ready' ? h('span', { class: 'dot unread-dot', title: 'Not read yet' }) : null))
        : h('p', { class: 'muted small-text pad' }, 'No edition yet.'));
  }

  empty(st) {
    put(this.mainEl, h('div', { class: 'paper-empty' }, icon('newspaper', 'big'), h('h2', {}, 'No edition yet'),
      h('p', { class: 'muted' }, st.enabled ? `The next edition is prepared ${st.next ? 'on ' + st.next.replace('T', ' at ') : 'soon'}.`
        : 'Turn on the Daily Paper and tell it what you work on in Settings › Daily Paper.'),
      h('div', { class: 'row' }, button('Open the settings', { icon: 'gear', onclick: () => { location.hash = '#/settings/newspaper'; } }),
        button('Prepare an edition now', { icon: 'refresh', kind: 'primary', onclick: () => this.run() }))));
  }

  async open(id) {
    let e;
    try { e = await api.get(`/api/v1/newspaper/editions/${encodeURIComponent(id)}?read=1`); }
    catch (err) { put(this.mainEl, h('p', { class: 'muted' }, err.message)); return; }
    this.edition = e;
    this.current = e.id;
    const listed = this.editions.find((x) => x.id === e.id);
    if (listed && e.status === 'ready') listed.read = true;
    this.renderList();
    this.printBtn.disabled = e.status !== 'ready';
    if (this.hooks.refreshBadges) this.hooks.refreshBadges();
    if (e.status === 'failed') { put(this.mainEl, h('div', { class: 'paper-empty' }, icon('warning', 'big'), h('h2', {}, 'This edition failed'), h('p', { class: 'muted' }, e.error || ''))); return; }
    if (e.status !== 'ready') { put(this.mainEl, h('div', { class: 'paper-empty' }, h('h2', {}, 'Preparing…'), h('p', { class: 'muted' }, 'The edition appears here when it is ready.'))); return; }
    const arts = e.articles || [];
    const u = e.usage || {};
    put(this.mainEl, h('article', { class: 'edition' },
      h('header', { class: 'masthead' }, h('h2', {}, 'The Daily Paper'),
        h('div', { class: 'muted' }, `${formatDate(e.date)} · Edition ${e.number} · about ${e.reading_minutes} min of reading`)),
      h('section', { class: 'front' }, h('h3', {}, 'Today'), h('ol', {}, arts.map((a) => h('li', {},
        badge(a.slot_label || 'New'), h('a', { href: '#', onclick: (ev) => { ev.preventDefault(); this.scrollTo(a.key); } }, a.title),
        h('div', { class: 'muted small-text' }, a.reason || ''))))),
      (e.notes || []).length ? h('p', { class: 'muted small-text' }, e.notes.join(' · ')) : null,
      arts.map((a) => this.article(a)),
      h('section', { class: 'sources' }, h('h3', {}, 'Sources'), h('ol', {}, (e.sources || []).map((s) => h('li', {}, s.title,
        s.authors && s.authors.length ? ' — ' + s.authors.join(', ') : '', s.doi ? [' · ', link('https://doi.org/' + s.doi, 'DOI ' + s.doi)] : null,
        s.arxiv ? [' · ', link('https://arxiv.org/abs/' + s.arxiv, 'arXiv:' + s.arxiv)] : null,
        s.fulltext ? [' · ', link(s.fulltext, 'full text used')] : null)))),
      h('footer', { class: 'muted small-text' }, `Tokens used: ${(u.input_tokens || 0).toLocaleString()} in, ${(u.output_tokens || 0).toLocaleString()} out` +
        (u.cost_usd != null ? ` · cost ${u.estimated ? 'about ' : ''}${Number(u.cost_usd).toFixed(4)} USD` : '') +
        (u.writers && u.writers.length ? ` · written by ${u.writers.join(', ')}` : ''))));
  }

  scrollTo(key) { const el = this.mainEl.querySelector(`[data-article="${CSS.escape(key)}"]`); if (el) el.scrollIntoView({ behavior: 'smooth' }); }

  article(a) {
    const t = a.text || null;
    const v = (x) => (x ? x[a.version || 'long'] || x.long || '' : '');
    const fb = a.feedback || {};
    const links = [a.doi ? link('https://doi.org/' + a.doi, 'DOI ' + a.doi) : null, a.arxiv ? link('https://arxiv.org/abs/' + a.arxiv, 'arXiv:' + a.arxiv) : null].filter(Boolean);
    const box = h('section', { class: 'paper-article', 'data-article': a.key });
    box.append(h('div', { class: 'badges' }, badge(a.slot_label || 'New'), a.access === 'open-access' ? badge('Open access') : null,
      a.access === 'library' ? badge('Library') : null, a.abstract_only ? badge('Based on the abstract only', 'warn') : null),
    h('h2', {}, a.title),
    h('div', { class: 'byline muted' }, (a.authors || []).slice(0, 8).join(', ') + ((a.authors || []).length > 8 ? ' et al.' : ''),
      ' · ', a.venue || '', ' · ', a.date || '', links.length ? [' · ', links.flatMap((l, i) => (i ? [' · ', l] : [l]))] : null));
    if (a.slot === 'background' && a.helps) box.append(h('p', { class: 'muted' }, 'Background: helps to understand ', h('em', {}, a.helps)));
    if (!t) box.append(h('h3', {}, 'Abstract'), h('p', {}, a.abstract || 'No abstract available.'));
    else {
      for (const [k, title] of SECTIONS) if (t[k] && v(t[k])) box.append(h('h3', {}, title), h('p', {}, v(t[k])));
      if ((t.results || []).length) box.append(h('h3', {}, 'Main results'), h('ul', {}, t.results.map((r) => h('li', {}, v(r), ' ',
        h('span', { class: 'muted small-text' }, `(${r.source_ref || 'no place given'})`), r.flag ? h('span', { class: 'flag small-text' }, ' ' + r.flag) : null))));
      if (t.key_figure || a.figure) box.append(h('h3', {}, 'Key figure'), t.key_figure ? h('p', {}, v(t.key_figure)) : null,
        a.figure ? h('figure', {}, h('figcaption', { class: 'muted' }, `Figure ${a.figure.index} (original caption): ${a.figure.caption}`)) : null);
      if (t.why_it_matters) box.append(h('div', { class: 'commentary' }, h('h3', {}, a.slot === 'exploration' ? 'Why this could matter to you' : 'Why it matters to you'),
        h('div', { class: 'small-text commentary-label' }, "Commentary: the assistant's own reasoning, not a claim of the paper"), h('p', {}, v(t.why_it_matters))));
      if ((t.limitations || []).length) box.append(h('h3', {}, 'Limits (as stated by the authors)'), h('ul', {}, t.limitations.map((x) => h('li', {}, v(x)))));
      if ((t.glossary || []).length) box.append(h('h3', {}, 'Glossary'), h('dl', {}, t.glossary.map((x) => [h('dt', {}, x.term), h('dd', {}, v(x))])));
      if ((t.read_next || []).length) box.append(h('h3', {}, 'Read next'), h('ul', {}, t.read_next.map((x) => h('li', {},
        x.doi ? link('https://doi.org/' + x.doi, x.title) : x.title, ' — ', v(x)))));
      if ((a.checks || []).length) box.append(h('details', { class: 'checks small-text muted' }, h('summary', {}, `${a.checks.length} statement(s) removed or flagged by the checks`),
        h('ul', {}, a.checks.map((c) => h('li', {}, `${c.check}: ${c.removed || c.flagged || ''}`)))));
    }
    // actions and feedback
    const url = `/api/v1/newspaper/editions/${encodeURIComponent(this.edition.id)}/articles/${encodeURIComponent(a.key)}`;
    const star = button(a.star ? 'Starred' : 'Star', { icon: 'star', kind: 'small' + (a.star ? ' on' : ''), onclick: async () => {
      try { const r = await api.post(url + '/star', { star: !a.star }); a.star = r.star; star.classList.toggle('on', a.star); star.querySelector('span:last-child').textContent = a.star ? 'Starred' : 'Star'; }
      catch (err) { toast(err.message, 'error'); } } });
    box.append(h('div', { class: 'row paper-article-actions' },
      button('Open PDF', { icon: 'file-pdf', kind: 'small', onclick: () => this.openPdf(url) }),
      button('Discuss in chat', { icon: 'chat-new', kind: 'small', onclick: () => this.discuss(url) }),
      a.abstract_only ? button('Get full text', { icon: 'download', kind: 'small', onclick: () => this.fullText(url) }) : null,
      a.abstract_only ? button('Use my PDF…', { icon: 'upload', kind: 'small', onclick: () => this.upload(url) }) : null, star));
    box.append(h('div', { class: 'paper-feedback' },
      rating('Quality of the presentation', fb.quality, (n) => api.post(url + '/rate', { quality: n })),
      rating('Relevance to me', fb.relevance, (n) => api.post(url + '/rate', { relevance: n })),
      h('div', { class: 'tags', role: 'group', 'aria-label': 'Quick tags' }, TAGS.map((tag) => {
        const on = (fb.tags || []).includes(tag);
        const b = h('button', { type: 'button', class: 'chip' + (on ? ' on' : ''), 'aria-pressed': String(on), onclick: async () => {
          const tags = new Set(fb.tags || []);
          tags.has(tag) ? tags.delete(tag) : tags.add(tag);
          try { const r = await api.post(url + '/tag', { tags: [...tags] }); fb.tags = r.tags; b.classList.toggle('on', r.tags.includes(tag)); b.setAttribute('aria-pressed', String(r.tags.includes(tag))); }
          catch (err) { toast(err.message, 'error'); } } }, tag);
        return b;
      })),
      commentBox(url, fb)));
    return box;
  }

  async openPdf(url) {
    try {
      const r = await api.request('GET', url + '/pdf', undefined, { raw: true });
      if ((r.headers.get('Content-Type') || '').includes('pdf')) {
        const blob = await r.blob();
        if (bridge()) { try { await call('openFile', await toBase64(blob), 'paper.pdf'); return; } catch {} }
        window.open(URL.createObjectURL(blob), '_blank');
      } else {
        const j = await r.json();
        if (j.url) window.open(j.url, '_blank', 'noopener');
      }
    } catch (err) { toast(err.message, 'error'); }
  }

  async discuss(url) {
    try {
      const r = await api.post(url + '/discuss');
      this.state.pendingAttach = { chat: r.chat, files: r.files || [] };
      location.hash = '#/chat/' + r.chat;
    } catch (err) { toast(err.message, 'error'); }
  }

  async fullText(url) {
    toast('Looking for a legal full text…');
    try {
      const r = await api.post(url + '/fulltext');
      if (r.ok) { toast(r.rewritten ? 'Rewritten from the full text' : r.reason); this.open(this.current); }
      else toast(r.reason, r.signin ? 'error' : '');
    } catch (err) { toast(err.message, 'error'); }
  }

  upload(url) {
    const input = h('input', { type: 'file', accept: 'application/pdf,.pdf', class: 'sr-only', onchange: async () => {
      const f = input.files[0];
      input.remove();
      if (!f) return;
      toast('Reading the PDF and writing the article again…');
      try { const r = await api.request('POST', url + '/upload', f, { type: 'application/pdf' }); toast(r.rewritten ? 'Rewritten from your PDF' : r.reason || 'Saved'); this.open(this.current); }
      catch (err) { toast(err.message, 'error'); }
    } });
    document.body.append(input);
    input.click();
  }

  async run() {
    try { await api.post('/api/v1/newspaper/run'); this.showProgress({ stage: 'collect', index: 0, stages: 8 }); toast('Preparing an edition (within your daily budget)'); }
    catch (err) { toast(err.message, 'error'); }
  }

  async print() {
    if (!this.edition) return;
    if (!(await confirmDialog('Print this edition', 'Print it now on the printer set in Settings › Daily Paper?', 'Print', 'primary'))) return;
    try {
      const r = await api.post(`/api/v1/newspaper/editions/${encodeURIComponent(this.edition.id)}/print`, {});
      toast(r.ok ? (r.where === 'device' ? 'Sent to ' + (r.devices || []).join(', ') : 'Printing') : (r.reason || r.output || 'Not printed'), r.ok ? '' : 'error');
    } catch (err) { toast(err.message, 'error'); }
  }
}

function badge(text, kind = '') { return h('span', { class: 'pbadge ' + kind }, text); }
function link(url, label) { return /^https?:\/\//.test(url || '') ? h('a', { href: url, target: '_blank', rel: 'noopener noreferrer' }, label) : label; }
function formatDate(d) {
  try { return new Date(d + 'T12:00:00').toLocaleDateString(undefined, { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' }); }
  catch { return d; }
}

function rating(label, value, save) {
  const group = h('div', { class: 'rating', role: 'radiogroup', 'aria-label': label }, h('span', { class: 'small-text' }, label));
  const stars = [1, 2, 3, 4, 5].map((n) => h('button', { type: 'button', class: 'star' + (value >= n ? ' on' : ''), role: 'radio',
    'aria-checked': String(value === n), 'aria-label': `${n} of 5`, title: `${n} of 5`, onclick: async () => {
      try { await save(n); value = n; stars.forEach((s, i) => { s.classList.toggle('on', i < n); s.setAttribute('aria-checked', String(i + 1 === n)); }); }
      catch (err) { toast(err.message, 'error'); } } }, icon('star')));
  group.append(...stars);
  return group;
}

function commentBox(url, fb) {
  const list = h('ul', { class: 'comments small-text' }, (fb.comments || []).map((c) => h('li', {}, c.text)));
  const area = h('textarea', { rows: 2, placeholder: 'A comment for the writer (e.g. "explain the method more simply")', 'aria-label': 'Comment' });
  return h('div', { class: 'comment-box' }, list, area, h('div', { class: 'row' }, button('Send comment', { kind: 'small', onclick: async () => {
    const text = area.value.trim();
    if (!text) return;
    try { await api.post(url + '/comment', { text }); list.append(h('li', {}, text)); area.value = ''; toast('Thanks — it improves the next editions'); }
    catch (err) { toast(err.message, 'error'); } } })));
}

function toBase64(blob) {
  return new Promise((resolve) => { const r = new FileReader(); r.onload = () => resolve(String(r.result).split(',')[1]); r.readAsDataURL(blob); });
}

// A paired desktop app (the Qt shell) prints the edition when the engine asks (newspaper.print), and announces
// itself as able to print while it runs.
export function startPrintAgent() {
  const b = bridge();
  if (!b || !b.printFile) return;
  const beat = async () => {
    let printers = [];
    try { printers = JSON.parse(await call('printers')) || []; } catch {}
    api.post('/api/v1/newspaper/print-device', { desktop: true, name: 'Desktop app', printers }).catch(() => {});
  };
  beat();
  setInterval(beat, 60000);
  api.addEventListener('event', async (ev) => {
    const e = ev.detail;
    if (e.type !== 'newspaper.print') return;
    try {
      const me = await api.get('/api/v1/me');
      if (!(e.devices || []).includes(me.id)) return;
      const r = await api.request('GET', `/api/v1/newspaper/editions/${encodeURIComponent(e.edition)}/pdf`, undefined, { raw: true });
      const data = await toBase64(await r.blob());
      await call('printFile', data, JSON.stringify({ printer: e.printer, copies: e.copies, duplex: e.duplex, paper: e.paper }));
    } catch (err) { toast('The Daily Paper could not be printed here: ' + err.message, 'error'); }
  });
}

