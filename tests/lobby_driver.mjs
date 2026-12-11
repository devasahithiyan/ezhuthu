// Runs the exam list's steps (static/lobby_logic.js) against a real Ezhuthu server, as the page would,
// with the voice replaced by a list of what would have been spoken. Not a test: tests/test_r56_exams.py
// gives it a script and checks what comes back.
//   node tests/lobby_driver.mjs '{"base": "http://127.0.0.1:8000", "platform": "mac", "steps": [{"wake": true}, {"key": "1"}, {"said": "Meena"}]}'
import { createLobby } from "../static/lobby_logic.js";

const cfg = JSON.parse(process.argv[2]);
let inflight = 0;
let spoken = [];
const out = { steps: [], go: null, handoff: null, practised: null, api: [] };
const io = {
  platform: cfg.platform || "mac",
  speak: (line, lang) => { spoken.push({ lang, text: lang === "en" ? line.en : line.ta }); return new Promise((r) => setTimeout(r, 1)); },
  async api(method, path, body, token) {
    inflight++;
    try {
      const r = await fetch(cfg.base + path, {
        method, headers: { ...(body ? { "Content-Type": "application/json" } : {}), ...(token ? { "X-Session-Token": token } : {}) },
        body: body ? JSON.stringify(body) : undefined,
      });
      const j = await r.json().catch(() => ({}));
      out.api.push([method, path, r.status]);
      if (!r.ok) throw { status: r.status, detail: typeof j.detail === "string" ? j.detail : "" };
      return j;
    } finally { inflight--; }
  },
  go: (url) => { out.go = url; },
  handoff: (sid) => { out.handoff = sid; },
  practised: (who) => { out.practised = who; },
  wait: () => new Promise((r) => setTimeout(r, 1)),
  show: () => {},
};
const lb = createLobby(io);
const settle = async () => { // until no call is waiting and nothing new was said for 40 ms
  let n = -1;
  for (let i = 0; i < 400; i++) {
    await new Promise((r) => setTimeout(r, 10));
    if (inflight === 0 && spoken.length === n) { await new Promise((r) => setTimeout(r, 30)); if (inflight === 0 && spoken.length === n) return; }
    n = spoken.length;
  }
};
await lb.start();
for (const s of cfg.steps) {
  spoken = [];
  if (s.wake) lb.wake();
  else if (s.key !== undefined) lb.key(s.key);
  else if (s.said !== undefined) lb.said(s.said);
  await settle();
  out.steps.push({ step: s, state: lb.state, lang: lb.lang, spoken, exam: lb.exam && lb.exam.id, student: lb.student });
}
out.session = lb.session;
console.log(JSON.stringify(out));
