// The exam list (/exams, round 56): the page around lobby_logic.js. It turns keys, taps and the words
// Wispr Flow types (or Chrome hears while Esc, or space in a space-bar exam, is held) into steps, and
// speaks each line in the exam's language: the server's Tamil voice when there is one, else the
// browser's. The steps themselves, and every line, are in lobby_logic.js.
import "./say_as.js"; // how the voices say "Ezhuthu" (speech only)
import { Speaker, BrowserSTT } from "./voice.js";
import { createLobby } from "./lobby_logic.js";
import { HOME } from "./prompts_ta.js";
const WAKE = HOME.wake;

const $ = (id) => document.getElementById(id);
const debug = new URLSearchParams(location.search).get("debug") === "1";
const sp = new Speaker();
const box = $("said");
const STEP = {
  name: { en: "Step 2 of 5 · Who are you?", ta: "படி 2 / 5 · நீங்கள் யார்?" },
  confirm: { en: "Step 2 of 5 · Who are you?", ta: "படி 2 / 5 · நீங்கள் யார்?" },
  sound: { en: "Step 3 of 5 · Sound check", ta: "படி 3 / 5 · ஒலிச் சோதனை" },
  heard: { en: "Step 3 of 5 · Sound check", ta: "படி 3 / 5 · ஒலிச் சோதனை" },
  ready: { en: "Step 4 of 5 · Instructions", ta: "படி 4 / 5 · வழிமுறைகள்" },
  countdown: { en: "Step 5 of 5 · Starting", ta: "படி 5 / 5 · தொடங்குகிறது" },
  gone: { en: "Step 5 of 5 · Starting", ta: "படி 5 / 5 · தொடங்குகிறது" },
  list: { en: "Step 1 of 5 · Choose your exam", ta: "படி 1 / 5 · தேர்வைத் தேர்ந்தெடுங்கள்" },
};

function platformKey() {
  const p = (navigator.userAgentData && navigator.userAgentData.platform) || navigator.platform || "";
  return /mac/i.test(p) ? "mac" : /win/i.test(p) ? "windows" : "other";
}

let speechReady = null; // the voices and the server's voice setting, once
function voiceReady() {
  if (!speechReady) {
    speechReady = (async () => {
      try {
        const cfg = await (await fetch("/api/config")).json();
        sp.server = !!(cfg.tts && cfg.tts !== "browser");
      } catch (_) { sp.server = false; }
      await sp.ready;
    })();
  }
  return speechReady;
}

const io = {
  platform: platformKey(),
  async speak(line, lang) {
    await voiceReady();
    sp.lang = lang === "en" ? "en" : "ta";
    try { await sp.speak(line); } catch (_) { /* the line is on screen */ }
  },
  async api(method, path, body, token) {
    let r;
    try {
      r = await fetch(path, {
        method,
        headers: { ...(body ? { "Content-Type": "application/json" } : {}), ...(token ? { "X-Session-Token": token } : {}) },
        body: body ? JSON.stringify(body) : undefined,
      });
    } catch (_) {
      throw {}; // no answer at all: the lobby says so
    }
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw { status: r.status, detail: typeof j.detail === "string" ? j.detail : "" };
    return j;
  },
  go(url) {
    location.href = url + (debug ? (url.includes("?") ? "&" : "?") + "debug=1" : "");
  },
  handoff(sid) {
    try { sessionStorage.setItem("ezhuthu:handoff", JSON.stringify({ sid, at: Date.now() })); } catch (_) { /* a key starts it */ }
  },
  // the sound check and the instructions take the place of the exam page's practice round for this student
  practised(student) {
    const who = (student || "").trim().toLowerCase().replace(/\s+/g, " ");
    const k = who ? `ezhuthu:prefs:${who}` : "ezhuthu:prefs";
    try {
      const prefs = JSON.parse(localStorage.getItem(k) || "{}") || {};
      localStorage.setItem(k, JSON.stringify({ ...prefs, practiced: true }));
    } catch (_) { /* private mode: the exam page offers its practice round */ }
  },
  wait: (ms) => new Promise((r) => setTimeout(r, ms)),
  show(state, line, lang) {
    document.body.dataset.state = state;
    document.documentElement.lang = lang;
    const text = lang === "en" ? line.en : line.ta;
    // the instructions (step 4) are long: on screen, one point per sentence; the voice reads the same words
    let pts = state === "ready" ? text.split(/(?<=[.?!।])\s+(?=\S)/).filter((p) => p.trim()) : [];
    if (/^(good|நல்லது)\.?$/i.test(pts[0] || "")) pts = pts.slice(1); // "Good." needs no line of its own
    if (/^here is your exam\.?$/i.test(pts[0] || "") && pts[1]) pts = [`Here is your exam: ${pts[1]}`, ...pts.slice(2)];
    if (pts.length > 2) {
      const ul = document.createElement("ul");
      ul.className = "points";
      for (const p of pts) {
        const li = document.createElement("li");
        const m = p.match(/^(.*?:)\s*(.+?,.+?)\.?$/); // "While you write, you can say: a, b, and c."
        if (m && li !== null && !/^here is your exam/i.test(p)) {
          li.append(m[1] + " ");
          for (const c of m[2].split(/,\s*(?:and\s+|மற்றும்\s+)?/)) {
            const k = document.createElement("span");
            k.className = "say-chip";
            k.textContent = c.trim();
            li.append(k, " ");
          }
        } else li.textContent = p;
        ul.append(li);
      }
      $("now").replaceChildren(ul);
    } else {
      $("now").textContent = text;
    }
    $("now").lang = lang;
    const st = STEP[state];
    $("step").hidden = !st;
    if (st) $("step").textContent = st[lang === "en" ? "en" : "ta"];
    drawList();
    $("skip").hidden = !lobby.canSkip();
  },
};

const lobby = createLobby(io);
$("skip").addEventListener("click", () => lobby.skip());
if (debug) window.__lobby = lobby;

function drawList() {
  const ol = $("list");
  const showList = ["idle", "list", "loading"].includes(lobby.state);
  ol.hidden = !showList && !lobby.exam;
  $("none").hidden = !["idle-none", "none"].includes(lobby.state);
  const items = lobby.exam ? [lobby.exam] : lobby.exams;
  ol.replaceChildren(...items.map((e) => {
    const i = lobby.exams.indexOf(e) + 1;
    const b = document.createElement("button");
    b.type = "button";
    b.className = lobby.exam ? "on" : "";
    b.lang = e.lang;
    const f = e.lang === "en"
      ? `${e.questions} questions · ${e.marks} marks · ${e.minutes ? e.minutes + " minutes" : "no time limit"} · English`
      : `${e.questions} கேள்விகள் · ${e.marks} மதிப்பெண்கள் · ${e.minutes ? e.minutes + " நிமிடங்கள்" : "நேர வரம்பு இல்லை"} · தமிழ்`;
    b.append(Object.assign(document.createElement("span"), { className: "n", textContent: String(i) }),
      Object.assign(document.createElement("span"), { className: "t", textContent: e.title }),
      Object.assign(document.createElement("span"), { className: "f", textContent: f }));
    b.addEventListener("click", (ev) => {
      ev.stopPropagation();
      if (!lobby.exam) lobby.key(String(i));
      box.focus();
    });
    const li = document.createElement("li");
    li.append(b);
    return li;
  }));
  // how to speak, once the exam (and so its way of answering) is known
  const ex = lobby.exam;
  const key = io.platform === "mac" ? "fn" : io.platform === "windows" ? "Ctrl + Windows" : "";
  $("how").textContent = ex && ex.input === "voice"
    ? (ex.lang === "en" ? "Hold the space bar, speak, and let go." : "ஸ்பேஸ் பட்டனை அழுத்திப் பிடித்தபடி பேசி, விடுங்கள்.")
    : ex && ex.lang === "ta" ? `Wispr Flow விசையை${key ? ` (${key})` : ""} அழுத்திப் பிடித்தபடி பேசி, விடுங்கள். (Esc: Chrome பேச்சு)`
      : `Hold your Wispr Flow key${key ? ` (${key})` : ""}, speak, and let go. Or hold Esc to use Chrome's speech.`;
}

// ---------------------------------------------------------------- words in
let settle = null;
let dropUntil = 0; // a key that picked something may be followed by Wispr's "." for it: dropped
function take(text) {
  clearTimeout(settle);
  settle = null;
  box.value = "";
  if (Date.now() < dropUntil) return;
  const t = text.trim();
  if (!/[\p{L}\p{N}]/u.test(t)) return; // only punctuation
  $("heard").textContent = `“${t}”`;
  lobby.said(t);
}
box.addEventListener("input", () => {
  clearTimeout(settle);
  if (!box.value.trim()) return;
  settle = setTimeout(() => take(box.value), 1000); // Wispr puts the words in at once; a typist pauses
});

// Chrome's own speech while a key is held (Esc always; space when the exam is answered with the space bar)
let stt = null;
let holding = null;
const holdKey = () => (lobby.exam && lobby.exam.input === "voice" && !["list", "idle"].includes(lobby.state) ? "Space" : "Escape");
async function startHold(code) {
  if (holding || !BrowserSTT.available()) return;
  holding = code;
  sp.cancel();
  try {
    stt = new BrowserSTT(lobby.lang === "en" ? "en-IN" : "ta-IN");
    stt.start();
  } catch (_) { holding = null; stt = null; }
}
async function stopHold() {
  if (!holding || !stt) { holding = null; return; }
  holding = null;
  const r = await stt.stop();
  stt = null;
  if (r && r.text) take(r.text);
}

// ---------------------------------------------------------------- keys and taps
const NAV = new Set(["Tab", "Shift", "Control", "Alt", "Meta", "CapsLock", "Insert", "NumLock", "ContextMenu", "Fn",
  "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "Home", "End", "PageUp", "PageDown"]);
window.addEventListener("keydown", (e) => {
  if (e.repeat || NAV.has(e.key)) return;
  if (e.metaKey || e.ctrlKey || e.altKey) { // a paste (Wispr) goes into the box
    if (e.key.toLowerCase() === "v" && document.activeElement !== box) box.focus();
    return;
  }
  if (e.code === holdKey()) { e.preventDefault(); startHold(e.code); return; }
  if (lobby.state === "idle" || lobby.state === "idle-none") {
    // the first key: browsers let the page speak only now. A digit picks at once; a letter is
    // probably Wispr typing, so it lands in the box and the list is read meanwhile.
    if (/^[1-9]$/.test(e.key) || e.key === "Enter" || e.key === " ") { e.preventDefault(); dropUntil = Date.now() + 400; lobby.key(e.key); }
    else lobby.wake();
    if (document.activeElement !== box) box.focus();
    return;
  }
  if (e.key === "Enter") {
    e.preventDefault();
    if (box.value.trim()) take(box.value);
    else lobby.key("Enter");
    return;
  }
  // in the list, a number key picks at once (when nothing is being typed)
  if (lobby.state === "list" && /^[1-9]$/.test(e.key) && !box.value.trim()) {
    e.preventDefault();
    dropUntil = Date.now() + 400;
    lobby.key(e.key);
    return;
  }
  if (e.key.length === 1 && document.activeElement !== box) box.focus(); // typing lands in the box
}, true);
window.addEventListener("keyup", (e) => {
  if (holding && e.code === holding) { e.preventDefault(); stopHold(); }
}, true);
window.addEventListener("pointerdown", (e) => {
  if (e.target.closest && e.target.closest("a, button, textarea")) {
    if (lobby.state === "idle" || lobby.state === "idle-none") lobby.wake();
    return;
  }
  lobby.wake();
  box.focus();
});

// The voice-first start: the first key (above) reads the exams. Without one, 5 seconds after the page
// opens it reads them by itself when the student has already pressed or tapped something here or on
// the page before (Chrome keeps that across the redirect from /), and says nothing until a key otherwise.
const woke = () => !!(navigator.userActivation && navigator.userActivation.hasBeenActive);
const wakeLine = $("wake");
lobby.start().then(() => {
  drawList();
  box.focus();
  const idle = () => lobby.state === "idle" || lobby.state === "idle-none";
  if (new URLSearchParams(location.search).get("awake") === "1" && woke() && idle()) lobby.wake();
  setTimeout(() => { if (idle() && woke()) lobby.wake(); }, 5000);
  // the wake line is announced once the page is ready (a live region speaks changes, not what was there at load)
  if (idle()) wakeLine.replaceChildren(WAKE.en + " · ", Object.assign(document.createElement("span"), { lang: "ta", textContent: WAKE.ta }));
});
