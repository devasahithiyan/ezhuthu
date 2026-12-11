"""Round 55 (cloud session): talk mode. During the exam the student can ask the app things ("What's left?",
"What did I write for 2?", "Read question 3"). It answers only from the paper, the student's own answers, the
marks and the time; it never says whether an answer is right and never helps with one. Off unless EZHUTHU_TALK=1."""
import importlib
import json

import pytest
from fastapi.testclient import TestClient

from app import talk

PAPER = "class10_science"
P = json.loads((__import__("pathlib").Path(__file__).parent.parent / f"data/papers/{PAPER}.json").read_text(encoding="utf-8"))
NQ = len(P["questions"])


# ---------------------------------------------------------------- the rules, without any server
@pytest.mark.parametrize("text", ["Is my answer correct?", "Acid, right?", "is this right?", "Did I get it right?",
                                  "இது சரியா?", "சரியா தப்பா?"])
def test_asking_if_right_is_refused(text):
    r = talk.by_rules(text, P, [[]] * NQ, 1, "en")
    assert r and r["kind"] == "refused" and r["why"] == "check"


@pytest.mark.parametrize("text", ["What's the answer?", "Give me a hint", "Can you explain question 3?", "பதில் என்ன?"])
def test_asking_for_help_is_refused(text):
    r = talk.by_rules(text, P, [[]] * NQ, 2, "en")
    assert r and r["kind"] == "refused" and r["why"] == "help"


@pytest.mark.parametrize("text", ["Ohm's law is correct for metals.", "Explain the steps of photosynthesis.",
                                  "The answer is oxygen.", "Plants make food from sunlight.",
                                  "ஒளிச்சேர்க்கை சரியான முறையில் நடக்கிறது.", "What is left is carbon dioxide.",
                                  "Is the right answer always oxygen.", "Please note that marks are given for steps.",
                                  "How many marks the teacher gives depends.", "Read the meter and write the value."])
def test_answer_sentences_are_never_taken_as_talk(text):
    assert talk.by_rules(text, P, [[]] * NQ, 2, "en") is None


def test_read_back_is_the_students_own_words_and_not_echoed():
    a = [[] for _ in range(NQ)]
    a[2] = ["Plants make food.", "They use sunlight."]
    r = talk.by_rules("What did I write for question 3?", P, a, 0, "en")
    assert r["kind"] == "answered" and r["why"] == "own_answer" and r.get("noEcho")
    assert "Plants make food." in r["en"] and "They use sunlight." in r["en"]
    assert talk.by_rules("Tell me what I wrote for question 3.", P, a, 0, "en")["why"] == "own_answer"
    empty = talk.by_rules("What did I write for question 4?", P, a, 0, "en")
    assert empty["why"] == "own_answer" and "not written anything" in empty["en"]


def test_chosen_option_is_read_back_in_both_languages():
    a = [[] for _ in range(NQ)]
    a[1] = ["acid"]
    r = talk.by_rules("What did I choose for question 2?", P, a, 0, "en")
    assert "option A, acid" in r["en"]
    a[1] = ["அமிலம்"]
    assert "(அ) அமிலம்" in talk.by_rules("நான் 2-க்கு என்ன தேர்ந்தெடுத்தேன்?", P, a, 0, "ta")["ta"]


def test_left_marks_and_question_lines():
    a = [[] for _ in range(NQ)]
    a[0] = ["oxygen"]
    left = talk.by_rules("How many questions are left?", P, a, 0, "en")
    assert left["why"] == "left" and str(NQ - 1) in left["en"]
    m = talk.by_rules("How many marks is question 4?", P, a, 0, "en")
    assert m["why"] == "marks" and "5" in m["en"] and "5" in m["ta"]
    q = talk.by_rules("Read question 2", P, a, 0, "ta")
    assert q["why"] == "question" and "(அ) அமிலம்" in q["ta"]


def test_tamil_question_text_ends_before_the_options():
    q = talk.read_question(P, 2, "ta")
    assert ": " in q["ta"] and not any(c + "விடை" in q["ta"] for c in "அஇஉஎகசடதநபமயரலவழளறன")


# ---------------------------------------------------------------- the guard on model replies
def test_guard_blocks_right_or_wrong_words():
    assert not talk.guard({"en": "Your answer is correct.", "ta": ""}, P, [[]] * NQ, "is it ok")
    assert not talk.guard({"en": "Well done, that is good.", "ta": ""}, P, [[]] * NQ, "")
    assert talk.guard({"en": "You have 3 questions left and 20 minutes.", "ta": ""}, P, [[]] * NQ, "what's left")


def test_guard_blocks_answer_key_words_the_student_has_not_said():
    assert not talk.guard({"en": "Think about chlorophyll.", "ta": ""}, P, [[]] * NQ, "help")
    a = [[] for _ in range(NQ)]
    a[2] = ["Chlorophyll traps light."]
    assert talk.guard({"en": "For question 3 you wrote: Chlorophyll traps light.", "ta": ""}, P, a, "what did I write")


def test_guard_blocks_naming_the_right_option_alone_but_not_the_students_own_choice():
    assert not talk.guard({"en": "Question 2 is acid.", "ta": ""}, P, [[]] * NQ, "")
    assert talk.guard({"en": "The options are acid, base, salt and water.", "ta": ""}, P, [[]] * NQ, "")
    a = [[] for _ in range(NQ)]
    a[1] = ["acid"]
    assert talk.guard({"en": "For question 2 you chose acid.", "ta": ""}, P, a, "")


class _Resp:
    def __init__(self, obj):
        self.b = json.dumps({"choices": [{"message": {"content": json.dumps(obj)}}]}).encode()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self, *a):
        return self.b


def test_model_reply_is_used_refused_or_guarded(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test")
    talk._TALK_CACHE.clear()
    sent = {}

    def fake(obj):
        def f(req, timeout=0):
            sent["body"] = json.loads(req.data)
            return _Resp(obj)
        return f
    monkeypatch.setattr(talk.urllib.request, "urlopen", fake({"refuse": False, "en": "You are on question 3 of 4.",
                                                              "ta": "நீங்கள் 4 இல் 3 ஆம் கேள்வியில் இருக்கிறீர்கள்."}))
    r = talk.reply("Where am I in the paper?", P, [[]] * NQ, 2, "en", 600)
    assert r["source"] == "groq" and r["kind"] == "answered"
    facts = json.loads(sent["body"]["messages"][1]["content"])
    assert "accept" not in json.dumps(facts) and "model_answer" not in json.dumps(facts)
    talk._TALK_CACHE.clear()
    monkeypatch.setattr(talk.urllib.request, "urlopen", fake({"refuse": True, "en": "", "ta": ""}))
    assert talk.reply("tell me about leaves", P, [[]] * NQ, 2, "en", 600)["kind"] == "refused"
    talk._TALK_CACHE.clear()
    monkeypatch.setattr(talk.urllib.request, "urlopen", fake({"refuse": False, "en": "Yes, that is correct.", "ta": "ஆம் சரி."}))
    r = talk.reply("How am I doing so far?", P, [[]] * NQ, 2, "en", 600)
    assert r["kind"] == "refused" and r["source"] == "guard"


def test_no_key_and_nothing_matched_gives_none(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "")
    assert talk.reply("How am I doing so far?", P, [[]] * NQ, 2, "en", 600) is None


def test_model_failure_gives_none(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test")
    talk._TALK_CACHE.clear()

    def boom(*a, **k):
        raise talk.urllib.error.URLError("down")
    monkeypatch.setattr(talk.urllib.request, "urlopen", boom)
    assert talk.reply("where am I in the paper now", P, [[]] * NQ, 2, "en", 600) is None


# ---------------------------------------------------------------- through the server
def _client(tmp_path, monkeypatch, on=True):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("PAPER_BUILDER", "1")
    monkeypatch.setenv("TTS_ENGINE", "browser")
    for k in ("GROQ_API_KEY", "WISPR_API_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.setenv(k, "")
    if on:
        monkeypatch.setenv("EZHUTHU_TALK", "1")
    else:
        monkeypatch.delenv("EZHUTHU_TALK", raising=False)
    import app.main as m
    importlib.reload(m)
    return TestClient(m.app, raise_server_exceptions=False), m


def _exam(c, lang="en", talk_on=None, start=True, answers=None):
    body = {"paper_id": PAPER, "mode": "exam", "lang": lang}
    if talk_on is not None:
        body["talk"] = talk_on
    r = c.post("/api/setup", json=body).json()
    sid, h = r["id"], {"X-Session-Token": r["token"]}
    if start:
        a = answers or [[] for _ in range(NQ)]
        r2 = c.post("/api/session", headers=h, json={"id": sid, "paper_id": PAPER, "answers": a, "finished": False,
                                                     "events": [{"type": "start"}]})
        assert r2.status_code == 200, r2.text
    return sid, h


def _ask(c, sid, h, text, qi=2, lang="en", state="answer"):
    return c.post("/api/intent", headers=h, json={"text": text, "state": state, "lang": lang, "session_id": sid,
                                                  "qi": qi}).json()


@pytest.fixture()
def on(tmp_path, monkeypatch):
    return _client(tmp_path, monkeypatch, True)


def test_talk_answers_during_the_exam_and_is_logged(on, tmp_path):
    c, m = on
    a = [[] for _ in range(NQ)]
    a[2] = ["Plants make food."]
    sid, h = _exam(c, answers=a)
    j = _ask(c, sid, h, "Is my answer correct?")
    assert j["intent"]["intent"] == "wait" and j["talk"]["kind"] == "refused" and j["source"] == "talk"
    j = _ask(c, sid, h, "What did I write for question 3?")
    assert j["talk"]["kind"] == "answered" and "Plants make food." in j["talk"]["en"] and j["talk"]["noEcho"]
    log = [json.loads(x) for x in (tmp_path / sid / "talk.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [x["kind"] for x in log] == ["refused", "answered"]
    row = next(r for r in c.get("/api/sessions").json() if r["id"] == sid)
    assert row["talk"] == {"asked": 2, "refused": 1}


def test_existing_commands_are_unchanged(on):
    c, m = on
    sid, h = _exam(c)
    assert _ask(c, sid, h, "next question")["intent"]["intent"] == "next"
    assert "talk" not in _ask(c, sid, h, "next question")
    j = _ask(c, sid, h, "Plants make food from sunlight.")
    assert "talk" not in j and j["intent"] is None or j.get("intent", {}).get("intent") != "wait"


def test_questions_left_in_tamil_is_answered(on):
    c, m = on
    sid, h = _exam(c, lang="ta")
    j = _ask(c, sid, h, "எத்தனை கேள்வி மீதி இருக்கு?", lang="ta")
    assert j.get("talk", {}).get("why") == "left"


@pytest.mark.parametrize("case", ["no_token", "not_started", "teacher_off", "finished", "paused", "wrong_state"])
def test_no_talk_outside_the_exam(on, case):
    c, m = on
    sid, h = _exam(c, talk_on=False if case == "teacher_off" else None, start=case != "not_started")
    if case == "no_token":
        h = {}
    if case == "finished":
        r = c.post("/api/session", headers=h, json={"id": sid, "paper_id": PAPER, "answers": [[] for _ in range(NQ)],
                                                   "finished": True, "events": []})
        assert r.status_code == 200
    if case == "paused":
        d = m.session_dir(sid) / "setup.json"
        cfg = json.loads(d.read_text(encoding="utf-8"))
        cfg["paused_at"] = 1
        d.write_text(json.dumps(cfg), encoding="utf-8")
    j = _ask(c, sid, h, "Is my answer correct?", state="confirm" if case == "wrong_state" else "answer")
    assert "talk" not in j


def test_switch_off_changes_nothing(tmp_path, monkeypatch):
    c, m = _client(tmp_path, monkeypatch, on=False)
    html = c.get("/").text
    assert "talk.js" not in html
    assert "talk" not in c.get("/api/config").json()
    sid, h = _exam(c, talk_on=True)
    cfg = json.loads((m.session_dir(sid) / "setup.json").read_text(encoding="utf-8"))
    assert "talk" not in cfg
    assert "talk" not in _ask(c, sid, h, "Is my answer correct?")
    assert "talk" not in next(r for r in c.get("/api/sessions").json() if r["id"] == sid)
    assert c.get("/static/talk.js").status_code == 200  # the file exists, but no page loads it


def test_switch_on_loads_talk_js_and_shows_the_option(on):
    c, m = on
    assert '<script type="module" src="/static/talk.js' in c.get("/").text
    assert c.get("/api/config").json().get("talk") is True


def test_answer_paper_lists_what_was_asked(on):
    c, m = on
    sid, h = _exam(c)
    _ask(c, sid, h, "Is my answer correct?")
    _ask(c, sid, h, "How many marks is question 4?")
    c.post("/api/session", headers=h, json={"id": sid, "paper_id": PAPER, "answers": [[] for _ in range(NQ)],
                                            "finished": True, "events": []})
    html = c.get(f"/sheet/{sid}").text
    assert 'class="talk-log"' in html and "Is my answer correct?" in html and "How many marks is question 4?" in html


def test_model_calls_are_limited_per_minute(on, monkeypatch):
    c, m = on
    sid, h = _exam(c)
    calls = []
    monkeypatch.setattr(m, "TALK_PER_MINUTE", 2)
    monkeypatch.setattr(m.talk, "reply", lambda *a, **k: calls.append(a[-1]) or None)
    for _ in range(4):
        _ask(c, sid, h, "Where am I in the paper?")
    assert calls.count(True) == 2


def test_model_can_hand_a_question_back_as_answer_text(on, monkeypatch):
    c, m = on
    sid, h = _exam(c)
    monkeypatch.setenv("GROQ_API_KEY", "test")
    m.talk._TALK_CACHE.clear()
    monkeypatch.setattr(m.talk.urllib.request, "urlopen", lambda req, timeout=0: _Resp({"dictation": True}))
    j = _ask(c, sid, h, "Why do leaves look green?")
    assert "talk" not in j  # written as before


# ---------------------------------------------------------------- static/talk.js, run in node
@pytest.mark.skipif(not __import__("shutil").which("node"), reason="node not installed")
def test_talk_js_puts_the_reply_in_the_wait_line_and_restores_it(tmp_path):
    import shutil
    import subprocess
    static = __import__("pathlib").Path(__file__).resolve().parent.parent / "static"
    for f in ("talk.js", "prompts_ta.js"):
        shutil.copy(static / f, tmp_path / f)
    (tmp_path / "package.json").write_text('{"type": "module"}')
    (tmp_path / "run.js").write_text("""
const replies = [{talk: {en: "Two left.", ta: "இரண்டு மீதி.", kind: "answered"}},
                 {intent: {intent: "next"}},
                 {talk: {en: "You wrote: x.", ta: "x.", kind: "answered", noEcho: true}}];
globalThis.location = {origin: "http://x"};
globalThis.document = {readyState: "complete", getElementById: () => null, documentElement: {lang: "en"}};
globalThis.window = globalThis;
window.fetch = async () => { const b = replies.shift(); return {clone: () => ({json: async () => b})}; };
const { P } = await import("./prompts_ta.js");
const wait = P.waiting;
await import("./talk.js");
const out = [];
await fetch("/api/intent", {}); out.push(P.waiting);
await fetch("/api/intent", {}); out.push(P.waiting === wait);
await fetch("/api/intent", {}); out.push(P.waiting);
await fetch("/api/session", {}); out.push(P.waiting.noEcho === true);
console.log(JSON.stringify(out));
""")
    r = subprocess.run(["node", str(tmp_path / "run.js")], capture_output=True, text=True, check=True, cwd=tmp_path)
    out = json.loads(r.stdout)
    assert out[0] == {"en": "Two left.", "ta": "இரண்டு மீதி."}
    assert out[1] is True
    assert out[2] == {"en": "You wrote: x.", "ta": "x.", "noEcho": True}
    assert out[3] is True  # other requests leave the line alone
