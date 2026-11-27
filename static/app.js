// Ezhuthu exam flow: a voice-only state machine.
// States: welcome -> answer <-> edit -> payload -> confirm -> ... -> finished

import { P, COMMAND_WORDS } from "./prompts_ta.js";
import { Speaker, BrowserSTT } from "./voice.js";
import { WavRecorder, beep } from "./recorder.js";

const $ = (id) => document.getElementById(id);
const speaker = new Speaker();
const recorder = new WavRecorder();

const S = {
  cfg: null,
  paper: null,
  sid: null,
  state: "welcome",
  q: 0,
  answers: [],
  history: [], // per question: stack of sentence snapshots for undo
  events: [], // audit log
  pending: null, // action waiting for yes/no, or for the payload sentence
  fails: 0,
  started: 0,
  deadline: 0,
  warned: false,
  input: "wispr-app", // "wispr-app": Wispr Flow types into a box; "voice": hold space or the button
  sttMode: "browser", // engine for hold-to-talk: "wispr-api" (server key) or "browser" (Chrome)
  browserStt: null,
  lastAudio: null,
  listening: false,
  busy: false,
  ready: false,
};

// ---------------------------------------------------------------- api
async function api(path, body) {
  const r = await fetch(path, body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  if (!r.ok) throw new Error(`${path} ${r.status}: ${await r.text()}`);
  return r.json();
}

// ---------------------------------------------------------------- output
async function say(line) {
  $("said-ta").textContent = line.ta;
  $("said-en").textContent = line.en;
  const li = document.createElement("li");
  li.textContent = line.en;
  $("log").prepend(li);
  await speaker.speak(line);
  // In Wispr mode the app cannot hear the key press, so a low tone tells the student
  // "I have finished speaking, your turn". Otherwise the mic would pick up the app's own voice.
  if (S.input === "wispr-app" && S.ready) beep(520, 110);
}

function setState(st) {
  S.state = st;
  const labels = {
    welcome: "Say 'start' / தொடங்கு", answer: "Answering", edit: "Edit: say a command",
    payload: "Say the new sentence", confirm: "Say yes / no", finished: "Submitted",
  };
  $("state").textContent = labels[st] || st;
  document.body.dataset.state = st;
}

function render() {
  if (!S.paper) return;
  const q = S.paper.questions[S.q];
  $("qnum").textContent = `Question ${S.q + 1} of ${S.paper.questions.length} · ${q.marks} marks`;
  $("qta").textContent = q.text_ta;
  $("qen").textContent = q.text_en;
  const ol = $("answer");
  ol.innerHTML = "";
  for (const s of S.answers[S.q]) {
    const li = document.createElement("li");
    li.textContent = s;
    ol.appendChild(li);
  }
  $("progress").textContent =
    `${S.answers.filter((a) => a.length).length}/${S.answers.length} answered`;
}

// ---------------------------------------------------------------- audit + save
function log(type, extra) {
  S.events.push({ type, q: S.q, t: Date.now() / 1000, ...extra });
}

function snapshot() {
  S.history[S.q].push([...S.answers[S.q]]);
}

async function save(finished = false) {
  const body = {
    id: S.sid, paper_id: S.paper.id, answers: S.answers, events: S.events,
    started: S.started, finished: finished ? Date.now() / 1000 : null,
  };
  try {
    return await api("/api/session", body);
  } catch (e) {
    console.error(e);
    await say(P.saveError);
    return null;
  }
}

// ---------------------------------------------------------------- listening
async function startListening() {
  if (!S.ready || S.listening || S.busy || S.state === "finished") return;
  speaker.cancel();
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
    await say(P.noStt);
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
  S.lastAudio = `${eventId}.wav`; // the server keeps every recording as evidence
  for (let attempt = 0; attempt < 2; attempt++) {
    try {
      const r = await api("/api/stt", body);
      if (r.language && !["ta", "en"].includes(r.language)) {
        await say(P.wrongLang);
        return null;
      }
      return r.text;
    } catch (e) {
      console.warn("wispr failed", e);
    }
  }
  if (BrowserSTT.available()) {
    S.sttMode = "browser";
    S.browserStt = new BrowserSTT("ta-IN");
    $("engine").textContent = "Speech: browser (fallback)";
    await say(P.switchedToBrowser);
  } else await say(P.netError);
  return null;
}

// ---------------------------------------------------------------- Wispr Flow app input
// The student holds the Wispr Flow key and speaks; Wispr Flow types the words into #wispr-box.
// When the text stops changing for SETTLE_MS (or Enter is pressed) it becomes one utterance.
const SETTLE_MS = 1200;
let settleTimer = null;

function wireWisprBox() {
  const box = $("wispr-box");
  const keepFocus = () => {
    if (S.input === "wispr-app" && S.state !== "finished") setTimeout(() => box.focus(), 0);
  };
  box.addEventListener("blur", keepFocus);
  box.addEventListener("input", () => {
    speaker.cancel(); // the student is talking: stop the app's voice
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
  keepFocus();
}

async function takeUtterance() {
  const box = $("wispr-box");
  // A blind student cannot see "press space to begin": the first thing Wispr types
  // (e.g. "தொடங்கு") also starts the app, and is then handled as their first utterance.
  if (!S.begun) await begin();
  if (!S.ready) return;
  if (S.busy) {
    settleTimer = setTimeout(takeUtterance, 400); // finish the current step first
    return;
  }
  const text = box.value.replace(/\s+/g, " ").trim();
  box.value = "";
  if (!text) return;
  beep(660, 70, 2); // received
  S.busy = true;
  $("busy").hidden = false;
  try {
    S.lastAudio = uploadCut();
    await handle(text);
  } finally {
    S.busy = false;
    $("busy").hidden = true;
  }
}

// Save the audio heard since the previous utterance, as evidence behind this one.
function uploadCut() {
  if (!S.rolling) return null;
  const rec = recorder.cut();
  if (rec.seconds < 0.5) return null;
  const eventId = `e${S.events.length}-${Date.now().toString(36)}`;
  api("/api/audio", { session_id: S.sid, event_id: eventId, audio: rec.wav })
    .catch((e) => console.warn("audio upload failed", e));
  return `${eventId}.wav`;
}

// ---------------------------------------------------------------- the brain
async function handle(text) {
  $("heard").textContent = text || "—";
  if (!text || !text.trim()) {
    await say(P.notHeard);
    return;
  }
  const handlers = { welcome: onWelcome, answer: onAnswer, edit: onEdit, payload: onPayload, confirm: onConfirm };
  await (handlers[S.state] || (() => {}))(text);
}

async function intentOf(text) {
  return (await api("/api/intent", { text })).intent;
}

async function onWelcome(text) {
  const it = await intentOf(text);
  if (it && it.intent === "start") return startExam();
  // They may not have heard the instructions yet (e.g. they started by speaking): give them all.
  await say(S.welcomed ? P.sayStart : P.welcome(S.mode, S.input));
  S.welcomed = true;
}

async function startExam() {
  S.started = Date.now() / 1000;
  if (S.minutes) S.deadline = Date.now() + S.minutes * 60_000;
  log("start", { paper: S.paper.id, stt: S.sttMode, mode: S.mode, minutes: S.minutes });
  setState("answer");
  render();
  save();
  await say(P.examIntro(S.paper.title, S.paper.questions.length, S.minutes, S.mode));
  await askQuestion();
}

async function askQuestion() {
  render();
  await say(P.question(S.q + 1, S.paper.questions[S.q], S.input));
}

async function onAnswer(text) {
  const it = await intentOf(text);
  if (it) return command(it);
  // Not a command: it is answer text. Clean it, guard it, read back exactly what was kept.
  const c = await api("/api/clean", { text });
  if (!c.sentences.length) return say(P.notHeard);
  snapshot();
  const from = S.answers[S.q].length + 1;
  S.answers[S.q].push(...c.sentences);
  log("dictate", { raw: text, sentences: c.sentences, engine: S.sttMode, audio: S.lastAudio });
  render();
  save();
  if (!c.guard_ok) await say(P.guardFallback);
  await say(P.heard(c.sentences, from));
}

async function command(it) {
  const n = S.paper.questions.length;
  switch (it.intent) {
    case "repeat":
      return askQuestion();
    case "readback":
      return say(P.readAnswer(S.q + 1, S.answers[S.q]));
    case "edit":
      if (!S.answers[S.q].length) return say(P.emptyAnswer);
      S.fails = 0;
      setState("edit");
      return say(P.editPrompt);
    case "undo":
      return requestUndo();
    case "next":
      if (S.q >= n - 1) return say(P.lastQuestion);
      S.q++;
      return askQuestion();
    case "prev":
      if (S.q === 0) return say(P.firstQuestion);
      S.q--;
      return askQuestion();
    case "goto":
      if (!it.n || it.n < 1 || it.n > n) return say(P.noSuchQuestion(it.n, n));
      S.q = it.n - 1;
      return askQuestion();
    case "status":
      return say(P.status(S.q + 1, n, S.answers.filter((a) => a.length).length,
        S.answers[S.q].length,
        S.deadline ? Math.max(0, Math.ceil((S.deadline - Date.now()) / 60_000)) : null));
    case "time":
      if (!S.deadline) return say(P.noTimer);
      return say(P.timeLeft(Math.max(0, Math.ceil((S.deadline - Date.now()) / 60_000))));
    case "spell": {
      const sents = S.answers[S.q];
      if (!sents.length) return say(P.emptyAnswer);
      const k = it.n === null || it.n === -1 ? sents.length : it.n;
      if (k < 1 || k > sents.length) return say(P.noSuchSentence(k, sents.length));
      return say(P.spell(k, sents[k - 1]));
    }
    case "slower":
      return say(P.speed(speaker.adjust(-0.2)));
    case "faster":
      return say(P.speed(speaker.adjust(+0.2)));
    case "help":
      return say(P.help);
    case "finish":
      return askConfirm({ kind: "finish" },
        P.confirmFinish(S.answers.filter((a) => a.length).length, n));
    case "yes":
    case "no":
    case "start":
      return say(P.help);
    default:
      return say(P.help);
  }
}

// Resolve a spoken target ('last', 'current', 2) to a 1-based sentence number.
function resolveTarget(target) {
  const total = S.answers[S.q].length;
  if (target === "last" || target === "current") return total;
  return target;
}

async function onEdit(text) {
  const r = await api("/api/command", { text, n_sentences: S.answers[S.q].length });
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
  const sents = S.answers[S.q];
  if (cmd.op === "undo") return requestUndo();
  if (cmd.op === "append") {
    const after = cmd.target === "end" ? sents.length : cmd.target;
    if (after < 0 || after > sents.length) return say(P.noSuchSentence(after, sents.length));
    S.pending = { kind: "insert", after };
    setState("payload");
    return say(P.sayInsert);
  }
  const k = resolveTarget(cmd.target);
  if (!k || k < 1 || k > sents.length) return say(P.noSuchSentence(k, sents.length));
  if (cmd.op === "delete") return askConfirm({ kind: "delete", n: k }, P.confirmDelete(k, sents[k - 1]));
  S.pending = { kind: "replace", n: k };
  setState("payload");
  return say(P.sayReplacement(k, sents[k - 1]));
}

async function onPayload(text) {
  const it = await intentOf(text);
  if (it && (it.intent === "no" || it.intent === "undo")) {
    S.pending = null;
    setState("answer");
    return say(P.cancelled);
  }
  const c = await api("/api/clean", { text });
  if (!c.sentences.length) return say(P.notHeard);
  const p = { ...S.pending, raw: text, sentences: c.sentences, audio: S.lastAudio };
  const joined = c.sentences.join(" ");
  if (p.kind === "replace") return askConfirm(p, P.confirmReplace(p.n, joined));
  return askConfirm(p, P.confirmInsert(joined));
}

async function requestUndo() {
  if (!S.history[S.q].length) {
    setState("answer");
    return say(P.nothingToUndo);
  }
  return askConfirm({ kind: "undo" }, P.confirmUndo);
}

async function askConfirm(pending, line) {
  S.pending = pending;
  setState("confirm");
  await say(line);
}

async function onConfirm(text) {
  const it = await intentOf(text);
  if (!it || !["yes", "no"].includes(it.intent)) return say(P.yesNo);
  const p = S.pending;
  S.pending = null;
  if (it.intent === "no") {
    setState("answer");
    return say(P.cancelled);
  }
  if (p.kind === "finish") return finish();
  apply(p);
  setState("answer");
  render();
  save();
  await say(P.applied);
}

// Apply a confirmed change and record it in the audit log.
function apply(p) {
  const sents = S.answers[S.q];
  if (p.kind === "undo") {
    const restore = S.history[S.q].pop();
    S.answers[S.q] = restore;
    log("undo", { restore });
    return;
  }
  snapshot();
  if (p.kind === "delete") {
    log("delete", { n: p.n, before: sents[p.n - 1] });
    sents.splice(p.n - 1, 1);
  } else if (p.kind === "replace") {
    log("replace", { n: p.n, before: sents[p.n - 1], raw: p.raw, sentences: p.sentences, audio: p.audio });
    sents[p.n - 1] = p.sentences.join(" ");
  } else if (p.kind === "insert") {
    log("insert", { after: p.after, raw: p.raw, sentences: p.sentences, audio: p.audio });
    sents.splice(p.after, 0, ...p.sentences);
  }
}

async function finish(timeUp = false) {
  if (S.state === "finished") return;
  log("finish", { time_up: timeUp });
  setState("finished");
  const r = await save(true);
  const words = S.answers.flat().join(" ").split(/\s+/).filter(Boolean).length;
  const ok = r ? r.integrity.ok : false;
  if (r) {
    $("sheet-link").href = r.sheet;
    $("done").hidden = false;
  }
  await say(P.finished(words, ok));
}

// ---------------------------------------------------------------- timer
setInterval(async () => {
  if (!S.deadline || S.state === "finished" || S.state === "welcome") return;
  const left = S.deadline - Date.now();
  $("timer").textContent = left > 0
    ? `${Math.floor(left / 60000)}:${String(Math.floor((left % 60000) / 1000)).padStart(2, "0")}`
    : "0:00";
  if (left <= 5 * 60_000 && !S.warned) {
    S.warned = true;
    if (!S.listening && !S.busy) await say(P.timeWarn);
  }
  if (left <= 0 && !S.busy && !S.listening && S.state !== "finished") {
    await say(P.timeUp);
    await finish(true);
  }
}, 1000);

// ---------------------------------------------------------------- input wiring
function wireInput() {
  const btn = $("talk");
  btn.addEventListener("pointerdown", (e) => { e.preventDefault(); startListening(); });
  btn.addEventListener("pointerup", (e) => { e.preventDefault(); stopListening(); });
  btn.addEventListener("pointerleave", () => stopListening());
  // In Wispr mode the space bar belongs to the text box (Wispr types into it), so only
  // the on-screen button triggers the Chrome fallback.
  window.addEventListener("keydown", (e) => {
    if (e.code !== "Space" || e.repeat || S.input === "wispr-app") return;
    e.preventDefault();
    startListening();
  });
  window.addEventListener("keyup", (e) => {
    if (e.code !== "Space" || S.input === "wispr-app") return;
    e.preventDefault();
    stopListening();
  });
}

// ---------------------------------------------------------------- begin
let beginning = null;
function begin() {
  if (!beginning) beginning = doBegin();
  return beginning;
}

async function doBegin() {
  S.begun = true;
  window.removeEventListener("keydown", begin, true);
  window.removeEventListener("pointerdown", begin, true);
  $("intro").hidden = true;
  if (S.input === "wispr-app") {
    try {
      await recorder.startRolling();
      S.rolling = true;
    } catch (e) {
      console.warn("no microphone access: recordings will not be kept", e);
      S.rolling = false;
    }
  }
  setTimeout(() => { S.ready = true; }, 0); // the press that began things is not an utterance
  if (S.resumed) {
    await say(P.resumed);
    return askQuestion();
  }
  // If the student began by speaking through Wispr, their words are on the way: let them
  // be handled (onWelcome gives the full instructions if they were not "start").
  await new Promise((r) => setTimeout(r, 600));
  if ($("wispr-box").value.trim()) return;
  S.welcomed = true;
  await say(P.welcome(S.mode, S.input));
}

// ---------------------------------------------------------------- boot
// A session comes from the teacher page (/?session=id). Opening / directly starts a
// practice session on the first paper, so anyone can try it at once.
async function loadSession() {
  const url = new URL(location.href);
  let sid = url.searchParams.get("session");
  if (!sid) {
    const papers = await api("/api/papers");
    const st = await api("/api/setup", { paper_id: papers[0].id, mode: "practice" });
    sid = st.id;
    url.searchParams.set("session", sid);
    history.replaceState(null, "", url);
  }
  return api(`/api/session/${sid}`);
}

async function boot() {
  S.cfg = await api("/api/config");
  const ses = await loadSession();
  S.sid = ses.id;
  S.mode = ses.mode;
  S.minutes = ses.minutes;
  S.paper = await api(`/api/papers/${ses.paper_id}`);
  S.answers = ses.answers || S.paper.questions.map(() => []);
  S.history = S.paper.questions.map(() => []); // undo covers changes made in this tab
  S.events = ses.events || [];
  S.resumed = S.events.some((e) => e.type === "start");
  if (S.resumed) {
    S.started = ses.started;
    if (S.minutes) S.deadline = ses.started * 1000 + S.minutes * 60_000;
  }
  $("mode").textContent = S.mode === "exam" ? "EXAM" : "PRACTICE";
  document.body.dataset.mode = S.mode;

  S.input = ses.input === "voice" ? "voice" : "wispr-app";
  document.body.dataset.input = S.input;
  S.sttMode = S.cfg.stt === "wispr-api" ? "wispr-api" : "browser";
  if (BrowserSTT.available()) S.browserStt = new BrowserSTT("ta-IN");
  else if (S.sttMode === "browser") {
    S.cfg.notes.push(S.input === "wispr-app"
      ? "This browser has no built-in speech recognition, so the on-screen button will not work. Wispr Flow input still works."
      : "This browser has no built-in speech recognition. Use Chrome, or choose Wispr Flow input on the teacher page.");
  }
  $("engine").textContent = S.input === "wispr-app"
    ? "Voice: Wispr Flow app"
    : `Voice: ${S.sttMode === "wispr-api" ? "Wispr Flow API" : "Chrome speech"}`;
  $("wispr-panel").hidden = S.input !== "wispr-app";
  $("talk-hint").textContent = S.input === "wispr-app"
    ? "Backup: hold this button to use Chrome speech instead"
    : "Hold to speak (or hold space)";
  await speaker.ready;
  if (!speaker.hasTamil) {
    S.cfg.notes.push("No Tamil voice found on this device, so prompts are spoken in English. " +
      "On macOS add the Tamil voice in System Settings → Accessibility → Spoken Content; on Android install Google Tamil text-to-speech.");
  }
  const notes = $("notes");
  for (const n of S.cfg.notes) {
    const li = document.createElement("li");
    li.textContent = n;
    notes.appendChild(li);
  }
  $("paper-title").textContent = S.paper.title;
  $("paper-en").textContent = S.paper.title_en;
  render();
  wireInput();
  wireWisprBox();
  if (ses.finished) {
    setState("finished");
    $("sheet-link").href = `/sheet/${S.sid}`;
    $("done").hidden = false;
    $("intro").hidden = true;
    return;
  }
  setState(S.resumed ? "answer" : "welcome");

  // Browsers only allow audio after a user gesture. Any key, tap, or the first words Wispr
  // types count, so a blind student never has to find a "start" control on screen.
  window.addEventListener("keydown", begin, true);
  window.addEventListener("pointerdown", begin, true);

  // ?debug=1 exposes a hook that feeds text as if it had been spoken (for automated testing).
  if (new URL(location.href).searchParams.get("debug") === "1") {
    window.__ezhuthu = { say: (t) => handle(t), state: () => S };
  }
}

boot().catch((e) => {
  console.error(e);
  $("said-en").textContent = "Could not start: " + e.message;
});
