// Unit checks of static/lobby_logic.js (the exam list's words), run by tests/test_r56_exams.py.
// Prints one JSON line: {"failed": [...], "checked": n}. Not a test module by itself.
import { isSkip, norm, yesNo, isStart, isRepeat, isBack, pickFrom, L, createLobby } from "../static/lobby_logic.js";

const failed = [];
let checked = 0;
const eq = (what, got, want) => {
  checked++;
  if (JSON.stringify(got) !== JSON.stringify(want)) failed.push({ what, got, want });
};

// ---- picking an exam
const three = [
  { id: "a", title: "Class 10 Science", lang: "en" },
  { id: "b", title: "அறிவியல் அலகுத் தேர்வு", lang: "ta" },
  { id: "c", title: "History revision", lang: "en" },
];
const picks = [
  ["1", 0], ["2", 1], ["3", 2], ["4", null], ["0", null], ["12", null], ["1 2", null], ["exam 2", 1], ["number 3.", 2],
  ["one", 0], ["One.", 0], ["two", 1], ["the second one", null], ["second", 1], ["third exam", 2], ["three", 2],
  ["exam number two please", 1], ["first", 0],
  ["ஒன்று", 0], ["ஒன்று.", 0], ["ஒண்ணு", 0], ["இரண்டு", 1], ["ரெண்டு", 1], ["இரண்டாவது", 1], ["இரண்டாவது தேர்வு", 1],
  ["மூன்றாவது", 2], ["மூணு", 2], ["முதல் தேர்வு", 0], ["2-வது", 1], ["இரண்டாவது தேர்வை எடுக்கிறேன்", 1],
  ["won", 0], ["to", 1], ["too", 1], ["tree", 2], ["for", null], ["I want to write", null], ["ate", null],
  ["science", 0], ["the science exam", 0], ["history", 2], ["அறிவியல்", 1], ["revision", 2],
  ["exam", null], ["", null], ["hello", null], ["what", null],
];
for (const [t, want] of picks) eq(`pickFrom(${JSON.stringify(t)})`, pickFrom(t, three), want);
eq("pickFrom one exam '1'", pickFrom("1", [three[0]]), 0);
eq("pickFrom one exam 'two'", pickFrom("two", [three[0]]), null);
eq("pickFrom no exams", pickFrom("1", []), null);
// a title word shared by two exams picks neither
eq("shared title word", pickFrom("science", [{ title: "Science one" }, { title: "Science two" }]), null);

// ---- yes / no
for (const t of ["yes", "Yes.", "yeah", "ok", "okay", "Yes, that's me", "correct", "right", "sure", "ஆமாம்", "ஆமாம்.", "ஆமா", "ஆம்", "சரி", "ஆமாங்க", "சரிங்க", "எஸ்", "ok yes"])
  eq(`yesNo(${t})`, yesNo(t), "yes");
for (const t of ["no", "No.", "nope", "no, I am Arun", "wrong", "இல்லை", "இல்ல", "இல்லைங்க", "வேண்டாம்", "தவறு", "தப்பு", "மறுபடியும்"])
  eq(`yesNo(${t})`, yesNo(t), "no");
for (const t of ["", "Meena", "maybe", "I don't know", "என் பெயர் மீனா", "nobody", "yesterday", "okra", "சரியா"])
  eq(`yesNo(${t})`, yesNo(t), null);

for (const t of ["It is not me.", "ஆமா இல்ல", "Correct, no wait", "yes no", "ஆமாம் இல்லை"])
  eq(`yesNo(${t})`, yesNo(t), "no");
for (const t of ["Yes, one minute", "Ready? Not yet.", "சரி கொஞ்சம் இருங்க", "ஆமா ஒரு நிமிஷம் இருங்க", "yes wait"])
  eq(`isStart(${t})`, isStart(t), false);

// ---- start, repeat, back
for (const t of ["start", "Start.", "Start the exam", "begin", "I'm ready", "ready", "let's start", "go", "yes", "ok start",
  "தொடங்கு", "தொடங்கு.", "தொடங்குங்கள்", "தொடங்கலாம்", "ஆரம்பி", "ஆரம்பிக்கலாம்", "ஸ்டார்ட்", "ரெடி", "தயார்", "சரி"])
  eq(`isStart(${t})`, isStart(t), true);
for (const t of ["", "what", "repeat", "stop", "no", "starting is hard", "goal", "இல்லை", "நிறுத்து"])
  eq(`isStart(${t})`, isStart(t), false);
for (const t of ["repeat", "Repeat please", "again", "say it again", "what", "pardon", "sorry", "மீண்டும்", "திரும்ப சொல்லு", "என்ன"])
  eq(`isRepeat(${t})`, isRepeat(t), true);
for (const t of ["start", "yes", "Meena", "whatever"]) eq(`isRepeat(${t})`, isRepeat(t), false);
for (const t of ["back", "go back", "change exam", "another exam", "exam list", "வேறு தேர்வு", "பின்னால்", "பட்டியல்"])
  eq(`isBack(${t})`, isBack(t), true);
for (const t of ["backpack", "start", "yes", "Meena"]) eq(`isBack(${t})`, isBack(t), false);
eq("norm", norm("  Yes, That's ME!  "), "yes thats me");

// ---- every line has both languages, and no line is empty
const sample = { id: "x", title: "Science", lang: "en", mode: "exam", input: "wispr-app", questions: 4, marks: 10, minutes: 30, on_list: true };
const lines = [];
for (const [k, v] of Object.entries(L)) if (!Array.isArray(v) && typeof v !== "function") lines.push([k, v]);
L.count.forEach((x, i) => lines.push([`count[${i}]`, x]));
for (const n of [1, 3]) lines.push([`listIntro(${n})`, L.listIntro(n)]);
lines.push(["notOnList", L.notOnList("Ramesh")], ["taken", L.taken("Meena")], ["confirm", L.confirm("Meena")], ["heardBack", L.heardBack("hello")]);
for (const plat of ["mac", "windows", "other"]) {
  for (const input of ["wispr-app", "voice"]) {
    const e = { ...sample, input };
    lines.push([`askName(${plat},${input})`, L.askName(e, input, plat)], [`sound(${plat},${input})`, L.sound("Meena", input, plat)]);
  }
}
for (const e of [sample, { ...sample, minutes: null, mode: "practice" }, { ...sample, minutes: null }, { ...sample, questions: 1, marks: 1 }]) {
  lines.push([`item(${e.mode},${e.minutes})`, L.item(1, e)], [`instructions(${e.mode},${e.minutes},${e.marks})`, L.instructions(e)]);
}
eq("one mark singular", /1 question, 1 mark in all/.test(L.instructions({ ...sample, questions: 1, marks: 1 }).en), true);
eq("every line checked", lines.length >= 30, true);
eq("read-back has one full stop", L.heardBack("இன்று மழை பெய்கிறது.").ta.startsWith("நான் கேட்டது: இன்று மழை பெய்கிறது. சரியாக"), true);
eq("read-back en has one full stop", L.heardBack("Hello there!").en.startsWith("I heard: Hello there. If"), true);
eq("not-on-list has one full stop", L.notOnList("12.").en.startsWith("Roll number 12 is not on"), true);
// roll number only (13 Dec): no line asks for or says a name
for (const [k, v] of [["askName", L.askName(sample, "wispr-app", "mac")], ["noName", L.noName], ["nameAgain", L.nameAgain], ["confirm", L.confirm("12")], ["sound", L.sound("12", "wispr-app", "mac")]]) {
  eq(`${k} has no name`, /\bname\b|பெயர்/i.test(v.en + v.ta), false);
}
eq("confirm says the roll number", L.confirm("12").en, "Roll number 12. Is that right? Say yes or no.");
for (const [k, x] of lines) {
  eq(`line ${k} has en`, typeof x?.en === "string" && x.en.trim().length > 0 && !/undefined|NaN|null|\[object/.test(x.en), true);
  eq(`line ${k} has ta`, typeof x?.ta === "string" && x.ta.trim().length > 0 && !/undefined|NaN|null|\[object/.test(x.ta), true);
}
// the Tamil lines are in Tamil (the English ones may name keys like fn)
for (const [k, x] of lines) if (x && x.ta) eq(`line ${k} ta is Tamil`, /[஀-௿]/.test(x.ta), true);
// a practice exam (no minutes) says so, in both languages
const pr = L.item(2, { ...sample, minutes: null, mode: "practice" });
eq("practice item en", /no time limit/.test(pr.en), true);
eq("practice item ta", /நேரக் கட்டுப்பாடு இல்லை/.test(pr.ta), true);
eq("one question singular", /1 question,/.test(L.item(1, { ...sample, questions: 1, marks: 1 }).en), true);

// ---- the steps, with a fake server: Tamil student on a Tamil-only list
async function run(exams, steps, answers) {
  const spoken = [], calls = [];
  let went = null;
  const io = {
    platform: "mac",
    speak: async (line, lang) => { spoken.push([lang, lang === "en" ? line.en : line.ta]); },
    api: async (m, path, body) => {
      calls.push([m, path, body]);
      if (path === "/api/exams") return exams;
      const a = answers(m, path, body);
      if (a && a.error) throw a.error;
      return a;
    },
    go: (u) => { went = u; }, handoff: () => {}, practised: () => {}, wait: async () => {}, show: () => {},
  };
  const lb = createLobby(io);
  await lb.start();
  const states = [];
  for (const s of steps) {
    spoken.length = 0;
    if (s === "WAKE") lb.wake(); else if (s.startsWith("KEY:")) lb.key(s.slice(4)); else await lb.said(s);
    await new Promise((r) => setTimeout(r, 5));
    states.push([s, lb.state, spoken.map((x) => x[0]).join(""), spoken.map((x) => x[1]).join(" | ")]);
  }
  return { states, went, calls, lb };
}
const ta = [{ id: "t1", title: "அறிவியல்", lang: "ta", mode: "exam", input: "wispr-app", questions: 4, marks: 10, minutes: 30, on_list: true }];
const server = (m, path, body) => {
  if (path.endsWith("/checkin")) {
    if (/மீனா|meena/i.test(body.said)) return { name: "Meena", heard: body.said, on_list: true, taken: false };
    if (/அருண்|arun/i.test(body.said)) return { name: "Arun Kumar", heard: body.said, on_list: true, taken: false };
    return { name: null, heard: body.said, on_list: true, taken: false };
  }
  if (path.endsWith("/join")) return { id: "s1", token: "tk", student: body.student };
  if (path.endsWith("/lobby")) return { stage: body.stage };
  return {};
};
let r = await run(ta, ["WAKE", "ஒன்று", "என் பெயர் மீனா", "இல்லை, நான் அருண்", "ஆமாம்", "ஏதோ ஒரு வாக்கியம்", "இல்லை", "மீண்டும் ஒரு வாக்கியம்", "ஆமாம்", "என்ன", "தொடங்கு"], server);
const st = r.states.map((x) => x[1]);
eq("ta flow states", st, ["list", "name", "confirm", "confirm", "sound", "heard", "sound", "heard", "ready", "ready", "gone"]);
eq("ta flow all Tamil", r.states.every((x) => /^t*$/.test(x[2].replace(/a/g, "t"))), true);
eq("ta flow only ta voice", r.states.map((x) => x[2]).join("").replace(/ta/g, ""), "");
eq("ta: the corrected name is the one confirmed", /Arun Kumar/.test(r.states[3][3]), true);
eq("ta: the sound check reads the sentence back", /ஏதோ ஒரு வாக்கியம்/.test(r.states[5][3]), true);
eq("ta: went to the exam", r.went, "/?session=s1&k=tk");
eq("ta: joined as Arun Kumar", r.calls.find((c) => c[1].endsWith("/join"))[2], { student: "Arun Kumar" });
eq("ta: stages posted in order", r.calls.filter((c) => c[1].endsWith("/lobby")).map((c) => c[2].stage), ["ready", "started"]);
eq("ta: countdown said 3 2 1", /மூன்று\. \| இரண்டு\. \| ஒன்று\./.test(r.states[10][3]), true);

// a mixed list reads each exam in its own language; after the pick, only that language
const mixed = [ta[0], { ...ta[0], id: "e1", title: "Science", lang: "en" }];
r = await run(mixed, ["WAKE", "2", "Meena"], server);
eq("mixed list has both", /en/.test(r.states[0][2]) && /ta/.test(r.states[0][2]), true);
eq("after an English pick, English only", r.states.slice(1).every((x) => !/ta/.test(x[2])), true);
// a number that is not on the list, then a word nobody can match
r = await run(mixed, ["WAKE", "KEY:7", "hello", "KEY:1"], server);
eq("missing number stays on list", r.states[1][1], "list");
eq("not caught stays on list", r.states[2][1], "list");
eq("key 1 picks", r.states[3][1], "name");
// a name not on the list, three times: the teacher is called
r = await run(ta, ["WAKE", "1", "ராமேஷ்", "ராமேஷ்", "ராமேஷ்"], server);
eq("not on list stays on name", r.states.slice(2).map((x) => x[1]), ["name", "name", "name"]);
eq("third miss calls the teacher", /ஆசிரியர/.test(r.states[4][3]), true);
// back to the list from the instructions
for (const [said, want] of [["go back", "list"], ["go to the list", "list"], ["yes, one minute", "ready"], ["Ready? Not yet.", "ready"], ["சரி கொஞ்சம் இருங்க", "ready"], ["ஆமா ஒரு நிமிஷம் இருங்க", "ready"]]) {
  r = await run(mixed, ["WAKE", "1", "Meena", "yes", "hello there", "yes", said], server);
  eq(`ready step ${said}`, r.states[6][1], want);
  eq(`ready step ${said} did not start`, r.went, null);
}
r = await run(mixed, ["WAKE", "1", "Meena", "yes", "hello there", "yes", "change exam", "2"], server);
eq("back from ready", r.states[6][1], "list");
eq("pick again after back", r.states[7][1], "name");
// Enter on a yes question, y and n letters
r = await run(ta, ["WAKE", "1", "மீனா", "y", "வணக்கம்", "KEY:Enter", "KEY:Enter"], server);
eq("letters and Enter", r.states.map((x) => x[1]), ["list", "name", "confirm", "sound", "heard", "ready", "gone"]);
// no exams: practice by P
r = await run([], ["WAKE", "p"], server);
eq("no exams", r.states[0][1], "none");
eq("no exams: p opens practice", r.went, "/?practice=1");
// a closed exam (409) says so and reads the list again
r = await run(ta, ["WAKE", "1", "மீனா"], (m, path, b) => (path.endsWith("/checkin") ? { error: { status: 409, detail: "this exam is closed; ask your teacher" } } : server(m, path, b)));
eq("closed exam back to list", r.states[2][1], "list");

// Skip (13 Dec): each step after the check-in moves on at once, by the word or the button
for (const t of ["skip", "Skip.", "skip this", "next", "ஸ்கிப்"]) eq(`isSkip(${t})`, isSkip(t), true);
for (const t of ["skipper", "Meena", "yes", "start", "nextdoor"]) eq(`isSkip(${t})`, isSkip(t), false);
r = await run(mixed, ["WAKE", "1", "Meena", "skip", "skip", "skip"], server);
eq("skip: confirm, sound, ready", r.states.map((x) => x[1]).slice(0, 6), ["list", "name", "confirm", "sound", "ready", "gone"]);
r = await run(mixed, ["WAKE", "1", "skip"], server);
eq("skip cannot pass the check-in", r.states.map((x) => x[1]), ["list", "name", "name"]);
r = await run(mixed, ["WAKE", "skip"], server);
eq("skip cannot pick one of several exams", r.states.map((x) => x[1]), ["list", "list"]);
r = await run([three[0]], ["WAKE", "skip"], server);
eq("skip picks the only exam", r.states.map((x) => x[1]), ["list", "name"]);

console.log(JSON.stringify({ failed, checked }));
