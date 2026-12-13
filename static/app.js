// Ezhuthu exam flow: a voice-only state machine, designed for a student who cannot see the screen.
// States: welcome -> answer <-> edit -> payload -> confirm -> ... -> finished
//
// Every step is spoken; every utterance is acknowledged with a tone; every change is read back
// and confirmed with yes/no; the student can always say "help" (உதவி) or "status" (நிலை).

import { P, COMMAND_WORDS, HOME } from "./prompts_ta.js";
import { Speaker, BrowserSTT } from "./voice.js";
import { WavRecorder, beep, cue, setCues } from "./recorder.js";
import { diag, setSession, flush as flushDiag } from "./diag.js";
import { createPhotos } from "./exam_photos.js";

const $ = (id) => document.getElementById(id);
const speaker = new Speaker();
const recorder = new WavRecorder();

const S = {
  cfg: null,
  paper: null,
  sid: null,
  token: null,
  state: "welcome",
  q: 0,
  answers: [],
  history: [], // per question: stack of sentence snapshots for undo (mirrors the server replay)
  cursor: [], // per question: the sentence the student last heard or changed ("this" sentence)
  events: [], // audit log; words are referenced by server utterance id, never sent here
  pending: null, // action waiting for yes/no, or for the payload sentence
  fails: 0,
  deadline: 0,
  warnedPts: new Set(), // time announcements already made (see warnPoints)
  input: "wispr-app", // "wispr-app": Wispr Flow types into a box; "voice": hold space or the button
  sttMode: "browser", // engine for hold-to-talk: "wispr-api" (server key) or "browser" (Chrome)
  browserStt: null,
  lastAudio: null,
  rolling: false,
  listening: false,
  busy: false,
  ready: false,
  begun: false,
  welcomed: false,
  appSpeech: [],
  lang: "ta", // exam language: "ta" or "en" (set by the teacher)
  choices: {}, // question index -> chosen option (for "choose" questions)
  flags: new Set(), // 1-based question numbers the student flagged to come back to
  prefs: loadPrefs("ezhuthu:prefs"), // replaced by the student's own once the session is known
};

// ---------------------------------------------------------------- remembered settings
// The student's own settings stay on this device across exams: speaking speed, short or full
// read-backs, sound cues, and stopping the app by speaking. School laptops are shared, so when
// the teacher typed the student's name or roll number the settings belong to that student;
// otherwise to the device.
let PREFS_KEY = "ezhuthu:prefs";
function loadPrefs(key = PREFS_KEY) {
  const d = { rate: 1.0, readback: null, cues: true, voiceInterrupt: true, textScale: 1 };
  try { return { ...d, ...JSON.parse(localStorage.getItem(key) || "{}") }; } catch (_) { return d; }
}
function usePrefsFor(student) {
  const who = (student || "").trim().toLowerCase().replace(/\s+/g, " ");
  PREFS_KEY = who ? `ezhuthu:prefs:${who}` : "ezhuthu:prefs";
  S.prefs = loadPrefs(PREFS_KEY);
}
function savePref(k, v) {
  S.prefs[k] = v;
  try { localStorage.setItem(PREFS_KEY, JSON.stringify(S.prefs)); } catch (_) { /* private mode */ }
  renderPrefs();
}
// every question and option text of the paper, in both languages (see stripLeadingEcho)
const paperTexts = () => (S.paper ? S.paper.questions.flatMap((q) =>
  [q.text_ta, q.text_en, ...((q.options || []).flatMap((o) => [o.ta, o.en]))].filter(Boolean)) : []);
const emptyList = () => S.answers.map((a, i) => (a.length ? null : i + 1)).filter((x) => x !== null);
function saveFlags() {
  try { localStorage.setItem(`ezhuthu:${S.sid}:flags`, JSON.stringify([...S.flags])); } catch (_) { /* off */ }
}

// The question in the exam's language, and the line as it is spoken in that language.
const qText = (q) => (S.lang === "en" ? q.text_en || q.text_ta : q.text_ta || q.text_en) || "";
const qType = (q) => (q && q.type) || "short";
const optTexts = (q) => ((q && q.options) || []).map((o) => (S.lang === "en" ? o.en : o.ta));
// the same options in the other language, when the paper has them all: "acid" on a Tamil paper
const altOptTexts = (q) => {
  const alt = ((q && q.options) || []).map((o) => (S.lang === "en" ? o.ta : o.en) || "");
  return alt.length && alt.every(Boolean) ? alt : [];
};
const oneAnswer = (q) => ["choose", "blank"].includes(qType(q)); // a new answer replaces the old one
const spoken = (line) => (S.lang === "en" ? line.en : line.ta) || line.en || line.ta || "";

// ---------------------------------------------------------------- api
async function api(path, body, timeoutMs = 15000, background = false) {
  const headers = { "Content-Type": "application/json" };
  if (S.token) headers["X-Session-Token"] = S.token;
  // never wait forever on flaky school Wi-Fi: a stalled request becomes a spoken error
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), timeoutMs);
  if (!background) { inflight++; document.body.classList.add("working"); }
  try {
    const r = await fetch(path, body === undefined ? { headers, signal: ctl.signal } : {
      method: "POST", headers, body: JSON.stringify(body), signal: ctl.signal,
    });
    if (!r.ok) {
      const err = new Error(`${path} ${r.status}: ${await r.text()}`);
      err.status = r.status;
      throw err;
    }
    return await r.json();
  } catch (e) {
    diag("api_error", { path, status: e.status || 0, message: String(e.message).slice(0, 120) });
    if (e.status) throw e;
    const err = new Error(`${path}: ${e.name === "AbortError" ? "timed out" : e.message}`);
    err.status = 0;
    throw err;
  } finally {
    clearTimeout(timer);
    if (!background && --inflight === 0) document.body.classList.remove("working");
  }
}

// "Still working": a soft tick every 3 s, but ONLY while a request is waiting and the app is
// silent, so it can never be confused with the "your turn" tone.
let inflight = 0;
setInterval(() => {
  if (inflight > 0 && !speaker.speaking && S.ready && S.state !== "finished" &&
      Date.now() - (S.lastTurnTone || 0) > 3000) cue("tick");
}, 3000);

// ---------------------------------------------------------------- output
// Lines are spoken in order, never cutting each other off. When the student starts talking
// (hush), everything still queued is dropped.
let sayChain = Promise.resolve();
let sayGen = 0;
let sayQueued = 0;

const waiting = []; // lines queued but not yet started (so a cut-off can be replayed)
let nowLine = null; // the line being spoken
function say(line) {
  const gen = sayGen;
  sayQueued++;
  waiting.push(line);
  clearTimeout(turnTimer);
  sayChain = sayChain.then(async () => {
    sayQueued--;
    const i = waiting.indexOf(line);
    if (i >= 0) waiting.splice(i, 1);
    if (gen !== sayGen) return;
    nowLine = line;
    try { await speakNow(line); } finally { if (nowLine === line) nowLine = null; }
  });
  return sayChain;
}

// The "your turn" tone plays once, 700 ms after the app has gone quiet AND finished handling the
// step (not busy, nothing queued). A line that follows within that time cancels it.
let turnTimer = null;
function scheduleTurnTone() {
  clearTimeout(turnTimer);
  turnTimer = setTimeout(() => {
    if (S.ready && S.state !== "finished" && !S.busy && sayQueued === 0 && !speaker.speaking) {
      S.lastTurnTone = Date.now();
      cue("turn");
    }
  }, 700);
}

function hush(fadeMs = 0) {
  // keep what was cut off, so "repeat" can bring it back
  const cut = [nowLine, ...waiting].filter(Boolean);
  if (cut.length) { S.cut = cut; S.cutTurn = S.turns || 0; }
  waiting.length = 0;
  nowLine = null;
  sayGen++;
  speaker.stop(fadeMs);
}

// ---------------------------------------------------------------- interrupting the app
// The student can stop the app talking at any time, without waiting for it to finish:
// 1. any key press (Wispr's Ctrl+Win shortcut on Windows included; a Mac's fn key is not
//    visible to browsers, so on a Mac the microphone does it);
// 2. speaking: while the app talks, the microphone first learns how loud the app's own voice
//    leaks into it, then stops the app when it hears something clearly louder for ~1/3 s.
// "repeat" brings back anything that was cut off.
// The voice fades out over INTERRUPT_FADE_MS rather than stopping mid-syllable. A modifier key
// (Option, Ctrl, Cmd, fn: the keys a dictation shortcut is made of) stops it with no beep, so the
// beep is not recorded into the dictation that key is starting.
const INTERRUPT_FADE_MS = 150;
const SHORTCUT_KEYS = new Set(["Alt", "AltGraph", "Control", "Meta", "Fn", "FnLock", "Shift", "OS", "Hyper", "Super"]);
function interrupt(how, key) {
  if (!speaker.speaking && sayQueued === 0) return;
  diag("barge_in", { how });
  hush(INTERRUPT_FADE_MS);
  if (!SHORTCUT_KEYS.has(key)) cue("stop"); // a cut sounds different from a line that finished
}
const barge = { n: 0, base: 0, loud: 0 };
recorder.onLevel = (lvl) => {
  // only while sound is actually coming out (not while a line is still loading)
  if (!speaker.audible || !S.prefs.voiceInterrupt) { barge.n = 0; barge.base = 0; barge.loud = 0; return; }
  barge.n++;
  if (barge.n <= 6) { barge.base = Math.max(barge.base, lvl); return; } // ~0.5 s: learn the leak
  if (lvl > Math.max(barge.base * 4, 0.05)) barge.loud++;
  else { barge.loud = 0; barge.base = Math.max(barge.base * 0.98, lvl); } // keep learning the app's own level
  if (barge.loud >= 4) { barge.loud = 0; barge.n = 0; interrupt("voice"); } // ~1/3 s of clearly louder sound
};
document.addEventListener("keydown", (e) => {
  if (!S.begun || e.repeat) return;
  if (speaker.speaking || sayQueued > 0) interrupt("key:" + (e.key.length === 1 ? "char" : e.key), e.key);
}, true);

async function speakNow(line) {
  clearTimeout(turnTimer);
  $("said-ta").textContent = S.lang === "en" ? line.en : line.ta;
  $("said-en").textContent = S.lang === "en" ? "" : line.en;
  const li = document.createElement("li");
  li.textContent = line.en;
  $("log").prepend(li);
  // remember what the app says for echo removal (see stripLeadingEcho), but never read-backs of
  // the student's own words: repeating your own sentence must not be mistaken for an echo
  // (practice prompts ask the student to repeat them, so they are never treated as echo either)
  if (!line.noEcho) S.appSpeech.push(S.lang === "en" || !speaker.hasTamil ? line.en : line.ta);
  S.lastLineStudent = !!line.student;
  recorder.held = true; // do not keep the app's own voice in the student's recordings
  document.body.classList.add("speaking");
  try {
    await speaker.speak(line);
  } finally {
    document.body.classList.remove("speaking");
    recorder.held = false;
    S.lastSpeechEnd = Date.now();
  }
  scheduleTurnTone();
}

function setState(st) {
  if (S.state !== st) diag("state", { from: S.state, to: st, q: S.q + 1 });
  S.state = st;
  const skipBtn = $("skip-practice");
  if (skipBtn) skipBtn.hidden = st !== "practice" || !S.practice;
  const labels = S.lang === "en" ? {
    welcome: "Press any key to begin", answer: "Your turn: speak your answer", edit: "Say what to change",
    payload: "Say the new words", confirm: "Say yes or no", finished: "Submitted", practice: "Practice: nothing is recorded",
  } : {
    welcome: "தொடங்க ஒரு விசையை அழுத்துங்கள்", answer: "உங்கள் முறை: விடையைச் சொல்லுங்கள்", edit: "என்ன மாற்ற வேண்டும்?",
    payload: "புதிய சொற்களைச் சொல்லுங்கள்", confirm: "ஆமாம் அல்லது இல்லை", finished: "சமர்ப்பிக்கப்பட்டது", practice: "பயிற்சி: எதுவும் பதிவாகாது",
  };
  $("state").textContent = labels[st] || st;
  const key = S.input === "wispr-app" ? (platformKey() === "mac" ? "fn" : "Wispr key") : "space";
  $("status-hint").textContent = ["answer", "payload", "confirm", "edit", "practice"].includes(st)
    ? (S.lang === "en" ? `hold ${key}, speak, let go` : `${key} விசையை அழுத்திப் பேசுங்கள்`) : "";
  document.body.dataset.state = st;
}

function render() {
  if (!S.paper) return;
  if (S.state === "finished") return renderFinished();
  const q = S.paper.questions[S.q];
  const sec = (S.paper.sections || []).find((x) => x.id === q.section);
  $("qnum").textContent = S.lang === "en"
    ? `Question ${S.q + 1} of ${S.paper.questions.length} · ${q.marks} ${q.marks === 1 ? "mark" : "marks"}${sec ? " · " + sec.title_en : ""}`
    : `கேள்வி ${S.q + 1} / ${S.paper.questions.length} · ${q.marks} மதிப்பெண்${sec ? " · " + sec.title_ta : ""}`;
  $("qta").textContent = qText(q).replace(/_{3,}/g, "______");
  $("qen").textContent = S.lang === "en" ? "" : q.text_en || "";
  const qo = $("qopts");
  qo.innerHTML = "";
  optTexts(q).forEach((o, k) => {
    const li = document.createElement("li");
    li.innerHTML = `<b>${LET(k)}</b>`;
    li.append(o);
    if (S.answers[S.q].length && S.choices[S.q] === k) li.className = "chosen";
    qo.appendChild(li);
  });
  const ol = $("answer");
  ol.innerHTML = "";
  for (const s of S.answers[S.q]) {
    const li = document.createElement("li");
    li.textContent = s;
    ol.appendChild(li);
  }
  $("progress").textContent =
    `${S.answers.filter((a) => a.length).length}/${S.answers.length} answered`;
  if (S.flags.has(S.q + 1)) $("qnum").append(Object.assign(document.createElement("span"),
    { className: "flag-badge", textContent: S.lang === "en" ? "⚑ flagged" : "⚑ குறியிட்டது" }));
  renderDots();
  renderPaper();
}

// One dot per question: filled = answered, ⚑ = flagged, ring = the question you are on.
function renderDots() {
  const ol = $("dots");
  if (!ol || !S.paper) return;
  ol.innerHTML = "";
  S.paper.questions.forEach((_, i) => {
    const li = document.createElement("li");
    li.textContent = i + 1;
    li.className = [S.answers[i] && S.answers[i].length ? "done" : "", S.flags.has(i + 1) ? "flagged" : "",
      i === S.q && S.state !== "finished" ? "cur" : ""].filter(Boolean).join(" ");
    li.title = `Question ${i + 1}${S.answers[i] && S.answers[i].length ? ", answered" : ", no answer yet"}${S.flags.has(i + 1) ? ", flagged" : ""}`;
    ol.appendChild(li);
  });
}

// The settings panel mirrors the spoken commands (slower / faster, brief / full) and adds the
// two switches that have no voice command. Everything is remembered on this device.
function renderPrefs() {
  if (!$("pref-rate")) return;
  $("pref-rate").textContent = `${speaker.rate.toFixed(1)}×`;
  $("pref-size").textContent = `${Math.round(textScale() * 100)}%`;
  $("pref-readback").checked = S.readback !== "brief";
  $("pref-cues").checked = !!S.prefs.cues;
  $("pref-voice").checked = !!S.prefs.voiceInterrupt;
}
// low-vision students: the whole student screen scales (everything is sized in rem)
const textScale = () => Math.min(2, Math.max(1, Number(S.prefs.textScale) || 1));
function applyTextScale() { document.documentElement.style.fontSize = `${18 * textScale()}px`; }
function wirePrefs() {
  const size = (d) => { savePref("textScale", Math.round(Math.min(2, Math.max(1, textScale() + d)) * 100) / 100); applyTextScale(); };
  $("pref-smaller").addEventListener("click", () => size(-0.25));
  $("pref-bigger").addEventListener("click", () => size(+0.25));
  applyTextScale();
  const step = (d) => { savePref("rate", speaker.adjust(d)); };
  $("pref-slower").addEventListener("click", () => step(-0.2));
  $("pref-faster").addEventListener("click", () => step(+0.2));
  $("pref-readback").addEventListener("change", (e) => {
    S.readback = e.target.checked ? "full" : "brief";
    try { localStorage.setItem(`ezhuthu:${S.sid}:readback`, S.readback); } catch (_) { /* off */ }
    renderPrefs();
  });
  $("pref-cues").addEventListener("change", (e) => { setCues(e.target.checked); savePref("cues", e.target.checked); });
  $("pref-voice").addEventListener("change", (e) => savePref("voiceInterrupt", e.target.checked));
  renderPrefs();
}

// After submitting: the card becomes a summary; the filled paper stays below.
function renderFinished() {
  const total = S.answers.length;
  const answered = S.answers.filter((a) => a.length).length;
  const words = S.answers.flat().join(" ").split(/\s+/).filter(Boolean).length;
  $("qnum").textContent = S.lang === "en" ? "Exam submitted" : "தேர்வு சமர்ப்பிக்கப்பட்டது";
  $("qta").textContent = S.lang === "en" ? `${answered} of ${total} questions answered · ${words} words`
    : `${total} கேள்விகளில் ${answered} க்கு விடை · ${words} சொற்கள்`;
  $("qen").textContent = "";
  $("qopts").innerHTML = "";
  $("answer").innerHTML = "";
  $("progress").textContent = `${answered}/${total} answered`;
  renderDots();
  renderPaper();
}

// The whole question paper, as printed, with the student's answers in handwriting: words inside
// the blanks, the chosen option circled, sentences on ruled lines. Read by sighted invigilators;
// the student hears everything.
const esc = (t) => String(t).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const LET = (k) => (S.lang === "en" ? ["A", "B", "C", "D", "E", "F"] : ["அ", "ஆ", "இ", "ஈ", "உ", "ஊ"])[k] ?? String(k + 1);

function renderPaper() {
  const box = $("paper-view");
  if (!box || !S.paper) return;
  const secs = S.paper.sections && S.paper.sections.length ? S.paper.sections : [{ id: undefined, title_ta: "", title_en: "" }];
  const total = S.paper.questions.reduce((a, q) => a + (q.marks || 0), 0);
  let html = `<header class="qp-head"><p class="qp-title">${esc(S.lang === "en" ? S.paper.title_en || S.paper.title : S.paper.title)}</p>` +
    `<p class="qp-meta">${S.minutes ? `${S.lang === "en" ? "Time" : "நேரம்"}: ${S.minutes} ${S.lang === "en" ? "min" : "நிமிடம்"} · ` : ""}` +
    `${S.lang === "en" ? "Total marks" : "மொத்த மதிப்பெண்கள்"}: ${total}</p></header>`;
  for (const sec of secs) {
    const qs = S.paper.questions.map((q, i) => [q, i]).filter(([q]) => q.section === sec.id);
    if (!qs.length) continue;
    if (sec.title_ta || sec.title_en) html += `<h3 class="qp-sec">${esc(S.lang === "en" ? sec.title_en : sec.title_ta)}</h3>`;
    for (const [q, i] of qs) {
      const ans = S.answers[i] || [];
      const type = qType(q);
      let body;
      if (type === "blank") {
        // the words the paper already prints after the blank ("degrees Celsius") are not repeated
        let word = ans.join(" ").replace(/[.?!।]+$/, "");
        const after = (qText(q).split(/_{3,}/)[1] || "").toLowerCase().replace(/[^\p{L}\p{N}\s]/gu, " ").split(/\s+/).filter(Boolean);
        const toks = word.split(/\s+/);
        for (let k = Math.min(after.length, toks.length - 1); k > 0; k--) {
          const tail = toks.slice(-k).join(" ").toLowerCase().replace(/[^\p{L}\p{N}\s]/gu, " ").split(/\s+/).filter(Boolean);
          if (tail.join(" ") === after.slice(0, tail.length).join(" ") && tail.length === k) { word = toks.slice(0, -k).join(" "); break; }
        }
        const filled = word ? `<span class="hw fill">${esc(word)}</span>` : `<span class="gap"></span>`;
        body = `<p class="qp-q">${esc(qText(q)).replace(/_{3,}/, filled)}</p>`;
      } else if (type === "choose") {
        const k = S.choices[i];
        body = `<p class="qp-q">${esc(qText(q))}</p><ol class="qp-opts">` + optTexts(q).map((o, j) =>
          `<li class="${ans.length && k === j ? "chosen" : ""}"><span class="let">(${LET(j)})</span> ${esc(o)}</li>`).join("") + "</ol>" +
          (ans.length && k !== undefined ? `<p class="hw ans-line">${S.lang === "en" ? "Answer" : "விடை"}: (${LET(k)}) ${esc(optTexts(q)[k])}</p>` : "");
      } else {
        const lines = Math.max(type === "long" ? 6 : 3, ans.length);
        body = `<p class="qp-q">${esc(qText(q))}</p><div class="ruled">` +
          Array.from({ length: lines }, (_, j) => `<p class="hw">${ans[j] ? esc(ans[j]) : "&nbsp;"}</p>`).join("") + "</div>";
      }
      html += `<article class="qp-item${i === S.q ? " current" : ""}"><span class="qp-n">${i + 1}.</span>` +
        `<div class="qp-body">${body}</div><span class="qp-m">(${q.marks})</span></article>`;
    }
  }
  box.innerHTML = html;
  const cur = box.querySelector(".current");
  if (cur && S.ready) cur.scrollIntoView({ block: "nearest", behavior: "smooth" });
}

// ---------------------------------------------------------------- audit + save
function log(type, extra) {
  S.events.push({ type, q: S.q, t: Date.now() / 1000, ...extra });
}

function snapshot(desc) {
  S.history[S.q].push({ snap: [...S.answers[S.q]], desc });
}

let saving = Promise.resolve();
function save(finished = false) {
  // Saves are queued so they reach the server in order.
  saving = saving.then(() => saveNow(finished));
  return saving;
}

let retryTimer = null;
// A failed save is tried again by itself every 5 seconds until it reaches the server, so a
// student on a dropped connection never has to do anything to get their answers saved.
function retryLater() {
  if (retryTimer) return;
  retryTimer = setTimeout(async () => {
    retryTimer = null;
    if (!S.saveFailed) return;
    const pending = S.submitPending;
    const r = await save(pending);
    if (pending && r && !r.failed && !r.paused && S.submitPending) {
      S.submitPending = false;
      await showFinished(r);
    } else if (pending && r && r.paused && S.submitPending) {
      // the teacher paused just then: nothing was submitted, so submit on resume
      S.submitPending = false;
      S.saveFailed = false;
      const last = S.events[S.events.length - 1];
      if (last && last.type === "finish") S.events.pop();
      setState("answer");
      S.finishPending = { timeUp: false };
    } else if (S.submitPending && Date.now() - (S.pendingSaidAt || 0) > 45000) {
      S.pendingSaidAt = Date.now();
      say(P.submitWaiting);
    }
  }, 5000);
}

async function saveNow(finished) {
  if (S.state === "finished" && !finished) return null;
  const body = { id: S.sid, paper_id: S.paper.id, answers: S.answers, events: S.events, q: S.q, finished };
  // keep a local copy first, so a failed save or a closed tab loses nothing
  try { localStorage.setItem(`ezhuthu:${S.sid}`, JSON.stringify(body)); } catch (_) { /* storage off */ }
  try {
    const r = await api("/api/session", body, 15000, true);
    if (S.saveFailed) {
      S.saveFailed = false;
      clearTimeout(retryTimer);
      retryTimer = null;
      if (!finished && S.state !== "finished") say(P.saveRecovered);
    }
    if (r.finished && !finished && S.state !== "finished") {
      // the server's clock says time is over: it has already submitted
      if (!S.timeUpSaid) { S.timeUpSaid = true; await say(P.timeUp); }
      await showFinished(r);
    }
    return r;
  } catch (e) {
    console.error(e);
    if (e.status === 409) {
      if (S.state !== "finished" || S.submitPending) {
        S.submitPending = false;
        S.saveFailed = false;
        clearTimeout(retryTimer);
        retryTimer = null;
        await showFinished(null);
      }
      return null;
    }
    if (e.status === 423) { // paused by the teacher: the local copy is kept and saved on resume
      S.unsaved = true;
      if (!S.paused) setPaused(true);
      return { paused: true };
    }
    if (e.status === 404) { // the teacher removed this exam: saving can never work again, so do not retry
      if (!S.removedSaid) { S.removedSaid = true; cue("error"); await say(P.examRemoved); }
      return null;
    }
    if (e.status === 403) { // the exam was re-opened on another computer: this page may not save
      if (!S.lockedOut) { S.lockedOut = true; cue("error"); await say(P.openedElsewhere); }
      return null;
    }
    // network failure or server trouble: keep trying by itself, tell the student once per outage
    const first = !S.saveFailed;
    S.saveFailed = true;
    retryLater();
    if (finished) return { failed: true };
    if (first) { cue("error"); await say(P.saveError); }
    return null;
  }
}

// ---------------------------------------------------------------- hold-to-talk (Chrome / Wispr API)
async function startListening() {
  if (!S.ready || S.listening || S.busy || S.state === "finished") return;
  if (S.paused) { say(P.stillPaused); return; }
  hush();
  S.listening = true;
  document.body.classList.add("listening");
  beep(880, 90);
  try {
    if (S.sttMode === "wispr-api") await recorder.start();
    else if (S.browserStt) S.browserStt.start();
    else throw new Error("no speech recognition in this browser");
  } catch (e) {
    console.error(e);
    S.listening = false;
    document.body.classList.remove("listening");
    if (e && e.name === "InvalidStateError") return; // a quick double press: just ignore it
    await say(S.browserStt ? P.micDenied : P.noStt);
  }
}

async function stopListening() {
  if (!S.listening) return;
  S.listening = false;
  document.body.classList.remove("listening");
  beep(660, 70, 2);
  S.busy = true;
  $("busy").hidden = false;
  try {
    const text = await transcribe();
    if (text !== null) await handle(text);
  } finally {
    S.busy = false;
    $("busy").hidden = true;
  }
}

// Returns the transcript, or null when the problem was already spoken to the user.
async function transcribe() {
  S.lastAudio = null;
  if (S.sttMode === "browser") {
    const r = await S.browserStt.stop();
    if (r.error === "not-allowed" || r.error === "service-not-allowed") {
      await say(P.micDenied);
      return null;
    }
    return r.text;
  }
  const rec = recorder.stop();
  if (rec.seconds < 0.6 || rec.rms < 0.004) return ""; // silence or a tap
  const q = S.paper ? S.paper.questions[S.q] : null;
  const eventId = `e${S.events.length}-${Date.now().toString(36)}`;
  const body = {
    audio: rec.wav,
    dictionary: [...(q ? q.key_terms : []), ...COMMAND_WORDS],
    before_text: S.paper ? S.answers[S.q].join(" ") : "",
    session_id: S.sid,
    event_id: eventId,
  };
  for (let attempt = 0; attempt < 2; attempt++) {
    try {
      const r = await api("/api/stt", attempt ? { ...body, session_id: null, event_id: null } : body);
      if (!attempt) S.lastAudio = `${eventId}.wav`;
      if (r.language && !["ta", "en"].includes(r.language)) {
        await say(P.wrongLang);
        return null;
      }
      return r.text;
    } catch (e) {
      console.warn("wispr api failed", e);
    }
  }
  if (BrowserSTT.available()) {
    S.sttMode = "browser";
    S.browserStt = S.browserStt || new BrowserSTT(S.lang === "en" ? "en-IN" : "ta-IN");
    $("engine").textContent = "Voice: Chrome speech (fallback)";
    await say(P.switchedToBrowser);
  } else await say(P.netError);
  return null;
}

// ---------------------------------------------------------------- Wispr Flow app input
// The student holds the Wispr Flow key and speaks; Wispr Flow types the words into #wispr-box.
// When the text stops changing for SETTLE_MS (or Enter is pressed) it becomes one utterance.
const SETTLE_MS = 600; // Wispr pastes a whole phrase at once, so a short wait is enough
let settleTimer = null;

function wireWisprBox() {
  const box = $("wispr-box");
  // Keep focus in the box so Wispr's typing always lands there, but never trap the keyboard:
  // only take focus back when it fell to nothing (Tab to other controls still works).
  const keepFocus = () => setTimeout(() => {
    if (S.input === "wispr-app" && S.state !== "finished" &&
        (document.activeElement === document.body || document.activeElement === null)) box.focus();
  }, 0);
  box.addEventListener("blur", keepFocus);
  document.addEventListener("click", keepFocus);
  // Wispr types (or pastes) wherever focus is. A screen-reader user must still be free to Tab
  // around, so focus is not trapped. Instead, any typing or paste that starts while focus is
  // elsewhere is redirected into the box before it lands, so no words are lost.
  document.addEventListener("keydown", (e) => {
    if (S.input !== "wispr-app" || S.state === "finished" || e.target === box) return;
    const paste = (e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "v";
    const typing = e.key.length === 1 && !e.metaKey && !e.ctrlKey && !e.altKey;
    const t = e.target;
    const editable = t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName));
    if ((paste || (typing && e.key !== " ")) && !editable) box.focus();
  }, true);
  box.addEventListener("focus", () => diag("box_focus", {}));
  box.addEventListener("blur", () => diag("box_blur", { now: document.activeElement ? document.activeElement.tagName : "none" }));
  box.addEventListener("input", () => {
    if (!settleTimer) diag("box_input_start", { ready: S.ready, begun: S.begun, busy: S.busy, speaking: speaker.speaking });
    // Echo is only possible if the app spoke since the student's previous utterance.
    if (!settleTimer && S.appSpeech.length) S.echoRisk = true;
    S.lastInput = Date.now();
    hush(); // the student is talking: stop the app's voice and drop queued lines
    clearTimeout(settleTimer);
    settleTimer = setTimeout(takeUtterance, SETTLE_MS);
  });
  box.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      clearTimeout(settleTimer);
      takeUtterance();
    }
  });
  if (S.input === "wispr-app") box.focus();
}

// Wispr Flow types a list or "new line" as a line break: that is a sentence break, never a space
// ("1. Light absorption⏎2. Water splitting" stays two sentences). Text without a line break is unchanged.
function flowLines(raw) {
  return String(raw || "").replace(/([^\s.?!।:;,])[ \t]*(?:\r?\n\s*)+/g, "$1. ").replace(/\s+/g, " ").trim();
}

async function takeUtterance() {
  const box = $("wispr-box");
  // A blind student cannot see "press space to begin": the first thing Wispr types
  // (e.g. "தொடங்கு") also starts the app, and is then handled as their first utterance.
  if (!S.begun) await begin();
  if (S.busy || !S.ready) {
    settleTimer = setTimeout(takeUtterance, 400); // finish the current step first
    return;
  }
  settleTimer = null;
  S.turns = (S.turns || 0) + 1; // one per utterance (see hush / "repeat")
  let text = flowLines(box.value);
  diag("utterance", { text, words: text ? text.split(" ").length : 0, state: S.state, q: S.q + 1 });
  box.value = "";
  if (!text) return;
  if (S.state === "finished") {
    if (S.submitPending) return say(P.submitWaiting);
    if (!S.closedSaid) { S.closedSaid = true; await say(P.closed); }
    return;
  }
  // If the student held the Wispr key while the app was still talking, Wispr may have typed
  // the app's own words FIRST. Only the app's fixed prompts (never read-backs of the student's
  // own answer) are compared, only a leading run of 4+ words is removed, and the student is
  // told exactly which words were removed so they can say them again if they were their own.
  let { kept, removed } = S.echoRisk ? stripLeadingEcho(text, S.appSpeech.join(" "), 4, paperTexts()) : { kept: text, removed: "" };
  // After a read-back of the student's own words, a match is an echo only if it carries the
  // app's frame words ("நான் கேட்டது", "வாக்கியம் 4", "இதை நீக்கவா"); a student restating their
  // own sentence is kept.
  // A student who starts a sentence again from its beginning ("ஒளிச்சேர்க்கை என்பது…") keeps it. An
  // echo of a read-back is its END (or the app's own instruction after it: "'அடுத்த கேள்வி' என்று
  // சொல்லுங்கள்"), which is removed, and the student is told which words were removed.
  if (removed && S.lastLineStudent) {
    const flat = (t) => String(t || "").replace(/[\s.,?!:;'"“”‘’()\-—_]/g, "").toLowerCase().replace(/[கசதப]்/g, "");
    const r = flat(removed);
    const mine = (S.answers[S.q] || []).map(flat);
    if (/(நான் கேட்டது|வாக்கியம்|நீக்கவா|சேர்க்கவா|சரியா|மாறும்|heard|Sentence)/.test(removed)) { /* the app's frame: an echo */ }
    else if (mine.some((m) => m.startsWith(r))) { kept = text; removed = ""; }
  }
  S.appSpeech = [];
  S.echoRisk = false;
  text = kept;
  // a time warning spoken while the student held the key can land in the MIDDLE of their words
  if (S.warnText && Date.now() - S.warnAt < 120_000) {
    const cut = cutInnerRun(text, S.warnText);
    if (cut.removed) { text = cut.kept; removed = removed ? `${removed} … ${cut.removed}` : cut.removed; S.warnText = null; }
  }
  if (!text) return say(P.echoRemoved(removed));
  if (S.paused) return say(P.stillPaused);
  cue("received");
  S.busy = true;
  $("busy").hidden = false;
  try {
    if (S.state === "practice") { if (S.rolling) recorder.cut(); S.lastAudio = null; } // practice is never kept
    else S.lastAudio = await uploadCut();
    if (removed) await say(P.echoRemoved(removed, text));
    await handle(text);
    // a time warning that was cut off is never lost: say it once the student's step is done
    if (S.cut && S.cutTurn >= S.turns - 1 && S.cut.some((l) => l.important)) { // cut by this turn or by "stop" in it
      S.later = [...(S.later || []), ...S.cut.filter((l) => l.important)];
      S.cut = S.cut.filter((l) => !l.important);
    }
    // ...said once the student is not in the middle of a yes/no question
    if (S.state === "finished") S.later = []; // the exam is closed: no time warnings after it
    if (S.later && S.later.length && S.state !== "confirm") {
      const imp = S.later;
      S.later = [];
      for (const l of imp) await say(l);
    }
  } finally {
    S.busy = false;
    scheduleTurnTone();
    $("busy").hidden = true;
  }
}

// Save the microphone audio since the previous utterance, as evidence behind this one.
// Awaited, so the server has the recording before the words that refer to it.
async function uploadCut() {
  if (!S.rolling) return null;
  const rec = recorder.cut();
  if (rec.seconds < 0.6 || rec.rms < 0.002) return null;
  const eventId = `e${S.events.length}-${Date.now().toString(36)}`;
  try {
    await api("/api/audio", { session_id: S.sid, event_id: eventId, audio: rec.wav });
    return `${eventId}.wav`;
  } catch (e) {
    console.warn("audio upload failed", e);
    return null;
  }
}

// The words of a fixed app line (4 or more in a row) anywhere in the text: removed.
function cutInnerRun(text, line) {
  const norm = (w) => w.replace(/[.,?!:;'"“”‘’()\-—_]/g, "").toLowerCase();
  const said = line.split(/\s+/).map(norm).filter(Boolean).join(" ");
  const ws = text.split(/\s+/);
  const nw = ws.map(norm);
  for (let k = Math.min(ws.length, 12); k >= 4; k--) {
    for (let i = 0; i + k <= ws.length; i++) {
      if (said.includes(nw.slice(i, i + k).join(" "))) {
        return { kept: [...ws.slice(0, i), ...ws.slice(i + k)].join(" ").trim(), removed: ws.slice(i, i + k).join(" ") };
      }
    }
  }
  return { kept: text, removed: "" };
}

// If the student held the Wispr key while the app was still talking, Wispr typed the END of
// what the app said, then the student's own words. So only a leading run of the transcript that
// is exactly a SUFFIX of the app's speech (4+ words) is removed. A student restating the question
// at the start of their answer is not a suffix of the app's speech, so it is kept.
function stripLeadingEcho(text, appSpeech, minRun = 4, own = []) {
  // a 2-3 word echo is enough when it carries a question frame ("இதை நீக்கவா", "சரியா")
  const FRAME = /(நீக்கவா|சேர்க்கவா|சரியா|வைக்கவா|சமர்ப்பிக்கவா)/;
  const SAME = { wispr: "விஸ்பர்", whisper: "விஸ்பர்", flow: "ஃப்ளோ", fn: "fn", one: "1", two: "2", three: "3",
    four: "4", five: "5", six: "6", seven: "7", eight: "8", nine: "9", ten: "10", marks: "mark" };
  const norm = (w) => { const x = w.replace(/[.,?!:;'"“”‘’()\-—_]/g, "").toLowerCase(); return SAME[x] || x; };
  const said = appSpeech.split(/\s+/).map(norm).filter(Boolean);
  const words = text.split(/\s+/);
  const nw = words.map(norm);
  // compared with spaces removed, so Wispr's different word splits ("அழுத்தி பேசுங்கள்" vs
  // "அழுத்திப் பேசுங்கள்") still match; ப்/க்/ச்/த் joining consonants are ignored too.
  // The echo may be ANY stretch of what the app said, not only its end: a student who holds the
  // Wispr key while a question is still being read gets the middle of the question typed first
  // (often starting or ending mid-word, which a character match still finds).
  const saidJoined = said.join("").replace(/[கசதப]்/g, "");
  // Students often restate the question ("The process of photosynthesis in plants uses..."): words
  // that are all from the paper's own question or option text are theirs to keep. An echo of the
  // app reading the question almost always carries the app's own frame too ("blank", "1 mark",
  // "Say the word..."), which is not in the paper's text.
  const ownJoined = own.map((t) => t.split(/\s+/).map(norm).join("").replace(/[கசதப]்/g, ""));
  for (let k = words.length; k >= 2; k--) {
    const head = nw.slice(0, k).join("").replace(/[கசதப]்/g, "");
    const longEnough = k >= minRun || FRAME.test(words.slice(0, k).join(" "));
    if (longEnough && head.length >= 6 && saidJoined.includes(head)) {
      if (ownJoined.some((o) => o.includes(head))) return { kept: text, removed: "" };
      return { kept: words.slice(k).join(" ").trim(), removed: words.slice(0, k).join(" ") };
    }
  }
  return { kept: text, removed: "" };
}

// ---------------------------------------------------------------- "You said" and "Understood as"
// Both lines are for sighted helpers only (screen, never spoken). They never change what the app does.
// Split a line into runs; `other` marks words in the other script than the exam's language
// (Latin on a Tamil exam, Tamil on an English exam). Digits and punctuation are never `other`.
function scriptRuns(text, lang) {
  const parts = String(text || "").match(/[A-Za-z]+(?:['’\-][A-Za-z]+)*|[\u0B80-\u0BFF]+|[^A-Za-z\u0B80-\u0BFF]+/g) || [];
  return parts.map((t) => ({ t, other: lang === "ta" ? /^[A-Za-z]/.test(t) : /^[\u0B80-\u0BFF]/.test(t) }));
}

function showHeard(text) {
  const el = $("heard");
  const runs = scriptRuns(text, S.lang);
  el.textContent = "";
  if (!runs.length) el.textContent = "—";
  for (const r of runs) {
    if (!r.other) { el.appendChild(document.createTextNode(r.t)); continue; }
    const sp = document.createElement("span");
    sp.className = "mix";
    sp.lang = S.lang === "ta" ? "en" : "ta";
    sp.textContent = r.t;
    el.appendChild(sp);
  }
  const hasTa = runs.some((r) => /^[\u0B80-\u0BFF]/.test(r.t));
  const hasEn = runs.some((r) => /^[A-Za-z]/.test(r.t));
  $("mixchip").hidden = !(hasTa && hasEn);
  $("understood").textContent = "…";
  $("understood-en").textContent = "";
}

const SENT_EN = (v) => (v.target === "last" ? "the last sentence" : `sentence ${v.n}`);
const SENT_TA = (v) => (v.target === "last" ? "கடைசி வாக்கியம்" : `வாக்கியம் ${v.n}`);
const UNDERSTOOD = {
  next: { en: "Command: next question", ta: "கட்டளை: அடுத்த கேள்வி" },
  prev: { en: "Command: previous question", ta: "கட்டளை: முந்தைய கேள்வி" },
  repeat: { en: "Command: read the question again", ta: "கட்டளை: கேள்வியை மீண்டும் படி" },
  readback: { en: "Command: read my answer", ta: "கட்டளை: என் விடையைப் படி" },
  status: { en: "Command: where am I", ta: "கட்டளை: நான் எங்கே இருக்கிறேன்" },
  time: { en: "Command: time left", ta: "கட்டளை: மீதி நேரம்" },
  help: { en: "Command: help", ta: "கட்டளை: உதவி" },
  goto: { en: (v) => (v.n === -1 ? "Command: go to the last question" : `Command: go to question ${v.n}`),
    ta: (v) => (v.n === -1 ? "கட்டளை: கடைசிக் கேள்விக்குச் செல்" : `கட்டளை: கேள்வி ${v.n}-க்குச் செல்`) },
  flag: { en: "Command: flag this question", ta: "கட்டளை: இந்தக் கேள்வியைக் குறி" },
  unflag: { en: "Command: remove the flag", ta: "கட்டளை: குறியை நீக்கு" },
  edit: { en: "Command: change a sentence", ta: "கட்டளை: வாக்கியத்தைத் திருத்து" },
  review: { en: "Command: review", ta: "கட்டளை: மறுபார்வை" },
  undo: { en: "Command: undo", ta: "கட்டளை: பழையபடி" },
  clear: { en: "Command: rewrite this answer (asks yes or no)", ta: "கட்டளை: விடையை மீண்டும் எழுது (ஆம் / இல்லை கேட்கும்)" },
  finish: { en: "Command: finish the exam (asks yes or no)", ta: "கட்டளை: தேர்வை முடி (ஆம் / இல்லை கேட்கும்)" },
  slower: { en: "Command: speak slower", ta: "கட்டளை: மெதுவாக" },
  faster: { en: "Command: speak faster", ta: "கட்டளை: வேகமாக" },
  yes: { en: "Reply: yes", ta: "பதில்: ஆம்" },
  no: { en: "Reply: no", ta: "பதில்: இல்லை" },
  edit_delete: { en: (v) => `Edit: delete ${SENT_EN(v)}`, ta: (v) => `திருத்தம்: ${SENT_TA(v)}${v.target === "last" ? "த்தை" : "-ஐ"} நீக்கு` },
  edit_replace: { en: (v) => `Edit: change ${SENT_EN(v)}`, ta: (v) => `திருத்தம்: ${SENT_TA(v)}${v.target === "last" ? "த்தை" : "-ஐ"} மாற்று` },
  edit_insert: { en: (v) => `Edit: add after ${SENT_EN(v)}`, ta: (v) => `திருத்தம்: ${SENT_TA(v)}${v.target === "last" ? "த்துக்குப்" : "-க்குப்"} பின் சேர்` },
  choice: { en: (v) => `Answer: option (${v.L})`, ta: (v) => `விடை: (${v.L})` },
  blank: { en: "Answer: written in the blank", ta: "விடை: கோடிட்ட இடத்தில் எழுதப்பட்டது" },
  written: { en: (v) => (v.b > v.a ? `Answer: sentences ${v.a}–${v.b} written` : `Answer: sentence ${v.a} written`),
    ta: (v) => (v.b > v.a ? `விடை: வாக்கியங்கள் ${v.a}–${v.b} எழுதப்பட்டன` : `விடை: வாக்கியம் ${v.a} எழுதப்பட்டது`) },
  asked: { en: "Not sure: asked you", ta: "உறுதியில்லை: உங்களிடம் கேட்டது" },
};

// Show what the app made of the words, in the exam's language (and English too on a Tamil exam).
// Display only: it never throws and never touches a decision.
function showUnderstood(key, vars = {}) {
  try {
    const row = UNDERSTOOD[key];
    const pick = (lng) => (row ? (typeof row[lng] === "function" ? row[lng](vars) : row[lng]) : "—");
    $("understood").textContent = pick(S.lang === "ta" ? "ta" : "en");
    $("understood-en").textContent = S.lang === "ta" && row ? pick("en") : "";
  } catch (_) { /* a display line must never break the exam */ }
}

// ---------------------------------------------------------------- the brain
async function handle(text) {
  S.lastText = text;
  showHeard(text);
  if (S.paused) return say(P.stillPaused); // nothing is written while the teacher has paused the exam
  if (!text || !text.trim()) {
    cue("error"); await say(P.notHeard);
    return;
  }
  const handlers = { welcome: onWelcome, practice: onPractice, answer: onAnswer, edit: onEdit, payload: onPayload, confirm: onConfirm };
  try {
    await (handlers[S.state] || (() => {}))(text);
    if ($("understood").textContent === "…") $("understood").textContent = "—"; // nothing was decided
  } catch (e) {
    console.error(e);
    if (e.status === 423) { // paused since the last 5-second clock check: this sentence was NOT written
      cue("error"); setPaused(true); await say(P.stillPaused); return;
    }
    if (e.status === 403) { await say(P.openedElsewhere); return; }
    if (e.status === 404) { await say(P.examRemoved); return; }
    await say(e.status === 409 ? P.closed : P.connection);
  }
}

async function intentOf(text, over = {}) {
  const action = over.action ?? (S.state === "confirm" && S.pending ? S.pending.kind : "");
  const q = S.paper ? S.paper.questions[S.q] : null;
  const r = await api("/api/intent", {
    text, state: over.state ?? (S.state === "practice" ? "answer" : S.state), action, question: q ? qText(q) : "", lang: S.lang,
    qtype: qType(q), options: optTexts(q), alt_options: altOptTexts(q),
    session_id: S.sid || null, qi: S.q, // the server knows the blank's expected words; the browser never gets them
    pending: over.pending ?? (S.state === "confirm" && S.pendingLine ? spoken(S.pendingLine) : ""),
  });
  S.lastNear = r.near_command;
  S.lastNearN = r.near_n === undefined ? null : r.near_n;
  S.lastEdit = r.edit;
  S.lastReply = r.reply;
  S.lastChoice = r.choice === undefined ? null : r.choice;
  S.lastLead = r.lead || null; // "Ohm. Next question.": the answer part, written before the command
  diag("classified", { state: S.state, intent: r.intent ? r.intent.intent : null, edit: r.edit ? r.edit.op : null,
    near: r.near_command, reply: r.reply ? r.reply.reply : null, source: r.source });
  return r.intent;
}

// The server records the words and returns its own id; the audit log only carries that id.
async function record(text, kind = "text") {
  return api("/api/clean", { text, session_id: S.sid, audio: S.lastAudio, kind });
}

async function onWelcome(text) {
  if (S.starting) return; // the exam is about to start by itself
  const it = await intentOf(text);
  if (it && it.intent === "start") return startExam();
  if (it && it.intent === "help") return say(P.welcome(S.mode, S.input, platformKey()));
  // They may not have heard the instructions yet (e.g. they started by speaking): give them all.
  await say(S.welcomed ? P.sayStart : P.welcome(S.mode, S.input, platformKey()));
  S.welcomed = true;
}

async function startExam() {
  if (S.state !== "welcome") return; // already started
  if (S.paused) return say(P.stillPaused); // reloaded while the teacher has the exam paused
  if (S.minutes) S.deadline = Date.now() + S.minutes * 60_000;
  log("start", { paper: S.paper.id, input: S.input, mode: S.mode });
  setState("answer");
  render();
  await save();
  reportScreen();
  try { // align with the server's clock, which is the one that counts
    const ses = await api(`/api/session/${S.sid}`);
    if (ses.seconds_left !== null && ses.seconds_left !== undefined) S.deadline = Date.now() + ses.seconds_left * 1000;
  } catch (_) { /* keep the local estimate */ }
  await say(P.examIntro(S.lang === "en" ? S.paper.title_en || S.paper.title : S.paper.title,
    S.paper.questions.length, S.minutes, S.mode));
  if (!S.welcomed) { S.welcomed = true; await say(P.quickHelp(S.input, platformKey())); }
  await askQuestion();
}

async function askQuestion(forceHow = false) {
  render();
  const i = S.q; // fixed now: the line must name this question even if speaking takes a while
  const q = S.paper.questions[i];
  const sec = (S.paper.sections || []).find((x) => x.id === q.section);
  if (sec && S.lastSection !== sec.id) {
    // entering a new section: say its heading once ("Section B — Choose the correct answer")
    const inSec = S.paper.questions.filter((x) => x.section === sec.id);
    const same = inSec.every((x) => x.marks === inSec[0].marks);
    await say(P.section(sec, inSec.length, same ? inSec[0].marks : null, inSec.reduce((t, x) => t + x.marks, 0)));
  }
  S.lastSection = sec ? sec.id : null;
  // how to answer is said the first time each kind of question comes up, and when asked for ("repeat")
  const type = qType(q);
  S.howSaid = S.howSaid || new Set();
  const how = forceHow || !S.howSaid.has(type);
  S.howSaid.add(type);
  await say(P.question(i + 1, q, S.input, how));
}

async function onAnswer(text, force = false) {
  const it = await intentOf(text);
  if (it && S.lastLead && !force) {
    // an answer followed by a command: write (and read back) the answer, then do the command
    const lead = S.lastLead;
    const before = S.answers[S.q].join(" ");
    await onAnswer(lead, true);
    // a choice that was not understood stays on this question (the app has asked "which option?")
    if (qType(S.paper.questions[S.q]) === "choose" && S.answers[S.q].join(" ") === before) return;
    return command(it);
  }
  if (it) return command(it);
  const q = S.paper.questions[S.q];
  if (qType(q) === "choose") {
    // "B", "option B", "ஆ", "the second one", "acid": anything else is asked again, never written
    if (S.lastChoice === null && S.lastNear && S.lastNear !== "chatter" && !force) {
      // "read the options again", "can you repeat it?": a request, not a wrong option
      return askConfirm({ kind: "maybeCommand", intent: S.lastNear, text, n: S.lastNearN }, P.didYouMean(S.lastNear, text));
    }
    if (S.lastChoice === null && /\b(options?|choices?)\b|ஆப்ஷன்|விடைகள|தெரியல|தெரியவில்லை|don'?t know/i.test(text)) {
      return say(P.question(S.q + 1, q, S.input)); // they want to hear the options: read them again
    }
    if (S.lastChoice === null) return cue("error"), say(P.whichOption(q.options.length));
    const k = S.lastChoice;
    showUnderstood("choice", { L: LET(k) });
    const c = await record(text);
    if (!c.sentences.length || !c.uid) return cue("error"), say(P.notHeard);
    writeOne(c);
    S.choices[S.q] = k;
    render();
    save();
    return cue("saved"), say(P.chose(k, q.options[k], S.q === S.paper.questions.length - 1));
  }
  if (S.lastEdit && !force) return runEdit(S.lastEdit); // "கடைசி வாக்கியத்தை நீக்கு" said straight away
  if (S.lastNear === "chatter" && !force) {
    // "வணக்கம்", "ஆமாம் சரி": not answer content, so it is only written if the student says yes
    return askConfirm({ kind: "write", text }, P.writeThis(text));
  }
  // finishing and clearing have their own confirmation (with counts): ask that one question, not two
  if ((S.lastNear === "finish" || S.lastNear === "clear") && !force) return command({ intent: S.lastNear });
  if (S.lastNear && !force) {
    // short and contains a command word: ask "did you mean <command>?" rather than guessing
    return askConfirm({ kind: "maybeCommand", intent: S.lastNear, text, n: S.lastNearN }, P.didYouMean(S.lastNear, text));
  }
  // Not a command: it is answer text. The server cleans, guards and records it.
  if (qType(q) === "blank") { const w = spelledWord(text); if (w) text = w; } // "E, Y, E, S" -> eyes
  const c = await record(text, qType(q) === "blank" ? "blank" : "text");
  if (!c.sentences.length || !c.uid) return cue("error"), say(P.notHeard);
  if (oneAnswer(q)) {
    showUnderstood("blank");
    writeOne(c);
    render();
    save();
    return cue("saved"), say(P.filled(c.sentences.join(" "), S.q === S.paper.questions.length - 1));
  }
  snapshot(P.descAdded(c.sentences.join(" ")));
  const from = S.answers[S.q].length + 1;
  showUnderstood("written", { a: from, b: from + c.sentences.length - 1 });
  S.answers[S.q].push(...c.sentences);
  S.cursor[S.q] = S.answers[S.q].length;
  log("dictate", { u: c.uid, text: c.sentences.join(" ") });
  render();
  save();
  if (!c.guard_ok) await say(P.guardFallback);
  // full read-back by default (safest check of what Wispr heard); "சுருக்கமா" makes it short
  cue("saved");
  await say(S.readback === "brief" ? P.added(from, c.sentences.length) : P.heard(c.sentences, from));
}

// After an undo or a clear, work out again which option a choice answer now picks.
async function refreshChoice() {
  const q = S.paper.questions[S.q];
  if (qType(q) !== "choose") return;
  delete S.choices[S.q];
  if (!S.answers[S.q].length) return;
  try {
    const r = await api("/api/intent", { text: S.answers[S.q].join(" "), state: "answer", qtype: "choose",
      options: optTexts(q), alt_options: altOptTexts(q), lang: S.lang });
    if (r.choice !== null && r.choice !== undefined) S.choices[S.q] = r.choice;
  } catch (_) { /* the sheet works it out on the server anyway */ }
}

// A blank or a choice holds one answer: a new one replaces the old (recorded as clear + dictate,
// so the audit replay and undo work exactly as for any other change).
function writeOne(c) {
  const had = S.answers[S.q].length;
  // one step for the student ("undo" puts the old answer back), two events in the audit log
  S.history[S.q].push({ snap: [...S.answers[S.q]], desc: P.descAdded(c.sentences.join(" ")), steps: had ? 2 : 1,
    choice: S.choices[S.q] });
  if (had) {
    log("clear", { n: had });
    S.answers[S.q] = [];
  }
  S.answers[S.q].push(...c.sentences);
  S.cursor[S.q] = S.answers[S.q].length;
  log("dictate", { u: c.uid, text: c.sentences.join(" ") });
}

async function command(it) {
  const n = S.paper.questions.length;
  const sents = S.answers[S.q];
  showUnderstood(it.intent, { n: it.n });
  switch (it.intent) {
    case "repeat":
      // straight after the app was cut off, "repeat" brings back what it was saying
      if (S.cut && S.cutTurn === (S.turns || 0) - 1 && !/question|கேள்வி|கேட்ட/i.test(S.lastText || "")) { const c = S.cut; S.cut = null; diag("replay_cut", { lines: c.length }); for (const l of c) say(l); return sayChain; }
      return askQuestion(true);
    case "readback": {
      const q = S.paper.questions[S.q];
      if (qType(q) === "choose") {
        return S.choices[S.q] !== undefined && sents.length ? say(P.chose(S.choices[S.q], q.options[S.choices[S.q]]))
          : say(P.noChoiceYet);
      }
      if (qType(q) === "blank") return sents.length ? say(P.filled(sents.join(" "))) : say(P.emptyAnswer);
      return say(P.readAnswer(S.q + 1, sents));
    }
    case "edit":
      if (!sents.length) return say(P.emptyAnswer);
      if (oneAnswer(S.paper.questions[S.q])) return say(P.editOneAnswer); // a blank or a choice: just say it again
      S.fails = 0;
      setState("edit");
      return say(P.editPrompt);
    case "undo":
      return requestUndo();
    case "clear":
      if (!sents.length) return say(P.emptyAnswer);
      return askConfirm({ kind: "clear" }, P.confirmClear(S.q + 1, sents.length));
    case "next":
      if (S.q >= n - 1) return say(P.lastQuestion);
      S.q++;
      save();
      return askQuestion();
    case "prev":
      if (S.q === 0) return say(P.firstQuestion);
      S.q--;
      save();
      return askQuestion();
    case "section": { // "go to section B", "பகுதி ஆ": the section's first question, its heading said again
      const id = "ABCDEF"[it.n - 1];
      const i = S.paper.questions.findIndex((x) => x.section === id);
      const have = [...new Set(S.paper.questions.map((x) => x.section).filter(Boolean))];
      if (i < 0) return say(P.noSuchSection(it.n, have.map((x) => "ABCDEF".indexOf(x) + 1).filter((k) => k > 0)));
      S.q = i;
      S.lastSection = null;
      save();
      return askQuestion();
    }
    case "goto":
      if (it.n === -1) it = { ...it, n }; // "the last question"
      if (!it.n) return say(P.whichQuestion(n)); // "go to a question": which one?
      if (it.n < 1 || it.n > n) return say(P.noSuchQuestion(it.n, n));
      S.q = it.n - 1;
      save();
      return askQuestion();
    case "status":
      return say(P.status(S.q + 1, n, S.answers.filter((a) => a.length).length, sents.length,
        S.deadline ? Math.max(0, Math.round((S.deadline - Date.now()) / 1000)) : null));
    case "time":
      if (!S.deadline) return say(P.noTimer);
      return say(P.timeLeft(Math.max(0, Math.round((S.deadline - Date.now()) / 1000))));
    case "spell": {
      if (!sents.length) return say(P.emptyAnswer);
      const k = it.n === null || it.n === -1 ? sents.length : it.n;
      if (k < 1 || k > sents.length) return say(P.noSuchSentence(k, sents.length));
      S.cursor[S.q] = k;
      return say(P.spell(k, sents[k - 1]));
    }
    case "wait":
      return say(P.waiting);
    case "brief":
    case "full":
      S.readback = it.intent;
      try { localStorage.setItem(`ezhuthu:${S.sid}:readback`, it.intent); } catch (_) { /* off */ }
      diag("readback_mode", { mode: it.intent });
      return say(it.intent === "brief" ? P.brief : P.full);
    case "slower":
    case "faster": {
      const r = speaker.adjust(it.intent === "slower" ? -0.2 : +0.2);
      savePref("rate", r);
      return say(P.speed(r));
    }
    case "stop":
      hush();
      return cue("stop");
    case "flag":
    case "unflag": {
      if (it.n != null && (it.n < 1 || it.n > S.paper.questions.length)) return say(P.noSuchQuestion(it.n, S.paper.questions.length));
      const k = it.n || S.q + 1;
      if (it.intent === "unflag" && !S.flags.has(k)) return say(P.notFlagged(k));
      if (it.intent === "flag") S.flags.add(k); else S.flags.delete(k);
      saveFlags();
      diag("flag", { q: k, on: it.intent === "flag" });
      render();
      return cue(it.intent === "flag" ? "flag" : "saved"), say(it.intent === "flag" ? P.flagged(k) : P.unflagged(k));
    }
    case "review":
      return say(P.review(emptyList(), [...S.flags].sort((a, b) => a - b), n, S.q + 1));
    case "finish":
      return screenThenFinish();
    case "start":
      return say(P.alreadyStarted);
    case "help": {
      // 'help' again on the same question within 3 turns: the full list; otherwise the short list for this question
      const turn = S.turns || 0;
      const again = S.helpAt && S.helpAt.q === S.q && turn - S.helpAt.turn <= 3;
      S.helpAt = { q: S.q, turn };
      return say(again ? P.helpFull(S.input) : P.helpFor(qType(S.paper.questions[S.q]), S.input));
    }
    default:
      return say(P.help(S.input));
  }
}

// Resolve a spoken target ('last', 'current', 2) to a 1-based sentence number.
function resolveTarget(target) {
  const total = S.answers[S.q].length;
  if (target === "last") return total;
  if (target === "current") return Math.min(S.cursor[S.q] || total, total);
  return target;
}

async function onEdit(text) {
  const it = await intentOf(text);
  if (it && it.intent === "no") {
    setState("answer");
    return say(P.editClosed);
  }
  if (it && it.intent === "help") return say(P.editPrompt);
  if (it && it.intent === "undo") return requestUndo();
  if (it && it.intent === "readback") return say(P.readAnswer(S.q + 1, S.answers[S.q]));
  if (it && ["time", "status", "repeat", "next", "prev", "goto", "section", "finish", "spell", "slower", "faster"].includes(it.intent)) {
    setState("answer");
    return command(it);
  }
  const r = await api("/api/command", { text, n_sentences: S.answers[S.q].length,
    question: qText(S.paper.questions[S.q]), lang: S.lang });
  diag("edit_command", { source: r.source, op: r.command ? r.command.op : null });
  const cmd = r.command;
  if (!cmd) {
    S.fails++;
    if (S.fails >= 3) {
      setState("answer");
      return say(P.keepAsIs);
    }
    return say(P.notUnderstood);
  }
  S.fails = 0;
  return runEdit(cmd);
}

// Carry out a parsed edit command (from edit mode, or said straight away in answer mode).
// Delete is confirmed; replace and add ask for the new words first, then confirm.
async function runEdit(cmd) {
  const sents = S.answers[S.q];
  {
    const k = cmd.target === "last" || cmd.target === "end" ? "last" : resolveTarget(cmd.target);
    const key = { delete: "edit_delete", replace: "edit_replace", append: "edit_insert", undo: "undo" }[cmd.op];
    showUnderstood(key, k === "last" ? { target: "last" } : { n: k });
  }
  if (!sents.length) {
    setState("answer");
    return say(P.emptyAnswer);
  }
  if (cmd.op === "undo") return requestUndo();
  if (cmd.op === "append") {
    const after = cmd.target === "end" ? sents.length : resolveTarget(cmd.target);
    if (after < 0 || after > sents.length) return say(P.noSuchSentence(after, sents.length));
    S.pending = { kind: "insert", after };
    setState("payload");
    return say(P.sayInsert(after));
  }
  const k = resolveTarget(cmd.target);
  if (!k || k < 1 || k > sents.length) {
    setState("answer");
    return say(P.noSuchSentence(k, sents.length));
  }
  S.cursor[S.q] = k;
  if (cmd.op === "delete") return askConfirm({ kind: "delete", n: k }, P.confirmDelete(k, sents[k - 1]));
  S.pending = { kind: "replace", n: k };
  setState("payload");
  return say(P.sayReplacement(k, sents[k - 1]));
}

async function onPayload(text) {
  // Here the student is dictating a new sentence, which may itself be "இல்லை" (a true/false
  // answer), so only explicit cancel words cancel.
  const it = await intentOf(text);
  if (/^(ரத்து|வேண்டாம்|வேணாம்|பழையபடி|cancel)(ங்க)?$/i.test(text.trim().replace(/[.!]/g, ""))) {
    S.pending = null;
    setState("answer");
    return say(P.cancelled);
  }
  const c = await record(text);
  if (!c.sentences.length || !c.uid) return cue("error"), say(P.notHeard);
  const p = { ...S.pending, u: c.uid, sentences: c.sentences };
  const joined = c.sentences.join(" ");
  if (p.kind === "replace") return askConfirm(p, P.confirmReplace(p.n, joined));
  return askConfirm(p, P.confirmInsert(joined));
}

async function requestUndo() {
  if (!S.history[S.q].length) {
    setState("answer");
    return say(P.nothingToUndo);
  }
  const last = S.history[S.q][S.history[S.q].length - 1];
  return askConfirm({ kind: "undo" }, P.confirmUndo(last.desc));
}

async function askConfirm(pending, line) {
  if (pending.kind === "maybeCommand" || pending.kind === "write") showUnderstood("asked");
  S.pending = pending;
  S.pendingLine = line;
  if (pending.q === undefined) pending.q = S.q; // a pending change always belongs to the question it was asked on
  try { localStorage.setItem(`ezhuthu:${S.sid}:pending`, JSON.stringify({ pending, line })); } catch (_) { /* off */ }
  setState("confirm");
  await say(line);
}

// Before "Finish and submit?": ask about written sentences that sound like talk to the app, one by
// one. Nothing is deleted without a yes. Any failure or a slow server means no screening at all.
function askFinish() {
  return askConfirm({ kind: "finish" },
    P.confirmFinish(S.answers.filter((a) => a.length).length, S.paper.questions.length, emptyList(),
      [...S.flags].sort((a, b) => a - b)));
}
// A word said letter by letter ("E, Y, E, S", "no, E Y E S", "spell it E Y E S") -> "eyes". Only single letters, 2-14
// of them, count: ordinary words and sentences are left alone.
function spelledWord(t) {
  const s = String(t || "").replace(/^\s*(?:no[,.\s]+)?(?:(?:it is|it's|change it to|make it|spelled?|spell it)[,:\s]+)*/i, "").trim();
  const parts = s.split(/[\s,.\-–—]+/).filter(Boolean);
  if (parts.length < 2 || parts.length > 14 || !parts.every((p) => /^[A-Za-z]$/.test(p))) return null;
  return parts.join("").toLowerCase();
}
async function screenThenFinish() {
  let found = [];
  try {
    await save();
    const r = await api(`/api/session/${S.sid}/screen`, {}, 5000, true);
    if (Array.isArray(r)) found = r.filter((f) => f && Number.isInteger(f.q) && Number.isInteger(f.n) && typeof f.text === "string"
      && (f.kind !== "mishear" || (typeof f.heard === "string" && typeof f.alt === "string")));
  } catch (_) { found = []; }
  found = found.filter((f) => (S.answers[f.q - 1] || [])[f.n - 1] === f.text); // still what the server saw
  S.screenQueue = found;
  return nextScreen();
}
function nextScreen() {
  const f = (S.screenQueue || [])[0];
  if (!f) { S.screenQueue = null; return askFinish(); }
  diag("screen_ask", { q: f.q, n: f.n });
  if (f.kind === "mishear") return askConfirm({ kind: "screen", q: f.q - 1, n: f.n, text: f.text }, P.mishear(f.q, f.heard, f.alt));
  return askConfirm({ kind: "screen", q: f.q - 1, n: f.n, text: f.text }, P.screenTalk(f.q, f.n, f.text));
}
async function onScreenReply(p, reply) {
  clearPendingCopy();
  const f = S.screenQueue.shift();
  const back = S.q;
  if (reply === "yes" && f && f.kind === "mishear") {
    S.q = f.q - 1;
    const fixed = f.text.replace(new RegExp(`(?<![A-Za-z])${f.heard.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}(?![A-Za-z])`, "i"), (m) => (/^[A-Z]/.test(m) ? f.alt[0].toUpperCase() + f.alt.slice(1) : f.alt));
    if (S.answers[S.q][f.n - 1] === f.text && fixed !== f.text) apply({ kind: "replace", n: f.n, sentences: [fixed] });
    S.q = back;
    render();
    save();
    await say(P.applied);
  } else if (reply === "yes" && f) {
    S.q = f.q - 1;
    if (S.answers[S.q][f.n - 1] === f.text) apply({ kind: "delete", n: f.n });
    S.q = back;
    for (const g of S.screenQueue) if (g.q === f.q && g.n > f.n) g.n--;
    render();
    save();
    await say(P.applied);
  }
  return nextScreen();
}

async function onConfirm(text) {
  await intentOf(text);
  // The server reads the reply as a person would (see confirm_reply): any negative in the opening
  // words means no ("நீக்காதீங்க", "இன்னும் முடியல"), yes needs a yes word or the action's own
  // verb, and submitting needs a plain yes. Words after the yes/no come back as "rest".
  const { reply, rest } = S.lastReply || { reply: "unclear", rest: "" };
  if (reply === "yes" || reply === "no") showUnderstood(reply);
  if (reply === "move") {
    // not an answer to the question: the student moved on (kept dictating, or gave a command).
    // Never drop their words: skip the question, then handle what they said.
    const p = S.pending;
    S.pending = null;
    clearPendingCopy();
    if (p && p.q !== undefined) S.q = p.q;
    setState("answer");
    if (p && p.kind === "maybeCommand" && p.intent !== "edit") await onAnswer(p.text, true); // held words first
    else if (p && (p.kind === "maybeCommand" || p.kind === "write")) await say(P.heldDropped(p.text)); // a remark, not answer text
    else if (p && p.kind !== "finish") await say(P.changeSkipped);
    return onAnswer(text);
  }
  if (reply === "unclear") {
    await say(P.heardShort(text));
    await say(S.pendingLine);
    return say(P.yesNo);
  }
  const p = S.pending;
  S.pending = null;
  if (!p) {
    setState("answer");
    return say(P.cancelled);
  }
  if (p.kind === "screen" && S.screenQueue && S.screenQueue.length) { S.afterConfirm = null; return onScreenReply(p, reply); }
  if (p.q !== undefined) S.q = p.q;
  clearPendingCopy();
  if (reply === "no") {
    setState("answer");
    if (p.kind === "maybeCommand") await onAnswer(p.text, true); // not the command: it is answer text
    else if (p.kind === "write") await say(P.heldDropped(p.text));
    else await say(P.cancelled);
    if (rest) return onAnswer(rest); // "இல்லை, <sentence>": the sentence is kept
    return;
  }
  if (rest) S.afterConfirm = rest; // "ஆமாம், <sentence>": handled right after the action
  if (p.kind === "finish") return finish();
  if (p.kind === "write") {
    setState("answer");
    await onAnswer(p.text, true);
    return runAfterConfirm();
  }
  if (p.kind === "maybeCommand") {
    setState("answer");
    await command({ intent: p.intent, n: p.n === undefined ? null : p.n });
    return runAfterConfirm();
  }
  apply(p);
  await refreshChoice();
  setState("answer");
  render();
  save();
  const q = S.paper.questions[S.q];
  if (p.kind === "undo" && oneAnswer(q)) {
    // say what the answer is NOW, so the student knows the old answer is back
    const a = S.answers[S.q];
    if (!a.length) await say(P.nowEmpty);
    else if (qType(q) === "choose" && S.choices[S.q] !== undefined) await say(P.chose(S.choices[S.q], q.options[S.choices[S.q]]));
    else await say(P.filled(a.join(" ")));
  } else await say(p.kind === "clear" ? P.cleared(S.q + 1) : P.applied);
  return runAfterConfirm();
}

async function runAfterConfirm() {
  const rest = S.afterConfirm;
  S.afterConfirm = null;
  if (rest && S.state === "answer") await onAnswer(rest);
}

function clearPendingCopy() {
  try { localStorage.removeItem(`ezhuthu:${S.sid}:pending`); } catch (_) { /* off */ }
}

// Apply a confirmed change and record it in the audit log.
function apply(p) {
  const sents = S.answers[S.q];
  if (p.kind === "undo") {
    const last = S.history[S.q].pop();
    if (!last) return;
    S.answers[S.q] = last.snap;
    S.cursor[S.q] = S.answers[S.q].length;
    for (let k = 0; k < (last.steps || 1); k++) log("undo", {});
    if ("choice" in last) { if (last.choice === undefined) delete S.choices[S.q]; else S.choices[S.q] = last.choice; }
    return;
  }
  if (p.kind === "clear") {
    snapshot(P.descCleared(sents.length));
    log("clear", { n: sents.length });
    S.answers[S.q] = [];
    S.cursor[S.q] = 0;
    return;
  }
  snapshot(p.kind === "delete" ? P.descDeleted(p.n, sents[p.n - 1])
    : p.kind === "replace" ? P.descReplaced(p.n, sents[p.n - 1]) : P.descAdded(p.sentences.join(" ")));
  if (p.kind === "delete") {
    log("delete", { n: p.n, text: sents[p.n - 1] });
    sents.splice(p.n - 1, 1);
    S.cursor[S.q] = 0; // nothing the student has heard is "this" any more
  } else if (p.kind === "replace") {
    log("replace", { n: p.n, u: p.u, text: p.sentences.join(" "), before: sents[p.n - 1] });
    sents[p.n - 1] = p.sentences.join(" ");
    S.cursor[S.q] = p.n;
  } else if (p.kind === "insert") {
    log("insert", { after: p.after, u: p.u, text: p.sentences.join(" ") });
    sents.splice(p.after, 0, ...p.sentences);
    S.cursor[S.q] = p.after + p.sentences.length;
  }
}

async function finish(timeUp = false) {
  if (S.state === "finished") return;
  if (!timeUp && typeof photos !== "undefined" && photos) await photos.last(); // "I am done" with no photo yet: one now, at most about 2 seconds
  if (timeUp && S.pending && S.pending.kind === "maybeCommand") {
    const held = S.pending.text;
    S.pending = null;
    setState("answer");
    await onAnswer(held, true); // the words are kept, written as answer text
  } else if (timeUp && S.pending && ["replace", "insert"].includes(S.pending.kind) && S.pending.u) {
    const p = S.pending;
    S.pending = null;
    if (p.q !== undefined) S.q = p.q;
    apply(p); // the new words were spoken and recorded before time ran out
  } else if (timeUp && S.pending && S.pending.kind !== "finish") await say(P.pendingDropped);
  S.pending = null;
  clearPendingCopy();
  log("finish", { time_up: timeUp });
  setState("finished");
  const r = await save(true);
  if (r && r.paused) { // the teacher paused just then: nothing was submitted, so submit on resume
    const last = S.events[S.events.length - 1];
    if (last && last.type === "finish") S.events.pop();
    setState("answer");
    S.finishPending = { timeUp };
    return;
  }
  if (r && r.failed) { // the server was not reached: say so, keep the answers, and keep trying
    S.submitPending = true;
    S.pendingSaidAt = Date.now();
    $("state").textContent = S.lang === "en" ? "Not submitted yet: trying again" : "இன்னும் சமர்ப்பிக்கப்படவில்லை: மீண்டும் முயல்கிறது";
    cue("error");
    await say(P.submitPending);
    return;
  }
  await showFinished(r);
}

async function showFinished(r) {
  diag("finished", { ok: r ? r.integrity.ok : null });
  setState("finished");
  render();
  if (r) { try { localStorage.removeItem(`ezhuthu:${S.sid}`); } catch (_) { /* ignore */ } }
  $("sheet-link").href = `/sheet/${S.sid}?k=${encodeURIComponent(S.token)}`;
  $("done").hidden = false;
  $("done-teacher").hidden = false;
  const words = S.answers.flat().join(" ").split(/\s+/).filter(Boolean).length;
  cue("done");
  await say(P.finished(words, r ? r.integrity.ok : null));
}

// ---------------------------------------------------------------- exam screen record
// An invigilator would notice a student switching to another window. During a timed exam the tab
// notes each time the page is hidden or another app comes to the front (2 seconds or more), and
// the teacher reads the count on the answer paper. It is information, never an accusation:
// the student is not told off, and moving focus inside the page does not count.
const away = { left: 0, seconds: 0, since: 0 };
function tracking() { return S.sid && S.mode === "exam" && !S.paused && !["welcome", "finished"].includes(S.state); }
function leftScreen() { if (tracking() && !away.since) away.since = Date.now(); }
function backOnScreen() {
  if (!away.since) return;
  const secs = (Date.now() - away.since) / 1000;
  away.since = 0;
  if (secs < 2) return; // a screen reader or the Wispr pop-up taking focus for a moment
  away.left++;
  away.seconds += secs;
  reportScreen();
}
function reportScreen() {
  if (!S.sid || S.mode !== "exam") return;
  api(`/api/session/${S.sid}/focus`, { left: away.left, seconds: Math.round(away.seconds * 10) / 10 }, 8000, true)
    .catch(() => {}); // sent again with the next change
  try { localStorage.setItem(`ezhuthu:${S.sid}:away`, JSON.stringify({ left: away.left, seconds: away.seconds })); } catch (_) { /* off */ }
}
document.addEventListener("visibilitychange", () => (document.hidden ? leftScreen() : backOnScreen()));
window.addEventListener("blur", () => setTimeout(() => { if (!document.hasFocus()) leftScreen(); }, 0));
window.addEventListener("focus", backOnScreen);

// ---------------------------------------------------------------- pause (by the teacher)
// The invigilator can stop the clock (a student is unwell, a power cut, a fire drill). The tab
// checks the server's clock every few seconds; while paused it accepts nothing and the timer
// stands still, and when the exam starts again the student hears the time left and where they are.
function setPaused(on, secondsLeft) {
  if (on === S.paused) return;
  S.paused = on;
  document.body.classList.toggle("paused", on);
  $("paused-note").hidden = !on;
  if (on) {
    backOnScreen(); // time away up to the pause counts; time while paused never does
    S.frozenLeft = Math.max(0, S.deadline - Date.now());
    hush();
    cue("warn");
    say(P.paused);
    return;
  }
  if (secondsLeft !== null && secondsLeft !== undefined) S.deadline = Date.now() + secondsLeft * 1000;
  cue("warn");
  say(P.resumed(Math.max(1, Math.round((S.deadline - Date.now()) / 1000)), S.q + 1));
  away.since = document.hidden || !document.hasFocus() ? Date.now() : 0; // counting starts again now
  if (S.finishPending) { const f = S.finishPending; S.finishPending = null; S.unsaved = false; finish(f.timeUp); return; }
  if (S.unsaved) { S.unsaved = false; save(); }
}
// The exam computer was off for a while and the server gave that time back: say so once per gap.
// A missing offline_s counts as 0 (an older server).
async function sayTimeBack(offlineS, secsLeft) {
  const total = Math.max(0, Math.round(Number(offlineS) || 0));
  const key = `ezhuthu:${S.sid}:offline`;
  let seen = 0;
  try { seen = Number(localStorage.getItem(key)) || 0; } catch (_) { /* off */ }
  if (total <= seen) return;
  try { localStorage.setItem(key, String(total)); } catch (_) { /* off */ }
  const mins = Math.max(1, Math.round((total - seen) / 60));
  await say(P.timeBack(mins, Math.max(0, Math.round(secsLeft || 0))));
}
async function checkClock() {
  if (S.mode !== "exam") S.clockStale = 0; // no server clock to ask in practice: never hold time up for it
  if (!S.sid || !S.minutes || S.mode !== "exam" || S.state === "finished" || (S.state === "welcome" && !S.paused)) return;
  const asked = Date.now();
  try {
    const c = await api(`/api/session/${S.sid}/clock`, undefined, 4000, true);
    S.clockOk = true;
    S.timeCheckSaid = false; // a successful check clears the "cannot reach" notice
    if (S.clockStale && asked >= S.clockStale) S.clockStale = 0; // asked after the jump, so the answer is fresh
    if (c.finished) { if (S.state !== "finished") await showFinished(null); return; }
    if (c.paused) { setPaused(true); return; }
    if (S.paused) setPaused(false, c.seconds_left);
    else if (c.seconds_left !== null && !(c.seconds_left <= 0 && S.deadline <= Date.now()) && Math.abs(S.deadline - Date.now() - c.seconds_left * 1000) > 3000) {
      S.deadline = Date.now() + c.seconds_left * 1000; // the server's clock is the one that counts
    }
    await sayTimeBack(c.offline_s, c.seconds_left);
  } catch (e) {
    S.clockOk = false; // a missed check is retried in 5 seconds
    if (e && e.status === 404) {
      if (!S.removedSaid) { S.removedSaid = true; cue("error"); await say(P.examRemoved); }
    } else if (e && e.status === 403) {
      if (!S.lockedOut) { S.lockedOut = true; cue("error"); await say(P.openedElsewhere); }
    }
  }
}
setInterval(checkClock, 5000);

// ---------------------------------------------------------------- timer
// Seconds-left points at which the time is announced: 30, 10 and 5 minutes, keeping only those in
// the first half of the exam; a short exam gets one announcement, at half time.
function warnPoints(minutes) {
  const total = (minutes || 0) * 60;
  const pts = [1800, 600, 300].filter((s) => s <= total / 2);
  return pts.length ? pts : (total ? [Math.floor(total / 2)] : []);
}
function markPassedWarnings(secondsLeft) {
  for (const p of warnPoints(S.minutes)) if (secondsLeft <= p) S.warnedPts.add(p);
}
async function tick() {
  if (!S.deadline || S.state === "finished" || S.state === "welcome") return;
  const nowMs = Date.now();
  if (S.tickAt && nowMs - S.tickAt > 20_000) S.clockStale = nowMs; // this computer slept or the tab was frozen: ask the exam computer first
  S.tickAt = nowMs;
  if (S.paused) { // the clock stands still: keep the same time showing
    S.deadline = Date.now() + (S.frozenLeft || 0);
    return;
  }
  const left = S.deadline - Date.now();
  $("timer").textContent = left > 0
    ? `${Math.floor(left / 60000)}:${String(Math.floor((left % 60000) / 1000)).padStart(2, "0")}`
    : "0:00";
  const quiet = !S.listening && !S.busy && !$("wispr-box").value && Date.now() - (S.lastInput || 0) > 4000;
  const due = warnPoints(S.minutes).filter((p) => left <= p * 1000 && !S.warnedPts.has(p));
  if (due.length && left > 0 && quiet && !S.clockStale && !S.lockedOut && !S.removedSaid) {
    for (const p of due) S.warnedPts.add(p); // spoken only while the student seems quiet (the key may still be held: see cutInnerRun)
    cue("warn");
    const w = P.timeWarn(Math.ceil(left / 1000)); // points that pass together are one line, with the true time left
    S.warnText = S.lang === "en" || !speaker.hasTamil ? w.en : w.ta;
    S.warnAt = Date.now();
    await say(w);
  }
  // With Wispr the box stays empty while the student holds the key, so the last sentence may still be
  // on its way: wait 10 seconds after time is up (the server allows 2 minutes) before closing.
  const inFlight = S.input === "wispr-app" && left > -10_000;
  if (left <= 0 && !S.listening && !S.timeUpSaid && !(inFlight && !$("wispr-box").value.trim() && !S.busy)) {
    if ($("wispr-box").value.trim() || S.busy) {
      // words are still arriving: let them in first (the server allows a short grace period)
      if (!S.busy && !S.rescuing) {
        S.rescuing = true;
        clearTimeout(settleTimer);
        takeUtterance().finally(() => { S.rescuing = false; });
      }
      return;
    }
    if (S.clockOk === false) { // the exam computer cannot be reached: it may have given time back, so do not submit yet
      if (!S.timeCheckSaid && !S.removedSaid && !S.lockedOut) { S.timeCheckSaid = true; await say(P.timeCheck); }
      return;
    }
    if (S.clockStale) return; // just woke: wait for the server's clock before deciding time is up
    S.timeUpSaid = true;
    await say(P.timeUp);
    await finish(true);
  }
}
setInterval(tick, 1000);

// ---------------------------------------------------------------- start over (testing)
// Leaves this exam (it stays saved for the teacher) and goes back to the language chooser.
// A click only, with a confirmation, so a student can never trigger it by voice or by accident.
function wireReset() {
  const b = $("reset");
  if (!b) return;
  b.addEventListener("pointerdown", (e) => e.stopPropagation(), true);
  b.addEventListener("click", (e) => {
    if (S.mode === "exam") return; // a timed exam can never be left from the screen
    e.stopPropagation();
    if (!confirm("Start over with a new exam? This one stays saved on the teacher page.")) return;
    try {
      for (const k of Object.keys(localStorage)) if (k.startsWith(`ezhuthu:${S.sid}`)) localStorage.removeItem(k);
      sessionStorage.removeItem("ezhuthu:reloaded");
    } catch (_) { /* storage off */ }
    speaker.cancel();
    diag("reset", {});
    const debug = new URL(location.href).searchParams.get("debug") === "1";
    location.href = debug ? "/?debug=1" : "/";
  });
}

// ---------------------------------------------------------------- input wiring
function wireInput() {
  const btn = $("talk");
  btn.addEventListener("pointerdown", (e) => { e.preventDefault(); startListening(); });
  btn.addEventListener("pointerup", (e) => { e.preventDefault(); stopListening(); });
  btn.addEventListener("pointerleave", () => stopListening());
  // Chrome-speech mode: hold space. In Wispr mode the keyboard belongs to the dictation box,
  // so the backup there is holding the Escape key instead.
  const holdKey = () => (S.input === "wispr-app" ? "Escape" : "Space");
  window.addEventListener("keydown", (e) => {
    if (e.code !== holdKey() || e.repeat) return;
    e.preventDefault();
    startListening();
  });
  window.addEventListener("keyup", (e) => {
    if (e.code !== holdKey()) return;
    e.preventDefault();
    stopListening();
  });
}

// ---------------------------------------------------------------- begin
let beginning = null;
// any click begins the exam, except on the "Start over" button
function beginOnPointer(e) {
  if (e && e.target && e.target.closest && e.target.closest("#reset, details, .prefs, a")) return;
  begin();
}
// Any key begins, except keys a screen-reader user or teacher presses to look around (Tab, the
// arrows, modifier keys, NVDA's Insert) and keys pressed inside Settings or other panels.
const NAV_KEYS = new Set(["Tab", "Shift", "Control", "Alt", "Meta", "CapsLock", "Insert", "NumLock", "ContextMenu",
  "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "Home", "End", "PageUp", "PageDown", "Escape"]);
function beginOnKey(e) {
  if (e && (NAV_KEYS.has(e.key) || e.ctrlKey || e.altKey || e.metaKey)) return;
  if (e && e.target && e.target.closest && e.target.closest("#reset, details, .prefs, a, button")) return;
  begin();
}
function begin() {
  if (!beginning) beginning = doBegin();
  return beginning;
}

async function doBegin() {
  S.begun = true;
  diag("begin", { input: S.input, mode: S.mode, resumed: !!S.resumed, audio_ctx: typeof AudioContext !== "undefined" });
  window.removeEventListener("keydown", beginOnKey, true);
  window.removeEventListener("pointerdown", beginOnPointer, true);
  $("intro").hidden = true;
  if (S.state === "finished") { // reopened after submitting: never "welcome back, continue"
    await new Promise((r) => setTimeout(r, 400)); // the key or words that woke the page land, then are dropped
    clearTimeout(settleTimer); settleTimer = null;
    $("wispr-box").value = "";
    S.ready = true;
    return say(P.closed);
  }
  if (S.input === "wispr-app") {
    // Recordings are a bonus: never let a missed microphone prompt block the exam.
    recorder.startRolling()
      .then(() => { S.rolling = true; diag("mic_ok", {}); })
      .catch((e) => {
        diag("mic_denied", { name: e && e.name });
        console.warn("no microphone access: recordings will not be kept", e);
        S.rolling = false;
        S.noticeRecOff = true; // told to the student once the welcome has been spoken
      });
  }
  setTimeout(() => { S.ready = true; }, 0); // the press that began things is not an utterance
  if (S.resumed) {
    if (S.restoredLocal) save();
    // The key that woke the reloaded page types into the focused box and arms the settle timer.
    // It is not an answer (pressing "b" must not pick option B): let it land, then drop it.
    await new Promise((r) => setTimeout(r, 400));
    clearTimeout(settleTimer);
    settleTimer = null;
    $("wispr-box").value = "";
    await say(P.welcomeBack);
    if (S.minutes && S.mode === "exam" && S.bootOffline) await sayTimeBack(S.bootOffline.s, Math.max(0, Math.round((S.deadline - Date.now()) / 1000)));
    if (S.resubmit) { // the student had asked to submit but the server was never reached
      S.resubmit = false;
      while (S.events.length && S.events[S.events.length - 1].type === "finish") S.events.pop();
      await say(P.resubmitting);
      return finish();
    }
    // a yes/no question that was waiting when the page reloaded is asked again, so a "yes"
    // never lands in the answer by mistake
    try {
      const saved = JSON.parse(localStorage.getItem(`ezhuthu:${S.sid}:pending`) || "null");
      // undo needs this tab's history, which a reload does not keep: drop it rather than guess
      if (saved && saved.pending && !["finish", "undo", "screen"].includes(saved.pending.kind)) {
        // whatever the student said to wake the page must not answer a question they have
        // not heard yet: drop it, then ask
        $("wispr-box").value = "";
        S.pending = saved.pending;
        S.pendingLine = saved.line;
        if (saved.pending.q !== undefined) S.q = saved.pending.q;
        render();
        setState("confirm");
        await say(P.onQuestion(S.q + 1));
        return say(saved.line);
      }
      clearPendingCopy();
    } catch (_) { /* off */ }
    return askQuestion();
  }
  // The key press (or the first words through Wispr) starts the exam: a short welcome on how to
  // answer, then the paper. Words typed to wake the page ("start") are not an answer.
  S.starting = true;
  await new Promise((r) => setTimeout(r, 400));
  $("wispr-box").value = "";
  S.welcomed = true;
  // From the exam list the student has just heard the instructions: no second welcome (13 Dec).
  if (!S.fromList) await say(P.welcomeGo(S.mode, S.input, platformKey()));
  if (S.mode === "exam" && !S.fromList) { // timed exams: the camera notice, once (the exam list reads it in its instructions)
    showNote(S.lang === "en" ? P.photoNotice.en : P.photoNotice.ta);
    await say(P.photoNotice);
  }
  // no microphone recordings matters to the teacher, not the student: shown, not spoken
  if (S.noticeRecOff) showNote("Microphone access is off, so no recordings are kept. The exam works as normal.");
  S.starting = false;
  if (!S.prefs.practiced) return offerPractice();
  return startExam();
}

// ---------------------------------------------------------------- three photos in a timed exam (exam_photos.js)
let photos = null;
function initPhotos() {
  const q = new URLSearchParams(location.search);
  const plan = q.get("debug") === "1" && q.get("photoplan") ? q.get("photoplan").split(",").map(Number).filter((n) => n >= 0).slice(0, 3) : null;
  photos = createPhotos({
    sid: S.sid, token: S.token, minutes: S.minutes, plan: plan && plan.length === 3 ? plan : undefined, spacingMs: plan && plan.length === 3 ? 300 : undefined,
    state: () => ({
      running: S.mode === "exam" && S.begun && !S.paused && !["welcome", "practice", "finished"].includes(S.state) && S.events.some((e) => e.type === "start"),
      elapsed: S.minutes && S.deadline ? S.minutes * 60 - (S.deadline - Date.now()) / 1000 : null,
    }),
    focus: () => { const b = $("wispr-box"); if (b && S.state !== "finished" && document.activeElement !== b) b.focus({ preventScroll: true }); },
  });
  S.photoState = photos.ph;
  setInterval(() => photos.tick(), 1000);
}

// ---------------------------------------------------------------- practice round
// Offered once per device, before the first exam. Runs only in this tab: nothing is recorded,
// saved or sent as an answer, and the exam clock has not started. "skip" ends it at any step.
// (JavaScript's \b does not work after Tamil letters, so word ends are spelled out)
const END = "(?=[\\s.,!?]|$)";
const YES_RE = new RegExp(`^(yes|yeah|yep|ok|okay|sure|ஆமாம்|ஆமா|ஆம்|சரி|ஓகே|ஓக்கே|எஸ்|யெஸ்)(ங்க|ங்கள்)?${END}`, "i");
const NO_RE = new RegExp(`^(no|nope|not now|skip|later|வேண்டாம்|வேணாம்|வேண்டா|இல்லை|இல்ல|ஸ்கிப்|நோ)(ங்க|ங்கள்)?${END}`, "i");
const SKIP_RE = /\b(skip|stop practice|start (the )?exam)\b|ஸ்கிப்|தேர்வைத் தொடங்கு|வேண்டாம்|வேணாம்/i;

const SKIP_STRICT_RE = /\b(skip|stop practice|start (the )?exam)\b|ஸ்கிப்|தேர்வைத் தொடங்கு/i;

async function offerPractice() {
  S.practice = { step: 0, tries: 0 };
  setState("practice");
  diag("practice", { step: "offer" });
  await say(P.practiceOffer);
}

$("skip-practice")?.addEventListener("click", () => { if (S.practice) endPractice(false); });

async function endPractice(done) {
  diag("practice", { step: done ? "done" : "skipped", at: S.practice ? S.practice.step : null });
  S.practice = null;
  savePref("practiced", true);
  setState("welcome");
  if (done) await say(P.practiceDone);
  return startExam();
}

async function onPractice(raw) {
  const text = raw.trim();
  const pr = S.practice || { step: 0, tries: 0 };
  if (pr.step === 0) {
    if (YES_RE.test(text)) { pr.step = 1; pr.tries = 0; cue("saved"); return say(P.practiceSay); }
    if (NO_RE.test(text) || SKIP_RE.test(text)) return endPractice(false);
    if (++pr.tries >= 2) return endPractice(false); // never hold the exam hostage to a practice
    return say(P.practiceOfferAgain);
  }
  // at the yes/no step "வேண்டாம்" means no, not "skip the practice"
  if ((pr.step === 3 ? SKIP_STRICT_RE : SKIP_RE).test(text)) return endPractice(false);
  if (pr.step === 1) { // say a sentence: hear it read back
    pr.step = 2; pr.tries = 0; pr.sentence = text;
    cue("saved");
    await say({ student: true, ta: `நான் கேட்டது: ${text}`, en: `I heard: ${text}` });
    return say(P.practiceDelete);
  }
  if (pr.step === 3) { // the yes/no question, asked exactly as in the exam
    await intentOf(text, { state: "confirm", action: "delete", pending: spoken(P.practiceConfirmDelete(pr.sentence || "")) });
    const reply = (S.lastReply && S.lastReply.reply) || "unclear";
    if (reply === "yes") { cue("saved"); pr.step = 4; pr.tries = 0; await say(P.practiceDeleteOk); return say(P.practiceRepeat); }
    if (reply === "no") { pr.step = 4; pr.tries = 0; await say(P.practiceKept); return say(P.practiceRepeat); }
    if (++pr.tries >= 2) { pr.step = 4; pr.tries = 0; await say(P.practiceMoveOn); return say(P.practiceRepeat); }
    cue("error");
    return say(P.yesNo);
  }
  const it = await intentOf(text); // classified as if answering, so it behaves as in the exam
  if (pr.step === 2) { // a command: delete the last sentence
    const ok = (S.lastEdit && S.lastEdit.op === "delete") || (it && ["edit", "undo", "clear"].includes(it.intent));
    if (ok) {
      pr.step = 3; pr.tries = 0;
      cue("saved");
      return say(P.practiceConfirmDelete(pr.sentence || ""));
    }
    if (++pr.tries >= 2) {
      pr.step = 4; pr.tries = 0;
      await say(P.practiceMoveOn);
      return say(P.practiceRepeat);
    }
    cue("error");
    return say(P.practiceTryDelete(text));
  }
  if (pr.step === 4) { // a question to the app: what was the question
    const ok = it && ["repeat", "status", "help", "readback"].includes(it.intent);
    if (ok) { cue("saved"); await say(P.practiceRepeated); }
    if (ok || ++pr.tries >= 2) return endPractice(true);
    cue("error");
    return say(P.practiceTryRepeat);
  }
  return endPractice(false);
}

function showNote(text) {
  const li = document.createElement("li");
  li.textContent = text;
  $("notes").appendChild(li);
}

function platformKey() {
  const p = (navigator.userAgentData && navigator.userAgentData.platform) || navigator.platform || "";
  return /mac/i.test(p) ? "mac" : /win/i.test(p) ? "windows" : "other";
}

// ---------------------------------------------------------------- boot
// A session comes from the teacher page (/?session=id&k=token). Opening / directly starts a
// practice session on the first paper, so anyone can try it at once.
// Opened without a session: the student picks the language first. One key does it (E or T),
// or the first letter Wispr types ("English" / "Tamil"); any other key reads the choices aloud.
// The same key press then starts the exam, so nobody has to find anything on screen.
function chooseLanguage() {
  document.body.classList.add("choosing");
  document.body.classList.remove("pre-choose");
  $("chooser").hidden = false;
  return new Promise((resolve) => {
    let talking = false;
    const done = (lang) => {
      clearTimeout(timer);
      talking = false;
      window.removeEventListener("keydown", onKey, true);
      window.removeEventListener("pointerdown", onPointer, true);
      speaker.cancel();
      diag("language_chosen", { lang });
      document.body.classList.remove("choosing");
      $("chooser").hidden = true;
      resolve(lang);
    };
    // The voice-first start. Any key wakes it (Chrome lets a page speak only after one); 5 seconds
    // after the page opens it speaks by itself when the student has already pressed or tapped
    // something. With no exam open it says so and how to practise. If a teacher has opened an exam
    // in the meantime, the exam list (/exams) takes over: it reads the exams and takes the number.
    const practiceLink = new URLSearchParams(location.search).has("practice");
    const woke = () => !!(navigator.userActivation && navigator.userActivation.hasBeenActive);
    let timer = null;
    const say2 = async (line) => {
      speaker.lang = "en";
      await speaker.speak({ en: line.en, ta: "" });
      speaker.lang = "ta";
      await speaker.speak({ ta: line.ta, en: line.en });
    };
    const readChoices = async () => {
      if (talking) return;
      talking = true;
      clearTimeout(timer);
      speaker.server = S.cfg.tts && S.cfg.tts !== "browser";
      await speaker.ready;
      let line = practiceLink ? HOME.choices : HOME.none;
      if (!practiceLink) {
        let open = [];
        try { open = await api("/api/exams"); } catch (_) { open = []; }
        if (open.length && talking) { // an exam was opened since this page loaded: the list reads it out
          window.removeEventListener("keydown", onKey, true);
          window.removeEventListener("pointerdown", onPointer, true);
          location.replace("/exams" + (new URLSearchParams(location.search).get("debug") === "1" ? "?debug=1&awake=1" : "?awake=1"));
          return;
        }
      }
      diag("home_announce", { practice_link: practiceLink });
      await say2(line);
      talking = false;
    };
    timer = setTimeout(() => { if (woke()) readChoices(); }, 5000);
    const wl = $("home-wake");
    wl.replaceChildren(HOME.wake.en + " · ", Object.assign(document.createElement("span"), { lang: "ta", textContent: HOME.wake.ta }));
    const onKey = (e) => {
      if (e.repeat || e.metaKey || e.ctrlKey || e.altKey) return;
      const focused = document.activeElement && document.activeElement.closest && document.activeElement.closest(".choice");
      if (focused && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); return done(focused.dataset.lang); }
      if (["Tab", "Shift", "Control", "Alt", "Meta", "Fn", "CapsLock", "Escape"].includes(e.key)) return; // not a choice
      const k = (e.key || "").toLowerCase();
      if (k === "e" || k === "t" || k === "த") { // always starts, even after a stray key left text in the box
        e.preventDefault();
        return done(k === "e" ? "en" : "ta");
      }
      readChoices();
    };
    const onPointer = (e) => {
      const b = e.target.closest && e.target.closest(".choice");
      if (b) { e.preventDefault(); done(b.dataset.lang); } else readChoices();
    };
    // Wispr Flow types the spoken word into this box: "English", "Tamil", "தமிழ்", "ஆங்கிலம்"
    const box = $("choose-box");
    box.focus();
    box.addEventListener("input", () => {
      const t = box.value.toLowerCase();
      if (/english|inglish|ஆங்கில|இங்கிலீஷ்/.test(t)) done("en");
      else if (/tamil|thamizh|tamizh|thamil|தமிழ்/.test(t)) done("ta");
      else if (/practi[cs]e|பயிற்சி/.test(t)) done("en"); // "practice" alone: English practice (E or T picks the language)
      else if (t.trim().length > 2) { box.value = ""; readChoices(); }
    });
    window.addEventListener("keydown", onKey, true);
    window.addEventListener("pointerdown", onPointer, true);
  });
}

async function loadSession() {
  const url = new URL(location.href);
  let sid = url.searchParams.get("session");
  let token = url.searchParams.get("k");
  if (!sid) {
    const lang = await chooseLanguage();
    S.autoBegin = true; // the key that chose the language also starts the exam
    const papers = (await api("/api/papers")).filter((p) => (p.langs || ["ta"]).includes(lang));
    const st = await api("/api/setup", { paper_id: papers[0].id, mode: "practice", lang });
    sid = st.id;
    token = st.token;
    url.searchParams.set("session", sid);
    url.searchParams.set("k", token);
    history.replaceState(null, "", url);
  }
  S.token = token;
  return api(`/api/session/${sid}`);
}

window.addEventListener("beforeunload", (e) => {
  if (S.saveFailed || S.submitPending) { e.preventDefault(); e.returnValue = ""; }
});

async function boot() {
  diag("boot", { ua: navigator.userAgent.slice(0, 120), platform: navigator.platform, url_has_session: location.search.includes("session=") });
  S.cfg = await api("/api/config");
  const ses = await loadSession();
  S.sid = ses.id;
  setSession(ses.id);
  diag("session", { mode: ses.mode, input: ses.input, minutes: ses.minutes, resumed_events: (ses.events || []).length });
  S.mode = ses.mode;
  S.fromList = !!ses.lobby; // came from the exam list: the photo notice was in the instructions it read
  for (const x of document.querySelectorAll(".exam-hide")) x.hidden = S.mode === "exam";
  S.minutes = ses.minutes;
  if (S.mode === "exam" && !ses.finished) initPhotos();
  S.paper = ses.paper || await api(`/api/papers/${ses.paper_id}`); // the copy taken when the exam started
  S.answers = ses.answers || S.paper.questions.map(() => []);
  S.history = S.paper.questions.map(() => []); // undo covers changes made in this tab
  S.cursor = S.paper.questions.map(() => 0);
  S.events = ses.events || [];
  // If this computer holds newer work than the server (a save failed before the tab closed),
  // restore it; the server re-checks every word against its own records on the next save.
  try {
    const local = JSON.parse(localStorage.getItem(`ezhuthu:${ses.id}`) || "null");
    if (local && !ses.finished && local.events.length > S.events.length &&
        local.answers.length === S.paper.questions.length) {
      if (local.finished) S.resubmit = true;
      S.answers = local.answers;
      S.events = local.events;
      ses.q = local.q;
      S.restoredLocal = true;
    }
  } catch (_) { /* storage off or corrupt: use the server copy */ }
  S.resumed = S.events.some((e) => e.type === "start");
  S.bootOffline = { s: ses.offline_s || 0 }; // time given back while the exam computer was off (see sayTimeBack)
  if (ses.away) { away.left = ses.away.left; away.seconds = ses.away.seconds; } // carry on counting after a reload
  if (ses.paused) { S.paused = true; document.body.classList.add("paused"); $("paused-note").hidden = false; }
  if (S.resumed) {
    S.q = Math.min(ses.q || 0, S.paper.questions.length - 1);
    if (ses.seconds_left !== null && ses.seconds_left !== undefined) {
      S.deadline = Date.now() + ses.seconds_left * 1000;
      markPassedWarnings(ses.seconds_left); // already announced before the reload
    }
  }
  $("mode").textContent = S.mode === "exam" ? "EXAM" : "PRACTICE";
  document.body.dataset.mode = S.mode;

  S.input = ses.input === "voice" ? "voice" : "wispr-app";
  S.lang = ses.lang === "en" ? "en" : "ta";
  S.choices = ses.choices || {};
  speaker.lang = S.lang;
  document.documentElement.lang = S.lang;
  document.body.dataset.lang = S.lang;
  $("lang-badge").textContent = S.lang === "en" ? "English" : "தமிழ்";
  $("commands").innerHTML = (S.lang === "en" ? P.commandsHtmlEn : P.commandsHtmlTa);
  $("wispr-box").lang = S.lang;
  if (S.lang === "en") {
    $("wispr-how").textContent = "Hold your Wispr Flow key (fn on Mac) and speak English. In Wispr Flow settings: language English, styles and auto-edits off.";
  }
  S.readback = ses.readback === "brief" ? "brief" : "full";
  usePrefsFor(ses.student);
  try { S.readback = localStorage.getItem(`ezhuthu:${ses.id}:readback`) || S.readback; } catch (_) { /* off */ }
  try { S.flags = new Set(JSON.parse(localStorage.getItem(`ezhuthu:${ses.id}:flags`) || "[]")); } catch (_) { S.flags = new Set(); }
  speaker.rate = Math.min(1.4, Math.max(0.6, Number(S.prefs.rate) || 1.0));
  setCues(S.prefs.cues);
  document.body.dataset.input = S.input;
  S.sttMode = S.cfg.stt === "wispr-api" ? "wispr-api" : "browser";
  if (BrowserSTT.available()) S.browserStt = new BrowserSTT(S.lang === "en" ? "en-IN" : "ta-IN");
  else if (S.input === "voice" && S.sttMode === "browser") {
    S.cfg.notes.push("This browser has no built-in speech recognition. Use Chrome, or choose Wispr Flow input on the teacher page.");
  }
  $("engine").textContent = S.input === "wispr-app"
    ? "Voice: Wispr Flow app"
    : `Voice: ${S.sttMode === "wispr-api" ? "Wispr Flow API" : "Chrome speech"}`;
  $("wispr-panel").hidden = S.input !== "wispr-app";
  $("talk-hint").textContent = S.input === "wispr-app"
    ? "Backup: hold this button (or Esc) to use Chrome speech"
    : "Hold to speak (or hold space)";
  $("intro-how").textContent = S.lang === "en"
    ? (S.input === "wispr-app" ? "Then, after each beep, hold your Wispr Flow key (fn on a Mac), speak, and let go."
      : "Then, after each beep, hold the space bar, speak, and let go.")
    : (S.input === "wispr-app" ? "பிறகு ஒவ்வொரு ஒலிக்குப் பின்னும் விஸ்பர் விசையை (Mac-இல் fn) அழுத்திப் பேசி, விடுங்கள்."
      : "பிறகு ஒவ்வொரு ஒலிக்குப் பின்னும் ஸ்பேஸ் பட்டனை அழுத்திப் பேசி, விடுங்கள்.");
  if (S.lang === "ta") $("wispr-how").textContent = "Wispr Flow அமைப்பு: மொழி தமிழ், auto-detect off, styles off.";
  // wire the inputs BEFORE waiting for voices, so nothing the student says early is lost
  wireInput();
  wireWisprBox();
  wireReset();
  wirePrefs();
  await speaker.ready;
  speaker.server = S.cfg.tts && S.cfg.tts !== "browser"; // Tamil audio made on the server
  if (speaker.server) {
    // pre-make every question and the common prompts, so moving between questions is instant
    const t = performance.now();
    // most-used first: the read-back openings and yes/no prompts, then the current question,
    // then the welcome and the other questions
    const lines = [P.heard(["."], 1), ...[2, 3, 4, 5, 6, 7, 8].map((n) => ({ ta: `வாக்கியம் ${n}:`, en: `Sentence ${n}:` })),
      P.applied, P.cancelled, P.yesNo, P.notHeard, P.added(1, 1), P.added(2, 1), P.added(3, 1),
      P.question(S.q + 1, S.paper.questions[S.q], S.input),
      P.welcome(S.mode, S.input, platformKey()), P.quickHelp(S.input, platformKey()), P.welcomeBack,
      P.connection, P.saveError, P.saveRecovered, P.submitPending, P.submitWaiting, P.openedElsewhere,
      ...S.paper.questions.map((q, i) => P.question(i + 1, q, S.input)),
      P.help(S.input), P.helpFor(qType(S.paper.questions[S.q]), S.input), P.editPrompt, P.lastQuestion, P.firstQuestion, P.brief, P.full];
    speaker.prefetch(lines.map(spoken)).then(() => diag("tts_prefetched", { lines: lines.length, ms: Math.round(performance.now() - t) }));
  }
  diag("tts_engine", { server: S.cfg.tts, browser_tamil: !!speaker.voice });
  if (S.lang === "ta" && !speaker.hasTamil) {
    S.cfg.notes.push("No Tamil voice found on this device, so prompts are spoken in English. " +
      "On macOS add the Tamil voice in System Settings → Accessibility → Spoken Content; on Windows add Tamil in " +
      "Settings → Time & language → Speech; on Android install Google Tamil text-to-speech.");
  }
  const notes = $("notes");
  // setup notes about API keys are for whoever runs the server, not the student: debug only
  const debug = new URL(location.href).searchParams.get("debug") === "1";
  for (const n of S.cfg.notes.filter((x) => debug || !/_KEY not set|API_KEY/.test(x))) {
    const li = document.createElement("li");
    li.textContent = n;
    notes.appendChild(li);
  }
  $("paper-title").textContent = S.lang === "en" ? S.paper.title_en || S.paper.title : S.paper.title;
  $("paper-en").textContent = S.lang === "en" ? "" : S.paper.title_en || "";
  render();
  // ?debug=1 exposes a hook that feeds text as if it had been spoken (for automated testing).
  if (new URL(location.href).searchParams.get("debug") === "1") {
    window.__ezhuthu = { say: (t) => handle(t), state: () => S };
  }
  if (ses.finished) {
    setState("finished");
    render();
    $("sheet-link").href = `/sheet/${S.sid}?k=${encodeURIComponent(S.token)}`;
    $("done").hidden = false;
    $("done-teacher").hidden = false;
    $("intro").hidden = true;
    // a key, click or Wispr words on a submitted exam get one true sentence (see doBegin)
    window.addEventListener("keydown", beginOnKey, true);
    window.addEventListener("pointerdown", beginOnPointer, true);
    return;
  }
  setState(S.resumed ? "answer" : "welcome");

  // Browsers only allow audio after a user gesture. Any key, tap, or the first words Wispr
  // types count, so a blind student never has to find a "start" control on screen.
  window.addEventListener("keydown", beginOnKey, true);
  window.addEventListener("pointerdown", beginOnPointer, true);
  if ($("wispr-box").value.trim()) settleTimer = setTimeout(takeUtterance, 300); // typed during boot
  if (S.autoBegin) begin();
}

boot().then(() => {
  try { sessionStorage.removeItem("ezhuthu:reloaded"); } catch (_) { /* off */ }
}).catch((e) => {
  diag("boot_failed", { message: String(e.message).slice(0, 160) });
  console.error(e);
  // Most likely a half-updated cache (new app.js, old module). Reload once, fetching fresh copies.
  try {
    if (!sessionStorage.getItem("ezhuthu:reloaded")) {
      sessionStorage.setItem("ezhuthu:reloaded", "1");
      flushDiag();
      return location.reload();
    }
  } catch (_) { /* storage off: fall through and tell the student */ }
  $("said-en").textContent = "Could not start: " + e.message;
  // a blind student must hear that something is wrong, not face a silent page
  const tell = () => {
    window.removeEventListener("keydown", tell, true);
    window.removeEventListener("pointerdown", tell, true);
    beep(220, 300);
    // Tamil from the server if it can; else English, which every browser voice can say
    fetch("/api/tts", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: "தேர்வைத் தொடங்க முடியவில்லை. ஆசிரியரை அழையுங்கள்.", rate: 1 }) })
      .then((r) => (r.status === 200 ? r.blob() : null))
      .then((b) => b ? new Audio(URL.createObjectURL(b)).play() : Promise.reject())
      .catch(() => {
        const u = new SpeechSynthesisUtterance("The exam could not start. Please call your teacher.");
        u.lang = "en-IN";
        speechSynthesis.speak(u);
      });
  };
  window.addEventListener("keydown", tell, true);
  window.addEventListener("pointerdown", tell, true);
  $("wispr-box").addEventListener("input", tell, { once: true });
});
