// The chat view: messages, live streaming, every card the engine can show (approval, model choice, budget,
// calendar / to-do changes, the outbox mail card, skills, worktree review, interrupted runs) and the composer.
import { api } from './api.js';
import { h, icon, button, clear, toast, menu, markdown, dialog, confirmDialog, promptDialog, put, statusMark } from './ui.js';
import { MODULE_ICONS } from './mona.js';
import { ModelPicker, mentionMenu, setCommands, commandList, PROFILES } from './picker.js';
import { bridge, call } from './bridge.js';
import { Recorder } from './voice.js';
import { providerColor, providerIcon } from './usage.js';
import { fileCard, upload, openFile, openUrl, looksLikePath, kindOf } from './files.js';

export class ChatView {
  constructor(state, hooks) {
    this.state = state;
    this.hooks = hooks;
    this.chat = null;
    this.attachments = [];
    this.pendingSkills = {};
    this.reviews = {};
    this.moves = {};
    this.recorder = null;
  }

  // ------------------------------------------------------------ mounting
  async mount(container, chatId) {
    this.container = container;
    this.chatId = chatId;
    this.chat = null;
    this.titleEl = h('h1', {}, '');
    this.subEl = h('div', { class: 'sub' });
    this.actionsEl = h('div', { class: 'row' });
    this.messagesEl = h('div', { class: 'messages', 'aria-live': 'polite' });
    this.liveEl = h('div');
    this.cardsEl = h('div');
    this.composer = this.buildComposer();
    const top = h('div', { class: 'topbar' }, this.hooks.menuButton(), h('div', { class: 'titles' }, this.titleEl, this.subEl),
      this.actionsEl);
    container.append(h('div', { class: 'chat' }, top, this.messagesEl, this.composer));
    if (!chatId) { this.renderEmpty(); this.syncComposer(); return; }
    let chat;
    let seen;
    try {
      [chat, seen] = await steadyChat(this.state, chatId);
    } catch (err) {
      if (this.chatId === chatId) this.renderEmpty(err.message);
      return;
    }
    if (this.chatId !== chatId || this.container !== container) return;      // another chat was opened meanwhile
    this.chat = chat;
    keepRun(this.state, chatId, this.chat.run, seen);
    this.renderAll();
    this.input.focus();
    if (this.state.pendingAsk && this.state.pendingAsk.chat === chatId) {     // asked by the host application
      const { text, send } = this.state.pendingAsk;
      this.state.pendingAsk = null;
      this.prefill(text, send);
    }
    // 0.9: files waiting in the composer (a Daily Paper article to discuss: its stored text, no new download)
    const waiting = this.state.pendingAttach && this.state.pendingAttach.chat === chatId ? this.state.pendingAttach.files
      : (!(chat.messages || []).some((m) => m.role === 'user') ? chat.context_files || [] : []);
    if (this.state.pendingAttach && this.state.pendingAttach.chat === chatId) this.state.pendingAttach = null;
    for (const f of waiting || []) {
      if (f && f.id && !this.attachments.some((a) => a.id === f.id)) this.attachments.push({ ...f, status: 'ready' });
    }
    if ((waiting || []).length) this.renderAttachments();
  }

  refresh() { if (this.chatId) this.reload(); }

  async reload() {
    if (!this.chatId) return;
    const chatId = this.chatId;
    let chat, seen;
    try { [chat, seen] = await steadyChat(this.state, chatId); } catch { return; }
    if (this.chatId !== chatId) return;
    this.chat = chat;
    keepRun(this.state, chatId, chat.run, seen);
    this.renderAll();
  }

  get run() { return this.state.runs[this.chatId] || { state: 'idle', approvals: [], tool_approvals: [], cards: [] }; }

  renderEmpty(error = '') {
    this.titleEl.textContent = 'Mona';
    put(this.messagesEl, h('div', { class: 'empty' }, h('img', { class: 'mona-mascot', src: 'img/mona-mascot.svg', alt: '', width: 72, height: 72 }),
      h('h2', {}, error ? 'Chat not found' : 'What are we working on?'),
      h('p', {}, error || 'Start a chat, or a brainstorming that plans without executing anything.'),
      h('div', { class: 'row', style: { justifyContent: 'center' } },
        button('New chat', { kind: 'primary', icon: 'chat-new', onclick: () => this.hooks.newChat() }),
        button('Brainstorming', { icon: 'brainstorm', onclick: () => this.hooks.newChat('', 'brainstorm') }))));
  }

  renderAll() {
    this.renderHeader();
    this.renderMessages();
    this.renderLive();
    this.syncComposer();
  }

  renderHeader() {
    const c = this.chat;
    const run = this.run;
    this.titleEl.textContent = c.title || 'New chat';
    this.titleEl.title = 'Double-click to rename';
    this.titleEl.ondblclick = async () => {
      const t = await promptDialog('Rename chat', 'Title', c.title || '');
      if (t !== null) await api.patch(`/api/v1/chats/${c.id}`, { title: t });
    };
    const project = this.state.projects.find((p) => p.id === c.project);
    const wt = c.worktree || {};
    put(this.subEl, 
      statusMark(run.state), h('span', {}, stateLabel(run.state)),
      run.model ? h('span', { class: 'model-line', title: run.model }, '· ' + run.model) : null,
      project ? h('a', { class: 'pill', href: '#/project/' + project.id, title: 'Project files: instructions, playbooks, templates' }, icon('folder'), project.name) : null,
      c.mode === 'brainstorm' ? h('span', { class: 'pill' }, icon('brainstorm'), 'Brainstorming') : null,
      wt.branch && wt.path ? h('span', { class: 'pill', title: wt.path }, icon('branch'), `${repoName(wt.repo)} · ${wt.branch}`) : null);
    const conf = this.state.settings || {};
    // 0.12: the routing profile moved into the model picker of the message box; here, the settings
    const settingsBtn = button('Settings', { icon: 'settings', iconOnly: true, kind: 'ghost settings-btn', onclick: () => { location.hash = '#/settings'; } });
    if (MODULE_ICONS.settings) settingsBtn.replaceChildren(h('span', { class: 'icon mona-icon', 'aria-hidden': 'true', html: MODULE_ICONS.settings }));
    const full = button(conf.full_access ? 'Full access is on (click to turn off)' : 'Full access: like an octopus, agents can reach anything without asking; sending anything still asks',
      { icon: 'full', iconOnly: true, kind: 'ghost full-access' + (conf.full_access ? ' on' : ''), onclick: async () => {
        if (!conf.full_access && !(await confirmDialog('Full access', 'Agents will run commands and change files anywhere without asking. Anything that leaves this computer (e-mails, pushes, uploads) still asks every time.', 'Turn on'))) return;
        this.state.settings = await api.put('/api/v1/settings', { full_access: !conf.full_access });
        this.renderHeader();
      } });
    full.setAttribute('aria-pressed', String(!!conf.full_access));
    put(this.actionsEl,
      wt.branch && wt.path ? button('Review changes', { icon: 'merge', kind: 'small', onclick: () => this.review() }) : null,
      full, settingsBtn,
      button('More', { icon: 'more', iconOnly: true, kind: 'ghost', onclick: (e) => this.chatMenu(e.currentTarget) }));
  }

  chatMenu(anchor) {
    const c = this.chat;
    const b = bridge();
    menu(anchor, [
      { label: 'Copy conversation', icon: 'copy', onclick: () => this.copyConversation() },
      { label: 'Export as Markdown', icon: 'export', onclick: () => this.exportMarkdown() },
      { label: 'Regenerate last reply', icon: 'regenerate', onclick: () => api.post(`/api/v1/chats/${c.id}/regenerate`) },
      { label: 'Edit last message', icon: 'edit', hint: 'Up', onclick: () => this.editLast() },
      c.mode === 'brainstorm' ? { label: 'Generate final prompt', icon: 'prompt', onclick: () => api.post(`/api/v1/chats/${c.id}/final-prompt`) } : null,
      { label: c.mode === 'brainstorm' ? 'Switch to normal mode' : 'Switch to brainstorming', icon: 'brainstorm',
        onclick: () => api.patch(`/api/v1/chats/${c.id}`, { mode: c.mode === 'brainstorm' ? '' : 'brainstorm' }).then(() => this.reload()) },
      b ? '-' : null,
      b ? { label: 'Detach / dock the panel', icon: 'float', onclick: () => call('toggleDock') } : null,
      '-',
      { label: 'Keyboard shortcuts and help', icon: 'help', hint: 'F1', onclick: () => document.dispatchEvent(new KeyboardEvent('keydown', { key: 'F1' })) },
      '-',
      { label: c.pinned ? 'Unpin' : 'Pin', icon: 'pin', onclick: () => api.patch(`/api/v1/chats/${c.id}`, { pinned: !c.pinned }) },
      { label: 'Archive', icon: 'archive', onclick: () => api.patch(`/api/v1/chats/${c.id}`, { archived: true }) },
    ]);
  }

  // ------------------------------------------------------------ messages
  renderMessages() {
    const box = clear(this.messagesEl);
    const msgs = this.chat.messages || [];
    if (!msgs.length) {
      box.append(h('div', { class: 'empty' }, h('h2', {}, this.chat.mode === 'brainstorm' ? 'Brainstorming' : 'New chat'),
        h('p', {}, this.chat.mode === 'brainstorm' ? 'Plan the work together; nothing is executed until you start it.'
          : 'Ask anything. Agents ask before acting outside the allowed folders, and always before sending anything away.'),
        h('div', { class: 'suggest' }, ['Plan my day from the calendar and to-do', 'Summarise my unread e-mail',
          'Review the changes in this project', 'Find two free hours this week for writing'].map((t) =>
          h('button', { type: 'button', onclick: () => { this.input.value = t; this.input.focus(); } }, t)))));
    }
    for (const m of msgs) box.append(this.messageEl(m));
    box.append(this.liveEl, this.cardsEl);
    this.scrollDown(true);
  }

  messageEl(m) {
    if (m.role === 'user') {
      if (['tool_result', 'host_result'].includes(m.kind)) return h('div', { class: 'msg note' }, h('div', { class: 'body' }, 'Results sent back to the assistant.'));
      if (m.kind === 'watch') {
        const subject = (String(m.content).match(/\nSubject: (.*)/) || [])[1] || '';
        const from = (String(m.content).match(/\nFrom: (.*)/) || [])[1] || '';
        return h('div', { class: 'msg note' }, h('div', { class: 'body' }, icon('inbox'),
          ` The e-mail you were waiting for arrived${from ? ' from ' + from : ''}${subject ? ': “' + subject + '”' : ''}. The assistant continues.`));
      }
      const shown = m.display !== undefined ? m.display : m.content;
      const files = (m.files || []).map((f) => fileCard(f, { compact: true, onOpen: f.id ? () => openFile(f) : null }));
      return h('div', { class: 'msg user' }, files.length ? h('div', { class: 'msg-files' }, files) : null,
        shown ? h('div', { class: 'bubble' }, shown) : null,
        m.kind === 'resume' ? h('div', { class: 'meta' }, 'sent again after the interruption') : null);
    }
    if (m.role === 'assistant') {
      const body = h('div', { class: 'body', html: markdown(m.content) });
      body.addEventListener('click', (e) => {
        const b = e.target.closest('.copy-code');
        if (b) { navigator.clipboard.writeText(b.closest('pre').querySelector('code').textContent); toast('Copied'); }
      });
      const u = m.usage || {};
      const tokens = (u.input_tokens || 0) + (u.output_tokens || 0);
      const meta = h('div', { class: 'meta' },
        m.group ? providerIcon(m.group, (m.backend || '').split(':')[1] || '', m.local) : null,
        m.model ? h('span', { class: 'answered-by', title: 'Answered by ' + m.model + (m.actual_model ? ' · ' + m.actual_model : '') },
          m.model + (m.actual_model && !String(m.model).includes(m.actual_model) ? ' · ' + m.actual_model : ''))
          : m.actual_model ? h('span', {}, m.actual_model) : null,
        tokens ? h('span', {}, `${tokens.toLocaleString()} tokens${u.source ? '' : ' (estimated)'}`) : null,
        // 0.11: a subscription (Claude Code, Codex) costs nothing extra: no price. Claude Code reports what the
        // turn would cost on the API; that stays in the tooltip only. A price is shown for API keys, which bill.
        subscription(m) ? h('span', { class: 'plan', title: u.cost_usd ? `Included in your subscription (on the API it would cost $${Number(u.cost_usd).toFixed(4)})` : 'Included in your subscription' }, 'included in your plan')
          : u.cost_usd ? h('span', { title: 'Billed to your API key' }, `$${Number(u.cost_usd).toFixed(4)}`) : null,
        (m.route || []).length ? h('span', { class: 'route', title: m.route.join(' · ') }, m.route[m.route.length - 1]) : null,
        m.duration_s ? h('span', {}, `${m.duration_s} s`) : null,
        h('span', { class: 'msg-actions' },
          button('Copy', { icon: 'copy', iconOnly: true, kind: 'ghost small', onclick: () => { navigator.clipboard.writeText(m.content); toast('Copied'); } })));
      const extra = m.kind === 'final_prompt' ? h('div', { class: 'card-actions', style: { marginTop: '6px' } },
        button('Start execution…', { kind: 'primary', icon: 'run', onclick: () => this.startExecution(m.content) })) : null;
      return h('div', { class: 'msg assistant' }, body, meta, extra);
    }
    return h('div', { class: 'msg note' }, h('div', { class: 'body' }, m.content));
  }

  scrollDown(force = false) {
    const box = this.messagesEl;
    const near = box.scrollHeight - box.scrollTop - box.clientHeight < 160;
    if (force || near) requestAnimationFrame(() => { box.scrollTop = box.scrollHeight; });
  }

  // ------------------------------------------------------------ live part and cards
  renderLive() {
    const run = this.run;
    clear(this.liveEl);
    if (run.state === 'running' || (run.state === 'approval' && run.partial)) {
      const body = h('div', { class: 'body streaming' });
      body.innerHTML = markdown(run.partial || '') || '';
      body.append(h('span', { class: 'cursor' }));
      const act = (run.activity || []).slice(-1)[0];
      // 0.10: Mona thinks (the cat's loop), small, while the reply is prepared and written
      const thinking = h('div', { class: 'mona-thinking', role: 'status' },
        h('img', { src: 'img/mona-thinking.gif', alt: '', width: 34, height: 34 }),
        h('span', {}, run.partial ? 'Mona is writing…' : act ? 'Mona is working…' : 'Mona is thinking…'));
      this.liveEl.append(h('div', { class: 'msg assistant' }, thinking, body,
        act ? h('div', { class: 'activity' }, icon('run'), act) : null,
        run.info ? h('div', { class: 'meta' }, run.info) : null));
    } else if (run.state === 'queued') {
      this.liveEl.append(h('div', { class: 'msg note' }, h('div', { class: 'body' }, 'Waiting in the queue: ' + (run.info || 'the account is busy.'))));
    } else if (run.info && run.state === 'error') {
      this.liveEl.append(h('div', { class: 'msg note' }, h('div', { class: 'body' }, run.info)));
    }
    this.renderCards();
  }

  renderCards() {
    const run = this.run;
    const box = clear(this.cardsEl);
    if (run.state === 'interrupted') {
      box.append(card('warn', 'resume', 'Interrupted', h('div', {},
        h('p', { class: 'card-note' }, run.info || 'This reply was cut off when the engine stopped.'),
        h('div', { class: 'card-actions' },
          button('Resume', { kind: 'primary', icon: 'resume', onclick: () => api.post(`/api/v1/chats/${this.chatId}/resume`) }),
          button('Dismiss', { onclick: () => api.post(`/api/v1/chats/${this.chatId}/stop`) })))));
    }
    for (const a of (run.approvals || []).slice(0, 1)) box.append(this.approvalCard(a));
    for (const t of run.tool_approvals || []) box.append(this.toolApprovalCard(t));
    if (run.route) box.append(this.routeCard(run.route));
    if (run.budget) box.append(this.budgetCard(run.budget));
    for (const c of run.cards || []) { const el = this.toolCard(c); if (el) box.append(el); }
    for (const s of Object.values(this.pendingSkills)) if (!s.chat || s.chat === this.chatId) box.append(this.skillCard(s));
    if (this.moves[this.chatId]) box.append(this.moveCard(this.moves[this.chatId]));
    if (this.reviews[this.chatId]) box.append(this.reviewCard(this.reviews[this.chatId]));
    this.scrollDown();
  }

  approvalCard(a) {
    const outbound = !!a.outbound;
    const answer = (choice) => api.post(`/api/v1/chats/${this.chatId}/approval`, { choice, card: a.id })
      .catch((e) => toast(e.message, 'error'));
    return card(outbound ? 'outbound' : 'warn', outbound ? 'export' : 'shield', a.title, h('div', {},
      outbound ? h('p', { class: 'card-note' }, `${a.outbound}: this sends something away on your behalf. It always ` +
        'asks, also with full access, and cannot be stored as “Always allow”.') : null,
      h('div', { class: 'card-detail' }, a.detail || a.tool),
      h('div', { class: 'card-actions' },
        button('Allow', { kind: 'primary', icon: 'check', title: 'Alt+Y', onclick: () => answer('allow') }),
        !outbound && a.rule ? button('Always allow', { title: 'Alt+A', onclick: () => answer('always') }) : null,
        button('Deny', { kind: 'danger', icon: 'close', title: 'Alt+N', onclick: () => answer('deny') }),
        a.waiting > 1 ? h('span', { class: 'muted small-text' }, `${a.waiting - 1} more waiting`) : null)), 'approval-card');
  }

  toolApprovalCard(t) {
    const answer = (allow) => api.post(`/api/v1/chats/${this.chatId}/tool`, { card: t.id, allow }).catch((e) => toast(e.message, 'error'));
    const project = t.tool.startsWith('project.');
    return card('warn', project ? 'playbook' : t.tool.startsWith('todo') ? 'todo' : 'calendar', t.title, h('div', {},
      project ? h('p', { class: 'card-note' }, 'The assistant wants to save this so it knows how to do the task next time. ' +
        'Lines with + are added, lines with - removed.') : null,
      project ? diffView(t.detail) : h('div', { class: 'card-detail' }, t.detail),
      h('div', { class: 'card-actions' }, button('Allow', { kind: 'primary', icon: 'check', onclick: () => answer(true) }),
        button('Deny', { kind: 'danger', onclick: () => answer(false) }))));
  }

  routeCard(r) {
    const answer = (choice) => api.post(`/api/v1/chats/${this.chatId}/route`, { choice, card: r.id }).catch((e) => toast(e.message, 'error'));
    return card('warn', 'clock', `${r.label} is busy`, h('div', {}, h('p', { class: 'card-note' }, r.reason || ''),
      h('div', { class: 'card-actions' },
        r.alternative ? button(`Use ${r.alt_label}`, { kind: 'primary', onclick: () => answer('alternative') }) : null,
        button('Wait in the queue', { onclick: () => answer('queue') }),
        button('Run in parallel anyway', { onclick: () => answer('anyway') }))));
  }

  budgetCard(b) {
    const answer = (choice) => api.post(`/api/v1/chats/${this.chatId}/budget`, { choice, card: b.id });
    return card('warn', 'usage', 'Brainstorming budget reached', h('div', {},
      h('p', { class: 'card-note' }, `${b.used.toLocaleString()} of ${b.limit.toLocaleString()} tokens used in this brainstorming.`),
      h('div', { class: 'card-actions' }, button('Continue (+50 %)', { kind: 'primary', onclick: () => answer('continue') }),
        button('Stop here', { onclick: () => answer('stop') }))));
  }

  toolCard(c) {
    if (c.kind === 'mail') return this.mailCard(c);
    if (c.kind === 'reminder') {
      return card('', 'bell', 'Reminder suggested: ' + (c.title || ''), h('div', {}, h('p', { class: 'card-note' }, c.text || ''),
        h('div', { class: 'card-actions' }, button('Open calendar', { onclick: () => { location.hash = '#/calendar'; } }),
          button('Dismiss', { onclick: () => this.dropCard(c) }))));
    }
    if (c.kind === 'admin_form') {
      return card('', 'form', 'Administrative e-mail', h('div', {}, h('p', { class: 'card-note' },
        'A to-do with the deadline was created. Fill in the form in the desktop app (Mona › To-do), or ask here for the ' +
        'missing values to be drafted.'), h('div', { class: 'card-actions' },
        button('Open to-do', { onclick: () => { location.hash = '#/todo'; } }), button('Dismiss', { onclick: () => this.dropCard(c) }))));
    }
    if (c.kind === 'file') {
      const f = { name: c.name, size: c.size, kind: c.file_kind || kindOf(c.name), path: c.path };
      return card('', 'check', c.title || 'File ready', h('div', {},
        fileCard(f, { meta: c.path, onOpen: () => this.openPath(c.path, c.name) }),
        c.more ? h('p', { class: 'card-note' }, `and ${c.more} more file(s)`) : null,
        h('div', { class: 'card-actions' }, button('Dismiss', { onclick: () => this.dropCard(c) }))));
    }
    if (c.kind === 'project_file' || c.kind === 'profile_saved') {
      return card('', c.kind === 'profile_saved' ? 'user' : 'playbook', c.title || 'Saved', h('div', {},
        h('p', { class: 'card-note' }, c.kind === 'profile_saved'
          ? 'Saved privately on this computer (never shared, never pushed anywhere): ' + (c.keys || []).join(', ')
          : `${c.path} is updated. It is used the next time.`),
        h('div', { class: 'card-actions' },
          button('Project files', { icon: 'folder', onclick: () => { location.hash = '#/project/' + (c.project || 'general'); } }),
          button('Dismiss', { onclick: () => this.dropCard(c) }))));
    }
    if (c.kind === 'watch') {
      return card('', 'inbox', c.title || 'Waiting for an e-mail', h('div', {},
        h('p', { class: 'card-note' }, `${c.detail || ''} — until ${c.until || ''}. When it arrives, this chat continues by itself; ` +
          'any e-mail it prepares still waits for your Send.'),
        h('div', { class: 'card-actions' },
          button('Stop waiting', { onclick: async () => { await api.del('/api/v1/watches/' + c.id).catch((e) => toast(e.message, 'error')); this.dropCard(c); } }),
          button('Dismiss', { onclick: () => this.dropCard(c) }))));
    }
    if (['created_task', 'created_tasks', 'planned', 'event'].includes(c.kind) || c.uid) {
      return card('', c.kind && c.kind.includes('task') ? 'todo' : 'calendar', (c.title || 'Done'), h('div', {},
        h('p', { class: 'card-note' }, (c.text || '').slice(0, 300)),
        h('div', { class: 'card-actions' }, button('Open', { onclick: () => { location.hash = c.kind && c.kind.includes('task') ? '#/todo' : '#/calendar'; } }),
          button('Dismiss', { onclick: () => this.dropCard(c) }))));
    }
    return null;
  }

  dropCard(c) { const run = this.run; run.cards = (run.cards || []).filter((x) => x !== c); this.renderCards(); }

  mailCard(c) {
    const box = h('div', {}, h('p', { class: 'muted' }, 'Loading the message…'));
    const el = card('outbound', 'mail-send', 'E-mail waiting for you', box);
    api.get('/api/v1/outbox').then((r) => {
      const item = r.items.find((i) => i.id === c.id);
      clear(box);
      if (!item) { box.append(h('p', { class: 'card-note' }, 'This message is no longer in the outbox (sent or discarded).')); return; }
      box.append(mailPreview(item), h('p', { class: 'card-note' }, 'Nothing has been sent. It leaves only when you press Send, ' +
        'and only this exact message (any change needs a new review).'),
      h('div', { class: 'card-actions' },
        button('Send', { kind: 'primary', icon: 'send', onclick: async () => {
          if (!await confirmDialog('Send this e-mail?', `To: ${(item.draft.to || []).join(', ')}\nSubject: ${item.draft.subject || ''}`, 'Send')) return;
          try { await api.post(`/api/v1/outbox/${item.id}/send`, { digest: item.digest }); toast('Sent'); this.dropCard(c); }
          catch (e) { toast(e.message, 'error'); }
        } }),
        button('Edit', { icon: 'edit', onclick: () => editDraft(item).then(() => this.renderCards()) }),
        button('Discard', { kind: 'danger', onclick: async () => { await api.del(`/api/v1/outbox/${item.id}`); this.dropCard(c); } })));
    }).catch((e) => { put(box, h('p', {}, e.message)); });
    return el;
  }

  // the preview card of a skill source (also used by Settings › Skills): name, description, source, the version it is
  // pinned to, which agents get it, every file with the scripts marked, a checklist for a repository with several skills
  skillCard(s, done) {
    const kind = { skill: 'Skill', mcp: 'Tool server (MCP)', repo: 'Repository' }[s.kind] || s.kind;
    const many = s.kind === 'skill' && s.skills.length > 1;
    const one = s.kind === 'skill' && s.skills.length === 1 ? s.skills[0] : null;
    const checks = many ? s.skills.map((x) => h('input', { type: 'checkbox', checked: x.selected !== false, 'data-name': x.name })) : [];
    const title = one ? one.name : many ? `${s.skills.length} skills` : s.kind === 'mcp' ? ((s.mcp || {}).name || kind) : 'A repository without skills';
    const fact = (k, v) => h('div', { class: 'fact' }, h('strong', {}, k + ': '), v);
    const finish = () => { if (done) done(); };            // in a chat, the skill.answered event removes the card
    const install = button(s.update ? 'Update' : 'Install', { kind: 'primary', icon: 'download', onclick: async () => {
      try {
        const selected = many ? checks.filter((c) => c.checked).map((c) => c.dataset.name) : null;
        await api.post('/api/v1/skills/approve', { id: s.id, hash: s.hash, selected });
        toast('Installed'); finish();
      } catch (e) { toast(e.message, 'error'); }
    } });
    const sync = () => { install.disabled = many && !checks.some((c) => c.checked); };
    checks.forEach((c) => c.addEventListener('change', sync));
    sync();
    return card('outbound', s.kind === 'mcp' ? 'plug' : s.kind === 'repo' ? 'branch' : 'skill', `${s.update ? 'Update' : 'Install'}: ${title}`, h('div', { class: 'skill-card' },
      h('p', {}, one ? (one.description || 'No description in its SKILL.md.') : many ? 'This repository has several skills: tick the ones to install.'
        : s.kind === 'mcp' ? 'A tool server (MCP). It is added switched off; you switch it on yourself.' : 'It is cloned into your repositories folder; nothing is linked into the agents.'),
      fact('Source', s.origin || s.source),
      fact('Pinned to', s.pin || (s.commit ? 'commit ' + s.commit.slice(0, 12) : 'content ' + s.hash.slice(0, 12))),
      fact('Agents that get it', (s.agents || []).join(', ') || 'none found on the engine computer yet'),
      s.command ? fact('From the command', `"${s.command}" was read, not run: Mona installs the same files itself.`) : null,
      (s.requested_missing || []).length ? h('p', { class: 'warn-text' }, 'Not found in this source: ' + s.requested_missing.join(', ') + '. Pick from the list below.') : null,
      many ? h('div', { class: 'skill-choices' }, s.skills.map((x, i) => h('label', { class: 'check' }, checks[i], h('span', {}, x.name + (x.description ? ' — ' + x.description : ''))))) : null,
      h('p', { class: 'card-note' }, `Files (${s.file_count})` + (s.scripts.length ? ` — ${s.scripts.length} script${s.scripts.length > 1 ? 's' : ''}, marked: read them before installing.` : ' — no scripts.')),
      h('div', { class: 'files' }, s.files.map((f) => h('div', { class: f.script ? 'script' : '' }, f.script ? icon('warning') : null,
        h('span', {}, `${f.path}  (${f.size} B)${f.script ? '  script' : ''}`)))),
      h('div', { class: 'card-actions', style: { marginTop: '8px' } },
        button('Cancel', { onclick: async () => { await api.post('/api/v1/skills/reject', { id: s.id }); finish(); } }), install)));
  }

  moveCard(m) {
    const done = () => { delete this.moves[this.chatId]; this.renderCards(); };
    return card('', 'folder', `Move this chat to “${m.name}”?`, h('div', { class: 'card-actions' },
      button('Move', { kind: 'primary', onclick: async () => { await api.post(`/api/v1/chats/${this.chatId}/move`, { project: m.project }); done(); } }),
      button('Keep here', { onclick: done })));
  }

  async review() {
    toast('Reviewing: committing, merging the base branch, running CI…');
    try {
      this.reviews[this.chatId] = await api.post(`/api/v1/chats/${this.chatId}/worktree/review`);
    } catch (e) { toast(e.message, 'error'); return; }
    this.renderCards();
  }

  reviewCard(r) {
    const act = async (action, label) => {
      try {
        const res = await api.post(`/api/v1/chats/${this.chatId}/worktree/${action}`);
        toast(label + (res.url ? ': ' + res.url : ''));
        if (['merge', 'discard', 'keep', 'pr'].includes(action)) delete this.reviews[this.chatId];
        this.reload();
      } catch (e) { toast(e.message, 'error'); }
    };
    const ci = r.ci;
    const green = ci && ci.ok && ci.sha === r.sha;
    return card(green ? '' : 'warn', 'merge', `Review: ${r.repo} · ${r.branch}`, h('div', {},
      r.conflicts && r.conflicts.length ? h('p', { class: 'card-note' }, 'Conflicts with ' + r.base + ': ' + r.conflicts.join(', ') +
        '. The agent was asked to resolve them in the worktree; review again afterwards.') : null,
      r.stat ? h('div', { class: 'card-detail' }, r.stat) : null,
      r.empty ? h('p', { class: 'card-note' }, 'No changes compared with ' + r.base + '.') : diffView(r.diff),
      ci ? h('div', { class: 'row' }, h('span', { class: 'pill ' + (green ? 'ok' : 'bad') }, icon(green ? 'check' : 'warning'),
        green ? 'CI green' : (ci.ran ? 'CI red' : 'CI not run')), h('span', { class: 'muted small-text' }, ci.summary || '')) : null,
      ci && !green && ci.log ? h('details', {}, h('summary', {}, 'CI log'), h('div', { class: 'diff' }, ci.log)) : null,
      h('div', { class: 'card-actions', style: { marginTop: '8px' } },
        button('Merge', { kind: 'primary', icon: 'merge', disabled: !green, title: green ? 'Fast-forward ' + r.base : 'Merge needs a green CI run',
          onclick: () => act('merge', 'Merged into ' + r.base) }),
        button('Open PR', { icon: 'pull-request', onclick: async () => {
          if (await confirmDialog('Open a pull request?', 'This pushes the branch to GitHub and opens a pull request.', 'Push and open PR')) act('pr', 'Pull request opened');
        } }),
        button('Keep working', { onclick: () => act('keep', 'Keep working') }),
        button('Discard', { kind: 'danger', onclick: async () => {
          if (await confirmDialog('Discard the work?', 'The worktree and its branch are deleted.', 'Discard', 'danger solid')) act('discard', 'Discarded');
        } }))));
  }

  // ------------------------------------------------------------ events
  onEvent(e) {
    if (e.type === 'skill.approval') { this.pendingSkills[e.card.id] = e.card; if (this.chatId) this.renderCards(); }
    if (e.type === 'skill.answered') { delete this.pendingSkills[e.id]; if (this.chatId) this.renderCards(); }
    if (!this.chatId || e.chat !== this.chatId || !this.chat) return;
    const run = this.run;
    switch (e.type) {
      case 'run.delta': this.renderLive(); break;
      case 'run.state': this.renderHeader(); this.renderLive(); this.syncComposer(); break;
      case 'run.info': case 'run.model': case 'run.activity': this.renderLive(); this.renderHeader(); break;
      case 'chat.message':
        if (!(this.chat.messages || []).some((m) => sameMessage(m, e.message))) {
          (this.chat.messages ||= []).push(e.message);
          if (e.message.role === 'assistant') run.partial = '';
          this.renderMessages();
          this.renderLive();
        }
        break;
      case 'approval.asked': run.approvals = [e.card]; this.renderCards(); if (document.hidden) notifyLocal(e.card.title); break;
      case 'approval.answered': run.approvals = (run.approvals || []).filter((a) => a.id !== e.id); this.renderCards();
        if (e.device && e.choice !== 'expired') toast(`${e.choice === 'deny' ? 'Denied' : 'Allowed'} on ${e.device}`); break;
      case 'route.asked': run.route = e.card; this.renderCards(); break;
      case 'route.answered': run.route = null; this.renderCards(); break;
      case 'budget.asked': run.budget = e.card; this.renderCards(); break;
      case 'budget.answered': run.budget = null; this.renderCards(); break;
      case 'tool.approval': (run.tool_approvals ||= []).push(e.card); this.renderCards(); break;
      case 'tool.answered': run.tool_approvals = (run.tool_approvals || []).filter((t) => t.id !== e.id); this.renderCards(); break;
      case 'tool.card': (run.cards ||= []).push(e.card); this.renderCards(); break;
      case 'move.suggested': this.moves[this.chatId] = e.suggestion; this.renderCards(); break;
      case 'worktree.review': this.reviews[this.chatId] = e.card; this.renderCards(); break;
      case 'worktree.changed': this.chat.worktree = e.worktree; this.renderHeader(); break;
      case 'run.final_prompt': this.renderCards(); break;
      case 'chats.changed': this.reload(); break;
      default: break;
    }
  }

  onKey(e) {
    const run = this.run;
    if (e.altKey && run.approvals && run.approvals.length) {
      const a = run.approvals[0];
      const choice = { y: 'allow', n: 'deny', a: a.rule && !a.outbound ? 'always' : null }[e.key.toLowerCase()];
      if (choice) { e.preventDefault(); api.post(`/api/v1/chats/${this.chatId}/approval`, { choice, card: a.id }); }
    }
    if (e.key === 'Escape' && ['running', 'approval', 'queued'].includes(run.state)) { e.preventDefault(); this.stop(); }
    if (e.ctrlKey && e.key === ' ') { e.preventDefault(); this.toggleVoice(); }
    if (e.key === 'F11' && !e.repeat) { e.preventDefault(); this.startVoice(); }
  }

  // ------------------------------------------------------------ composer
  buildComposer() {
    this.input = h('textarea', { rows: 1, placeholder: 'Message Mona', 'aria-label': 'Message' });
    this.input.addEventListener('input', () => this.autosize());
    this.input.addEventListener('keydown', (e) => this.composerKeys(e));
    this.input.addEventListener('paste', (e) => this.pasteFiles(e));
    this.attachEl = h('div', { class: 'attachments' });
    this.modelSel = new ModelPicker((key) => this.chatId && api.patch(`/api/v1/chats/${this.chatId}`, { backend: key }), {
      profile: () => (this.state.settings || {}).routing_profile || 'balanced',
      autoEngine: () => (this.state.settings || {}).auto_engine || 'mona',
      setProfile: async (key) => {
        try { this.state.settings = await api.put('/api/v1/settings', { routing_profile: key }); }
        catch (e) { toast(e.message, 'error'); }
      },
      openSettings: () => { location.hash = '#/settings/routing'; },
    });
    if (!commandList().length) api.get('/api/v1/commands').then((r) => setCommands(r.commands)).catch(() => {});
    this.modelSel.set(this.state.backends, 'auto');
    this.input.addEventListener('input', () => { this.mention = mentionMenu(this.input); });
    this.fileInput = h('input', { type: 'file', multiple: true, class: 'sr-only', onchange: (e) => this.addFiles(e.target.files) });
    this.micBtn = button('Voice (hold F11, or Ctrl+Space)', { icon: 'mic', iconOnly: true, kind: 'ghost mic', onclick: () => this.toggleVoice() });
    this.sendBtn = button('Send', { icon: 'send', iconOnly: true, kind: 'primary send-btn', onclick: () => this.sendOrStop() });
    const ctx = bridge() ? button('Attach the active scan', { icon: 'scan', iconOnly: true, kind: 'ghost', onclick: () => this.attachScan() }) : null;
    const wrap = h('div', { class: 'composer-wrap' }, h('div', { class: 'composer' }, this.attachEl, this.input,
      h('div', { class: 'composer-bar' },
        button('Attach files of any type (or drop them, or paste a file path)', { icon: 'attach', iconOnly: true, kind: 'ghost', onclick: () => this.pickFiles() }), ctx, this.micBtn,
        h('span', { class: 'spacer' }), this.modelSel.el, this.fileInput, this.sendBtn)));
    wrap.addEventListener('dragover', (e) => { e.preventDefault(); wrap.classList.add('drop-hint'); });
    wrap.addEventListener('dragleave', () => wrap.classList.remove('drop-hint'));
    wrap.addEventListener('drop', (e) => { e.preventDefault(); wrap.classList.remove('drop-hint'); this.addFiles(e.dataTransfer.files); });
    document.addEventListener('keyup', (e) => { if (e.key === 'F11' && this.recorder && this.recorder.hold) this.stopVoice(); });
    return wrap;
  }

  syncComposer() {
    this.modelSel.set(this.state.backends, (this.chat && this.chat.backend) || 'auto');
    const busy = ['running', 'approval', 'queued'].includes(this.run.state);
    put(this.sendBtn, icon(busy ? 'stop' : 'send'));
    this.sendBtn.title = busy ? 'Stop (Esc)' : 'Send (Enter)';
    this.sendBtn.setAttribute('aria-label', busy ? 'Stop' : 'Send');
    this.input.placeholder = this.chat && this.chat.mode === 'brainstorm' ? 'Brainstorm — nothing is executed' : 'Message Mona';
  }

  autosize() { this.input.style.height = 'auto'; this.input.style.height = Math.min(this.input.scrollHeight, innerHeight * 0.4) + 'px'; }

  composerKeys(e) {
    const pop = this.mention && document.body.contains(this.mention) ? this.mention : null;
    if (pop && ['Enter', 'Tab'].includes(e.key)) { e.preventDefault(); pop.pick(); this.mention = null; return; }
    if (pop && ['ArrowDown', 'ArrowUp'].includes(e.key)) { e.preventDefault(); pop.move(e.key === 'ArrowDown' ? 1 : -1); return; }
    if (pop && e.key === 'Escape') { e.preventDefault(); pop.close(); this.mention = null; return; }
    const enter = this.state.settings.send_with_enter !== false;
    if (e.key === 'Enter' && ((enter && !e.shiftKey) || e.ctrlKey || e.metaKey)) { e.preventDefault(); this.sendOrStop(true); }
    if (e.key === 'ArrowUp' && !this.input.value) { e.preventDefault(); this.editLast(); }
  }

  prefill(text, send) { this.input.value = text; this.autosize(); if (send) this.send(); else this.input.focus(); }

  sendOrStop(fromKey = false) {
    const busy = ['running', 'approval', 'queued'].includes(this.run.state);
    if (busy && !fromKey) return this.stop();
    if (!busy) this.send();
  }

  async send() {
    const text = this.input.value.trim();
    if (!text && !this.attachments.length) return;
    if (await this.pageCommand(text)) return;
    const pending = this.attachments.filter((a) => a.promise && ['uploading', 'reading'].includes(a.status));
    if (pending.length) {
      this.sendBtn.disabled = true;
      await Promise.all(pending.map((a) => a.promise));
      this.sendBtn.disabled = false;
    }
    const failed = this.attachments.filter((a) => a.status === 'error');
    if (failed.length) { toast(`${failed[0].name}: ${failed[0].error || 'could not be attached'} — remove it or attach it again.`, 'error'); return; }
    if (!this.chatId) {
      const chat = await api.post('/api/v1/chats', { backend: this.modelSel.value || 'auto' });
      this.state.chats.unshift(chat);
      this.chatId = chat.id;
      history.replaceState(null, '', '#/chat/' + chat.id);
      this.chat = await api.get(`/api/v1/chats/${chat.id}`);
      this.renderAll();
    }
    const attachments = this.attachments.map((a) => (a.id ? { id: a.id, name: a.name } : a.text !== undefined ? { name: a.name, text: a.text } : null)).filter(Boolean);
    const body = { text, attachments, backend: this.modelSel.value };
    const kept = this.attachments;
    this.input.value = '';
    this.attachments = [];
    this.renderAttachments();
    this.autosize();
    try { await api.post(`/api/v1/chats/${this.chatId}/send`, body); }
    catch (e) { toast(e.message, 'error'); this.input.value = text; this.attachments = kept; this.renderAttachments(); }
  }

  // 0.12: the commands the page handles itself (/new, /brainstorm, /profile, /help); the others go to the engine
  async pageCommand(text) {
    const m = text.match(/^\/(new|brainstorm|profile|help)\b\s*(.*)$/i);
    if (!m) return false;
    const [, name, rest] = [m[0], m[1].toLowerCase(), m[2].trim().toLowerCase()];
    const done = () => { this.input.value = ''; this.autosize(); };
    if (name === 'new') { done(); this.hooks.newChat(); return true; }
    if (name === 'help') { done(); location.hash = '#/settings/commands'; return true; }
    if (name === 'profile') {
      const found = PROFILES.find(([key, label]) => key === rest || label.toLowerCase() === rest || label.toLowerCase().startsWith(rest + ' '));
      if (!found) { toast('Write /profile eco, balanced, performance, local or manual.', 'error'); return true; }
      try { this.state.settings = await api.put('/api/v1/settings', { routing_profile: found[0] }); toast(`Routing profile: ${found[1]}`); done(); }
      catch (e) { toast(e.message, 'error'); }
      return true;
    }
    if (!this.chatId) { done(); this.hooks.newChat('', 'brainstorm'); return true; }
    const on = (this.chat && this.chat.mode) === 'brainstorm';
    try { await api.patch(`/api/v1/chats/${this.chatId}`, { mode: on ? '' : 'brainstorm' }); await this.reload(); done();
      toast(on ? 'Brainstorming is off' : 'Brainstorming is on: nothing is executed'); }
    catch (e) { toast(e.message, 'error'); }
    return true;
  }

  stop() { api.post(`/api/v1/chats/${this.chatId}/stop`).catch(() => {}); }

  async editLast() {
    if (!this.chatId) return;
    try {
      const r = await api.post(`/api/v1/chats/${this.chatId}/edit-last`);
      if (r.text) { this.input.value = r.text; this.autosize(); this.input.focus(); }
      await this.reload();
    } catch (e) { toast(e.message, 'error'); }
  }

  async startExecution(prompt) {
    const text = h('textarea', { rows: 10 }, prompt);
    const sel = h('select', {}, [['auto', 'Auto']].concat(this.state.backends.filter((b) => b.tools).map((b) => [b.key, b.label]))
      .map(([v, t]) => h('option', { value: v }, t)));
    const r = await dialog('Start execution', h('div', {}, h('p', { class: 'muted' }, 'A new chat runs this prompt. Nothing ran yet.'),
      h('label', { class: 'field' }, h('span', {}, 'Prompt'), text), h('label', { class: 'field' }, h('span', {}, 'Agent'), sel)),
    [{ label: 'Cancel' }, { label: 'Start', kind: 'primary', icon: 'run', value: () => 'go' }]);
    if (r !== 'go') return;
    const chat = await api.post(`/api/v1/chats/${this.chatId}/execute`, { prompt: text.value, backend: sel.value });
    this.hooks.openChat(chat.id);
  }

  // files: any type; each one shows a card (uploading → reading → ready, or why it failed)
  async pickFiles() {
    if (bridge()) {
      let picked = [];
      try { picked = JSON.parse(await call('pickFiles') || '[]'); } catch {}
      for (const f of picked) this.addPath(f.path, f.name, f.size);
      return;
    }
    this.fileInput.click();
  }

  addFiles(list) {
    for (const file of list || []) {
      const entry = { name: file.name, size: file.size, kind: kindOf(file.name), status: 'uploading', progress: 0 };
      this.attachments.push(entry);
      entry.promise = upload(file, (fr) => { entry.progress = fr; this.renderAttachments(); })
        .then((meta) => { Object.assign(entry, meta, { status: meta.error ? 'warn' : 'ready' }); })
        .catch((e) => { entry.status = 'error'; entry.error = e.message; })
        .finally(() => this.renderAttachments());
    }
    this.fileInput.value = '';
    this.renderAttachments();
  }

  // a file on the engine's computer (picked in the app window, or a pasted path)
  addPath(path, name = '', size = 0) {
    const entry = { name: name || String(path).split(/[\\/]/).pop(), size, kind: kindOf(name || path), status: 'reading', path };
    this.attachments.push(entry);
    entry.promise = api.post('/api/v1/files/from-path', { path })
      .then((meta) => { Object.assign(entry, meta, { status: meta.error ? 'warn' : 'ready' }); })
      .catch(async (e) => {
        if (bridge() && e.status === 404) {         // the engine runs elsewhere (a server): send the bytes instead
          try {
            const b64 = await call('readFile', path);
            if (!b64) throw new Error(e.message);
            const bytes = Uint8Array.from(atob(b64), (ch) => ch.charCodeAt(0));
            const meta = await upload(new File([bytes], entry.name), (fr) => { entry.status = 'uploading'; entry.progress = fr; this.renderAttachments(); });
            Object.assign(entry, meta, { status: meta.error ? 'warn' : 'ready' });
            return;
          } catch (err) { entry.error = err.message; }
        } else entry.error = e.message;
        entry.status = 'error';
      })
      .finally(() => this.renderAttachments());
    this.renderAttachments();
  }

  pasteFiles(e) {
    if (!e.clipboardData) return;
    if (e.clipboardData.files.length) { e.preventDefault(); this.addFiles(e.clipboardData.files); return; }
    const path = looksLikePath(e.clipboardData.getData('text'));
    if (path && this.state.settings.attach_paths !== false) { e.preventDefault(); this.addPath(path); }
  }

  openPath(path, name) {
    const lib = String(path || '').match(/[\\/]library[\\/]([^\\/]+)[\\/](.+)$/);
    if (lib) openUrl(`/api/v1/projects/${lib[1]}/library/file?path=${encodeURIComponent(lib[2].replace(/\\/g, '/'))}`, name);
    else toast(path);
  }

  async attachScan() {
    const text = await call('scanContext');
    if (text) { this.attachments.push({ name: 'active scan (metadata)', text }); this.renderAttachments(); }
    else toast('No scan is open in the application.');
  }

  renderAttachments() {
    put(this.attachEl, this.attachments.map((a, i) => fileCard(a.text !== undefined && !a.status ? { ...a, kind: 'text', size: a.text.length } : a, {
      status: a.status || 'ready', progress: a.progress, error: a.error,
      meta: a.status === 'error' ? a.error : undefined,
      onOpen: a.id ? () => openFile(a) : null,
      onRemove: () => { this.attachments.splice(i, 1); this.renderAttachments(); } })));
  }

  // voice: browser microphone → 16 kHz PCM → the engine transcribes
  async toggleVoice() { if (this.recorder) this.stopVoice(); else this.startVoice(false); }

  async startVoice(hold = true) {
    if (this.recorder) return;
    this.recorder = new Recorder();
    this.recorder.hold = hold;
    try { await this.recorder.start(); } catch (e) { this.recorder = null; toast(e.message, 'error'); return; }
    this.micBtn.classList.add('recording');
    this.micBtn.setAttribute('aria-pressed', 'true');
  }

  async stopVoice() {
    const rec = this.recorder;
    this.recorder = null;
    this.micBtn.classList.remove('recording');
    this.micBtn.setAttribute('aria-pressed', 'false');
    if (!rec) return;
    const pcm = rec.stop();
    if (!pcm.byteLength) return;
    try {
      const r = await api.request('POST', '/api/v1/voice/transcribe?rate=16000', pcm, { type: 'application/octet-stream' });
      if (r.text) { this.input.value = (this.input.value ? this.input.value + ' ' : '') + r.text; this.autosize(); this.input.focus(); }
      else toast('Nothing was recognised.');
    } catch (e) { toast(e.message, 'error'); }
  }

  copyConversation() {
    navigator.clipboard.writeText(this.asMarkdown());
    toast('Conversation copied');
  }

  asMarkdown() {
    return (this.chat.messages || []).filter((m) => m.role !== 'note').map((m) =>
      `## ${m.role === 'user' ? 'You' : (m.model || 'Assistant')}\n\n${m.content}`).join('\n\n');
  }

  exportMarkdown() {
    const blob = new Blob([`# ${this.chat.title || 'Chat'}\n\n` + this.asMarkdown()], { type: 'text/markdown' });
    const a = h('a', { href: URL.createObjectURL(blob), download: (this.chat.title || 'chat').replace(/[^\w.-]+/g, '_') + '.md' });
    document.body.append(a); a.click(); a.remove();
  }
}

function card(kind, ic, title, body, cls = '') {
  return h('div', { class: 'card ' + cls }, h('div', { class: 'card-box ' + kind, role: 'group', 'aria-label': title },
    h('div', { class: 'card-title' }, icon(ic), h('span', {}, title)), body));
}

function stateLabel(s) {
  return { idle: 'Ready', running: 'Working', approval: 'Waiting for you', done: 'Done', error: 'Error', queued: 'Queued',
    interrupted: 'Interrupted' }[s] || s;
}

function sameMessage(a, b) {
  return a.ts === b.ts && a.role === b.role && (a.content || '').length === (b.content || '').length;
}

function repoName(path) { return String(path || '').split(/[\\/]/).pop(); }

function diffView(text) {
  const el = h('div', { class: 'diff' });
  for (const line of String(text || '').split('\n').slice(0, 4000)) {
    const cls = line.startsWith('+') && !line.startsWith('+++') ? 'add' : line.startsWith('-') && !line.startsWith('---') ? 'del'
      : line.startsWith('@@') ? 'hunk' : '';
    el.append(h('div', { class: cls }, line || ' '));
  }
  return el;
}

export function mailPreview(item) {
  const d = item.draft || {};
  return h('div', {}, h('div', { class: 'card-detail' },
    `${item.action}${d.to ? '\nTo: ' + (d.to || []).join(', ') : ''}${d.cc && d.cc.length ? '\nCc: ' + d.cc.join(', ') : ''}` +
    `${d.bcc && d.bcc.length ? '\nBcc: ' + d.bcc.join(', ') : ''}\nSubject: ${d.subject || ''}` +
    `${d.attachments && d.attachments.length ? '\nAttachments: ' + d.attachments.map((a) => a.name || a).join(', ') : ''}` +
    `\n\n${d.body || ''}`));
}

export async function editDraft(item) {
  const d = item.draft || {};
  const to = h('input', { type: 'text', value: (d.to || []).join(', ') });
  const subject = h('input', { type: 'text', value: d.subject || '' });
  const body = h('textarea', { rows: 10 }, d.body || '');
  const r = await dialog('Edit the e-mail', h('div', {}, h('label', { class: 'field' }, h('span', {}, 'To'), to),
    h('label', { class: 'field' }, h('span', {}, 'Subject'), subject), h('label', { class: 'field' }, h('span', {}, 'Text'), body)),
  [{ label: 'Cancel' }, { label: 'Save', kind: 'primary', value: () => 'save' }]);
  if (r === 'save') {
    await api.patch(`/api/v1/outbox/${item.id}`, { to: to.value.split(',').map((s) => s.trim()).filter(Boolean),
      subject: subject.value, body: body.value });
  }
}

function notifyLocal(title) {
  try { if (Notification.permission === 'granted') new Notification('Mona: approval needed', { body: title }); } catch {}
}

// Answered through a subscription (no extra cost): Claude Code, Codex, Pi signed in with an account, or any agent
// whose account group is a subscription. API keys bill per token; local models are free.
function subscription(m) {
  const kind = m.connection || '';
  if (kind === 'api' || kind === 'ollama' || m.local) return false;
  return ['claude-code', 'codex', 'pi'].includes(kind) || ['anthropic', 'openai'].includes(m.group || '');
}

// 0.11: a chat fetched while its run was changing must not overwrite the newer state the live events brought
// (a reply that finished during the fetch stayed "running" and the composer kept its Stop button).
function runEvents(state, chatId) { return (state.runSeq || {})[chatId] || 0; }
// 0.11.1: the chat as it is once no live event came in during the fetch: a reply that arrived meanwhile is in the
// fetched copy, not lost (it vanished until the next reload). Returns [chat, the event count it was fetched at].
async function steadyChat(state, chatId) {
  let chat, seen;
  for (let i = 0; i < 4; i++) {
    seen = runEvents(state, chatId);
    chat = await api.get(`/api/v1/chats/${chatId}`);
    if (runEvents(state, chatId) === seen) break;
  }
  return [chat, seen];
}
export function keepRun(state, chatId, run, seen) {
  if (!run) return;
  const now = state.runs[chatId];
  if (now && runEvents(state, chatId) !== seen) {
    // events arrived meanwhile: everything they keep up to date (state, text, approval and other cards) stays;
    // the fetched copy only fills in what the live state does not have (0.12: an approval card was lost here)
    state.runs[chatId] = { ...run, ...now };
    return;
  }
  state.runs[chatId] = run;
}
