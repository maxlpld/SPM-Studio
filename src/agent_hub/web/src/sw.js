// Service worker: keeps the interface available offline (the shell; data comes from the engine) and shows
// web push notifications (approval cards, finished runs, reminders). tools/build_web.py fills VERSION and ASSETS.
const VERSION = 'dev';
const ASSETS = ['/', '/index.html'];
const CACHE = 'agent-hub-' + VERSION;

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(CACHE).then((c) => c.addAll(ASSETS)).then(() => self.skipWaiting()).catch(() => self.skipWaiting()));
});

self.addEventListener('activate', (event) => {
  event.waitUntil(caches.keys().then((keys) => Promise.all(keys.filter((k) => k.startsWith('agent-hub-') && k !== CACHE)
    .map((k) => caches.delete(k)))).then(() => self.clients.claim()));
});

self.addEventListener('fetch', (event) => {
  const url = new URL(event.request.url);
  if (event.request.method !== 'GET' || url.origin !== location.origin || url.pathname.startsWith('/api/')) return;
  event.respondWith(fetch(event.request).then((resp) => {
    if (resp.ok && VERSION !== 'dev') {
      const copy = resp.clone();
      caches.open(CACHE).then((c) => c.put(event.request, copy));
    }
    return resp;
  }).catch(() => caches.match(event.request).then((hit) => hit || caches.match('/index.html'))));
});

self.addEventListener('push', (event) => {
  let data = {};
  try { data = event.data ? event.data.json() : {}; } catch { data = { title: 'Agent Hub', body: event.data ? event.data.text() : '' }; }
  const chat = data.data && data.data.chat;
  event.waitUntil(self.registration.showNotification(data.title || 'Agent Hub', {
    body: data.body || '', tag: (data.kind || 'hub') + (chat ? ':' + chat : ''), renotify: data.kind === 'approval',
    icon: '/img/icon-192.png', badge: '/img/icon-192.png',
    data: { open: chat ? '#/chat/' + chat : data.kind === 'reminder' ? '#/calendar' : '#/' },
  }));
});

self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  const target = (event.notification.data && event.notification.data.open) || '#/';
  event.waitUntil(self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then((wins) => {
    for (const w of wins) { w.postMessage({ open: target }); return w.focus(); }
    return self.clients.openWindow('/' + target);
  }));
});
