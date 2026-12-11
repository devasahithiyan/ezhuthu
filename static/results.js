// Spoken results (served only when the server runs with EZHUTHU_RESULTS=1; see app/results.py).
// The student types the results code the teacher gave them and hears the total, the teacher's note,
// and each answer with its mark, in the exam's language. Keys: Space pauses, the arrow keys move
// between parts, R starts again. The voice is the exam's own (server audio, else the browser's).
import "./say_as.js"; // how the voices say "Ezhuthu" (speech only)
import { Speaker } from "./voice.js";

const $ = (id) => document.getElementById(id);
const sp = new Speaker();
let lines = [];
let at = 0;
let lang = "ta";
let paused = false;
let gen = 0;

const KEYS = {
  ta: "இடைவெளி விசை: நிறுத்த அல்லது தொடர. அம்புக்குறி விசைகள்: முந்தைய அல்லது அடுத்த பகுதி. R: மீண்டும் தொடக்கத்திலிருந்து.",
  en: "Space: pause or go on. Arrow keys: previous or next part. R: from the start.",
};

function show() {
  const l = lines[at];
  if (!l) return;
  $("now").textContent = lang === "en" ? l.en : l.ta;
  $("now-en").textContent = lang === "en" ? "" : l.en;
  [...$("all").children].forEach((li, i) => li.classList.toggle("on", i === at));
  $("pause").textContent = paused ? "Go on" : "Pause";
}

async function play(from) {
  const g = ++gen;
  at = Math.max(0, Math.min(from, lines.length - 1));
  paused = false;
  while (g === gen && at < lines.length) {
    show();
    try { await sp.speak(lines[at]); } catch (_) { /* a line that cannot be spoken is still on screen */ }
    if (g !== gen) return;
    if (at === lines.length - 1) break;
    at++;
  }
  show();
}

function stop() {
  gen++;
  sp.cancel();
}

async function open(code) {
  $("code-err").textContent = "";
  let r;
  try {
    r = await fetch(`/api/results/${encodeURIComponent(code)}`);
  } catch (_) {
    $("code-err").textContent = "The exam computer did not answer. Check the Wi-Fi and try again.";
    return;
  }
  const j = await r.json().catch(() => ({}));
  if (!r.ok) {
    $("code-err").textContent = j.detail || "That code did not work. Ask your teacher.";
    $("code").focus();
    return;
  }
  lines = j.lines || [];
  lang = j.lang === "en" ? "en" : "ta";
  document.documentElement.lang = lang;
  sp.lang = lang;
  try {
    const cfg = await (await fetch("/api/config")).json();
    sp.server = !!(cfg.tts && cfg.tts !== "browser");
  } catch (_) { sp.server = false; }
  $("all").replaceChildren(...lines.map((l) => {
    const li = document.createElement("li");
    li.textContent = lang === "en" ? l.en : l.ta;
    return li;
  }));
  $("keys").textContent = KEYS[lang];
  $("code-form").hidden = true;
  $("player").hidden = false;
  $("pause").focus();
  play(0);
}

$("code-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const code = $("code").value.trim();
  if (code) open(code);
});
$("prev").addEventListener("click", () => { stop(); play(at - 1); });
$("next").addEventListener("click", () => { stop(); play(at + 1); });
$("again").addEventListener("click", () => { stop(); play(0); });
$("pause").addEventListener("click", () => {
  if (paused) return play(at);
  stop();
  paused = true;
  show();
});
document.addEventListener("keydown", (e) => {
  if ($("player").hidden || e.target === $("code")) return;
  if (e.key === " " || e.key === "Spacebar") { e.preventDefault(); $("pause").click(); }
  else if (e.key === "ArrowRight" || e.key === "ArrowDown") { e.preventDefault(); stop(); play(at + 1); }
  else if (e.key === "ArrowLeft" || e.key === "ArrowUp") { e.preventDefault(); stop(); play(at - 1); }
  else if (e.key === "r" || e.key === "R") { e.preventDefault(); stop(); play(0); }
});

// Space on a focused button would also "click" it on key-up: the keydown above already did the work
document.addEventListener("keyup", (e) => {
  if (!$("player").hidden && (e.key === " " || e.key === "Spacebar") && e.target.tagName === "BUTTON") e.preventDefault();
});

// a code in the address (/results?code=K7PQ-2MXD, from the teacher's page) opens at once on the first key
const given = new URLSearchParams(location.search).get("code");
if (given) $("code").value = given;
