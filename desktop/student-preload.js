// Speech shim: replaces Chrome's Web Speech API (unavailable in Electron) with
// MediaRecorder + Groq Whisper (transcribed in the main process).
const { ipcRenderer } = require('electron');
let hasKey = false;
try { hasKey = !!ipcRenderer.sendSync('stt-available'); } catch (e) {}

if (!hasKey) {
  try { delete window.SpeechRecognition; } catch (e) {}
  try { delete window.webkitSpeechRecognition; } catch (e) {}
  try { window.SpeechRecognition = undefined; window.webkitSpeechRecognition = undefined; } catch (e) {}
} else {
  class ShimRecognition {
    constructor() {
      this.lang = 'en-IN'; this.continuous = false; this.interimResults = false; this.maxAlternatives = 1;
      this.onresult = null; this.onend = null; this.onerror = null; this.onstart = null;
      this._rec = null; this._stream = null; this._chunks = []; this._ended = false; this._aborted = false; this._starting = false;
    }
    _end() { if (this._ended) return; this._ended = true; this._release(); try { this.onend && this.onend({}); } catch (e) {} }
    _err(code) { try { this.onerror && this.onerror({ error: code }); } catch (e) {} this._end(); }
    _release() { try { this._stream && this._stream.getTracks().forEach(t => t.stop()); } catch (e) {} this._stream = null; }
    async start() {
      this._ended = false; this._aborted = false; this._chunks = []; this._starting = true;
      try {
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        this._starting = false;
        if (this._aborted) { stream.getTracks().forEach(t => t.stop()); return this._end(); }
        this._stream = stream;
        const rec = new MediaRecorder(stream, { mimeType: 'audio/webm' });
        this._rec = rec;
        rec.ondataavailable = ev => { if (ev.data && ev.data.size) this._chunks.push(ev.data); };
        rec.onstop = () => this._finish();
        rec.start();
        try { this.onstart && this.onstart({}); } catch (e) {}
      } catch (e) {
        this._starting = false;
        this._err(e && e.name === 'NotAllowedError' ? 'not-allowed' : 'audio-capture');
      }
    }
    stop() {
      if (this._rec && this._rec.state !== 'inactive') { try { this._rec.stop(); } catch (e) { this._end(); } }
      else if (this._starting) { this._aborted = true; }
      else this._end();
    }
    abort() {
      this._aborted = true;
      if (this._rec && this._rec.state !== 'inactive') { try { this._rec.stop(); } catch (e) { this._end(); } }
      else this._end();
    }
    async _finish() {
      this._release();
      if (this._aborted) return this._end();
      try {
        const blob = new Blob(this._chunks, { type: 'audio/webm' });
        if (blob.size < 1000) return this._end();
        const bytes = new Uint8Array(await blob.arrayBuffer());
        const text = await ipcRenderer.invoke('stt', { lang: this.lang, bytes });
        if (this._aborted) return this._end();
        if (text) {
          const alt = { transcript: text, confidence: 0.9 };
          const result = [alt]; result.isFinal = true; result.item = i => result[i];
          const results = [result]; results.item = i => results[i];
          try { this.onresult && this.onresult({ resultIndex: 0, results }); } catch (e) {}
        }
        this._end();
      } catch (e) {
        this._err('network');
      }
    }
    addEventListener() {} removeEventListener() {}
  }
  window.SpeechRecognition = ShimRecognition;
  window.webkitSpeechRecognition = ShimRecognition;
}
