// Lists every fixed line the app speaks for the bundled paper (questions, options, prompts), split
// into the same pieces the browser asks the server for (see Speaker.pieces in static/voice.js).
// Used by tools/prebake_tts.py to pre-make natural-voice audio that ships with the app.
import { readFileSync } from "node:fs";
import { P } from "../static/prompts_ta.js";
import { L } from "../static/lobby_logic.js";

const paper = JSON.parse(readFileSync(new URL("../data/papers/class10_science.json", import.meta.url), "utf8"));
const pieces = (text) => {
  const parts = (text || "").match(/[^.?!:।]+[.?!:।]*/g) || [];
  const out = [];
  for (const p of parts.map((x) => x.trim()).filter(Boolean)) {
    if (out.length && /\d$/.test(out[out.length - 1].replace(/[.]$/, "")) && /^\d/.test(p)) out[out.length - 1] += p;
    else out.push(p);
  }
  return out;
};
const out = { ta: new Set(), en: new Set() };
const add = (line) => { for (const l of ["ta", "en"]) for (const p of pieces(line[l])) out[l].add(p); };
const n = paper.questions.length;
for (const input of ["wispr-app", "voice"]) {
  paper.questions.forEach((q, i) => add(P.question(i + 1, q, input)));
  for (const key of ["mac", "windows", "other"]) { add(P.welcomeGo("exam", input, key)); add(P.welcomeGo("practice", input, key)); }
  add(P.help(input));
  for (const type of ["blank", "choose", "short", "long"]) add(P.helpFor(type, input));
  add(P.helpFull(input));
  // the question said again without the how-to-answer sentence (it was already said for this kind)
  paper.questions.forEach((q, i) => add(P.question(i + 1, q, input, false)));
}
for (const sec of paper.sections) {
  const k = paper.questions.filter((q) => q.section === sec.id);
  add(P.section(sec, k.length, k[0].marks));
}
for (const mode of ["exam", "practice"]) for (const m of [null, paper.minutes, paper.minutes + 10, paper.minutes + 15, paper.minutes + 30])
  { add(P.examIntro(paper.title, n, m, mode)); add(P.examIntro(paper.title_en, n, m, mode)); }
for (const [k, v] of Object.entries(P)) if (v && typeof v === "object" && typeof v.ta === "string") add(v);
for (let i = 1; i <= 12; i++) add({ ta: `வாக்கியம் ${i}:`, en: `Sentence ${i}:` });
add(P.heard(["."], 1));
for (let i = 1; i <= 8; i++) add(P.added(i, 1));
for (let i = 1; i <= n; i++) { add(P.flagged(i)); add(P.unflagged(i)); add(P.notFlagged(i)); }
// review and finish lines for every combination of unanswered / flagged questions (small papers)
const subsets = (xs) => xs.reduce((acc, x) => acc.concat(acc.map((s) => [...s, x])), [[]]);
const qs = paper.questions.map((_, i) => i + 1);
if (n <= 6) for (const empty of subsets(qs)) for (const flagged of subsets(qs)) {
  for (let cur = 0; cur <= n; cur++) add(P.review(empty, flagged, n, cur));
  add(P.confirmFinish(n - empty.length, n, empty, flagged));
}
// the exam list and its spoken start (round 56): every fixed line, and the bundled paper as a listed exam.
// Lines with a student's name or words in them are made live (or by the browser) as before.
for (const [k, v] of Object.entries(L)) if (v && typeof v === "object" && typeof v.ta === "string") add(v);
for (const c of L.count) add(c);
for (let i = 1; i <= 9; i++) add(L.listIntro(i));
for (const lang of ["ta", "en"]) {
  const title = lang === "en" ? paper.title_en : paper.title;
  for (const mode of ["exam", "practice"]) for (const minutes of mode === "exam" ? [paper.minutes, paper.minutes + 10, paper.minutes + 15, paper.minutes + 30] : [null]) {
    const marks = paper.questions.reduce((a, q) => a + (q.marks || 0), 0);
    for (const input of ["wispr-app", "voice"]) {
      const e = { title, lang, mode, input, questions: n, marks, minutes };
      for (let i = 1; i <= 9; i++) add(L.item(i, e));
      for (const key of ["mac", "windows", "other"]) add(L.askName(e, input, key));
      add(L.instructions(e));
    }
  }
}
console.log(JSON.stringify({ ta: [...out.ta], en: [...out.en] }));
