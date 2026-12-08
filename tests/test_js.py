"""Front-end logic that decides what goes into a blind student's answer, run in node.
Skipped when node is not installed (the Docker image has no node)."""
import json
import re
import shutil
import subprocess
import time
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parent.parent / "static"
APP = (STATIC / "app.js").read_text(encoding="utf-8")
PROMPTS = (STATIC / "prompts_ta.js").read_text(encoding="utf-8")
pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="node not installed")


def extract(name: str) -> str:
    start = APP.index(f"function {name}(")
    end = APP.index("\n}\n", start) + 3
    return APP[start:end]


def run(js: str):
    out = subprocess.run(["node", "--input-type=module", "-e", js], capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def strip(cases, app_speech, own):
    js = extract("stripLeadingEcho") + f"""
const own = {json.dumps(own, ensure_ascii=False)};
console.log(JSON.stringify({json.dumps(cases, ensure_ascii=False)}.map((c) => stripLeadingEcho(c, {json.dumps(app_speech, ensure_ascii=False)}, 4, own))));"""
    return run(js)


Q_BLANK = "The gas we breathe in to stay alive is ________."
SPOKEN_BLANK = ("Question 1. The gas we breathe in to stay alive is blank . 1 mark. "
                "Say the word that fills the blank.")


def test_echo_of_the_question_being_read_is_removed():
    got = strip(["breathe in to stay alive is blank. One mark. Oxygen.",
                 "eathe in to stay alive is blank Oxygen",
                 "Say the word that fills the blank. Oxygen."], SPOKEN_BLANK, [Q_BLANK])
    assert [g["kept"] for g in got] == ["Oxygen.", "Oxygen", "Oxygen."]


@pytest.mark.parametrize("question,spoken_extra,answer", [
    (Q_BLANK, " 1 mark. Say the word that fills the blank.", "The gas we breathe in to stay alive is oxygen."),
    ("Explain the process of photosynthesis in plants.", " 5 marks.",
     "The process of photosynthesis in plants uses sunlight to make food."),
    ("What are the three states of matter?", " 2 marks.", "The three states of matter are solid liquid and gas."),
    ("நியூட்டனின் முதல் இயக்க விதியைக் கூறுக.", " 2 மதிப்பெண்கள்.",
     "நியூட்டனின் முதல் இயக்க விதி ஒரு பொருள் ஓய்வில் இருக்கும்."),
])
def test_a_student_restating_the_question_keeps_every_word(question, spoken_extra, answer):
    got = strip([answer], "Question 1. " + question + spoken_extra, [question])
    assert got[0]["kept"] == answer and got[0]["removed"] == ""


def test_practice_yes_no_understands_tamil():
    lines = [l for l in APP.splitlines() if l.startswith(("const END", "const YES_RE", "const NO_RE"))]
    words = ["ஆமாம்", "ஆமாம்.", "ஆமா", "சரி", "சரிங்க", "ஓகே", "எஸ்", "yes", "Yes.", "okay",
             "இல்லை", "இல்ல", "வேணாம்", "வேண்டாம்", "நோ", "no", "Not now.", "யெஸ்டர்டே", "noise", "yesterday"]
    js = "\n".join(lines) + f"""
console.log(JSON.stringify({json.dumps(words, ensure_ascii=False)}.map((w) => YES_RE.test(w) ? "y" : NO_RE.test(w) ? "n" : "-")));"""
    got = dict(zip(words, run(js)))
    assert all(got[w] == "y" for w in ["ஆமாம்", "ஆமாம்.", "ஆமா", "சரி", "சரிங்க", "ஓகே", "எஸ்", "yes", "Yes.", "okay"])
    assert all(got[w] == "n" for w in ["இல்லை", "இல்ல", "வேணாம்", "வேண்டாம்", "நோ", "no", "Not now."])
    assert got["noise"] == got["yesterday"] == "-"


# ------------------------------------------------------------------ saving and submitting (item 1)
def extract_fn(name: str) -> str:
    """A top-level function, with its leading `async` when it has one."""
    start = APP.index(f"function {name}(")
    if APP[:start].endswith("async "):
        start -= len("async ")
    end = APP.index("\n}\n", start) + 3
    return APP[start:end]


SAVE_HARNESS = """
console.debug = () => {};
const P = (await import(%(prompts)s)).P;
const said = [], cues = [], timers = [], store = new Map();
const localStorage = { setItem: (k, v) => store.set(k, v), getItem: (k) => store.get(k) ?? null, removeItem: (k) => store.delete(k) };
const S = { sid: "s1", paper: { id: "p1" }, answers: [[]], events: [], q: 0, state: "answer", lang: "en", pending: null };
const els = {};
const $ = (id) => (els[id] = els[id] || { textContent: "" });
const say = async (l) => { said.push(typeof l === "string" ? l : l.en); };
const cue = (c) => cues.push(c);
const log = (type) => S.events.push({ type });
const setState = (st) => { S.state = st; };
const render = () => {}, diag = () => {}, clearPendingCopy = () => {};
let shown = 0;
const showFinished = async (r) => { shown++; S.state = "finished"; };
const setTimeout = (cb) => { timers.push(cb); return timers.length; };
const clearTimeout = (id) => { if (id) timers[id - 1] = null; };
let apiMode = "ok", apiCalls = 0;
const api = async () => {
  apiCalls++;
  if (apiMode === "net") { const e = new Error("down"); e.status = 0; throw e; }
  if (apiMode === "403") { const e = new Error("no"); e.status = 403; throw e; }
  return { finished: false, integrity: { ok: true } };
};
const setPaused = () => {};
%(fns)s
"""


def save_run(body: str):
    fns = "\n".join(extract_fn(n) for n in ("retryLater", "saveNow", "finish")) + "\nlet retryTimer = null;\nlet saving = Promise.resolve();\n" + extract_fn("save")
    # `let` declarations must come first in the module
    prompts_url = json.dumps((STATIC / "prompts_ta.js").as_uri())
    js = SAVE_HARNESS % {"prompts": prompts_url, "fns": ""}
    js = js.replace("const setPaused", "let retryTimer = null;\nlet saving = Promise.resolve();\nconst setPaused") + \
        "\n".join(extract_fn(n) for n in ("save", "retryLater", "saveNow", "finish")) + "\n" + body + "\nsetTimeout_exit();"
    js = js.replace("setTimeout_exit();", "process.exit(0);")
    return run(js)


def test_submit_that_cannot_reach_the_server_is_not_called_submitted():
    got = save_run("""
apiMode = "net";
await finish();
console.log(JSON.stringify({ said, pending: S.submitPending, shown, local: JSON.parse(store.get("ezhuthu:s1")).finished, timers: timers.length }));
""")
    assert got["said"] == [P_EN("submitPending")]
    assert not any(x.startswith("Exam submitted") for x in got["said"])
    assert got["pending"] is True and got["shown"] == 0 and got["local"] is True and got["timers"] == 1


def test_submit_is_retried_and_announced_once_it_reaches_the_server():
    got = save_run("""
apiMode = "net";
await finish();
apiMode = "ok";
await timers[0]();
console.log(JSON.stringify({ pending: S.submitPending, failed: S.saveFailed, shown, said }));
""")
    assert got["shown"] == 1 and got["pending"] is False and got["failed"] is False
    assert not any(x.startswith("Exam submitted") for x in got["said"])


def test_save_error_is_spoken_once_per_outage_and_recovery_is_said():
    got = save_run("""
apiMode = "net";
await save(); await save();
const during = [...said];
apiMode = "ok";
await save();
console.log(JSON.stringify({ during, said }));
""")
    assert got["during"] == [P_EN("saveError")]
    assert got["said"] == [P_EN("saveError"), P_EN("saveRecovered")]


def test_403_says_opened_elsewhere_and_never_retries():
    got = save_run("""
apiMode = "403";
await save(); await save();
console.log(JSON.stringify({ said, timers: timers.length }));
""")
    assert got["said"] == [P_EN("openedElsewhere")] and got["timers"] == 0


def P_EN(key: str) -> str:
    """The English text of a fixed prompt, read from prompts_ta.js."""
    m = re.search(r"^  " + key + r": \{.*?\ben: \"([^\n]*?)\",?\s*(?:\}|\n)", PROMPTS, re.M | re.S)
    assert m, key
    return m.group(1)


# ------------------------------------------------------------------ the voice never freezes (item 2)
VOICE_HARNESS = """
console.debug = () => {};
globalThis.location = { href: "http://x/", pathname: "/" };
globalThis.window = { addEventListener() {} };
globalThis.document = { addEventListener() {} };
Object.defineProperty(globalThis, "navigator", { value: { sendBeacon: () => true }, configurable: true });
URL.createObjectURL = () => "blob:x"; URL.revokeObjectURL = () => {};
globalThis.Blob = globalThis.Blob || class {};
const spoken = [];
globalThis.SpeechSynthesisUtterance = class { constructor(t) { this.text = t; } };
globalThis.speechSynthesis = { speak(u) { spoken.push(u.text); setTimeout(() => u.onend && u.onend(), 5); }, cancel() {}, getVoices: () => [], speaking: false, pending: false };
globalThis.window.speechSynthesis = globalThis.speechSynthesis;
class FakeAudio {
  constructor() { this.duration = 0.2; this.playbackRate = 1; FakeAudio.last = this; }
  pause() {}
  play() { setTimeout(() => this.onplaying && this.onplaying(), 5); return Promise.resolve(); }
}
globalThis.Audio = FakeAudio;
const { Speaker } = await import(%(voice)s);
const mk = () => { const s = new Speaker(); s.server = true; s.lang = "en"; return s; };
const timed = async (p) => { const t = Date.now(); await p; return Date.now() - t; };
"""


def voice_run(body: str):
    js = VOICE_HARNESS % {"voice": json.dumps((STATIC / "voice.js").as_uri())} + body + "\nprocess.exit(0);"
    return run(js)


def test_a_stalled_audio_request_falls_back_within_the_limit():
    got = voice_run("""
Speaker.URGENT_MS = 100;
globalThis.fetch = (url, o) => new Promise((res, rej) => { o.signal.addEventListener("abort", () => rej(new Error("aborted"))); });
const s = mk();
const ms = await timed(s.speak({ ta: "a", en: "Hello there." }));
console.log(JSON.stringify({ ms, spoken }));
""")
    assert got["ms"] < 2000 and got["spoken"] == ["Hello there."]


def test_cancel_releases_a_line_that_is_still_loading():
    got = voice_run("""
globalThis.fetch = () => new Promise(() => {});
const s = mk();
setTimeout(() => s.cancel(), 50);
const ms = await timed(s.speak({ ta: "a", en: "Hello there. Second piece." }));
console.log(JSON.stringify({ ms }));
""")
    assert got["ms"] < 1000


def test_audio_that_never_ends_is_released():
    got = voice_run("""
Speaker.TAIL_MS = 100;
globalThis.fetch = async () => ({ status: 200, blob: async () => ({}) });
const s = mk();
const ms = await timed(s.speak({ ta: "a", en: "Hello there." }));
console.log(JSON.stringify({ ms }));
""")
    assert got["ms"] < 2000


def test_a_piece_that_fails_midway_is_still_spoken():
    got = voice_run("""
FakeAudio.prototype.play = function () { setTimeout(() => { this.onplaying && this.onplaying(); this.onended && this.onended(); }, 5); return Promise.resolve(); };
globalThis.fetch = async (url, o) => {
  const t = JSON.parse(o.body).text;
  return t.startsWith("One") ? { status: 200, blob: async () => ({}) } : { status: 500, blob: async () => null };
};
const s = mk();
await s.speak({ ta: "a", en: "One piece. Two piece." });
console.log(JSON.stringify({ spoken }));
""")
    assert got["spoken"] == ["Two piece."]


# ------------------------------------------------------------------ prompts (item 3)
def test_prompt_keys_are_never_defined_twice():
    block = PROMPTS[PROMPTS.index("export const P = {"):]
    block = block[:block.index("\n};\n")]
    keys = re.findall(r"^  ([A-Za-z_]\w*):", block, re.M)
    dupes = sorted({k for k in keys if keys.count(k) > 1})
    assert not dupes, dupes


def test_welcome_back_is_a_spoken_line():
    js = f"""console.debug = () => {{}};
const {{ P }} = await import({json.dumps((STATIC / "prompts_ta.js").as_uri())});
console.log(JSON.stringify({{ ta: P.welcomeBack.ta, en: P.welcomeBack.en, resumed: typeof P.resumed }}));"""
    got = run(js)
    assert got["ta"].strip() and got["en"].strip() and got["resumed"] == "function"


# ------------------------------------------------------------------ practice: yes and no (round 40, item 4)
PRACTICE_HARNESS = """
console.debug = () => {};
const P = (await import(%(prompts)s)).P;
const said = [], cues = [], calls = [], store = new Map();
const localStorage = { setItem: (k, v) => store.set(k, v), getItem: (k) => store.get(k) ?? null };
const S = { sid: "s1", paper: { questions: [{ text_en: "Q", type: "short" }] }, answers: [[]], events: [], q: 0,
  state: "practice", lang: "en", pending: null, practice: { step: 0, tries: 0 }, prefs: {} };
const spoken = (l) => l.en;
const qText = (q) => q.text_en, qType = () => "short", optTexts = () => [], altOptTexts = () => [];
const say = async (l) => { said.push(typeof l === "string" ? l : l.en); };
const cue = (c) => cues.push(c);
const diag = () => {}, savePref = () => {}, startExam = async () => { said.push("[EXAM]"); };
const setState = (st) => { S.state = st; };
const api = async (path, body) => {
  calls.push(path);
  const t = body.text.toLowerCase();
  const out = { intent: { intent: "answer" }, near_command: false, reply: { reply: "unclear", rest: "" }, edit: null };
  if (t.includes("delete the last")) { out.intent = { intent: "edit" }; out.edit = { op: "delete" }; }
  else if (/^(yes|ஆமாம்)/.test(t)) out.reply = { reply: "yes", rest: "" };
  else if (/^(no|இல்லை|வேண்டாம்)/.test(t)) out.reply = { reply: "no", rest: "" };
  else if (t.includes("what was the question")) out.intent = { intent: "repeat" };
  if (body.state === "confirm") out.seenConfirm = { action: body.action, pending: body.pending };
  lastBody = body;
  return out;
};
let lastBody = null;
%(fns)s
"""


def practice_run(body: str):
    fns = "\n".join(l for l in APP.splitlines() if l.startswith(("const END", "const YES_RE", "const NO_RE", "const SKIP_RE", "const SKIP_STRICT_RE")))
    fns += "\n" + "\n".join(extract_fn(n) for n in ("intentOf", "endPractice", "onPractice"))
    js = PRACTICE_HARNESS % {"prompts": json.dumps(PROMPTS_URL), "fns": fns} + body + "\nprocess.exit(0);"
    return run(js)


PROMPTS_URL = (STATIC / "prompts_ta.js").as_uri()
PRACTICE_TO_CONFIRM = """
for (const t of ["yes", "My name is Ravi", "delete the last sentence"]) await onPractice(t);
"""


def test_practice_yes_deletes_and_nothing_is_recorded():
    got = practice_run(PRACTICE_TO_CONFIRM + """
const asked = said[said.length - 1];
await onPractice("yes");
console.log(JSON.stringify({ asked, said, step: S.practice.step, calls, state: S.state, body: lastBody }));
""")
    assert "Shall I delete this sentence: My name is Ravi?" in got["asked"]
    assert got["said"][-2:] == [P_EN("practiceDeleteOk"), P_EN("practiceRepeat")] and got["step"] == 4
    assert set(got["calls"]) == {"/api/intent"}
    assert got["body"]["state"] == "confirm" and got["body"]["action"] == "delete"
    assert "Shall I delete this sentence" in got["body"]["pending"]


def test_practice_no_keeps_the_sentence():
    got = practice_run(PRACTICE_TO_CONFIRM + """
await onPractice("no");
console.log(JSON.stringify({ said, step: S.practice.step, calls }));
""")
    assert got["said"][-2:] == [P_EN("practiceKept"), P_EN("practiceRepeat")] and got["step"] == 4
    assert set(got["calls"]) == {"/api/intent"}


def test_practice_tamil_no_is_an_answer_not_a_skip():
    got = practice_run(PRACTICE_TO_CONFIRM + """
await onPractice("வேண்டாம்");
console.log(JSON.stringify({ said, step: S.practice, state: S.state }));
""")
    assert got["step"] is not None and got["step"]["step"] == 4 and got["said"][-2] == P_EN("practiceKept")


def test_practice_unclear_twice_moves_on_and_skip_still_works():
    got = practice_run(PRACTICE_TO_CONFIRM + """
await onPractice("banana");
const first = said[said.length - 1];
await onPractice("banana");
const mid = { step: S.practice.step, said: said.slice(-2) };
await onPractice("skip");
console.log(JSON.stringify({ first, mid, last: said[said.length - 1], practice: S.practice, calls: [...new Set(calls)] }));
""")
    assert got["first"] == P_EN("yesNo")
    assert got["mid"]["step"] == 4 and got["mid"]["said"] == [P_EN("practiceMoveOn"), P_EN("practiceRepeat")]
    assert got["practice"] is None and got["last"] == "[EXAM]" and got["calls"] == ["/api/intent"]


def test_practice_confirm_prompt_is_in_both_languages_and_unrecorded():
    js = f"""const {{ P }} = await import({json.dumps(PROMPTS_URL)});
const l = P.practiceConfirmDelete("Hi");
console.log(JSON.stringify({{ l, k: P.practiceKept }}));"""
    got = run(js)
    assert got["l"]["noEcho"] and "Hi" in got["l"]["ta"] and "Hi" in got["l"]["en"]
    assert got["k"]["noEcho"] and got["k"]["ta"] and got["k"]["en"]


# ------------------------------------------------------------------ time announcements (round 40, item 5)
def test_warn_points_by_exam_length():
    js = extract_fn("warnPoints") + """
console.log(JSON.stringify([0, 6, 20, 60, 180].map((m) => warnPoints(m))));"""
    assert run(js) == [[], [180], [600, 300], [1800, 600, 300], [1800, 600, 300]]


TICK_HARNESS = """
console.debug = () => {};
const P = (await import(%(prompts)s)).P;
const said = [], cues = [];
const els = {};
const $ = (id) => (els[id] = els[id] || { textContent: "", value: "" });
const S = { deadline: 0, state: "answer", paused: false, minutes: 60, warnedPts: new Set(), lang: "en", listening: false, busy: false, input: "wispr-app" };
const speaker = { hasTamil: true };
const say = async (l) => { said.push(l.en); };
const cue = (c) => cues.push(c);
let settleTimer = null;
const finish = async () => {}, takeUtterance = async () => {};
%(fns)s
const at = (secs) => { S.deadline = Date.now() + secs * 1000 - 50; };
"""


def tick_run(body: str):
    fns = "\n".join(extract_fn(n) for n in ("warnPoints", "markPassedWarnings", "tick"))
    js = TICK_HARNESS % {"prompts": json.dumps(PROMPTS_URL), "fns": fns} + body + "\nprocess.exit(0);"
    return run(js)


def test_each_time_point_is_announced_once():
    got = tick_run("""
for (const s of [2000, 1800, 1799, 1790, 1000, 600, 590, 300, 299, 120]) { at(s); await tick(); }
console.log(JSON.stringify(said));""")
    assert got == ["Only 30 minutes left.", "Only 10 minutes left.", "Only 5 minutes left."]


def test_points_that_pass_together_are_one_line_with_the_true_time():
    got = tick_run("""
at(590); await tick();
at(250); await tick();
console.log(JSON.stringify({ said, pts: [...S.warnedPts].sort((x, y) => x - y) }));""")
    # 1800 and 600 both due at once: one line, then 300 on its own
    assert got["said"] == ["Only 10 minutes left.", "Only 4 minutes left."]
    assert got["pts"] == [300, 600, 1800]


def test_no_announcement_while_the_student_is_speaking():
    got = tick_run("""
els["wispr-box"] = { textContent: "", value: "some words" };
at(1740); await tick();
const held = [...said];
els["wispr-box"].value = ""; S.lastInput = 0;
await tick();
console.log(JSON.stringify({ held, said }));""")
    assert got["held"] == [] and got["said"] == ["Only 29 minutes left."]


def test_after_a_reload_the_passed_points_are_marked():
    got = tick_run("""
markPassedWarnings(700);
const a = [...S.warnedPts].sort((x, y) => x - y);
markPassedWarnings(200);
const b = [...S.warnedPts].sort((x, y) => x - y);
at(190); await tick();
console.log(JSON.stringify({ a, b, said }));""")
    assert got["a"] == [1800] and got["b"] == [300, 600, 1800] and got["said"] == []


def test_the_old_single_warning_flag_is_gone():
    assert "S.warned " not in APP and "S.warned=" not in APP and "S.warned;" not in APP and "S.warned)" not in APP
