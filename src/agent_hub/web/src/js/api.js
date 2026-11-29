// Agent Hub client: REST calls with the device token, and one WebSocket event stream that resumes after a
// disconnection from the last sequence number it saw (the engine replays what was missed, or asks to resync).

const TOKEN_KEY = 'agent-hub-token';
const ENGINE_KEY = 'agent-hub-engine';

function safeGet(key) { try { return localStorage.getItem(key) || ''; } catch { return ''; } }
function safeSet(key, value) { try { value ? localStorage.setItem(key, value) : localStorage.removeItem(key); } catch {} }

export class ApiError extends Error {
  constructor(status, message) { super(message); this.status = status; }
}

export class Client extends EventTarget {
  constructor(base = '') {
    super();
    this.base = (base || safeGet(ENGINE_KEY) || '').replace(/\/$/, '');
    this.token = safeGet(TOKEN_KEY);
    this.epoch = '';
    this.seq = 0;
    this.ws = null;
    this.connected = false;
    this.retry = 0;
    this.closedByUs = false;
  }

  setToken(token) { this.token = token || ''; safeSet(TOKEN_KEY, this.token); }
  setBase(base) { this.base = (base || '').replace(/\/$/, ''); safeSet(ENGINE_KEY, this.base); }

  async request(method, path, body, opts = {}) {
    const headers = {};
    if (this.token) headers.Authorization = 'Bearer ' + this.token;
    let data;
    if (body instanceof Blob || body instanceof ArrayBuffer || body instanceof Uint8Array) {
      headers['Content-Type'] = opts.type || 'application/octet-stream';
      data = body;
    } else if (body !== undefined) {
      headers['Content-Type'] = 'application/json';
      data = JSON.stringify(body);
    }
    let resp;
    try {
      resp = await fetch(this.base + path, { method, headers, body: data, cache: 'no-store' });
    } catch (err) {
      throw new ApiError(0, 'The engine cannot be reached.');
    }
    if (opts.raw) {
      if (!resp.ok) throw new ApiError(resp.status, (await resp.json().catch(() => ({}))).error || resp.statusText);
      return resp;
    }
    const json = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      if (resp.status === 401) this.dispatchEvent(new CustomEvent('unauthorized'));
      throw new ApiError(resp.status, json.error || resp.statusText);
    }
    return json;
  }
  get(p) { return this.request('GET', p); }
  post(p, b = {}) { return this.request('POST', p, b); }
  put(p, b = {}) { return this.request('PUT', p, b); }
  patch(p, b = {}) { return this.request('PATCH', p, b); }
  del(p) { return this.request('DELETE', p); }

  // ---- event stream
  connect() {
    this.closedByUs = false;
    const url = (this.base || location.origin).replace(/^http/, 'ws') + '/api/v1/stream';
    let ws;
    try { ws = new WebSocket(url); } catch { return this._again(); }
    this.ws = ws;
    ws.onopen = () => ws.send(JSON.stringify({ type: 'auth', token: this.token, since: this.seq, epoch: this.epoch }));
    ws.onmessage = (msg) => {
      let e;
      try { e = JSON.parse(msg.data); } catch { return; }
      if (e.type === 'hello') {
        const resync = e.resync || (this.epoch && this.epoch !== e.epoch);
        this.epoch = e.epoch;
        this.retry = 0;
        this.connected = true;
        if (resync) this.seq = e.seq;
        this.dispatchEvent(new CustomEvent('status', { detail: { connected: true, resync, device: e.device } }));
        return;
      }
      if (e.type === 'error') { this.dispatchEvent(new CustomEvent('unauthorized')); return; }
      if (typeof e.seq === 'number') {
        if (e.seq <= this.seq) return;                       // already seen (replayed after a reconnect)
        this.seq = e.seq;
      }
      this.dispatchEvent(new CustomEvent('event', { detail: e }));
    };
    ws.onclose = (ev) => {
      this.connected = false;
      this.dispatchEvent(new CustomEvent('status', { detail: { connected: false } }));
      if (ev.code === 4401) { this.dispatchEvent(new CustomEvent('unauthorized')); return; }
      if (!this.closedByUs) this._again();
    };
    ws.onerror = () => {};
  }
  _again() {
    this.retry = Math.min(this.retry + 1, 8);
    setTimeout(() => this.connect(), Math.min(15000, 400 * 2 ** this.retry));
  }
  close() { this.closedByUs = true; if (this.ws) this.ws.close(); }
}

export const api = new Client();
