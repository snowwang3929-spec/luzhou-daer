// ==========================================
// 泸州大贰 - Web Audio 轻音效引擎（支持离线缓存 WAV + 合成回退）
// ==========================================

const SOUND_EVENTS = [
  'select',
  'draw',
  'discard',
  'chi',
  'peng',
  'zhao',
  'long',
  'baopai',
  'hu',
  'pass',
];

const FALLBACK_TONES = {
  select: [[660, 0.035]],
  draw: [[520, 0.04]],
  discard: [[420, 0.045]],
  pass: [[360, 0.04]],
  chi: [[587, 0.055], [740, 0.065]],
  peng: [[659, 0.06], [880, 0.075]],
  zhao: [[523, 0.055], [659, 0.055], [988, 0.09]],
  long: [[440, 0.055], [587, 0.055], [880, 0.1]],
  baopai: [[784, 0.07], [1046, 0.11]],
  hu: [[523, 0.065], [659, 0.065], [784, 0.07], [1046, 0.15]],
};

export class SoundEngine {
  constructor(enabled = true) {
    this.enabled = Boolean(enabled);
    this.ctx = null;
    this.buffers = new Map();
    this._preloading = false;
  }

  _ensureContext() {
    if (!this.ctx) {
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      if (AudioCtx) {
        this.ctx = new AudioCtx();
      }
    }
    if (this.ctx && this.ctx.state === 'suspended') {
      this.ctx.resume().catch(() => {});
    }
    return this.ctx;
  }

  unlock() {
    const ctx = this._ensureContext();
    if (ctx && !this._preloading) {
      this._preloading = true;
      this.preloadAll();
    }
  }

  async preloadAll() {
    const ctx = this._ensureContext();
    if (!ctx) return;
    await Promise.allSettled(
      SOUND_EVENTS.map(async (name) => {
        if (this.buffers.has(name)) return;
        try {
          const resp = await fetch(`./sounds/${name}.wav`);
          if (!resp.ok) return;
          const arr = await resp.arrayBuffer();
          const buf = await ctx.decodeAudioData(arr);
          this.buffers.set(name, buf);
        } catch {
          // 缺失或解码失败时走合成提示音
        }
      })
    );
  }

  play(eventName) {
    if (!this.enabled) return;
    const ctx = this._ensureContext();
    if (!ctx) return;

    const buffer = this.buffers.get(eventName);
    if (buffer) {
      try {
        const src = ctx.createBufferSource();
        src.buffer = buffer;
        src.connect(ctx.destination);
        src.start(0);
        return;
      } catch {
        // fallback below
      }
    }

    const tones = FALLBACK_TONES[eventName];
    if (!tones) return;
    let t = ctx.currentTime;
    for (const [freq, dur] of tones) {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = 'triangle';
      osc.frequency.setValueAtTime(freq, t);
      gain.gain.setValueAtTime(0.08, t);
      gain.gain.exponentialRampToValueAtTime(0.001, t + dur);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(t);
      osc.stop(t + dur);
      t += dur + 0.01;
    }
  }
}
