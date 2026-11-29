// Web push on this device: the service worker subscribes with the engine's VAPID key; the engine then sends
// encrypted notifications for approval cards, finished runs and reminders. On the iPhone this works once the
// web app is added to the home screen (iOS 16.4 or later).
import { api } from './api.js';

function keyBytes(b64) {
  const s = atob(b64.replace(/-/g, '+').replace(/_/g, '/') + '='.repeat((4 - (b64.length % 4)) % 4));
  return Uint8Array.from(s, (c) => c.charCodeAt(0));
}

export async function pushState() {
  const standalone = matchMedia('(display-mode: standalone)').matches || navigator.standalone;
  if (!('serviceWorker' in navigator) || !('PushManager' in window)) {
    const ios = /iPhone|iPad/.test(navigator.userAgent);
    return { supported: false, text: ios && !standalone ? 'On the iPhone, first add this page to the home screen (Share › Add to Home Screen), then open it from there.'
      : 'This browser has no web push here (it needs HTTPS — the Tailscale address — or this is the desktop window, which shows its own notifications).' };
  }
  const key = await api.get('/api/v1/push/key').catch(() => ({ available: false }));
  if (!key.available) return { supported: false, text: 'The engine cannot send push notifications: ' + (key.reason || 'unavailable') };
  const reg = await navigator.serviceWorker.ready;
  const sub = await reg.pushManager.getSubscription();
  return { supported: true, subscribed: !!sub, text: sub ? 'Notifications are on for this device.' : 'Notifications are off for this device.' };
}

export async function subscribePush() {
  const perm = await Notification.requestPermission();
  if (perm !== 'granted') throw new Error('Notifications were not allowed.');
  const { key } = await api.get('/api/v1/push/key');
  const reg = await navigator.serviceWorker.ready;
  const sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(key) });
  await api.post('/api/v1/push/subscribe', { subscription: sub.toJSON() });
}

export async function unsubscribePush() {
  const reg = await navigator.serviceWorker.ready;
  const sub = await reg.pushManager.getSubscription();
  if (sub) await sub.unsubscribe();
  await api.del('/api/v1/push/subscribe');
}
