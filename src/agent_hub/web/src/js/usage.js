// Usage rings: one per connected account, in the provider's colour. The ring shows the share of the current
// limit window and the time to reset only as reported by the provider; otherwise "limit n/a" (never guessed).
import { h, dialog } from './ui.js';

const COLORS = { anthropic: '#D97757', openai: '#10A37F', pi: '#8B6CEF', local: '#4C8DF6', api: '#E0A030',
  'api:openai': '#10A37F', 'api:anthropic': '#D97757', 'api:gemini': '#4285F4', 'api:openrouter': '#6467F2',
  'api:mistral': '#FA520F', 'api:deepseek': '#4D6BFE', 'api:groq': '#F55036', 'api:xai': '#9AA0A6',
  'api:together': '#0F6FFF', 'api:custom': '#E0A030' };
const LABELS = { anthropic: 'Claude', openai: 'ChatGPT', pi: 'Pi', local: 'Local', api: 'API' };
const NS = 'http://www.w3.org/2000/svg';

export function providerColor(group, provider = '') {
  return COLORS['api:' + provider] || COLORS[group] || COLORS[String(group).split(':')[0]] || '#9AA0A6';
}

function svgEl(tag, attrs) {
  const el = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
  return el;
}

function ringSvg(color, share) {
  const r = 9;
  const c = 2 * Math.PI * r;
  const svg = svgEl('svg', { viewBox: '0 0 24 24' });
  svg.append(svgEl('circle', { cx: 12, cy: 12, r, fill: 'none', stroke: 'var(--border)', 'stroke-width': 3 }));
  if (share !== null) {
    svg.append(svgEl('circle', { cx: 12, cy: 12, r, fill: 'none', stroke: color, 'stroke-width': 3, 'stroke-linecap': 'round',
      'stroke-dasharray': `${c * Math.max(0.02, Math.min(1, share))} ${c}`, transform: 'rotate(-90 12 12)' }));
  } else {
    svg.append(svgEl('circle', { cx: 12, cy: 12, r: 3, fill: color }));
  }
  return svg;
}

export function usageRings(data, backends) {
  const groups = [...new Set(backends.filter((b) => b.group !== 'local')
    .map((b) => (b.group === 'api' ? 'api:' + (b.provider || '') : b.group)))];
  return groups.map((g) => {
    const lim = (data.limits || {})[g];
    const windows = lim ? Object.values(lim.windows || {}).filter((w) => !w.reset && typeof w.used === 'number') : [];
    const main = windows.sort((a, b) => (b.used || 0) - (a.used || 0))[0];
    const share = main ? main.used : null;
    const color = providerColor(g.split(':')[0], g.split(':')[1] || '');
    const label = LABELS[g] || g.replace('api:', '');
    const text = main ? `${Math.round(main.used * 100)} %${main.resets_in ? ' · ' + main.resets_in : ''}` : 'limit n/a';
    return h('button', { class: 'ring', type: 'button', title: `${label}: ${text}`, onclick: () => details(g, label, lim, data) },
      ringSvg(color, share), h('span', {}, label), h('span', {}, text));
  });
}

function details(group, label, lim, data) {
  const [grp, acct] = group.split(':');
  const rows = (data.usage || []).filter((r) => r.group === grp && (!acct || r.account === acct));
  const windows = lim ? Object.values(lim.windows || {}) : [];
  const body = h('div', {},
    windows.length ? windows.map((w) => h('div', { class: 'list-row' }, h('div', { class: 'grow' }, w.label,
      h('small', {}, w.reset ? 'reset since the last report'
        : `${typeof w.used === 'number' ? Math.round(w.used * 100) + ' % used' : 'usage not reported'}` +
          (w.resets_in ? ` · resets ${w.resets_in}` : '')))))
      : h('p', { class: 'muted' }, 'The provider has not reported a limit for this account yet (shown as “limit n/a”; nothing is estimated).'),
    lim && lim.source ? h('p', { class: 'muted small-text' }, 'Source: ' + lim.source) : null,
    h('h3', {}, 'Observed in Agent Hub'),
    rows.length ? rows.map((r) => h('div', { class: 'list-row' }, h('div', { class: 'grow' }, r.account || label,
      h('small', {}, `last 5 h: ${r.tokens_5h.toLocaleString()} tokens · 7 days: ${r.tokens_week.toLocaleString()} tokens` +
        (r.estimated ? ` (${Math.round(r.estimated_share * 100)} % estimated)` : '') +
        (r.cost_usd_week !== null && r.cost_usd_week !== undefined ? ` · $${r.cost_usd_week}` : '')))))
      : h('p', { class: 'muted' }, 'No use yet.'));
  dialog(label + ' usage', body, [{ label: 'Close' }]);
}
