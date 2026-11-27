// Speaking (text-to-speech) and the browser speech-recognition fallback.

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
      const u = new SpeechSynthesisUtterance(this.voice ? line.ta : line.en);
      if (this.voice) {
        u.voice = this.voice;
        u.lang = this.voice.lang;
      } else u.lang = "en-IN";
      u.rate = this.rate;
      u.onend = u.onerror = () => resolve();
      speechSynthesis.speak(u);
    });
  }

  cancel() {
    if ("speechSynthesis" in window) speechSynthesis.cancel();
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
      };
    });
    this.error = null;
    this.rec.start();
  }

  async stop() {
    try {
      this.rec.stop();
    } catch (_) {
      /* already stopped */
    }
    const text = await this._done;
    return { text, error: this.error, engine: "browser" };
  }
}
