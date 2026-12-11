"""Round 55 (cloud session): spoken results. Once the teacher has marked a submitted paper and released it, the
student types a results code at /results and hears the total, the teacher's note, and each question with their own
answer and mark. Off unless EZHUTHU_RESULTS=1."""
import importlib
import json

import pytest
from fastapi.testclient import TestClient

from app import results as spoken

PAPER = "class10_science"
P = json.loads((__import__("pathlib").Path(__file__).parent.parent / f"data/papers/{PAPER}.json").read_text(encoding="utf-8"))
NQ = len(P["questions"])


def test_lines_in_order_with_note_and_own_answers():
    a = [["oxygen"], ["acid"], ["Plants make food."], []]
    per = {0: (1, "provisional"), 1: (1, "provisional"), 2: (1.5, "teacher"), 3: (0, "no answer")}
    ls = spoken.lines(P, a, per, 3.5, 9, "en", "Kavya", "Good effort.  Revise question 3.")
    assert [x["kind"] for x in ls] == ["total", "note", "question", "question", "question", "question", "end"]
    assert "Kavya" in ls[0]["en"] and "3.5 out of 9" in ls[0]["en"]
    assert ls[1]["en"] == "Your teacher's note: Good effort. Revise question 3."
    assert "option A, acid" in ls[3]["en"] and "1 out of 1" in ls[3]["en"]
    assert "You wrote: Plants make food." in ls[4]["en"] and "1.5 out of 2" in ls[4]["en"]
    assert "No answer." in ls[5]["en"]
    ta = spoken.lines(P, [[], ["அமிலம்"], [], []], {1: (1, "provisional")}, 1, 9, "ta")
    assert "(அ) அமிலம்" in ta[2]["ta"] and "மாற்றுவது. நீங்கள்" in ta[2]["ta"]
    assert "இன்னும் மதிப்பிடவில்லை" in ta[1]["ta"]


def test_nothing_from_the_answer_key_is_read():
    blob = json.dumps(spoken.lines(P, [[] for _ in range(NQ)], {}, 0, 9, "en"), ensure_ascii=False).lower()
    for q in P["questions"]:
        for k in ("model_answer",):
            if q.get(k):
                assert str(q[k]).lower()[:30] not in blob


# ---------------------------------------------------------------- through the server
@pytest.fixture()
def srv(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("PAPER_BUILDER", "1")
    monkeypatch.setenv("TTS_ENGINE", "browser")
    monkeypatch.setenv("EZHUTHU_RESULTS", "1")
    for k in ("GROQ_API_KEY", "WISPR_API_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.setenv(k, "")
    import app.main as m
    importlib.reload(m)
    c = TestClient(m.app, raise_server_exceptions=False)
    r = c.post("/api/setup", json={"paper_id": PAPER, "mode": "practice", "lang": "en", "student": "Kavya"}).json()
    sid, h = r["id"], {"X-Session-Token": r["token"]}

    def submit(finished=True):
        a, ev = [[] for _ in range(NQ)], []
        for q, text in ((0, "oxygen"), (1, "acid"), (2, "Plants make food from sunlight.")):
            u = c.post("/api/clean", json={"text": text, "session_id": sid}, headers=h).json()
            a[q] = u["sentences"]
            ev.append({"type": "dictate", "q": q, "u": u["uid"]})
        r = c.post("/api/session", headers=h, json={"id": sid, "paper_id": PAPER, "answers": a, "finished": finished,
                                                    "events": ev})
        assert r.status_code == 200, r.text
    return c, m, sid, submit


def test_not_before_submission_and_not_while_answers_are_to_mark(srv):
    c, m, sid, submit = srv
    submit(finished=False)
    assert c.post(f"/api/session/{sid}/results", json={"release": True}).status_code == 409
    submit()
    r = c.post(f"/api/session/{sid}/results", json={"release": True})
    assert r.status_code == 409 and "still to mark" in r.json()["detail"]
    st = c.post(f"/api/session/{sid}/results", json={"note": "Well done."}).json()
    assert st["note"] == "Well done." and st["released"] is None and st["to_mark"] == 1


def test_release_listen_and_take_back(srv):
    c, m, sid, submit = srv
    submit()
    assert c.post(f"/api/session/{sid}/grades", json={"marks": {"2": 1.5}}).status_code == 200
    st = c.post(f"/api/session/{sid}/results", json={"note": "Revise question 3.", "release": True}).json()
    code = st["code"]
    assert st["released"] and len(code.replace("-", "")) == 8
    j = c.get(f"/api/results/{code.lower()}").json()
    assert j["student"] == "Kavya" and j["lang"] == "en"
    assert [x["kind"] for x in j["lines"]][:2] == ["total", "note"]
    assert "3.5 out of 9" in j["lines"][0]["en"]
    row = next(r for r in c.get("/api/sessions").json() if r["id"] == sid)
    assert row["results_code"] == code
    again = c.post(f"/api/session/{sid}/results", json={"note": "Revise question 3.", "release": True}).json()
    assert again["code"] == code  # releasing again keeps the same code
    c.post(f"/api/session/{sid}/results", json={"note": "", "withdraw": True})
    assert c.get(f"/api/results/{code}").status_code == 404


def test_wrong_codes_are_limited(srv):
    c, m, sid, submit = srv
    codes = [c.get("/api/results/ZZZZ-ZZZZ").status_code for _ in range(31)]
    assert codes[:30] == [404] * 30 and codes[30] == 429


def test_bad_code_shapes(srv):
    c, *_ = srv
    for bad in ("x", "../../etc", "ABCDEFGHIJ", "%00"):
        assert c.get(f"/api/results/{bad}").status_code in (404, 429)


def test_pages(srv):
    c, m, sid, submit = srv
    html = c.get("/results").text
    assert "results.js" in html and 'id="code"' in html
    assert c.get("/api/config").json().get("results") is True
    submit()
    assert 'class="results-bar' in c.get(f"/sheet/{sid}").text


def test_switch_off(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.delenv("EZHUTHU_RESULTS", raising=False)
    import app.main as m
    importlib.reload(m)
    c = TestClient(m.app, raise_server_exceptions=False)
    assert c.get("/results").status_code == 404
    assert c.get("/api/results/ABCD-EFGH").status_code == 404
    assert "results" not in c.get("/api/config").json()
    r = c.post("/api/setup", json={"paper_id": PAPER, "mode": "practice", "lang": "en"}).json()
    assert c.post(f"/api/session/{r['id']}/results", json={"release": True}).status_code == 404
