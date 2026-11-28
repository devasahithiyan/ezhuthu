// Speaking (text-to-speech) and the browser speech-recognition fallback.
import { diag } from "./diag.js";

export class Speaker {
  constructor() {
    this.rate = 1.0;
    this.voice = null;
    this.ready = this._loadVoices();
  }

  _loadVoices() {
    return new Promise((resolve) => {
      if (!("speechSynthesis" in window)) return resolve(null);
      const pick = () => {
        const vs = speechSynthesis.getVoices();
        this.voice = vs.find((v) => v.lang && v.lang.toLowerCase().startsWith("ta")) || null;
        diag("voices", { count: vs.length, tamil: this.voice ? `${this.voice.name} (${this.voice.lang})` : "none" });
        resolve(this.voice);
      };
      if (speechSynthesis.getVoices().length) pick();
      else {
        speechSynthesis.onvoiceschanged = pick;
        setTimeout(pick, 1500); // some browsers never fire the event
      }
    });
  }

  get hasTamil() {
    return !!this.voice;
  }

  // Speak the Tamil text with a Tamil voice. If the device has no Tamil voice,
  // speak the English gloss instead so the user is never left in silence.
  speak(line) {
    this.cancel();
    if (!("speechSynthesis" in window)) return Promise.resolve();
    return new Promise((resolve) => {
      const text = this.voice ? line.ta : line.en;
      const u = new SpeechSynthesisUtterance(text);
      if (this.voice) {
        u.voice = this.voice;
        u.lang = this.voice.lang;
      } else u.lang = "en-IN";
      u.rate = this.rate;
      // Chrome sometimes never fires onend (and drops utterances that are garbage-collected),
      // which would freeze the exam. Keep a reference and add a watchdog.
      this.current = u;
      this.speaking = true;
      let done = false;
      const finish = () => {
        if (done) return;
        done = true;
        this.speaking = false;
        clearTimeout(watchdog);
        resolve();
      };
      const started = performance.now();
      const watchdog = setTimeout(() => {
        diag("tts_watchdog", { text_len: text.length, speaking: speechSynthesis.speaking, pending: speechSynthesis.pending });
        finish();
      }, 4000 + (text.length * 150) / this.rate);
      u.onstart = () => diag("tts_start", { voice: u.voice ? u.voice.name : u.lang, after_ms: Math.round(performance.now() - started) });
      u.onend = () => { diag("tts_end", { ms: Math.round(performance.now() - started) }); finish(); };
      u.onerror = (e) => { diag("tts_error", { error: e.error }); finish(); };
      diag("tts_queue", { voice: u.voice ? u.voice.name : u.lang, text_len: text.length, paused: speechSynthesis.paused });
      this._finish = finish;
      speechSynthesis.speak(u);
    });
  }

  cancel() {
    if ("speechSynthesis" in window) speechSynthesis.cancel();
    if (this._finish) this._finish(); // release anyone awaiting the interrupted line
  }

  adjust(delta) {
    this.rate = Math.min(1.4, Math.max(0.6, Math.round((this.rate + delta) * 10) / 10));
    return this.rate;
  }
}

// Chrome's built-in recognition (needs no key). Used when WISPR_API_KEY is not set,
// or if Wispr stops working mid-exam.
export class BrowserSTT {
  static available() {
    return !!(window.SpeechRecognition || window.webkitSpeechRecognition);
  }

  constructor(lang = "ta-IN") {
    const R = window.SpeechRecognition || window.webkitSpeechRecognition;
    this.rec = new R();
    this.rec.lang = lang;
    this.rec.continuous = true;
    this.rec.interimResults = false;
    this.rec.maxAlternatives = 1;
    this.parts = [];
    this.rec.onresult = (e) => {
      for (let i = e.resultIndex; i < e.results.length; i++) {
        if (e.results[i].isFinal) this.parts.push(e.results[i][0].transcript);
      }
    };
  }

  start() {
    this.parts = [];
    this._done = new Promise((resolve) => {
      this.rec.onend = () => resolve(this.parts.join(" ").trim());
      this.rec.onerror = (e) => {
        this.error = e.error;
        diag("stt_error", { error: e.error });
      };
    });
    this.error = null;
    try {
      this.rec.start();
    } catch (e) {
      // already running (a quick double press): stop and let the caller retry
      try { this.rec.abort(); } catch (_) { /* ignore */ }
      throw e;
    }
  }

  async stop() {
    try {
      this.rec.stop();
    } catch (_) {
      /* already stopped */
    }
    // Chrome occasionally never fires onend: never let that freeze the exam.
    const timeout = new Promise((r) => setTimeout(() => r(this.parts.join(" ").trim()), 4000));
    const text = await Promise.race([this._done, timeout]);
    return { text, error: this.error, engine: "browser" };
  }
}
