"""API tests: session tokens, server-side integrity, exam clock, recordings, abuse cases."""
import base64
import struct
import time

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.delenv("WISPR_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    import importlib
    import app.main as m
    importlib.reload(m)
    return TestClient(m.app), m


def wav(seconds=1.0):
    data = b"\x00\x00" * int(16000 * seconds)
    hdr = (b"RIFF" + struct.pack("<I", 36 + len(data)) + b"WAVEfmt " +
           struct.pack("<IHHIIHH", 16, 1, 1, 16000, 32000, 2, 16) + b"data" + struct.pack("<I", len(data)))
    return base64.b64encode(hdr + data).decode()


def setup(c, mode="practice"):
    r = c.post("/api/setup", json={"paper_id": "class10_science", "mode": mode, "extra_minutes": 0})
    assert r.status_code == 200
    s = r.json()
    return s["id"], {"X-Session-Token": s["token"]}


def say(c, sid, h, text, audio=None):
    r = c.post("/api/clean", json={"text": text, "session_id": sid, "audio": audio}, headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def save(c, sid, h, answers, events, finished=False):
    return c.post("/api/session", headers=h, json={"id": sid, "paper_id": "class10_science",
                                                    "answers": answers, "events": events, "finished": finished})


def blank():
    return [[] for _ in range(6)]


def test_starts_without_keys_and_says_so(client):
    c, _ = client
    assert c.get("/").status_code == 200 and c.get("/teacher").status_code == 200
    notes = " ".join(c.get("/api/config").json()["notes"])
    assert "WISPR_API_KEY not set" in notes and "ANTHROPIC_API_KEY not set" in notes


def test_full_session_verifies(client):
    c, _ = client
    sid, h = setup(c)
    u = say(c, sid, h, "ஓம் விதி மின்னோட்டம் பற்றியது")
    ans = blank()
    ans[0] = u["sentences"]
    r = save(c, sid, h, ans, [{"type": "start", "q": 0}, {"type": "dictate", "q": 0, "u": u["uid"]}], finished=True)
    assert r.status_code == 200 and r.json()["integrity"]["ok"]
    assert "Audit check passed" in c.get(f"/sheet/{sid}").text
    assert save(c, sid, h, ans, []).status_code == 409  # submitted once only


def test_forged_words_fail_the_audit(client):
    c, _ = client
    sid, h = setup(c)
    ans = blank()
    ans[0] = ["teacher wrote this."]
    r = save(c, sid, h, ans, [{"type": "dictate", "q": 0, "u": "forged", "sentences": ["teacher wrote this."]}])
    assert not r.json()["integrity"]["ok"]
    assert "Audit check FAILED" in c.get(f"/sheet/{sid}").text


def test_editing_answer_after_the_fact_fails(client):
    c, _ = client
    sid, h = setup(c)
    u = say(c, sid, h, "நீர் ஆவியாகிறது")
    ans = blank()
    ans[0] = ["நீர் ஆவியாகாது."]
    r = save(c, sid, h, ans, [{"type": "dictate", "q": 0, "u": u["uid"]}])
    assert not r.json()["integrity"]["ok"]


def test_writes_need_the_session_token(client):
    c, _ = client
    sid, _h = setup(c)
    assert c.post("/api/clean", json={"text": "x y", "session_id": sid}).status_code == 403
    assert c.post("/api/clean", json={"text": "x y", "session_id": sid},
                  headers={"X-Session-Token": "wrong"}).status_code == 403
    assert save(c, sid, {"X-Session-Token": "wrong"}, blank(), []).status_code == 403


def test_get_session_never_leaks_token(client):
    c, _ = client
    sid, _h = setup(c)
    body = c.get(f"/api/session/{sid}").text
    assert "token" not in body


@pytest.mark.parametrize("bad", ["../etc", "x" * 16 + "/", "ABCDEF0123456789", ""])
def test_bad_session_ids(client, bad):
    c, _ = client
    assert c.get(f"/api/session/{bad}").status_code in (400, 404, 405)


def test_exam_clock_is_on_the_server(client):
    c, m = client
    sid, h = setup(c, mode="exam")
    save(c, sid, h, blank(), [{"type": "start", "q": 0}])
    cfg = m.read_json(m.session_dir(sid) / "setup.json")
    cfg["started_server"] = time.time() - (cfg["minutes"] * 60 + m.GRACE_S + 5)
    m.write_json(m.session_dir(sid) / "setup.json", cfg)
    assert c.post("/api/clean", json={"text": "late words", "session_id": sid}, headers=h).status_code == 409
    assert save(c, sid, h, blank(), []).status_code == 409


def test_save_just_after_deadline_auto_submits(client):
    c, m = client
    sid, h = setup(c, mode="exam")
    save(c, sid, h, blank(), [{"type": "start", "q": 0}])
    cfg = m.read_json(m.session_dir(sid) / "setup.json")
    cfg["started_server"] = time.time() - (cfg["minutes"] * 60 + 10)  # within the grace period
    m.write_json(m.session_dir(sid) / "setup.json", cfg)
    r = save(c, sid, h, blank(), [{"type": "start", "q": 0}])
    assert r.status_code == 200 and r.json()["finished"]


def test_recordings(client):
    c, _ = client
    sid, h = setup(c)
    ok = c.post("/api/audio", headers=h, json={"session_id": sid, "event_id": "e1-a", "audio": wav()})
    assert ok.status_code == 200
    # no overwrite, no tiny fake WAVs, no junk, no token
    assert c.post("/api/audio", headers=h, json={"session_id": sid, "event_id": "e1-a", "audio": wav()}).status_code == 409
    assert c.post("/api/audio", headers=h, json={"session_id": sid, "event_id": "e2-a", "audio": wav(0.01)}).status_code == 400
    assert c.post("/api/audio", headers=h, json={"session_id": sid, "event_id": "e3-a", "audio": "aGVsbG8="}).status_code == 400
    assert c.post("/api/audio", json={"session_id": sid, "event_id": "e4-a", "audio": wav()}).status_code == 403
    assert c.get(f"/api/session/{sid}/audio/e1-a.wav").status_code == 200


def test_sheet_links_recording_to_sentence(client):
    c, _ = client
    sid, h = setup(c)
    c.post("/api/audio", headers=h, json={"session_id": sid, "event_id": "e1-a", "audio": wav()})
    u = say(c, sid, h, "இதயம் நான்கு அறைகள் கொண்டது", audio="e1-a.wav")
    ans = blank()
    ans[2] = u["sentences"]
    save(c, sid, h, ans, [{"type": "dictate", "q": 2, "u": u["uid"]}])
    assert "/audio/e1-a.wav" in c.get(f"/sheet/{sid}").text


def test_malformed_events_never_500(client):
    c, _ = client
    sid, h = setup(c)
    for ev in ([{"type": "insert", "q": 0, "after": "z", "u": "x"}], [{"type": "dictate", "q": 0, "sentences": [{}]}]):
        r = save(c, sid, h, blank(), ev)
        assert r.status_code == 200 and not r.json()["integrity"]["ok"]
        assert c.get(f"/sheet/{sid}").status_code == 200


def test_oversized_requests_rejected(client):
    c, _ = client
    sid, h = setup(c)
    assert c.post("/api/clean", json={"text": "அ " * 4000, "session_id": sid}, headers=h).status_code == 422
    huge = [{"type": "start", "q": 0}] * 6000
    assert save(c, sid, h, blank(), huge).status_code == 422


def test_paper_builder_endpoint(client):
    c, _ = client
    r = c.post("/api/papers", json={"title": "அறிவியல் அலகுத் தேர்வு", "minutes": 20,
                                     "text": "ஒளிச்சேர்க்கை என்றால் என்ன? | 2 | ஒளிச்சேர்க்கை"})
    assert r.status_code == 200 and r.json()["id"].startswith("paper-")
    assert c.post("/api/papers", json={"title": "T", "text": "q | -5"}).status_code == 400
