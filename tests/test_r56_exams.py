"""Round 56: the exam list and a proper start.

The teacher publishes exams; a student's laptop opens /exams, hears only the published exams, picks one by
number, checks in by name or roll number (matched with the teacher's list on the server, never shown), does a
sound check, hears the instructions, says start, hears 3, 2, 1, and the exam page opens. The teacher sees
each step. The clock starts only when the exam page writes, as before.

1. The words: tests/lobby_unit.mjs (node) checks every number, yes / no, start, repeat and back word, and every
   line in both languages; app/lobby.py's name matching is checked here.
2. The server: publish, the student and teacher views, close / open / remove, the list's limit, check-in,
   join, the steps, "/" and /exams.
3. Whole starts with a real server and the real step code (tests/lobby_driver.mjs), in Tamil and English,
   with several exams, then the exam itself over the API.
4. Every command the instructions name is one the exam understands, in both languages and every state."""
import importlib
import json
import re
import shutil
import subprocess
import urllib.request
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(not NODE, reason="node not installed")
PAPER = "class10_science"  # Tamil and English, 4 questions, 9 marks, 20 minutes
CLASS = ["Meena (11)", "Arun Kumar (13)", "Kavin (12)", "Lakshmi (14)", "Imran (15)", "Namitha (16)"]


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("PAPER_BUILDER", "1")
    monkeypatch.setenv("TTS_ENGINE", "browser")
    for k in ("GROQ_API_KEY", "WISPR_API_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.setenv(k, "")
    import app.main as m
    importlib.reload(m)
    return TestClient(m.app), m


def publish(c, **kw):
    body = {"paper_id": PAPER, "lang": "ta", "mode": "exam", "students": [], "class_name": "", **kw}
    r = c.post("/api/exams", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def english_paper(c, title="History revision"):
    r = c.post("/api/papers", json={"title": title, "lang": "en", "minutes": 15,
                                     "text": "Who was the first Prime Minister of India? | 2 | Nehru\nName one river of India. | 1 | Ganga"})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def setup_of(m, sid):
    return json.loads((m.session_dir(sid) / "setup.json").read_text())


# ---------------------------------------------------------------- 1. the words

@needs_node
def test_lobby_words_and_lines_node():
    p = subprocess.run([NODE, str(ROOT / "tests" / "lobby_unit.mjs")], capture_output=True, text=True, cwd=ROOT, timeout=60)
    assert p.returncode == 0, p.stderr
    out = json.loads(p.stdout.strip().splitlines()[-1])
    assert out["failed"] == [], json.dumps(out["failed"], ensure_ascii=False, indent=1)
    assert out["checked"] >= 290


def test_name_matching():
    from app import lobby
    names = ["Meena", "Arun Kumar", "Kavin (12)", "Lakshmi", "Imran", "Namitha"]  # match_roster still reads names
    m = lambda said: lobby.match_roster(said, names)  # noqa: E731
    cases = {
        "Meena": "Meena", "meena.": "Meena", "My name is Meena": "Meena", "I am Meena": "Meena", "மீனா": "Meena",
        "என் பெயர் மீனா": "Meena", "நான் மீனா": "Meena", "நான் மீனா தான்": "Meena", "மீனாங்க": "Meena",
        "Arun": "Arun Kumar", "arun kumar": "Arun Kumar", "அருண்": "Arun Kumar", "அருண் குமார்": "Arun Kumar",
        "12": "Kavin (12)", "roll number 12": "Kavin (12)", "my roll number is 12": "Kavin (12)", "Kavin": "Kavin (12)",
        "கவின்": "Kavin (12)", "லட்சுமி": "Lakshmi", "Lakshmi": "Lakshmi", "Laxmi": "Lakshmi",
        "Imran": "Imran", "இம்ரான்": "Imran", "Namitha": "Namitha", "நமிதா": "Namitha",
    }
    for said, want in cases.items():
        assert m(said) == want, (said, m(said))
    for said in ["Ramesh", "99", "13", "", "  ", "hello", "yes", "Meena and Arun"]:
        assert m(said) is None, (said, m(said))
    assert lobby.match_roster("Arun", ["Arun Kumar", "Arun Raj"]) is None  # two Aruns: ask again, never guess
    assert lobby.match_roster("Arun Raj", ["Arun Kumar", "Arun Raj"]) == "Arun Raj"
    # leads are taken off only as whole words: names that start like them stay whole
    assert lobby.clean_said("Imran") == "Imran" and lobby.clean_said("Namitha") == "Namitha"
    assert lobby.clean_said("My name is Deva.") == "Deva"
    assert lobby.same_student("Kavin (12)", "kavin (12)") and not lobby.same_student("Meena", "Meenakshi")


# ---------------------------------------------------------------- 2. the server

def test_publish_and_the_two_views(client):
    c, m = client
    en_only = english_paper(c)
    a = publish(c, students=CLASS, class_name="Class 10 A", extra_minutes=10)
    b = publish(c, lang="en", mode="practice")
    d = publish(c, paper_id=en_only, lang="en")
    assert (a["title"], a["questions"], a["marks"], a["minutes"]) == ("பத்தாம் வகுப்பு அறிவியல் — மாதிரித் தேர்வு", 4, 9, 30)
    assert (b["title"], b["minutes"]) == ("Class 10 Science — model exam", None)  # practice: no clock
    assert (d["title"], d["questions"], d["marks"], d["minutes"]) == ("History revision", 2, 3, 15)
    # a language the paper does not have is refused
    assert c.post("/api/exams", json={"paper_id": en_only, "lang": "ta"}).status_code == 400
    assert c.post("/api/exams", json={"paper_id": "nope", "lang": "ta"}).status_code == 404

    student = c.get("/api/exams")
    assert student.status_code == 200
    rows = student.json()
    assert [r["id"] for r in rows] == [a["id"], b["id"], d["id"]]  # oldest first: the numbers the teacher sees
    assert [r["lang"] for r in rows] == ["ta", "en", "en"]
    assert [r["on_list"] for r in rows] == [True, False, False]
    for r in rows:
        assert set(r) == {"id", "lang", "mode", "input", "on_list", "title", "questions", "marks", "minutes"}
    for name in CLASS + ["Class 10 A"]:  # the class list never reaches a student's laptop
        assert name not in student.text

    teacher = c.get("/api/exams?all=1").json()
    assert [t["id"] for t in teacher] == [a["id"], b["id"], d["id"]]
    assert teacher[0]["students"] == CLASS and teacher[0]["class_name"] == "Class 10 A"
    assert teacher[0]["count"] == {"joined": 0, "ready": 0, "started": 0, "writing": 0, "submitted": 0}


def test_close_open_remove_and_the_limit(client):
    c, m = client
    ids = [publish(c)["id"] for _ in range(9)]
    r = c.post("/api/exams", json={"paper_id": PAPER, "lang": "en"})
    assert r.status_code == 409 and "9 open exams" in r.json()["detail"]
    assert c.post(f"/api/exams/{ids[0]}/open", json={"open": False}).json() == {"id": ids[0], "open": False}
    assert ids[0] not in [x["id"] for x in c.get("/api/exams").json()]
    assert ids[0] in [x["id"] for x in c.get("/api/exams?all=1").json()]  # the teacher still sees it
    new = publish(c, lang="en")["id"]
    assert c.post(f"/api/exams/{ids[0]}/open", json={"open": True}).status_code == 409  # 9 open again
    assert c.delete(f"/api/exams/{new}").json() == {"ok": True}
    assert c.post(f"/api/exams/{ids[0]}/open", json={"open": True}).status_code == 200
    assert len(c.get("/api/exams").json()) == 9
    assert c.delete(f"/api/exams/{new}").status_code == 404
    for bad in ["../../etc", "ABCDEF123456", "x" * 12, "abc"]:
        assert c.post(f"/api/exams/{bad}/open", json={"open": True}).status_code == 404
        assert c.post(f"/api/exams/{bad}/checkin", json={"said": "Meena"}).status_code == 404


def test_checkin_join_and_steps(client):
    c, m = client
    ex = publish(c, students=CLASS, class_name="Class 10 A")
    eid = ex["id"]
    chk = lambda said: c.post(f"/api/exams/{eid}/checkin", json={"said": said}).json()  # noqa: E731
    # roll number only (13 Dec): a name is never matched, the number is
    assert chk("என் பதிவு எண் 11") == {"name": "Meena (11)", "roll": "11", "heard": "என் பதிவு எண் 11", "on_list": True, "taken": False}
    assert chk("roll number 12")["name"] == "Kavin (12)"
    assert chk("twelve")["name"] == "Kavin (12)"
    r = chk("Ramesh")
    assert r["name"] is None and r["roll"] is None and r["on_list"]
    assert chk("Meena")["name"] is None
    r = chk("roll number 40")
    assert r["name"] is None and r["roll"] == "40"
    assert chk("")["name"] is None
    assert [d.name for d in m.SESSIONS.iterdir() if not d.name.startswith("_")] == []  # check-in writes nothing

    assert c.post(f"/api/exams/{eid}/join", json={"student": "Ramesh"}).status_code == 403
    j = c.post(f"/api/exams/{eid}/join", json={"student": "Meena (11)"})
    assert j.status_code == 200, j.text
    j = j.json()
    sid, tok = j["id"], j["token"]
    cfg = setup_of(m, sid)
    assert (cfg["student"], cfg["sitting"], cfg["exam"], cfg["lobby"], cfg["class_name"]) == ("Meena (11)", eid, eid, "joined", "Class 10 A")
    assert cfg["lang"] == "ta" and cfg["mode"] == "exam" and not cfg.get("started_server")
    row = next(r for r in c.get("/api/sessions").json() if r["id"] == sid)
    assert row["lobby"] == "joined" and row["student"] == "Meena (11)" and not row["started"]

    # a second check-in before "start" (the laptop reloaded) replaces the first: one paper per student
    j2 = c.post(f"/api/exams/{eid}/join", json={"student": "meena (11)"}).json()
    assert j2["student"] == "Meena (11)" and j2["id"] != sid
    assert not m.session_dir(sid).exists()
    sid, tok = j2["id"], j2["token"]
    h = {"X-Session-Token": tok}

    # the steps: token needed, forward only, never the clock
    assert c.post(f"/api/session/{sid}/lobby", json={"stage": "ready"}).status_code in (401, 403)
    assert c.post(f"/api/session/{sid}/lobby", json={"stage": "ready"}, headers={"X-Session-Token": "x" * 20}).status_code in (401, 403)
    assert c.post(f"/api/session/{sid}/lobby", json={"stage": "joined"}, headers=h).status_code == 422
    assert c.post(f"/api/session/{sid}/lobby", json={"stage": "ready"}, headers=h).json() == {"stage": "ready"}
    assert c.post(f"/api/session/{sid}/lobby", json={"stage": "started"}, headers=h).json() == {"stage": "started"}
    assert c.post(f"/api/session/{sid}/lobby", json={"stage": "ready"}, headers=h).json() == {"stage": "started"}
    assert not setup_of(m, sid).get("started_server")
    assert c.get("/api/exams?all=1").json()[0]["count"]["started"] == 1
    # said start: the name is taken now, on every laptop
    assert chk("பதினொன்று")["taken"] is True
    assert c.post(f"/api/exams/{eid}/join", json={"student": "Meena (11)"}).status_code == 409

    # the exam page writes: the clock starts then, and only then
    r = c.post("/api/session", headers=h, json={"id": sid, "paper_id": PAPER, "answers": [[], [], [], []], "finished": False,
                                                 "events": [{"type": "start"}]})
    assert r.status_code == 200, r.text
    assert setup_of(m, sid).get("started_server")
    assert c.get("/api/exams?all=1").json()[0]["count"]["writing"] == 1
    row = next(r for r in c.get("/api/sessions").json() if r["id"] == sid)
    assert row["started"]
    # the teacher follows it like a class exam
    sit = next(s for s in c.get("/api/sittings").json() if s["id"] == eid)
    assert sit["class_name"] == "Class 10 A" and sit["students"] == 1

    # a session that did not come from the list has no steps
    s = c.post("/api/setup", json={"paper_id": PAPER, "lang": "ta"}).json()
    assert c.post(f"/api/session/{s['id']}/lobby", json={"stage": "ready"}, headers={"X-Session-Token": s["token"]}).status_code == 409

    # closing stops new check-ins; the student already writing carries on
    c.post(f"/api/exams/{eid}/open", json={"open": False})
    assert c.post(f"/api/exams/{eid}/checkin", json={"said": "Arun"}).status_code == 409
    assert c.post(f"/api/exams/{eid}/join", json={"student": "Arun Kumar (13)"}).status_code == 409
    r = c.post("/api/session", headers=h, json={"id": sid, "paper_id": PAPER, "answers": [["oxygen"], [], [], []], "finished": False,
                                                 "events": [{"type": "start"}]})
    assert r.status_code == 200
    # removing it keeps the answer paper
    c.delete(f"/api/exams/{eid}")
    assert any(r["id"] == sid for r in c.get("/api/sessions").json())


def test_no_class_list_takes_the_roll_number_said(client):
    c, m = client
    eid = publish(c, lang="en", mode="practice")["id"]
    r = c.post(f"/api/exams/{eid}/checkin", json={"said": "My roll number is 7."}).json()
    assert r == {"name": "7", "roll": "7", "heard": "7", "on_list": False, "taken": False}
    assert c.post(f"/api/exams/{eid}/checkin", json={"said": "..."}).json()["name"] is None
    assert c.post(f"/api/exams/{eid}/checkin", json={"said": "My name is Deva."}).json()["name"] is None
    j = c.post(f"/api/exams/{eid}/join", json={"student": "7"}).json()
    assert j["student"] == "7" and j["mode"] == "practice"
    # the teacher sees "roll number 7", never a name: the answer paper and the PDF's name say so too
    row7 = next(r for r in c.get("/api/sessions").json() if r["id"] == j["id"])
    assert row7["roll"] == "7" and row7["name"] == ""
    assert m._sheet_file_name(setup_of(m, j["id"]), "Science") == "Answer sheet - 7 - Science"
    # a practice exam that has not written yet is still listed for the teacher
    row = next(r for r in c.get("/api/sessions").json() if r["id"] == j["id"])
    assert row["lobby"] == "joined"
    assert c.post(f"/api/exams/{eid}/join", json={"student": "   "}).status_code in (400, 422)


def test_home_page_goes_to_the_list_only_when_there_is_one(client):
    c, m = client
    home = lambda q="": c.get("/" + q, follow_redirects=False)  # noqa: E731
    r = home()
    assert r.status_code == 200 and '<script src="/static/handoff.js' not in r.text  # nothing published: exactly as before
    eid = publish(c)["id"]
    r = home()
    assert r.status_code == 303 and r.headers["location"] == "/exams"
    assert home("?debug=1").headers["location"] == "/exams?debug=1"
    assert home("?practice=1").status_code == 200
    s = c.post("/api/setup", json={"paper_id": PAPER, "lang": "ta"}).json()
    r = home(f"?session={s['id']}&k={s['token']}")
    assert r.status_code == 200 and '<script src="/static/handoff.js' in r.text  # the demo stage and the run sheet use these
    c.post(f"/api/exams/{eid}/open", json={"open": False})
    assert home().status_code == 200  # only closed exams: as before
    c.post(f"/api/exams/{eid}/open", json={"open": True})
    assert home().status_code == 303

    page = c.get("/exams")
    assert page.status_code == 200
    assert "say_as.js" in page.text and "/static/exams.js" in page.text and "importmap" in page.text
    for f in ("exams.js", "exams.css", "lobby_logic.js", "handoff.js"):
        assert c.get(f"/static/{f}").status_code == 200, f


def test_deleted_paper_drops_off_the_list(client):
    c, m = client
    pid = english_paper(c)
    eid = publish(c, paper_id=pid, lang="en")["id"]
    assert [x["id"] for x in c.get("/api/exams").json()] == [eid]
    assert c.delete(f"/api/papers/{pid}").status_code == 200
    assert c.get("/api/exams").json() == []
    assert c.get("/api/exams?all=1").json()[0].get("missing") is True
    assert c.get("/", follow_redirects=False).status_code == 200


# ---------------------------------------------------------------- 4. the commands the instructions name

COMMANDS = {
    "en": {"repeat the question": "repeat", "next question": "next", "read my answer": "readback", "where am I": "status", "help": "help"},
    "ta": {"கேள்வியை மீண்டும் படி": "repeat", "அடுத்த கேள்வி": "next", "என் பதிலைப் படி": "readback",
           "நான் எங்கே இருக்கேன்": "status", "உதவி": "help"},
}


def test_every_command_in_the_instructions_works(client):
    c, m = client
    src = (ROOT / "static" / "lobby_logic.js").read_text()
    assert "repeat the question, next question, read my answer, where am I, and help." in src
    assert "கேள்வியை மீண்டும் படி, அடுத்த கேள்வி, என் பதிலைப் படி, நான் எங்கே இருக்கேன், உதவி." in src
    for lang, cmds in COMMANDS.items():
        for text, want in cmds.items():
            for state in ("answer", "idle"):
                r = c.post("/api/intent", json={"text": text, "state": state, "lang": lang}).json()
                assert r["intent"] and r["intent"]["intent"] == want, (lang, state, text, r)


# ---------------------------------------------------------------- 3. whole starts, real server, real step code

def drive(base, steps, platform="mac"):
    p = subprocess.run([NODE, str(ROOT / "tests" / "lobby_driver.mjs"), json.dumps({"base": base, "platform": platform, "steps": steps})],
                       capture_output=True, text=True, cwd=ROOT, timeout=120)
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout.strip().splitlines()[-1])


def http(base, method, path, body=None, token=None):
    req = urllib.request.Request(base + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={**({"Content-Type": "application/json"} if body is not None else {}),
                                          **({"X-Session-Token": token} if token else {})})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"null")


def langs_spoken(step):
    return {s["lang"] for s in step["spoken"]}


def text_spoken(step):
    return " ".join(s["text"] for s in step["spoken"])


@pytest.fixture
def live(tmp_path):
    from tests.srvutil import Server
    s = Server(tmp_path / "data").start()
    yield s
    s.stop()


@needs_node
def test_whole_start_tamil_english_and_several_exams(live):
    base = live.base
    st, pid = http(base, "POST", "/api/papers", {"title": "History revision", "lang": "en", "minutes": 15,
                                                 "text": "Who was the first Prime Minister of India? | 2 | Nehru\nName one river of India. | 1 | Ganga"})
    assert st == 200
    pid = pid["id"]
    _, e1 = http(base, "POST", "/api/exams", {"paper_id": PAPER, "lang": "ta", "mode": "exam", "students": CLASS, "class_name": "Class 10 A"})
    _, e2 = http(base, "POST", "/api/exams", {"paper_id": PAPER, "lang": "en", "mode": "exam", "extra_minutes": 10, "students": CLASS, "class_name": "Class 10 A"})
    _, e3 = http(base, "POST", "/api/exams", {"paper_id": pid, "lang": "en", "mode": "practice"})

    # ---- Meena, in Tamil: the first exam
    out = drive(base, [{"wake": True}, {"said": "ஒன்று."}, {"said": "என் பதிவு எண் பதினொன்று"}, {"said": "ஆமாம்"},
                       {"said": "இன்று வானம் நீலமாக இருக்கிறது."}, {"said": "ஆமாம்."}, {"said": "தொடங்கு"}])
    s = out["steps"]
    assert [x["state"] for x in s] == ["list", "name", "confirm", "sound", "heard", "ready", "gone"]
    # the list: three exams, each read in its own language, numbered as the teacher sees them
    assert langs_spoken(s[0]) == {"en", "ta"}
    lst = text_spoken(s[0])
    assert "3 exams" in lst and "1 அழுத்துங்கள்: பத்தாம் வகுப்பு அறிவியல்" in lst and "Press 2: Class 10 Science" in lst and "Press 3: History revision" in lst
    assert "4 கேள்விகள், 9 மதிப்பெண்கள், 20 நிமிடங்கள்" in lst and "30 minutes" in lst and "no time limit" in lst
    for x in s[1:]:  # after the pick: Tamil only
        assert langs_spoken(x) <= {"ta"}, x
    assert "பதிவு எண் 11. சரியா" in text_spoken(s[2]) and "Meena" not in text_spoken(s[2])
    assert "இன்று வானம் நீலமாக இருக்கிறது" in text_spoken(s[4])
    assert "20 நிமிடங்கள்" in text_spoken(s[5]) and "தொடங்கு என்று" in text_spoken(s[5])
    assert re.search(r"மூன்று\. இரண்டு\. ஒன்று\.", text_spoken(s[6]))
    sess = out["session"]
    assert out["go"] == f"/?session={sess['id']}&k={sess['token']}"
    assert out["handoff"] == sess["id"] and out["practised"] == "Meena (11)"
    # the teacher sees "starting", the clock has not started, and nothing was posted out of order
    lobby_calls = [a for a in out["api"] if a[1].endswith("/lobby")]
    assert [a[2] for a in lobby_calls] == [200, 200]
    _, all_ = http(base, "GET", "/api/exams?all=1")
    assert all_[0]["count"]["started"] == 1
    _, rows = http(base, "GET", "/api/sessions")
    row = next(r for r in rows if r["id"] == sess["id"])
    assert row["lobby"] == "started" and not row["started"] and row["student"] == "Meena (11)"

    # the exam page takes over: it writes, the clock starts, the demo's commands work in Tamil
    tok = sess["token"]
    st, _ = http(base, "POST", "/api/session", {"id": sess["id"], "paper_id": PAPER, "answers": [[], [], [], []], "finished": False,
                                               "events": [{"type": "start"}]}, tok)
    assert st == 200
    _, rows = http(base, "GET", "/api/sessions")
    assert next(r for r in rows if r["id"] == sess["id"])["started"]
    for text, want in COMMANDS["ta"].items():
        st, r = http(base, "POST", "/api/intent", {"text": text, "state": "answer", "lang": "ta", "session_id": sess["id"], "qi": 0}, tok)
        assert st == 200 and r["intent"]["intent"] == want, (text, r)
    _, all_ = http(base, "GET", "/api/exams?all=1")
    assert all_[0]["count"]["writing"] == 1

    # ---- another laptop says Meena again: taken, and the student is told to call the teacher
    out = drive(base, [{"wake": True}, {"key": "1"}, {"said": "11"}])
    assert out["steps"][-1]["state"] == "name" and "ஏற்கெனவே" in text_spoken(out["steps"][-1])

    # ---- Kavin, in English, by roll number, with a wrong name first, a failed sound check and a repeat
    out = drive(base, [{"wake": True}, {"said": "Two."}, {"said": "roll number 40"}, {"said": "roll number 12"}, {"said": "yes"},
                       {"said": "The quick brown fox."}, {"said": "no"}, {"said": "Testing one two three."}, {"said": "yes"},
                       {"said": "repeat"}, {"said": "Start."}], platform="windows")
    s = out["steps"]
    assert [x["state"] for x in s] == ["list", "name", "name", "confirm", "sound", "heard", "sound", "heard", "ready", "ready", "gone"]
    for x in s[1:]:
        assert langs_spoken(x) <= {"en"}, x
    assert "Hold Ctrl and the Windows key" in text_spoken(s[1])
    assert "Roll number 40 is not on the class list" in text_spoken(s[2])
    assert "Roll number 12. Is that right?" in text_spoken(s[3]) and "Kavin" not in text_spoken(s[3])
    assert "30 minutes" in text_spoken(s[8]) and "where am I" in text_spoken(s[8])
    assert text_spoken(s[9]) == text_spoken(s[8])  # "repeat": the instructions again
    k = out["session"]
    _, cfg_rows = http(base, "GET", "/api/sessions")
    krow = next(r for r in cfg_rows if r["id"] == k["id"])
    assert krow["student"] == "Kavin (12)" and krow["minutes"] == 30 and krow["lobby"] == "started"
    for text, want in COMMANDS["en"].items():
        http(base, "POST", "/api/session", {"id": k["id"], "paper_id": PAPER, "answers": [[], [], [], []], "finished": False,
                                            "events": [{"type": "start"}]}, k["token"])
        st, r = http(base, "POST", "/api/intent", {"text": text, "state": "answer", "lang": "en", "session_id": k["id"], "qi": 0}, k["token"])
        assert st == 200 and r["intent"]["intent"] == want, (text, r)

    # ---- the third exam has no class list: any name, practice, the history paper
    out = drive(base, [{"wake": True}, {"key": "3"}, {"said": "My roll number is 21"}, {"said": "Yes."}, {"said": "Hello."},
                       {"said": "yes"}, {"said": "I'm ready"}])
    s = out["steps"]
    assert [x["state"] for x in s] == ["list", "name", "confirm", "sound", "heard", "ready", "gone"]
    assert "Roll number 21. Is that right?" in text_spoken(s[2]) and "practice exam, with no time limit" in text_spoken(s[5])

    # ---- the teacher closes the English exam: a new laptop hears two, numbered again
    http(base, "POST", f"/api/exams/{e2['id']}/open", {"open": False})
    out = drive(base, [{"wake": True}, {"said": "two"}])
    lst = text_spoken(out["steps"][0])
    assert "2 exams" in lst and "Class 10 Science" not in lst and "Press 2: History revision" in lst
    assert out["steps"][1]["exam"] == e3["id"]

    # ---- only Tamil left: the whole list in Tamil, nothing in English
    http(base, "POST", f"/api/exams/{e3['id']}/open", {"open": False})
    out = drive(base, [{"wake": True}, {"said": "இரண்டாவது"}, {"said": "ஒன்று"}])
    assert langs_spoken(out["steps"][0]) == {"ta"}
    assert "ஒரு தேர்வு" in text_spoken(out["steps"][0])
    assert out["steps"][1]["state"] == "list"  # no second exam
    assert out["steps"][2]["state"] == "name" and out["steps"][2]["exam"] == e1["id"]

    # ---- nothing open: the student is told, and can practise
    http(base, "POST", f"/api/exams/{e1['id']}/open", {"open": False})
    out = drive(base, [{"wake": True}, {"said": "p"}])
    assert out["steps"][0]["state"] == "none" and out["go"] == "/?practice=1"
    assert langs_spoken(out["steps"][0]) == {"en", "ta"}

    # the teacher's numbers add up, and the class list never left the server
    _, all_ = http(base, "GET", "/api/exams?all=1")
    assert all_[0]["count"] == {"joined": 0, "ready": 0, "started": 0, "writing": 1, "submitted": 0}
    assert all_[1]["count"]["writing"] == 1
    assert all_[2]["count"]["started"] == 1
    _, sit = http(base, "GET", "/api/sittings")
    assert {e1["id"], e2["id"], e3["id"]} <= {x["id"] for x in sit}


@needs_node
def test_exam_closed_while_a_student_checks_in(live):
    base = live.base
    _, e1 = http(base, "POST", "/api/exams", {"paper_id": PAPER, "lang": "en", "students": CLASS})
    _, e2 = http(base, "POST", "/api/exams", {"paper_id": PAPER, "lang": "en", "mode": "practice"})
    # the driver picks exam 1, then the teacher closes it before the name arrives: simulated with a closed exam
    http(base, "POST", f"/api/exams/{e1['id']}/open", {"open": False})
    st, _ = http(base, "POST", f"/api/exams/{e1['id']}/checkin", {"said": "11"})
    assert st == 409
    out = drive(base, [{"wake": True}, {"said": "one"}, {"said": "roll number 11"}])
    # the list now has only the practice exam, so "one" picks it, and Meena checks in there
    assert out["steps"][1]["exam"] == e2["id"]
    assert out["steps"][2]["state"] == "confirm"


@needs_node
def test_two_laptops_same_name_at_once(live):
    """Two laptops check in as Meena and both say start: one exam page each would be two answer papers.
    The second join replaces the first while neither has started; once one starts, the other is refused."""
    base = live.base
    _, e1 = http(base, "POST", "/api/exams", {"paper_id": PAPER, "lang": "en", "students": CLASS})
    eid = e1["id"]
    _, a = http(base, "POST", f"/api/exams/{eid}/join", {"student": "Meena (11)"})
    _, b = http(base, "POST", f"/api/exams/{eid}/join", {"student": "Meena (11)"})
    st, _ = http(base, "POST", f"/api/session/{a['id']}/lobby", {"stage": "ready"}, a["token"])
    assert st in (401, 403, 404)  # the first laptop's check-in was replaced
    st, _ = http(base, "POST", f"/api/session/{b['id']}/lobby", {"stage": "started"}, b["token"])
    assert st == 200
    st, _ = http(base, "POST", f"/api/exams/{eid}/join", {"student": "Meena (11)"})
    assert st == 409
    _, all_ = http(base, "GET", "/api/exams?all=1")
    assert sum(all_[0]["count"].values()) == 1
