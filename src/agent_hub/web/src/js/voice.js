// Browser microphone → 16 kHz mono 16-bit PCM, sent to the engine for transcription (offline Vosk or the
// cloud service the user allowed). Works on the iPhone (Safari) as well; nothing is uploaded elsewhere.
export class Recorder {
  async start() {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      throw new Error('This browser gives no microphone access here (it needs HTTPS, e.g. through Tailscale Serve).');
    }
    this.stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true } })
      .catch(() => { throw new Error('Microphone access was refused.'); });
    const Ctx = window.AudioContext || window.webkitAudioContext;
    this.ctx = new Ctx();
    this.rate = this.ctx.sampleRate;
    this.chunks = [];
    const source = this.ctx.createMediaStreamSource(this.stream);
    this.node = this.ctx.createScriptProcessor(4096, 1, 1);
    this.node.onaudioprocess = (e) => this.chunks.push(new Float32Array(e.inputBuffer.getChannelData(0)));
    source.connect(this.node);
    this.node.connect(this.ctx.destination);
  }

  stop() {
    try { this.node.disconnect(); } catch {}
    try { this.stream.getTracks().forEach((t) => t.stop()); } catch {}
    try { this.ctx.close(); } catch {}
    return toPcm16(this.chunks || [], this.rate || 16000, 16000);
  }
}

export function toPcm16(chunks, from, to) {
  const total = chunks.reduce((n, c) => n + c.length, 0);
  const input = new Float32Array(total);
  let o = 0;
  for (const c of chunks) { input.set(c, o); o += c.length; }
  const ratio = from / to;
  const n = Math.floor(total / ratio);
  const out = new Int16Array(n);
  for (let i = 0; i < n; i++) {
    const start = Math.floor(i * ratio);
    const end = Math.min(total, Math.floor((i + 1) * ratio));
    let sum = 0;
    for (let j = start; j < end; j++) sum += input[j];
    const v = Math.max(-1, Math.min(1, sum / Math.max(1, end - start)));
    out[i] = v < 0 ? v * 0x8000 : v * 0x7fff;
  }
  return new Uint8Array(out.buffer);
}
