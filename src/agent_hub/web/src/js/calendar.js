// Calendar: day, week, month and schedule views, calendars with colours and show / hide, create by click,
// move by drag (week / day), edit with repeat rules and reminders, .ics import / export. Keys: d w m a t j k c.
import { api } from './api.js';
import { h, icon, button, clear, toast, actionToast, dialog, confirmDialog, put } from './ui.js';
import { openLinkedNote } from './notes.js';

const DAY = 86400000;
const pad = (n) => String(n).padStart(2, '0');
const ymd = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
const localIso = (d) => `${ymd(d)}T${pad(d.getHours())}:${pad(d.getMinutes())}:00`;
const parse = (s) => { const d = new Date(s.length <= 10 ? s + 'T00:00:00' : s); return d; };
const hm = (d) => `${pad(d.getHours())}:${pad(d.getMinutes())}`;

export class CalendarView {
  constructor(state, hooks) {
    this.state = state;
    this.hooks = hooks;
    this.mode = state.settings.calendar_default_view || 'week';
    this.anchor = new Date();
    this.calendars = [];
    this.events = [];
  }

  async mount(container) {
    this.container = container;
    if (innerWidth < 760 && this.mode === 'week') this.mode = 'schedule';
    this.titleEl = h('h2', {});
    const modeBtn = (m, label, key) => button(label, { kind: 'small' + (this.mode === m ? ' active' : ''), title: `${label} (${key})`,
      onclick: () => { this.mode = m; this.render(); } });
    this.bar = h('div', { class: 'cal-bar' }, this.hooks.menuButton(),
      button('Today', { kind: 'small', title: 'Today (t)', onclick: () => { this.anchor = new Date(); this.render(); } }),
      button('Previous', { icon: 'chevron-left', iconOnly: true, kind: 'ghost', title: 'Previous (k)', onclick: () => this.step(-1) }),
      button('Next', { icon: 'chevron-right', iconOnly: true, kind: 'ghost', title: 'Next (j)', onclick: () => this.step(1) }),
      this.titleEl, h('span', { class: 'spacer' }),
      this.modeBar = h('div', { class: 'row' }),
      button('New event', { icon: 'plus', kind: 'primary small', title: 'New event (c)', onclick: () => this.edit(null, this.defaultStart()) }),
      button('More', { icon: 'more', iconOnly: true, kind: 'ghost', onclick: (e) => this.more(e.currentTarget) }));
    this.modeButtons = () => put(this.modeBar, modeBtn('day', 'Day', 'd'), modeBtn('week', 'Week', 'w'),
      modeBtn('month', 'Month', 'm'), modeBtn('schedule', 'Schedule', 'a'));
    this.body = h('div', { class: 'cal-body' });
    this.calList = h('div', { class: 'row', style: { padding: '4px 14px', borderBottom: '1px solid var(--border)' } });
    container.append(h('div', { class: 'cal' }, this.bar, this.calList, this.body,
      h('button', { class: 'fab only-phone', type: 'button', 'aria-label': 'New event', onclick: () => this.edit(null, this.defaultStart()) }, icon('plus'))));
    // 0.11: on the phone, swipe left / right for the next / previous day, week or month
    let x0 = null;
    let y0 = null;
    this.body.addEventListener('touchstart', (e) => { x0 = e.touches[0].clientX; y0 = e.touches[0].clientY; }, { passive: true });
    this.body.addEventListener('touchend', (e) => {
      if (x0 === null) return;
      const dx = e.changedTouches[0].clientX - x0;
      const dy = e.changedTouches[0].clientY - y0;
      x0 = null;
      if (Math.abs(dx) > 70 && Math.abs(dx) > 2 * Math.abs(dy)) this.step(dx < 0 ? 1 : -1);
    }, { passive: true });
    await this.load();
  }

  async load() {
    try { this.calendars = (await api.get('/api/v1/calendar/calendars')).calendars; } catch (e) { toast(e.message, 'error'); }
    this.render();
  }

  refresh() { this.render(); }
  onEvent(e) { if (e.type === 'organizer.changed' && this.state.view === 'calendar') this.render(); }

  onKey(e) {
    if (e.target.matches('input, textarea, select') || e.ctrlKey || e.metaKey || e.altKey) return;
    const k = e.key.toLowerCase();
    const modes = { d: 'day', w: 'week', m: 'month', a: 'schedule' };
    if (modes[k]) { this.mode = modes[k]; this.render(); }
    else if (k === 't') { this.anchor = new Date(); this.render(); }
    else if (k === 'j') this.step(1);
    else if (k === 'k') this.step(-1);
    else if (k === 'c') this.edit(null, this.defaultStart());
    else return;
    e.preventDefault();
  }

  defaultStart() { const d = new Date(); d.setMinutes(0, 0, 0); d.setHours(d.getHours() + 1); return d; }

  range() {
    const a = new Date(this.anchor.getFullYear(), this.anchor.getMonth(), this.anchor.getDate());
    const weekStart = this.state.settings.calendar_week_start === 6 ? 0 : 1;
    if (this.mode === 'day') return [a, new Date(+a + DAY)];
    if (this.mode === 'week') {
      const s = new Date(+a - ((a.getDay() - weekStart + 7) % 7) * DAY);
      return [s, new Date(+s + 7 * DAY)];
    }
    if (this.mode === 'month') {
      const first = new Date(a.getFullYear(), a.getMonth(), 1);
      const s = new Date(+first - ((first.getDay() - weekStart + 7) % 7) * DAY);
      return [s, new Date(+s + 42 * DAY)];
    }
    return [a, new Date(+a + 30 * DAY)];
  }

  step(n) {
    const a = this.anchor;
    if (this.mode === 'day') this.anchor = new Date(+a + n * DAY);
    else if (this.mode === 'week') this.anchor = new Date(+a + 7 * n * DAY);
    else if (this.mode === 'month') this.anchor = new Date(a.getFullYear(), a.getMonth() + n, 1);
    else this.anchor = new Date(+a + 30 * n * DAY);
    this.render();
  }

  async render() {
    if (!this.body) return;
    this.modeButtons();
    this.renderCalendars();
    const [s, e] = this.range();
    const opts = this.mode === 'month' ? { month: 'long', year: 'numeric' } : { day: 'numeric', month: 'short', year: 'numeric' };
    this.titleEl.textContent = this.mode === 'month' ? this.anchor.toLocaleDateString(undefined, opts)
      : `${s.toLocaleDateString(undefined, opts)}${this.mode === 'day' ? '' : ' – ' + new Date(+e - DAY).toLocaleDateString(undefined, opts)}`;
    try {
      this.events = (await api.get(`/api/v1/calendar/events?start=${ymd(s)}&end=${ymd(e)}`)).events;
    } catch (err) { toast(err.message, 'error'); this.events = []; }
    clear(this.body);
    if (this.mode === 'month') this.renderMonth(s);
    else if (this.mode === 'schedule') this.renderSchedule();
    else this.renderWeek(s, this.mode === 'day' ? 1 : 7);
  }

  renderCalendars() {
    put(this.calList, this.calendars.map((c) => h('label', { class: 'pill', style: { cursor: 'pointer' } },
      h('input', { type: 'checkbox', checked: c.visible !== false, 'aria-label': 'Show ' + c.name, onchange: async (ev) => {
        await api.patch(`/api/v1/calendar/calendars/${c.id}`, { visible: ev.target.checked });
        c.visible = ev.target.checked; this.render();
      } }), h('span', { class: 'dot', style: { background: c.color } }), c.name)));
  }

  evButton(o, extra = {}) {
    const start = parse(o.start);
    return h('button', { class: extra.cls || 'ev', type: 'button', style: { background: o.color, ...(extra.style || {}) },
      title: `${o.title}${o.all_day ? '' : ' · ' + hm(start)}${o.location ? ' · ' + o.location : ''}`,
      onclick: (e) => { e.stopPropagation(); this.edit(o); } }, (o.all_day ? '' : hm(start) + ' ') + o.title);
  }

  renderMonth(s) {
    const grid = h('div', { class: 'month' });
    const days = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
    if (this.state.settings.calendar_week_start === 6) days.unshift(days.pop());
    days.forEach((d) => grid.append(h('div', { class: 'dow' }, d)));
    const month = this.anchor.getMonth();
    const today = ymd(new Date());
    for (let i = 0; i < 42; i++) {
      const d = new Date(+s + i * DAY);
      const key = ymd(d);
      const evs = this.events.filter((o) => {
        const os = parse(o.start), oe = parse(o.end);
        const dayEnd = new Date(+d + DAY);
        return os < dayEnd && (o.all_day ? oe > d : oe > d);
      });
      const cell = h('div', { class: 'day' + (d.getMonth() !== month ? ' other' : '') + (key === today ? ' today' : ''),
        onclick: () => { const st = new Date(d); st.setHours(9); this.edit(null, st); } },
      h('span', { class: 'num' }, d.getDate()), evs.slice(0, 4).map((o) => this.evButton(o)),
      evs.length > 4 ? h('div', { class: 'small-text muted' }, `+${evs.length - 4} more`) : null);
      grid.append(cell);
    }
    this.body.append(grid);
  }

  renderWeek(s, n) {
    const first = Math.max(0, Math.min(12, this.state.settings.calendar_day_start ?? 7));
    const allday = h('div', { class: 'allday', style: { '--days': n } }, h('div', { class: 'hour' }, 'all day'));
    const grid = h('div', { class: 'week', style: { '--days': n } }, h('div', { class: 'head' }));
    const today = ymd(new Date());
    for (let i = 0; i < n; i++) {
      const d = new Date(+s + i * DAY);
      grid.append(h('div', { class: 'head' + (ymd(d) === today ? ' today' : '') },
        d.toLocaleDateString(undefined, { weekday: 'short' }), ' ', h('b', {}, d.getDate())));
      allday.append(h('div', { class: 'col', style: { minHeight: '24px', padding: '2px' } },
        this.events.filter((o) => o.all_day && parse(o.start) <= d && parse(o.end) > d).map((o) => this.evButton(o))));
    }
    const hours = h('div', {});
    for (let hr = 0; hr < 24; hr++) hours.append(h('div', { class: 'hour' }, `${pad(hr)}:00`));
    grid.append(hours);
    for (let i = 0; i < n; i++) {
      const d = new Date(+s + i * DAY);
      const col = h('div', { class: 'col' });
      for (let hr = 0; hr < 24; hr++) {
        const slot = h('div', { class: 'slot', onclick: () => { const st = new Date(d); st.setHours(hr, 0, 0, 0); this.edit(null, st); } });
        slot.dataset.time = String(+d + hr * 3600000);
        col.append(slot);
      }
      for (const o of this.events.filter((x) => !x.all_day && ymd(parse(x.start)) === ymd(d))) {
        const os = parse(o.start), oe = parse(o.end);
        const top = (os.getHours() + os.getMinutes() / 60) * 48;
        const height = Math.max(20, ((oe - os) / 3600000) * 48 - 2);
        const b = this.evButton(o, { cls: 'tev', style: { top: top + 'px', height: height + 'px' } });
        if (!o.readonly) this.draggable(b, o, col);
        col.append(b);
      }
      if (ymd(d) === today) {
        const now = new Date();
        col.append(h('div', { class: 'now', style: { top: (now.getHours() + now.getMinutes() / 60) * 48 + 'px' } }));
      }
      grid.append(col);
    }
    this.body.append(allday, grid);
    this.body.scrollTop = first * 48;
  }

  draggable(el, o, col) {
    let startY = 0, moved = false, origTop = 0;
    el.addEventListener('pointerdown', (e) => {
      startY = e.clientY; moved = false; origTop = parseFloat(el.style.top);
      el.setPointerCapture(e.pointerId);
    });
    el.addEventListener('pointermove', (e) => {
      if (!el.hasPointerCapture(e.pointerId)) return;
      const dy = e.clientY - startY;
      if (Math.abs(dy) > 4) moved = true;
      if (moved) el.style.top = Math.max(0, Math.round((origTop + dy) / 12) * 12) + 'px';
    });
    el.addEventListener('pointerup', async (e) => {
      if (!moved) return;
      e.stopPropagation();
      const minutes = Math.round(((parseFloat(el.style.top) - origTop) / 48) * 60 / 15) * 15;
      if (!minutes) return;
      const os = new Date(+parse(o.start) + minutes * 60000), oe = new Date(+parse(o.end) + minutes * 60000);
      try {
        await api.patch(`/api/v1/calendar/events/${o.uid}`, { start: localIso(os), end: localIso(oe),
          instance: o.recurring ? o.instance : '', scope: o.recurring ? 'this' : 'all' });
        toast(`Moved to ${hm(os)}`);
      } catch (err) { toast(err.message, 'error'); }
      this.render();
    });
    el.addEventListener('click', (e) => { if (moved) { e.stopPropagation(); e.preventDefault(); } }, true);
  }

  renderSchedule() {
    const box = h('div', { class: 'schedule' });
    let last = '';
    if (!this.events.length) box.append(h('p', { class: 'muted' }, 'Nothing in the next 30 days.'));
    const byDay = [...this.events].sort((a, b) => ymd(parse(a.start)).localeCompare(ymd(parse(b.start))) ||
      (b.all_day - a.all_day) || (parse(a.start) - parse(b.start)));
    for (const o of byDay) {
      const os = parse(o.start);
      const day = ymd(os);
      if (day !== last) { box.append(h('div', { class: 'date' }, os.toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'long' }))); last = day; }
      box.append(h('div', { class: 'item', role: 'button', tabindex: 0, onclick: () => this.edit(o),
        onkeydown: (e) => { if (e.key === 'Enter') this.edit(o); } },
      h('span', { class: 'swatch', style: { background: o.color } }),
      h('div', { style: { width: '110px', flex: 'none' }, class: 'muted' }, o.all_day ? 'All day' : `${hm(os)} – ${hm(parse(o.end))}`),
      h('div', { class: 'grow' }, o.title, o.location ? h('div', { class: 'small-text muted' }, o.location) : null)));
    }
    this.body.append(box);
  }

  async edit(o, start = null, kind0 = '') {
    const isNew = !o;
    const s0 = o ? parse(o.start) : start;
    const e0 = o ? parse(o.end) : new Date(+start + 3600000);
    const linkedTask = !!(o && o.links && o.links.todo);
    let kind = linkedTask ? 'task' : ((o && o.kind) || kind0 || 'event');
    const KINDS = [['event', 'Event', 'calendar'], ['task', 'Task', 'circle-check'], ['meeting', 'Meeting', 'video'],
      ['ooo', 'Out of office', 'away'], ['focus', 'Focus time', 'focus']];
    const allDay = h('input', { type: 'checkbox', checked: o ? o.all_day : false });
    const title = h('input', { type: 'text', value: o ? o.title : '', placeholder: 'Add title', 'aria-label': 'Title' });
    const st = h('input', { type: 'datetime-local', value: localIso(s0).slice(0, 16) });
    const en = h('input', { type: 'datetime-local', value: localIso(e0).slice(0, 16) });
    const loc = h('input', { type: 'text', value: o ? o.location : '' });
    const conf = h('input', { type: 'url', value: o ? (o.conference || '') : '', placeholder: 'Paste a meeting link', 'aria-label': 'Video call' });
    const confHint = h('div', { class: 'vc-hint muted small-text' });
    const desc = h('textarea', { rows: 3 }, o ? o.description : '');
    const cal = h('select', {}, this.calendars.filter((c) => (!c.readonly && c.kind !== 'tasks') || (o && c.id === o.calendar)).map((c) =>
      h('option', { value: c.id, selected: o ? c.id === o.calendar : !c.readonly }, c.name)));
    const def = this.state.settings.calendar_default_reminder;
    const rem = h('input', { type: 'text', value: o ? (o.reminders || []).join(', ') : (def >= 0 ? String(def) : ''),
      placeholder: 'minutes before, e.g. 10, 60' });
    const mDefault = this.state.settings.meeting_reminder_minutes ?? 5;
    const mrem = h('select', { 'aria-label': 'Meeting popup' }, [['', `Default (${mDefault} min before)`], ['-1', 'Off for this event'],
      ['0', 'At the start'], ['1', '1 min before'], ['5', '5 min before'], ['10', '10 min before'], ['15', '15 min before'], ['30', '30 min before']]
      .map(([v, t]) => h('option', { value: v, selected: String(o && o.meeting_reminder != null ? o.meeting_reminder : '') === v }, t)));
    const repeat = h('select', {}, [['', 'Does not repeat'], ['FREQ=DAILY', 'Every day'], ['FREQ=WEEKLY', 'Every week'],
      ['FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR', 'Every weekday'], ['FREQ=MONTHLY', 'Every month'], ['FREQ=YEARLY', 'Every year']]
      .map(([v, t]) => h('option', { value: v }, t)));
    const scope = h('select', {}, [['this', 'This event'], ['following', 'This and following events'], ['all', 'All events']]
      .map(([v, t]) => h('option', { value: v }, t)));
    const ro = o && o.readonly;
    const f = (label, el) => h('label', { class: 'field' }, h('span', {}, label), el);
    const rows = { conf: f('Video call', h('div', {}, conf, confHint)), loc: f('Location', loc), cal: f('Calendar', cal),
      repeat: isNew ? f('Repeat', repeat) : null, mrem: f('Meeting popup', mrem), desc: h('label', { class: 'field' }, h('span', {}, 'Description'), desc) };
    const seg = h('div', { class: 'kind-seg', role: 'group', 'aria-label': 'Type' });
    const showKind = () => {
      put(seg, KINDS.map(([k, label, ic]) => button(label, { icon: ic, kind: 'small', 'aria-pressed': String(k === kind),
        disabled: !isNew && ((k === 'task') !== linkedTask),
        onclick: () => { kind = k; if (k === 'ooo') allDay.checked = true; showKind(); } })));
      seg.querySelectorAll('button').forEach((b, i) => b.setAttribute('aria-pressed', String(KINDS[i][0] === kind)));
      const vis = { conf: ['event', 'meeting'].includes(kind), loc: !['task', 'ooo'].includes(kind), cal: kind !== 'task',
        repeat: kind !== 'task', mrem: ['event', 'meeting', 'focus'].includes(kind) };
      for (const [k, shown] of Object.entries(vis)) if (rows[k]) rows[k].style.display = shown ? '' : 'none';
      rows.desc.firstChild.textContent = kind === 'task' ? 'Notes' : 'Description';
    };
    let timer = 0;
    const detect = () => {
      clearTimeout(timer);
      timer = setTimeout(async () => {
        let link = null;
        try { link = (await api.post('/api/v1/calendar/link', { conference: conf.value, location: loc.value, description: desc.value })).link; } catch {}
        const where = link ? { conference: '', url: ' (from the event address)', location: ' (found in the location)', description: ' (found in the description)' }[link.source] : '';
        put(confHint, link ? [icon(link.icon || 'video'), link.label + where] : 'Zoom, Teams, Meet, Webex and other links are recognised');
        this._link = link;
      }, 200);
    };
    [conf, loc, desc].forEach((el) => el.addEventListener('input', detect));
    detect();
    const join = o && o.link ? button('Join', { icon: 'video', kind: 'primary small', title: o.link.url,
      onclick: (e) => { e.preventDefault(); window.open(o.link.url, '_blank', 'noopener'); } }) : null;
    const body = h('div', {}, seg, join ? h('div', { class: 'row', style: { marginBottom: '8px' } }, join, h('span', { class: 'muted small-text' }, o.link.label)) : null,
      f('Title', title),
      h('label', { class: 'toggle' }, allDay, h('span', { class: 'switch' }), h('span', {}, 'All day')),
      h('div', { class: 'row' }, h('label', { class: 'field', style: { flex: 1 } }, h('span', {}, 'Starts'), st),
        h('label', { class: 'field', style: { flex: 1 } }, h('span', {}, 'Ends'), en)),
      rows.conf, rows.cal, rows.repeat,
      o && o.recurring ? f('Apply changes to', scope) : null,
      rows.loc, f('Reminders', rem), rows.mrem, rows.desc,
      ro ? h('p', { class: 'muted' }, 'This calendar is read-only (a subscription).') : null);
    showKind();
    const actions = [{ label: 'Cancel' }];
    if (o) actions.unshift({ label: 'Notes', value: () => 'note' });          // 0.11: meeting notes, linked
    if (o && !ro) actions.unshift({ label: 'Delete', kind: 'danger', value: () => 'delete' });
    if (!ro) actions.push({ label: 'Save', kind: 'primary', value: () => 'save' });
    const r = await dialog(isNew ? 'New event' : 'Event', body, actions);
    if (r === 'note') {
      const when = parse(o.start).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' });
      await openLinkedNote('event', o.uid + (o.recurring ? '@' + (o.instance || '') : ''), `${o.title} — ${when}`);
      return;
    }
    const fields = () => {
      const x = { title: title.value || '(no title)', all_day: allDay.checked, calendar: cal.value, location: loc.value,
        description: desc.value, reminders: rem.value.split(/[ ,;]+/).filter(Boolean).map(Number).filter((n) => n >= 0),
        kind, conference: conf.value.trim(), meeting_reminder: mrem.value === '' ? null : Number(mrem.value) };
      x.start = allDay.checked ? st.value.slice(0, 10) : st.value + ':00';
      x.end = allDay.checked ? ymd(new Date(+parse(en.value.slice(0, 10)) + DAY)) : en.value + ':00';
      return x;
    };
    try {
      if (r === 'save' && isNew) {
        const x = fields();
        if (repeat.value && kind !== 'task') x.rrule = repeat.value;
        await api.post('/api/v1/calendar/events', x);
        if (kind === 'task') toast('Added to the to-do list and the calendar');
      } else if (r === 'save') {
        await api.patch(`/api/v1/calendar/events/${o.uid}`, { ...fields(), instance: o.recurring ? o.instance : '', scope: o.recurring ? scope.value : 'all' });
      } else if (r === 'delete') {
        const which = o.recurring ? scope.value : 'all';
        if (!await confirmDialog('Delete event', `Delete “${o.title}”${o.recurring ? ' (' + scope.selectedOptions[0].textContent.toLowerCase() + ')' : ''}?`, 'Delete', 'danger solid')) return;
        const res = await api.del(`/api/v1/calendar/events/${o.uid}?instance=${encodeURIComponent(o.recurring ? o.instance : '')}&scope=${which}`);
        this.undoToast('Event deleted', res && res.undo);
      } else return;
      this.render();
    } catch (err) { toast(err.message, 'error'); }
  }

  undoToast(text, snap) {
    if (!snap) { toast(text); return; }
    actionToast(text, 'Undo', async () => {
      try { await api.post('/api/v1/calendar/restore', { undo: snap }); this.render(); } catch (e) { toast(e.message, 'error'); }
    }, 'undo');
  }

  more(anchor) {
    import('./ui.js').then(({ menu }) => menu(anchor, [
      { label: 'Export .ics', icon: 'export', onclick: async () => {
        const resp = await api.request('GET', '/api/v1/calendar/ics', undefined, { raw: true });
        const a = h('a', { href: URL.createObjectURL(await resp.blob()), download: 'calendar.ics' });
        document.body.append(a); a.click(); a.remove();
      } },
      { label: 'Import .ics…', icon: 'import', onclick: () => {
        const input = h('input', { type: 'file', accept: '.ics,text/calendar', onchange: async () => {
          const f = input.files[0];
          if (!f) return;
          try { await api.request('POST', '/api/v1/calendar/ics?name=' + encodeURIComponent(f.name.replace(/\.ics$/, '')), new Uint8Array(await f.arrayBuffer()), { type: 'text/calendar' }); toast('Imported'); this.load(); }
          catch (e) { toast(e.message, 'error'); }
        } });
        input.click();
      } },
      { label: 'Subscribe to a calendar (iCal URL)…', icon: 'link', onclick: () => this.subscribe() },
      { label: 'New calendar…', icon: 'plus', onclick: async () => {
        const { promptDialog } = await import('./ui.js');
        const name = await promptDialog('New calendar', 'Name');
        if (name) { await api.post('/api/v1/calendar/calendars', { name }); this.load(); }
      } },
    ]));
  }

  async subscribe() {
    const url = h('input', { type: 'url', placeholder: 'https://… or webcal://…' });
    const name = h('input', { type: 'text', placeholder: 'Name' });
    const r = await dialog('Subscribe to a calendar', h('div', {}, h('label', { class: 'field' }, h('span', {}, 'Address'), url),
      h('label', { class: 'field' }, h('span', {}, 'Name'), name), h('p', { class: 'muted small-text' }, 'Read-only, refreshed by the engine.')),
    [{ label: 'Cancel' }, { label: 'Subscribe', kind: 'primary', value: () => 'ok' }]);
    if (r !== 'ok') return;
    try { await api.post('/api/v1/calendar/subscriptions', { url: url.value, name: name.value }); toast('Subscribed'); this.load(); }
    catch (e) { toast(e.message, 'error'); }
  }
}

// Meeting reminder inside the page (the browser tab or the phone app is open): Join · Snooze · Open event · Dismiss.
export function meetingPopup(e, openEvent) {
  const d = e.data || {};
  let box = document.querySelector('.meet-stack');
  if (!box) { box = h('div', { class: 'meet-stack', role: 'region', 'aria-label': 'Meeting reminders' }); document.body.append(box); }
  const close = () => card.remove();
  const snooze = (m) => { close(); setTimeout(() => meetingPopup(e, openEvent), m * 60000); };
  const snoozeSel = h('select', { 'aria-label': 'Snooze', onchange: (ev) => { if (ev.target.value) snooze(+ev.target.value); } },
    h('option', { value: '' }, 'Snooze'), [1, 5, 10].map((m) => h('option', { value: m }, `${m} min`)));
  const card = h('div', { class: 'meet-popup', role: 'alertdialog', 'aria-label': 'Meeting reminder: ' + e.title },
    h('div', { class: 'meet-head' }, icon(d.join ? 'video' : 'calendar'),
      h('div', { class: 'grow' }, h('b', {}, e.title), h('div', { class: 'muted small-text' }, e.text || '')),
      button('Dismiss', { icon: 'close', iconOnly: true, kind: 'ghost', onclick: close })),
    h('div', { class: 'row' },
      d.join ? button('Join', { icon: 'video', kind: 'primary small', onclick: () => { window.open(d.join, '_blank', 'noopener'); close(); } }) : null,
      snoozeSel,
      button('Open event', { kind: 'small', onclick: () => { close(); openEvent && openEvent(d.event); } }),
      button('Dismiss', { kind: 'small', onclick: close })));
  box.append(card);
  return card;
}

export { icon };
