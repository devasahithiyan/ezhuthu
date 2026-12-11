// "Test this computer": the speakers, the Tamil voice, Wispr Flow and the microphone, in about a
// minute, with no exam. It never creates a session and uploads nothing: it only reads /api/config,
// /healthz, cleans one word and asks for the exam's own voice (/api/tts).
import "./say_as.js"; // how the voices say "Ezhuthu" (speech only)
import { Speaker } from "./voice.js";
import { WavRecorder, cue } from "./recorder.js";
import { CHECK } from "./check_lines.js";
import { netVerdict, voiceVerdict, flowVerdict, langVerdict, micVerdict, summary } from "./check_logic.js";

const $ = (id) => document.getElementById(id);
const params = new URLSearchParams(location.search);
const DEBUG = params.get("debug") === "1";
const WAIT_S = DEBUG && Number(params.get("wait")) > 0 ? Number(params.get("wait")) : 30;
const SETTLE_MS = 600; // the exam's value: Wispr pastes a whole phrase at once
const MIC_WAIT_MS = 20000; // a permission prompt nobody answers
const ORDER = ["net", "voice", "flow", "lang", "mic"];
const BADGE = { ok: "OK", warn: "Check", fix: "Fix" };

const speaker = new Speaker();
let lang = "ta";
let step = "idle";
let cfg = null;
let mic = null;
let listening = false;
const rows = {};

const say = (key) => speaker.speak(CHECK[key]);
const text = (key) => CHECK[key][lang];

// ---------------------------------------------------------------- results
function setRow(key, v) {
  rows[key] = v;
  let li = $("row-" + key);
  if (!li) {
    li = document.createElement("li");
    li.id = "row-" + key;
    for (const cls of ["badge", "row-title", "row-text"]) {
      const el = document.createElement(cls === "row-text" ? "p" : "span");
      el.className = cls;
      li.appendChild(el);
    }
    const after = ORDER.slice(ORDER.indexOf(key) + 1).map((k) => $("row-" + k)).find(Boolean);
    $("results").insertBefore(li, after || null);
  }
  li.dataset.level = v.level;
  li.querySelector(".badge").textContent = BADGE[v.level];
  li.querySelector(".row-title").textContent = v.title;
  li.querySelector(".row-text").textContent = v.text;
}

function dropRow(key) {
  delete rows[key];
  const li = $("row-" + key);
  if (li) li.remove();
}

// ---------------------------------------------------------------- the exam computer
async function netStep() {
  let ok = !!cfg;
  const times = [];
  for (let i = 0; i < 3; i++) {
    const t = performance.now();
    try {
      const r = await fetch("/healthz", { cache: "no-store" });
      if (!r.ok) ok = false;
    } catch (_) { ok = false; }
    times.push(performance.now() - t);
  }
  times.sort((a, b) => a - b);
  // the exam's cleaning route, with no session: it only cleans, and records nothing
  try {
    await fetch("/api/clean", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text: "வணக்கம்" }) });
  } catch (_) { /* the health check above already decided */ }
  const local = ["localhost", "127.0.0.1", "::1", "[::1]"].includes(location.hostname);
  setRow("net", netVerdict({ ok, ms: Math.round(times[1]), local, origin: location.origin }));
}

// ---------------------------------------------------------------- the microphone
function micStart() {
  const secure = !!window.isSecureContext && !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia);
  if (!secure) return { secure: false, ready: Promise.resolve({}) };
  const recorder = new WavRecorder();
  const state = { settled: false };
  const rolling = recorder.startRolling().then(
    () => { state.settled = true; return {}; },
    (e) => { state.settled = true; return { error: (e && e.name) || "Error" }; },
  );
  const ready = Promise.race([
    rolling,
    new Promise((r) => setTimeout(() => r({ error: "NoAnswer" }), MIC_WAIT_MS)),
  ]);
  return { secure: true, recorder, ready, rolling, state };
}

async function micEnd() {
  const { secure, recorder, rolling, state } = mic;
  const got = await mic.ready;
  let seconds = 0;
  let rms = 0;
  if (!got.error && recorder.ctx) {
    ({ seconds, rms } = recorder.cut());
  }
  try {
    if (recorder && recorder.node) recorder.node.onaudioprocess = null;
    if (recorder && recorder.stream) recorder.stream.getTracks().forEach((t) => t.stop());
    if (recorder && recorder.ctx) recorder.ctx.close();
  } catch (_) { /* already closed */ }
  if (rolling && !state.settled) {
    // permission may still be granted later: switch the microphone off the moment it is
    rolling.then((r) => {
      if (r.error) return;
      try {
        if (recorder.node) recorder.node.onaudioprocess = null;
        if (recorder.stream) recorder.stream.getTracks().forEach((t) => t.stop());
        if (recorder.ctx) recorder.ctx.close();
      } catch (_) { /* already closed */ }
    });
  }
  return micVerdict({ secure, origin: location.origin, error: got.error, seconds, rms });
}

// ---------------------------------------------------------------- the voice
function voiceStep() {
  const line = text("testLine");
  const vq = $("voice-q");
  vq.textContent = "";
  if (lang === "en") vq.append("Did you hear “Welcome to Ezhuthu” in a clear voice?");
  else {
    const w = document.createElement("span");
    w.lang = "ta";
    w.textContent = "எழுத்துக்கு வருக";
    vq.append("Did you hear “", w, "” (Welcome to Ezhuthu) in a clear voice?");
  }
  $("voice-step").hidden = false;
  step = "voice";
  const vs = { fetched: false, played: false, server: false };
  // the same path the exam uses: the server's audio when it has a voice, else the browser's
  const play = async () => {
    speaker.cancel();
    vs.server = !!speaker.server;
    if (speaker.server) {
      const blobs = await Promise.all(Speaker.pieces(line).map((p) => speaker._audio(p)));
      vs.fetched = blobs.every(Boolean);
      vs.server = !!speaker.server && vs.fetched; // a 204 switches it off; with pre-made audio only, a line without it
      if (vs.server) {                            // is said by the browser's voice, as in the exam
        vs.played = vs.fetched ? await speaker._speakServer(line) : false;
        return;
      }
    }
    vs.fetched = vs.played = true;
    await speaker.speak(CHECK.testLine);
  };
  return new Promise((resolve) => {
    let playing = play();
    let closed = false;
    const verdict = async (heard) => {
      await playing;
      setRow("voice", voiceVerdict({ lang, server: vs.server, fetched: vs.fetched, played: vs.played, heard, browserTamil: !!speaker.voice }));
    };
    const close = () => {
      if (closed) return;
      closed = true;
      $("voice-step").hidden = true;
      resolve();
    };
    $("heard-yes").onclick = async () => { await verdict(true); close(); };
    $("heard-no").onclick = async () => { await verdict(false); $("voice-skip").hidden = false; };
    $("heard-again").onclick = () => { playing = play(); };
    $("voice-skip").onclick = close;
  });
}

// ---------------------------------------------------------------- Wispr Flow
// Wispr types a list or "new line" as a line break: that is a break, never a space (as in the exam).
const flowLines = (raw) => String(raw || "").replace(/([^\s.?!।:;,])[ \t]*(?:\r?\n\s*)+/g, "$1. ").replace(/\s+/g, " ").trim();

function flowStep() {
  const box = $("check-box");
  box.value = "";
  box.readOnly = false;
  $("flow-label").textContent = lang === "en"
    ? "Hold the Wispr Flow key, say “Hello”, and let go. The word appears here."
    : "Hold the Wispr Flow key, say “வணக்கம்”, and let go. The word appears here.";
  $("flow-step").hidden = false;
  box.hidden = false;
  $("flow-label").hidden = false;
  $("flow-skip").hidden = false;
  $("flow-again").hidden = true;
  step = "flow";
  listening = true;
  return new Promise((resolve) => {
    let settle = null;
    let timer = null;
    let done = false;
    const end = (r) => {
      if (done) return;
      done = true;
      listening = false;
      clearTimeout(settle);
      clearTimeout(timer);
      box.oninput = box.onkeydown = $("flow-skip").onclick = null;
      box.readOnly = true;
      resolve(r);
    };
    const take = () => {
      const t = flowLines(box.value);
      if (!t) return;
      cue("received");
      end({ text: t });
    };
    box.oninput = () => { clearTimeout(settle); settle = setTimeout(take, SETTLE_MS); };
    box.onkeydown = (e) => {
      if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); clearTimeout(settle); take(); }
    };
    $("flow-skip").onclick = () => end({ skipped: true });
    say("sayWord").then(() => {
      if (done) return;
      cue("turn");
      box.focus();
      timer = setTimeout(() => end({ timeout: true }), WAIT_S * 1000);
    });
  });
}

// Keep focus in the box while it waits, so Wispr's typing lands there, but never trap the keyboard:
// only take focus back when it fell to nothing. Typing that starts elsewhere is redirected into it.
function wireFlowBox() {
  const box = $("check-box");
  const keepFocus = () => setTimeout(() => {
    if (listening && (document.activeElement === document.body || document.activeElement === null)) box.focus();
  }, 0);
  box.addEventListener("blur", keepFocus);
  document.addEventListener("click", keepFocus);
  document.addEventListener("keydown", (e) => {
    if (!listening || e.target === box) return;
    const paste = (e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "v";
    const typing = e.key.length === 1 && !e.metaKey && !e.ctrlKey && !e.altKey;
    const t = e.target;
    const editable = t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName));
    if ((paste || (typing && e.key !== " ")) && !editable) box.focus();
  }, true);
}

// ---------------------------------------------------------------- the run
async function finish(r) {
  step = "finishing";
  const micRow = await micEnd();
  setRow("flow", flowVerdict({ text: r.text, skipped: r.skipped, seconds: WAIT_S, micCode: micRow.code }));
  setRow("lang", langVerdict(r.text, lang));
  setRow("mic", micRow);
  $("check-box").hidden = true;
  $("flow-label").hidden = true;
  $("flow-skip").hidden = true;
  const all = ORDER.map((k) => rows[k]).filter(Boolean);
  const sum = summary(all);
  $("summary").textContent = sum.text;
  $("summary").dataset.level = sum.level;
  const retry = rows.flow.level !== "ok" || rows.lang.level !== "ok";
  $("flow-again").hidden = !retry || !!r.skipped;
  $("flow-step").hidden = $("flow-again").hidden;
  $("after").hidden = false;
  step = "done";
  if (r.text) await say("arrived");
  else if (!r.skipped) { cue("error"); await say("nothing"); }
  cue(sum.level === "fix" ? "error" : "done");
  await say(sum.level === "fix" ? "fix" : "ready");
}

async function start() {
  if (step !== "idle") return;
  step = "starting";
  lang = document.querySelector('input[name="clang"]:checked').value;
  document.querySelectorAll('input[name="clang"]').forEach((i) => { i.disabled = true; });
  $("check-start").disabled = true;
  speaker.lang = lang;
  mic = micStart(); // inside the button press, so the browser may ask for the microphone
  try {
    const r = await fetch("/api/config", { cache: "no-store" });
    cfg = r.ok ? await r.json() : null;
  } catch (_) { cfg = null; }
  speaker.server = !!(cfg && cfg.tts && cfg.tts !== "browser");
  await Promise.race([speaker.ready, new Promise((r) => setTimeout(r, 3000))]);
  netStep();
  await say("intro");
  await voiceStep();
  await finish(await flowStep());
}

async function again() {
  // Try again: only Wispr Flow and the microphone are tested once more
  for (const k of ["flow", "lang", "mic"]) dropRow(k);
  $("summary").textContent = "";
  $("after").hidden = true;
  mic = micStart();
  await finish(await flowStep());
}

wireFlowBox();
if (params.get("lang") === "en") $("clang-en").checked = true;
$("check-start").addEventListener("click", start);
$("flow-again").addEventListener("click", again);
$("check-again").addEventListener("click", () => {
  const q = new URLSearchParams(location.search);
  q.set("lang", document.querySelector('input[name="clang"]:checked').value);
  location.search = q.toString();
});
if (DEBUG) {
  window.__check = {
    rows: () => Object.fromEntries(Object.entries(rows).map(([k, v]) => [k, { level: v.level, text: v.text }])),
    state: () => step,
  };
}
