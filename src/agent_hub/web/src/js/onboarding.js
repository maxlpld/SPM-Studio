// First-run wizard for a new user: choose the mode, sign into your own accounts, add models, done.
// A new user gets only the skeleton: built-in projects and settings, no chat, account or address of anyone else.
import { api } from './api.js';
import { h, icon, button, clear, toast, put } from './ui.js';
import { diagram } from './guide.js';

export function runWizard(root, state) {
  return new Promise((resolve) => {
    let step = 0;
    let mode = state.settings.mode || 'local';
    const panel = h('div', { class: 'panel', style: { width: 'min(720px, 100%)' } });
    put(root, h('div', { class: 'center-page' }, panel));
    const finish = async () => {
      await api.put('/api/v1/settings', { mode, first_run_done: true });
      resolve();
    };
    const steps = [
      async () => [h('h1', {}, 'Welcome to Agent Hub'),
        h('p', { class: 'muted' }, 'Choose how you want to use it. You can change this later in Settings › Mode & server.'),
        h('div', { class: 'modes' }, [
          ['direct', 'Cloud only (no agents)', 'Chat with cloud or local models. No agents, no file tools.', 'cloud'],
          ['local', 'This computer', 'Agents run here in the background, also when the window is closed.', 'laptop'],
          ['remote', 'My server', 'Agents run on your own server; this app is one of its devices.', 'server']].map(([k, t, d, ic]) =>
          h('button', { class: 'mode-card' + (mode === k ? ' active' : ''), type: 'button', 'aria-pressed': String(mode === k),
            onclick: () => { mode = k; render(); } }, icon(ic), h('h4', {}, t), h('p', {}, d)))),
        await diagram('modes')],
      async () => {
        if (mode === 'remote') {
          return [h('h1', {}, 'Connect to your server'), h('p', { class: 'muted' }, 'Set up the server first (Settings › Mode & server › Server guide ' +
            'has every step). Then in Settings › Mode & server, choose My server, give its address, press Connect and type the pairing code.'),
          await diagram('overview')];
        }
        const b = (await api.get('/api/v1/backends')).backends;
        const agents = b.filter((x) => x.tools).map((x) => x.label);
        return [h('h1', {}, mode === 'direct' ? 'Your models' : 'Your accounts'),
          mode === 'local' ? h('div', {}, h('p', {}, 'Agents sign in with your own accounts, in a terminal on this computer:'),
            h('pre', { class: 'card-detail' }, 'claude          (Claude Code: sign in with your Claude account)\ncodex login     (Codex: your ChatGPT account)\npi              (Pi: then /login)'),
            h('p', { class: 'muted' }, agents.length ? 'Found here: ' + agents.join(', ') + '.' : 'None found yet: install them with npm (see the guide), then press Detect.'),
            button('Detect again', { icon: 'refresh', onclick: async () => { await api.post('/api/v1/backends/refresh'); render(); } })) : null,
          h('p', {}, 'Local models (Ollama, LM Studio, llama.cpp) and API keys are added in the next step or later in Settings › Models & accounts.')];
      },
      async () => [h('h1', {}, 'Models'), h('p', { class: 'muted' }, 'Add an API key or a local model now, or skip this step.'),
        button('Open Models & accounts after setup', { icon: 'ai', onclick: () => { state.afterWizard = '#/settings/models'; toast('It opens when you finish.'); } }),
        h('p', { class: 'muted small-text' }, 'Keys are stored in the system keyring (or the encrypted file on a server), never in a file you share.')],
      async () => [h('h1', {}, 'Ready'), h('p', {}, mode === 'remote' ? 'Pair this app with your server to see its chats.'
        : 'Start a chat. Agents ask before acting outside the allowed folders, and always before sending anything away (e-mail, pushes, uploads).'),
      h('p', { class: 'muted' }, 'Press F1 at any time for the keyboard shortcuts.')],
    ];
    async function render() {
      put(panel, h('div', { class: 'wizard-steps' }, steps.map((_, i) => h('span', { class: i <= step ? 'on' : '' }))),
        ...(await steps[step]()),
        h('div', { class: 'dialog-actions', style: { padding: '14px 0 0' } },
          step ? button('Back', { onclick: () => { step--; render(); } }) : null,
          button('Skip setup', { kind: 'ghost', onclick: finish }),
          step < steps.length - 1 ? button('Next', { kind: 'primary', onclick: () => { step++; render(); } })
            : button('Start', { kind: 'primary', icon: 'check', onclick: async () => { await finish(); if (state.afterWizard) location.hash = state.afterWizard; } })));
      const next = panel.querySelector('.btn.primary');
      if (next) next.focus();
    }
    render();
  });
}
