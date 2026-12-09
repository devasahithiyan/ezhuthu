"""Round 42, item 3 (server): time the exam computer was off is given back, never lost."""
import json
import time

from tests.test_api import client, setup  # noqa: F401  (the fixture)


def exam(c, m, started_ago=600.0, **extra):
    """A timed exam (20 min) whose clock started `started_ago` seconds ago."""
    sid, h = setup(c, "exam")
    p = m.SESSIONS / sid / "setup.json"
    cfg = json.loads(p.read_text(encoding="utf-8"))
    cfg["started_server"] = time.time() - started_ago
    cfg.update(extra)
    p.write_text(json.dumps(cfg), encoding="utf-8")
    return sid, h


def clock(c, sid, h):
    r = c.get(f"/api/session/{sid}/clock", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def test_gap_moves_the_deadline_by_the_gap(client):
    c, m = client
    sid, h = exam(c, m)
    before = clock(c, sid, h)
    assert before["offline_s"] == 0 and before["offline_long"] is False
    now = time.time()
    assert m.note_offline(now - 300, now) == [sid]
    after = clock(c, sid, h)
    assert after["offline_s"] == 300
    assert abs((after["seconds_left"] - before["seconds_left"]) - 300) <= 2
    s = c.get(f"/api/session/{sid}", headers=h).json()
    assert s["offline_s"] == 300 and s["offline_long"] is False


def test_short_gap_does_nothing(client):
    c, m = client
    sid, h = exam(c, m)
    now = time.time()
    assert m.note_offline(now - 60, now) == []
    assert m.note_offline(now - 10, now) == []
    assert clock(c, sid, h)["offline_s"] == 0


def test_negative_gap_is_ignored(client):
    c, m = client
    sid, h = exam(c, m)
    now = time.time()
    assert m.note_offline(now + 500, now) == []
    assert clock(c, sid, h)["offline_s"] == 0


def test_long_gap_is_noted_but_gives_nothing(client):
    c, m = client
    sid, h = exam(c, m)
    before = clock(c, sid, h)
    now = time.time()
    assert m.note_offline(now - 4 * 3600, now) == []  # started_server is later than since: not running then
    sid2, h2 = exam(c, m, started_ago=5 * 3600 + 600, minutes=24 * 60 * 5)
    assert m.note_offline(now - 4 * 3600, now) == [sid2]
    after = clock(c, sid2, h2)
    assert after["offline_long"] is True and after["offline_s"] == 0
    assert clock(c, sid, h)["seconds_left"] <= before["seconds_left"]


def test_nothing_for_paused_finished_not_started_or_expired(client):
    c, m = client
    now = time.time()
    paused, _ = exam(c, m, paused_at=now - 1000)
    fresh, _ = setup(c, "exam")  # clock not started
    expired, _ = exam(c, m, started_ago=3 * 3600)
    done, hd = exam(c, m)
    (m.SESSIONS / done / "session.json").write_text(json.dumps({"answers": [[]], "finished": now - 100}), encoding="utf-8")
    running, _ = exam(c, m)
    got = m.note_offline(now - 300, now)
    assert got == [running]
    for sid in (paused, fresh, expired, done):
        cfg = json.loads((m.SESSIONS / sid / "setup.json").read_text(encoding="utf-8"))
        assert not cfg.get("offline") and not cfg.get("offline_long")


def test_overlapping_gaps_count_once(client):
    c, m = client
    cfg = {"offline": [[100, 400], [300, 500], [900, 1000], [950, 960]]}
    assert m.offline_seconds(cfg) == 400 + 100
    assert m.offline_seconds({}) == 0


def test_record_keeps_the_pause_sentence_and_adds_the_offline_line(client):
    c, m = client
    now = time.time()
    sid, h = exam(c, m, pauses=[[now - 900, now - 800]])
    m.note_offline(now - 300, now)
    lines = m.exam_record(sid)
    pause = [x for x in lines if x.startswith("The teacher paused")]
    off = [x for x in lines if x.startswith("The exam computer was off")]
    assert pause and "(2 minutes in all). The clock was stopped, so no time was lost." in pause[0]
    assert off and "(5 minutes). That time was added to the exam, so no time was lost." in off[0]
    assert m.paused_seconds(json.loads((m.SESSIONS / sid / "setup.json").read_text(encoding="utf-8"))) == 100


def test_record_for_a_long_gap(client):
    c, m = client
    now = time.time()
    sid, h = exam(c, m, started_ago=5 * 3600, minutes=24 * 60 * 5)
    m.note_offline(now - 4 * 3600, now)
    lines = m.exam_record(sid)
    assert any("more than 3 hours). No time was added." in x for x in lines)


def test_heartbeat_off_on_vercel_and_by_switch(client, monkeypatch):
    c, m = client
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.delenv("EZHUTHU_HEARTBEAT", raising=False)
    assert m.heartbeat_enabled() is True
    monkeypatch.setenv("VERCEL", "1")
    assert m.heartbeat_enabled() is False
    monkeypatch.delenv("VERCEL")
    monkeypatch.setenv("EZHUTHU_HEARTBEAT", "0")
    assert m.heartbeat_enabled() is False


def test_beat_does_nothing_while_off(client):
    c, m = client
    sid, h = exam(c, m)
    assert m.HEARTBEAT_ON is False
    m.LAST_BEAT = time.time() - 500
    m._beat(time.time())
    assert clock(c, sid, h)["offline_s"] == 0
    assert not m.ALIVE.exists()


def test_beat_records_a_gap_when_on(client):
    c, m = client
    sid, h = exam(c, m)
    m.HEARTBEAT_ON = True
    try:
        now = time.time()
        m.LAST_BEAT = now - 400
        m._beat(now)
        assert clock(c, sid, h)["offline_s"] == 400
        assert m.ALIVE.exists()
        m._beat(now + 5)  # a normal beat: nothing more
        assert clock(c, sid, h)["offline_s"] == 400
    finally:
        m.HEARTBEAT_ON = False


def test_startup_gap_is_recorded_before_any_request(client, monkeypatch):
    """The server was off 25 minutes of a 20-minute exam: the first /clock must not auto-submit."""
    c, m = client
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.delenv("EZHUTHU_HEARTBEAT", raising=False)
    sid, h = exam(c, m, started_ago=10 * 60 + 25 * 60)  # started 35 min ago, 25 min of it off
    m.ALIVE.write_text(json.dumps({"t": time.time() - 25 * 60}), encoding="utf-8")
    sp = m.SESSIONS / sid / "session.json"
    sp.write_text(json.dumps({"answers": [["x."]], "events": [], "integrity": {"ok": True}}), encoding="utf-8")
    from fastapi.testclient import TestClient
    with TestClient(m.app) as live:
        r = live.get(f"/api/session/{sid}/clock", headers=h)
        assert r.status_code == 200
        j = r.json()
        assert j["finished"] is False
        assert j["offline_s"] >= 24 * 60
        assert j["seconds_left"] > 5 * 60
    assert not json.loads(sp.read_text(encoding="utf-8")).get("finished")
    assert m.HEARTBEAT_ON is False
