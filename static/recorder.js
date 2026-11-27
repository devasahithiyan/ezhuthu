// Records the microphone and encodes 16 kHz mono 16-bit WAV in the browser
// (the format the Wispr API expects), so the server needs no audio tools.

const TARGET_RATE = 16000;
const MAX_SECONDS = 60;
const ROLLING_SECONDS = 90;

export class WavRecorder {
  async init() {
    if (this.ctx) return;
    this.stream = await navigator.mediaDevices.getUserMedia({
      audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    });
    this.ctx = new (window.AudioContext || window.webkitAudioContext)();
    this.source = this.ctx.createMediaStreamSource(this.stream);
    this.node = this.ctx.createScriptProcessor(4096, 1, 1);
    this.chunks = [];
    this.recording = false;
    this.node.onaudioprocess = (e) => {
      if (!this.recording || this.held) return; // held: the app itself is speaking
      this.chunks.push(new Float32Array(e.inputBuffer.getChannelData(0)));
      if (this.rolling) {
        // keep only the most recent ROLLING_SECONDS so memory and uploads stay small
        while (this.chunks.length > 1 && this.length() / this.ctx.sampleRate > ROLLING_SECONDS) {
          this.chunks.shift();
        }
      } else if (this.length() / this.ctx.sampleRate > MAX_SECONDS) this.recording = false;
    };
    this.source.connect(this.node);
    this.node.connect(this.ctx.destination);
  }

  length() {
    return this.chunks.reduce((n, c) => n + c.length, 0);
  }

  async start() {
    await this.init();
    if (this.ctx.state === "suspended") await this.ctx.resume();
    this.chunks = [];
    this.recording = true;
  }

  // Wispr Flow app mode: the app cannot see when the Wispr key is pressed, so it records
  // continuously and cuts the audio each time an utterance arrives.
  async startRolling() {
    await this.start();
    this.rolling = true;
  }

  // Audio since the previous cut (at most ROLLING_SECONDS); recording continues.
  cut() {
    const out = this.stop();
    this.chunks = [];
    this.recording = true;
    return out;
  }

  // Returns {wav (base64), seconds, rms}. rms lets the app treat near-silence as "not heard".
  stop() {
    this.recording = false;
    const n = this.length();
    const all = new Float32Array(n);
    let off = 0;
    for (const c of this.chunks) {
      all.set(c, off);
      off += c.length;
    }
    const pcm = downsample(all, this.ctx.sampleRate, TARGET_RATE);
    let sum = 0;
    for (const v of pcm) sum += v * v;
    return {
      wav: toBase64(encodeWav(pcm, TARGET_RATE)),
      seconds: pcm.length / TARGET_RATE,
      rms: Math.sqrt(sum / Math.max(1, pcm.length)),
    };
  }
}

function downsample(buf, from, to) {
  if (from === to) return buf;
  const ratio = from / to;
  const out = new Float32Array(Math.floor(buf.length / ratio));
  for (let i = 0; i < out.length; i++) {
    // average the source samples that fall into this output sample (simple low-pass)
    const start = Math.floor(i * ratio);
    const end = Math.min(buf.length, Math.floor((i + 1) * ratio));
    let s = 0;
    for (let j = start; j < end; j++) s += buf[j];
    out[i] = s / Math.max(1, end - start);
  }
  return out;
}

function encodeWav(samples, rate) {
  const buf = new ArrayBuffer(44 + samples.length * 2);
  const v = new DataView(buf);
  const str = (o, s) => [...s].forEach((ch, i) => v.setUint8(o + i, ch.charCodeAt(0)));
  str(0, "RIFF");
  v.setUint32(4, 36 + samples.length * 2, true);
  str(8, "WAVE");
  str(12, "fmt ");
  v.setUint32(16, 16, true);
  v.setUint16(20, 1, true); // PCM
  v.setUint16(22, 1, true); // mono
  v.setUint32(24, rate, true);
  v.setUint32(28, rate * 2, true);
  v.setUint16(32, 2, true);
  v.setUint16(34, 16, true);
  str(36, "data");
  v.setUint32(40, samples.length * 2, true);
  for (let i = 0; i < samples.length; i++) {
    const s = Math.max(-1, Math.min(1, samples[i]));
    v.setInt16(44 + i * 2, s < 0 ? s * 0x8000 : s * 0x7fff, true);
  }
  return buf;
}

function toBase64(buf) {
  const bytes = new Uint8Array(buf);
  let bin = "";
  for (let i = 0; i < bytes.length; i += 0x8000) {
    bin += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
  }
  return btoa(bin);
}

// Short audio cues so a blind user always knows the state without speech.
let beepCtx;
export function beep(freq = 880, ms = 120, times = 1) {
  beepCtx = beepCtx || new (window.AudioContext || window.webkitAudioContext)();
  for (let k = 0; k < times; k++) {
    const t = beepCtx.currentTime + k * (ms / 1000 + 0.06);
    const o = beepCtx.createOscillator();
    const g = beepCtx.createGain();
    o.frequency.value = freq;
    g.gain.setValueAtTime(0.0001, t);
    g.gain.exponentialRampToValueAtTime(0.25, t + 0.01);
    g.gain.exponentialRampToValueAtTime(0.0001, t + ms / 1000);
    o.connect(g).connect(beepCtx.destination);
    o.start(t);
    o.stop(t + ms / 1000 + 0.02);
  }
}
