"""Round 48, item 2: one long dictation never stops the exam from saving."""
import json

from tests.test_api import client, setup, say, save, N_Q  # noqa: F401

EN = "Photosynthesis is the process by which green plants make their own food using sunlight, water and carbon dioxide. "
TA = "ஒளிச்சேர்க்கை என்பது பச்சை தாவரங்கள் சூரிய ஒளி நீர் மற்றும் கார்பன் டை ஆக்சைடு கொண்டு உணவு தயாரிக்கும் செயல் "


def long_text(unit, n):
    return (unit * (n // len(unit) + 1))[:n].strip()


def blank():
    return [[] for _ in range(N_Q)]


def test_english_4500_characters_saves(client):
    c, _ = client
    sid, h = setup(c)
    u = say(c, sid, h, long_text(EN, 4500))
    assert len(u["sentences"]) == 40
    ans = blank()
    ans[2] = u["sentences"]
    ev = [{"type": "start", "q": 0}, {"type": "dictate", "q": 2, "u": u["uid"], "text": " ".join(u["sentences"])}]
    assert len(json.dumps(ev[1], ensure_ascii=False)) > 4000
    r = save(c, sid, h, ans, ev)
    assert r.status_code == 200, r.text
    assert r.json()["integrity"]["ok"]


def test_tamil_unpunctuated_3500_characters_saves(client):
    c, _ = client
    sid, h = setup(c)
    u = say(c, sid, h, long_text(TA, 3500))
    assert any(len(s) > 3000 for s in u["sentences"])
    ans = blank()
    ans[2] = u["sentences"]
    r = save(c, sid, h, ans, [{"type": "start", "q": 0}, {"type": "dictate", "q": 2, "u": u["uid"]}])
    assert r.status_code == 200, r.text
    assert r.json()["integrity"]["ok"]


def test_replace_of_a_long_sentence_by_another_long_one_saves(client):
    c, _ = client
    sid, h = setup(c)
    u1 = say(c, sid, h, long_text(TA, 3500))
    u2 = say(c, sid, h, long_text(TA[::-1], 3500))
    assert len(u1["sentences"]) == 1 and len(u2["sentences"]) == 1
    ans = blank()
    ans[2] = u2["sentences"]
    ev = [{"type": "start", "q": 0}, {"type": "dictate", "q": 2, "u": u1["uid"]},
          {"type": "replace", "q": 2, "n": 1, "u": u2["uid"], "text": u2["sentences"][0], "before": u1["sentences"][0]}]
    r = save(c, sid, h, ans, ev)
    assert r.status_code == 200, r.text
    assert r.json()["integrity"]["ok"]


def test_the_five_thousand_character_cap_is_unchanged(client):
    c, _ = client
    sid, h = setup(c)
    over = "a" * 5001
    assert c.post("/api/clean", json={"text": over, "session_id": sid}, headers=h).status_code == 422
    assert c.post("/api/intent", json={"text": over}, headers=h).status_code == 422
    assert c.post("/api/clean", json={"text": "a" * 5000, "session_id": sid}, headers=h).status_code == 200
