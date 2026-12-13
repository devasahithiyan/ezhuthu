// Speaking (text-to-speech) and the browser speech-recognition fallback.
import { diag } from "./diag.js";

export class Speaker {
  // Time limits so a slow network or a stuck audio element never freezes the voice.
  static URGENT_MS = 12000; // a line the student is waiting to hear
  static BACKGROUND_MS = 30000; // prefetch
  static START_MS = 8000; // audio that never starts playing
  static TAIL_MS = 3000; // audio that plays but never reports its end
  // The server's voice (Sarvam, pre-made at normal pace) is slow for a student who listens all day, so it is
  // played this much faster in the browser, pitch kept. The student's own speed (faster/slower) multiplies it.
  // The server is always asked for normal pace: that is the speed its pre-made lines are made at, so a student
  // who sets another speed still hears the same voice (a different pace used to fall back to the default voice).
  static SERVER_SPEED = 1.35;

  constructor() {
    this.rate = 1.0;
    this.voice = null;
    this.server = false; // set true when the server can make the audio (see app/tts.py)
    this.lang = "ta"; // exam language: "ta" or "en"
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
    return this.server || !!this.voice;
  }

  // Speak a line. Preferred: Tamil audio made on the server and played as a sound file
  // (Chrome on macOS cannot speak Tamil script with the system voice; it only says "comma").
  // Fallback: the browser's own voice, in Tamil if it has one, else the English gloss.
  async speak(line) {
    this.cancel();
    if (this.server) {
      const ok = await this._speakServer(this.lang === "en" ? line.en : line.ta);
      if (ok) return;
      diag("tts_server_fallback", {});
    }
    return this._speakBrowser(line);
  }

  // Split a line into short pieces at sentence marks and colons. Each piece is made separately,
  // so fixed openings ("நான் கேட்டது.", "வாக்கியம் 2:") come straight from cache and start at once
  // while the student's own sentence is still being made.
  static pieces(text) {
    const parts = (text || "").match(/[^.?!:।]+[.?!:।]*/g) || [];
    const out = [];
    for (const p of parts.map((x) => x.trim()).filter(Boolean)) {
      // keep decimals like 9.8 together with their sentence
      if (out.length && /\d$/.test(out[out.length - 1].replace(/[.]$/, "")) && /^\d/.test(p)) out[out.length - 1] += p;
      else out.push(p);
    }
    return out;
  }

  // At most 2 audio downloads at once, spoken lines before background prefetch. The browser
  // allows only 6 connections to the server: a long question split into many pieces must never
  // make the student's next command wait in line behind it.
  _slot(urgent) {
    this.waiting = this.waiting || [];
    this.active = this.active || 0;
    if (this.active < 2) { this.active++; return Promise.resolve(); }
    return new Promise((resolve) => (urgent ? this.waiting.unshift(resolve) : this.waiting.push(resolve)));
  }

  _release() {
    const next = this.waiting.shift();
    if (next) next(); else this.active--;
  }

  // Fetch one piece of audio (memory cache, then server). Returns a Blob or null.
  _audio(piece, urgent = true) {
    this.cache = this.cache || new Map();
    const key = `${this.lang}|${piece}`;
    if (this.cache.has(key)) return this.cache.get(key);
    const job = this._slot(urgent).then(() => {
      const ctl = new AbortController();
      const timer = setTimeout(() => ctl.abort(), urgent ? Speaker.URGENT_MS : Speaker.BACKGROUND_MS);
      return fetch("/api/tts", {
        method: "POST", headers: { "Content-Type": "application/json" }, signal: ctl.signal,
        body: JSON.stringify({ text: piece, rate: 1.0, lang: this.lang }),
      }).then(async (r) => {
        // the body counts too: a stalled download is aborted by the same timer
        if (r.status === 204) { this.server = false; return null; }
        if (r.status !== 200) return null;
        return r.blob();
      }).finally(() => { clearTimeout(timer); this._release(); });
    }).catch(() => null);
    this.cache.set(key, job);
    job.then((b) => { if (!b) this.cache.delete(key); });
    if (this.cache.size > 400) this.cache.delete(this.cache.keys().next().value);
    return job;
  }

  // Make the audio for lines ahead of time (most-used first), a few pieces at a time in the
  // background so the server is never flooded, without playing anything.
  async prefetch(texts, parallel = 2) {
    const queue = [];
    for (const text of texts) for (const p of Speaker.pieces(text)) if (!queue.includes(p)) queue.push(p);
    const worker = async () => {
      while (queue.length && this.server) await this._audio(queue.shift(), false);
    };
    await Promise.all(Array.from({ length: parallel }, worker));
  }

  async _speakServer(text) {
    const gen = (this._gen = (this._gen || 0) + 1);
    const pieces = Speaker.pieces(text);
    if (!pieces.length) return true;
    const t0 = performance.now();
    const jobs = pieces.map((p) => this._audio(p)); // all pieces are made in parallel
    // cancel() releases a line that is still loading
    const cancelled = new Promise((r) => { this._wake = () => r(null); });
    this.speaking = true;
    let first = true;
    try {
      for (let i = 0; i < jobs.length; i++) {
        let timer;
        const blob = await Promise.race([jobs[i], cancelled,
          new Promise((r) => { timer = setTimeout(() => r(null), Speaker.URGENT_MS); })]);
        clearTimeout(timer);
        if (gen !== this._gen) return true; // cancelled: stay silent
        if (!blob) {
          if (i === 0) { this.speaking = false; return false; } // nothing playable: use the browser voice
          // a middle piece failed: say the rest with the browser voice rather than skip it
          const rest = pieces.slice(i).join(" ");
          diag("tts_server_fallback", { at: i });
          this.speaking = false;
          await this._speakBrowser({ ta: rest, en: rest });
          return true;
        }
        if (first) {
          diag("tts_first_audio", { ms: Math.round(performance.now() - t0), pieces: pieces.length, text_len: text.length });
          first = false;
        }
        const ok = await this._play(blob, gen);
        if (!ok) { this.speaking = false; return i > 0; }
      }
      diag("tts_end", { ms: Math.round(performance.now() - t0), engine: "server", pieces: pieces.length });
      return true;
    } finally {
      if (gen === this._gen) this.speaking = false;
    }
  }

  _play(blob, gen) {
    return new Promise((resolve) => {
      if (gen !== this._gen) return resolve(true);
      const url = URL.createObjectURL(blob);
      const audio = new Audio(url);
      audio.preservesPitch = true;
      audio.defaultPlaybackRate = audio.playbackRate = Math.min(2, Speaker.SERVER_SPEED * this.rate);
      this.audio = audio;
      let done = false;
      let startGuard = null;
      let endGuard = null;
      const finish = (ok) => {
        if (done) return;
        done = true;
        clearTimeout(startGuard);
        clearTimeout(endGuard);
        setTimeout(() => URL.revokeObjectURL(url), 2000); // a line fading out still reads it
        if (this.audio === audio) this.audio = null;
        this.audible = false;
        resolve(ok);
      };
      this._finish = () => { if (this._fading !== audio) audio.pause(); finish(true); };
      // never freeze on audio that does not start, or that plays but never reports its end
      startGuard = setTimeout(() => { diag("tts_error", { error: "never started" }); audio.pause(); finish(false); }, Speaker.START_MS);
      audio.onplaying = () => {
        this.audible = true;
        clearTimeout(startGuard);
        if (Number.isFinite(audio.duration) && !endGuard) {
          endGuard = setTimeout(() => { audio.pause(); finish(true); },
            (audio.duration / (audio.playbackRate || 1)) * 1000 + Speaker.TAIL_MS);
        }
      };
      audio.onended = () => finish(true);
      audio.onerror = () => { diag("tts_error", { error: "audio element", engine: "server" }); finish(false); };
      audio.play().catch((e) => { diag("tts_error", { error: e.name, engine: "server" }); finish(false); });
    });
  }

  _speakBrowser(line) {
    if (!("speechSynthesis" in window)) return Promise.resolve();
    return new Promise((resolve) => {
      const tamil = this.voice && this.lang !== "en";
      const text = tamil ? line.ta : line.en;
      const u = new SpeechSynthesisUtterance(text);
      if (tamil) {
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
        this.audible = false;
        clearTimeout(watchdog);
        resolve();
      };
      const started = performance.now();
      const watchdog = setTimeout(() => {
        diag("tts_watchdog", { text_len: text.length, speaking: speechSynthesis.speaking, pending: speechSynthesis.pending });
        finish();
      }, 4000 + (text.length * 150) / this.rate);
      u.onstart = () => this._startedBrowser(u, started) || diag("tts_start", { voice: u.voice ? u.voice.name : u.lang, after_ms: Math.round(performance.now() - started) });
      u.onend = () => { diag("tts_end", { ms: Math.round(performance.now() - started) }); finish(); };
      u.onerror = (e) => { diag("tts_error", { error: e.error }); finish(); };
      diag("tts_queue", { voice: u.voice ? u.voice.name : u.lang, text_len: text.length, paused: speechSynthesis.paused });
      this._finish = finish;
      speechSynthesis.speak(u);
    });
  }

  _startedBrowser() { this.audible = true; return false; }

  cancel() {
    this.audible = false;
    this._gen = (this._gen || 0) + 1; // a server line still loading must not start playing
    if (this._wake) { const w = this._wake; this._wake = null; w(); }
    if (this.audio) this.audio.pause();
    if ("speechSynthesis" in window) speechSynthesis.cancel();
    if (this._finish) this._finish(); // release anyone awaiting the interrupted line
  }

  // Stop gracefully: the line playing now fades out over fadeMs instead of stopping mid-syllable,
  // while everything else (lines still loading or queued, the browser voice) stops at once and
  // anyone awaiting the line is released at once.
  stop(fadeMs = 0) {
    const a = this.audio;
    if (!fadeMs || !a || a.paused || a.ended) { this.cancel(); return; }
    const vol = a.volume;
    const t0 = performance.now();
    this._fading = a;
    this.audio = null; // cancel() must not pause it: it fades
    this.cancel();
    const step = () => {
      const k = 1 - (performance.now() - t0) / fadeMs;
      if (k <= 0 || a.paused) { a.pause(); a.volume = vol; if (this._fading === a) this._fading = null; return; }
      a.volume = Math.max(0, Math.min(1, vol * k));
      setTimeout(step, 15);
    };
    step();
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
