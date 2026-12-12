"""Round 59: three photos during a timed exam. The endpoints, their limits, the listing, and that a photo can
never make an honest paper look tampered with (photos are kept apart from the audit log)."""
import importlib
import json

import pytest
from fastapi.testclient import TestClient

PAPER = "class10_science"
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 200 + b"\xff\xd9"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("TTS_ENGINE", "browser")
    for k in ("GROQ_API_KEY", "WISPR_API_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.setenv(k, "")
    import app.main as m
    importlib.reload(m)
    return TestClient(m.app), m


def make(c, mode="exam"):
    j = c.post("/api/setup", json={"paper_id": PAPER, "mode": mode, "lang": "en", "student": "Asha"}).json()
    return j["id"], {"X-Session-Token": j["token"]}


def send(c, sid, h, body=JPEG, ctype="image/jpeg"):
    return c.post(f"/api/session/{sid}/photo", content=body, headers={**h, "Content-Type": ctype})


def test_photo_stored_listed_and_served(client):
    c, m = client
    sid, h = make(c)
    r = send(c, sid, h)
    assert r.status_code == 200 and r.json()["taken"] == 1
    assert send(c, sid, h, json.dumps({"ok": False, "reason": "camera blocked"}).encode(), "application/json").status_code == 200
    lst = c.get(f"/api/session/{sid}/photos").json()
    assert lst["expected"] == 3 and lst["mode"] == "exam" and [i["ok"] for i in lst["items"]] == [True, False]
    assert lst["items"][1]["reason"] == "camera blocked"
    got = c.get(lst["items"][0]["url"])
    assert got.status_code == 200 and got.content == JPEG and got.headers["content-type"] == "image/jpeg"
    assert c.get(f"/api/session/{sid}/photos/9.jpg").status_code == 404
    assert c.get(f"/api/session/{sid}/photo-count", headers=h).json() == {"taken": 1, "failed": 1, "total": 2}
    assert c.get("/api/photos/counts").json()[sid] == {"ok": 1, "failed": 1}


def test_validation(client):
    c, m = client
    sid, h = make(c)
    assert send(c, sid, h, JPEG, "image/png").status_code == 415
    assert send(c, sid, h, b"GIF89a" + b"\x00" * 50).status_code == 400  # not a JPEG
    assert send(c, sid, h, b"\xff\xd8\xff" + b"\x00" * (400 * 1024)).status_code == 413
    assert send(c, sid, h, b"not json", "application/json").status_code == 400
    assert send(c, sid, h, b'{"ok": true}', "application/json").status_code == 400
    assert send(c, sid, {"X-Session-Token": "wrong"}).status_code == 403
    assert send(c, sid, {}).status_code == 403
    for _ in range(4):
        assert send(c, sid, h).status_code == 200
    assert send(c, sid, h).status_code == 409  # at most 4 per session
    assert len(list((m.session_dir(sid) / "photos").glob("*.jpg"))) == 4
    # a note flood is capped too
    sid2, h2 = make(c)
    codes = [send(c, sid2, h2, b'{"ok": false, "reason": "x"}', "application/json").status_code for _ in range(12)]
    assert codes.count(200) == 12 and send(c, sid2, h2, b'{"ok": false}', "application/json").status_code == 409


def test_practice_and_submitted_take_none_and_no_clock_starts(client):
    c, m = client
    sid, h = make(c, "practice")
    assert send(c, sid, h).status_code == 409
    sid, h = make(c)
    assert send(c, sid, h).status_code == 200
    assert not json.loads((m.session_dir(sid) / "setup.json").read_text()).get("started_server")  # a photo never starts the clock
    body = {"id": sid, "paper_id": PAPER, "answers": [[], [], [], []], "events": [], "q": 0, "finished": True}
    assert c.post("/api/session", json=body, headers=h).status_code == 200
    assert send(c, sid, h).status_code == 409


def test_integrity_stays_ok_with_photos(client):
    c, m = client
    sid, h = make(c)
    send(c, sid, h)
    send(c, sid, h, b'{"ok": false, "reason": "no camera found"}', "application/json")
    ev = [{"type": "start", "t": 1}]
    body = {"id": sid, "paper_id": PAPER, "answers": [[], [], [], []], "events": ev, "q": 0, "finished": True}
    r = c.post("/api/session", json=body, headers=h)
    assert r.status_code == 200 and r.json()["integrity"]["ok"] is True
    s = json.loads((m.session_dir(sid) / "session.json").read_text())
    assert s["integrity"]["ok"] and "photo" not in json.dumps(s["events"])
    page = c.get(f"/sheet/{sid}").text
    assert "sheet_photos.js" in page
    assert "/photos" not in c.get(f"/print/answer-paper/{sid}?download=1").text  # not in the downloaded sheet
    assert c.delete(f"/api/session/{sid}").status_code == 200
    assert c.get(f"/api/session/{sid}/photos").status_code == 404


def test_elapsed_time_is_recorded(client):
    c, m = client
    sid, h = make(c)
    p = m.session_dir(sid) / "setup.json"
    cfg = json.loads(p.read_text())
    import time
    cfg["started_server"] = time.time() - 252
    p.write_text(json.dumps(cfg))
    send(c, sid, h)
    at = c.get(f"/api/session/{sid}/photos").json()["items"][0]["at"]
    assert 250 <= at <= 256
