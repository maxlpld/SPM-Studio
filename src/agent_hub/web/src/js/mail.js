// E-mail: accounts, recent messages (read on the engine), and the outbox. Nothing is ever sent by the assistant:
// a message leaves only when you press Send on the card that shows it (the engine checks the exact content).
import { api } from './api.js';
import { h, icon, button, clear, toast, confirmDialog, put } from './ui.js';
import { mailPreview, editDraft } from './chat.js';

export class MailView {
  constructor(state, hooks) { this.state = state; this.hooks = hooks; this.account = ''; this.tab = 'inbox'; }

  async mount(container) {
    this.tabs = h('div', { class: 'tabs', style: { margin: 0, padding: '0 14px' } });
    this.list = h('div', { class: 'mail-list' });
    this.read = h('div', { class: 'mail-read' });
    this.accountSel = h('select', { 'aria-label': 'Account', style: { width: 'auto' }, onchange: (e) => { this.account = e.target.value; this.load(true); } });
    container.append(h('div', { class: 'chat' }, h('div', { class: 'topbar' }, this.hooks.menuButton(),
      h('div', { class: 'titles' }, h('h1', {}, 'E-mail')), this.accountSel,
      button('Check now', { icon: 'refresh', iconOnly: true, kind: 'ghost', onclick: () => this.load(true) })), this.tabs,
    h('div', { class: 'mail', style: { flex: 1, minHeight: 0 } }, this.list, this.read)));
    try {
      this.accounts = (await api.get('/api/v1/mail/accounts')).accounts;
    } catch (e) { this.accounts = []; }
    put(this.accountSel, this.accounts.map((a) => h('option', { value: a.id }, a.label || a.address || a.id)));
    this.account = (this.accounts[0] || {}).id || '';
    this.load(false);
  }

  onEvent(e) { if (e.type === 'organizer.changed' && e.kind === 'mail' && this.state.view === 'mail') this.load(false); }

  renderTabs(outboxCount) {
    const tab = (key, label) => h('button', { class: 'tab' + (this.tab === key ? ' active' : ''), type: 'button',
      onclick: () => { this.tab = key; this.load(false); } }, label);
    put(this.tabs, tab('inbox', 'Inbox'), tab('outbox', `Outbox${outboxCount ? ' (' + outboxCount + ')' : ''}`));
  }

  async load(live) {
    let outbox = [];
    try { outbox = (await api.get('/api/v1/outbox')).items; } catch {}
    this.renderTabs(outbox.length);
    clear(this.list);
    clear(this.read);
    if (!this.accounts.length) {
      this.read.append(h('div', { class: 'empty' }, icon('mail'), h('h2', {}, 'No e-mail account yet'),
        h('p', {}, 'Connect a mailbox in Settings › E-mail (IMAP / SMTP with an app password, or Gmail / Microsoft 365). ' +
          'The assistant reads and drafts; sending always needs your click.'),
        button('Open settings', { kind: 'primary', onclick: () => { location.hash = '#/settings/mail'; } })));
      if (this.tab !== 'outbox') return;
    }
    if (this.tab === 'outbox') {
      if (!outbox.length) this.list.append(h('p', { class: 'muted', style: { padding: '14px' } }, 'The outbox is empty.'));
      for (const item of outbox) {
        this.list.append(h('div', { class: 'mail-item', tabindex: 0, role: 'button', onclick: () => this.showOutbox(item) },
          h('div', { class: 'from' }, `${item.action} · ${(item.draft.to || []).join(', ')}`), h('div', { class: 'subj' }, item.draft.subject || '(no subject)'),
          h('div', { class: 'snip' }, item.note || item.origin)));
      }
      if (outbox[0]) this.showOutbox(outbox[0]);
      return;
    }
    let msgs = [];
    try { msgs = (await api.get(`/api/v1/mail/messages?account=${encodeURIComponent(this.account)}&cached=${live ? 0 : 1}`)).messages; }
    catch (e) { toast(e.message, 'error'); }
    if (!msgs.length) this.list.append(h('p', { class: 'muted', style: { padding: '14px' } }, live ? 'No recent messages.' : 'Nothing cached yet: press Check now.'));
    for (const m of msgs) {
      this.list.append(h('div', { class: 'mail-item', tabindex: 0, role: 'button', onclick: () => this.showMessage(m),
        onkeydown: (e) => { if (e.key === 'Enter') this.showMessage(m); } },
      h('div', { class: 'from' }, m.from || ''), h('div', { class: 'subj' }, m.subject || '(no subject)'),
      h('div', { class: 'snip' }, (m.body || m.snippet || '').slice(0, 140))));
    }
  }

  showMessage(m) {
    put(this.read, h('h2', {}, m.subject || '(no subject)'), h('p', { class: 'muted' }, `${m.from || ''} · ${m.date || ''}`),
      h('div', { class: 'mail-body' }, m.body || m.snippet || ''),
      h('div', { class: 'card-actions', style: { marginTop: '14px' } },
        button('Ask the assistant to reply', { icon: 'ai', onclick: () => this.ask(`Draft a reply to the e-mail “${m.subject}” from ${m.from} (account ${m.account}, uid ${m.uid}).`) }),
        button('Summarise', { icon: 'sparkle', onclick: () => this.ask(`Summarise the e-mail “${m.subject}” from ${m.from} (account ${m.account}, uid ${m.uid}).`) })));
  }

  async ask(text) {
    const chat = await api.post('/api/v1/chats', { title: 'E-mail', backend: this.state.settings.default_backend || 'auto' });
    await api.post(`/api/v1/chats/${chat.id}/send`, { text });
    location.hash = '#/chat/' + chat.id;
  }

  showOutbox(item) {
    put(this.read, h('h2', {}, item.draft.subject || '(no subject)'), mailPreview(item),
      h('p', { class: 'card-note' }, 'Nothing has been sent. It leaves only when you press Send.'),
      h('div', { class: 'card-actions' },
        button('Send', { kind: 'primary', icon: 'send', onclick: async () => {
          if (!await confirmDialog('Send this e-mail?', `To: ${(item.draft.to || []).join(', ')}`, 'Send')) return;
          try { await api.post(`/api/v1/outbox/${item.id}/send`, { digest: item.digest }); toast('Sent'); this.load(false); }
          catch (e) { toast(e.message, 'error'); }
        } }),
        button('Edit', { icon: 'edit', onclick: () => editDraft(item).then(() => this.load(false)) }),
        button('Discard', { kind: 'danger', onclick: async () => { await api.del(`/api/v1/outbox/${item.id}`); this.load(false); } })));
  }
}
