"""Round 41, A1: the live "watch the class" view reads these fields from /api/sessions."""
import json

from tests.test_api import N_Q, _age, blank, client, save, say, setup  # noqa: F401  (client is the fixture)


def row(c, sid):
    return next(r for r in c.get("/api/sessions").json() if r["id"] == sid)


def test_a_fresh_row_has_no_position_and_has_not_spoken(client):
    c, _ = client
    sid, _h = setup(c, mode="exam")
    r = row(c, sid)
    assert r["spoke_ago"] is None and r["q"] is None and r["seconds_left"] is None  # not started: no clock


def test_spoke_ago_follows_the_last_utterance(client):
    c, _ = client
    sid, h = setup(c, mode="exam")
    say(c, sid, h, "oxygen")
    r = row(c, sid)
    assert r["spoke_ago"] is not None and 0 <= r["spoke_ago"] <= 5


def test_q_is_the_saved_question_and_seconds_left_is_a_countdown(client):
    c, _ = client
    sid, h = setup(c, mode="exam")
    body = {"id": sid, "paper_id": "class10_science", "answers": blank(), "events": [{"type": "start", "q": 0}], "q": 1}
    assert c.post("/api/session", headers=h, json=body).status_code == 200
    r = row(c, sid)
    assert r["q"] == 1 and isinstance(r["seconds_left"], int) and r["seconds_left"] > 0


def test_seconds_left_does_not_drop_while_paused(client):
    c, m = client
    sid, h = setup(c, mode="exam")
    save(c, sid, h, blank(), [{"type": "start", "q": 0}])
    c.post(f"/api/session/{sid}/pause")
    a = row(c, sid)
    assert a["paused"]
    _age(m, sid, 600)  # ten minutes go by with the clock stopped
    b = row(c, sid)
    assert abs(a["seconds_left"] - b["seconds_left"]) <= 2
    c.post(f"/api/session/{sid}/resume")
    assert abs(row(c, sid)["seconds_left"] - a["seconds_left"]) <= 2


def test_seconds_left_stops_at_zero_and_a_submitted_paper_has_none(client):
    c, m = client
    sid, h = setup(c, mode="exam")
    save(c, sid, h, blank(), [{"type": "start", "q": 0}])
    _age(m, sid, 24 * 3600)  # far past the end (auto-submitted)
    r = row(c, sid)
    assert r["finished"] and r["seconds_left"] is None
    sid2, h2 = setup(c, mode="exam")
    save(c, sid2, h2, blank(), [{"type": "start", "q": 0}])
    assert row(c, sid2)["seconds_left"] >= 0


def test_rows_carry_no_answer_text(client):
    c, _ = client
    sid, h = setup(c, mode="exam")
    u = say(c, sid, h, "A very particular secret answer about oxygen")
    ans = blank()
    ans[0] = u["sentences"]
    body = {"id": sid, "paper_id": "class10_science", "answers": ans, "q": 0,
            "events": [{"type": "start", "q": 0}, {"type": "dictate", "q": 0, "u": u["uid"]}]}
    assert c.post("/api/session", headers=h, json=body).status_code == 200
    raw = c.get("/api/sessions").text
    assert "particular" not in raw and "secret" not in raw
    assert "answers" not in json.dumps([k for r in c.get("/api/sessions").json() for k in r])
