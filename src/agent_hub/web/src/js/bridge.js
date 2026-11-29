// Host bridge: inside the Agent Hub app window or SPM Studio's panel (Qt WebEngine), a QWebChannel object
// "host" gives native features — docking / detach / re-dock, native file pickers, the active scan as context,
// theme colours, desktop notifications. In a browser or on the iPhone the bridge is absent and the web
// equivalents are used (file input, Notification / web push).

let host = null;
const listeners = [];

export function bridge() { return host; }
export function onBridge(fn) { if (host) fn(host); else listeners.push(fn); }

export function initBridge() {
  return new Promise((resolve) => {
    const transport = window.qt && window.qt.webChannelTransport;
    if (!transport || typeof window.QWebChannel !== 'function') { resolve(null); return; }
    // eslint-disable-next-line no-new
    new window.QWebChannel(transport, (channel) => {
      host = channel.objects.host || null;
      if (host) listeners.splice(0).forEach((fn) => fn(host));
      resolve(host);
    });
    setTimeout(() => resolve(host), 1500);
  });
}

// Qt slots answer through a callback; this turns them into promises.
export function call(name, ...args) {
  return new Promise((resolve) => {
    if (!host || typeof host[name] !== 'function') { resolve(undefined); return; }
    host[name](...args, (value) => resolve(value));
  });
}

export function applyHostTheme(json) {
  let t;
  try { t = typeof json === 'string' ? JSON.parse(json) : json; } catch { return; }
  if (!t) return;
  const root = document.documentElement;
  const map = { window: '--window', surface: '--surface', surface_alt: '--surface-alt', border: '--border', text: '--text',
    muted: '--muted', subtle: '--subtle', accent: '--accent', accent_fg: '--accent-fg', selection: '--selection',
    warning: '--warning', error: '--error', success: '--success', hub_user_bubble: '--user-bubble',
    hub_code_bg: '--code-bg', hub_composer_bg: '--composer', hub_sidebar_bg: '--sidebar' };
  for (const [k, v] of Object.entries(map)) if (t[k]) root.style.setProperty(v, t[k]);
  if (t.font_family) root.style.setProperty('--font', `"${t.font_family}", system-ui, sans-serif`);
  if (t.font_size) root.style.setProperty('--font-size', `${t.font_size}px`);
  if (t.dark !== undefined) root.dataset.theme = t.dark ? 'dark' : 'light';
}
