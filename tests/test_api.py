"""API tests: session tokens, server-side integrity, exam clock, recordings, abuse cases."""
import base64
import re
import struct
import time

import json as _json_n
from pathlib import Path as _Path_n
N_Q = len(_json_n.loads((_Path_n(__file__).parent.parent / "data/papers/class10_science.json").read_text(encoding="utf-8"))["questions"])

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("PAPER_BUILDER", "1")  # in development: off in the product, tested here
    monkeypatch.delenv("WISPR_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    for k in ("GROQ_API_KEY", "WISPR_API_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.setenv(k, "")  # set-but-empty: the app's .env loader must not fill them in tests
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
    return [[] for _ in range(N_Q)]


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
    assert "Answers verified" in c.get(f"/sheet/{sid}", params={"k": h["X-Session-Token"]}).text
    assert save(c, sid, h, ans, []).status_code == 409  # submitted once only


def test_forged_words_fail_the_audit(client):
    c, _ = client
    sid, h = setup(c)
    ans = blank()
    ans[0] = ["teacher wrote this."]
    r = save(c, sid, h, ans, [{"type": "dictate", "q": 0, "u": "forged", "sentences": ["teacher wrote this."]}])
    assert not r.json()["integrity"]["ok"]
    assert "Please check this paper" in c.get(f"/sheet/{sid}", params={"k": h["X-Session-Token"]}).text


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


def test_get_session_needs_key_and_never_leaks_it(client):
    c, _ = client
    sid, h = setup(c)
    assert c.get(f"/api/session/{sid}").status_code == 403
    body = c.get(f"/api/session/{sid}", headers=h).text
    assert "token" not in body


@pytest.mark.parametrize("bad", ["../etc", "x" * 16 + "/", "ABCDEF0123456789", ""])
def test_bad_session_ids(client, bad):
    c, _ = client
    assert c.get(f"/api/session/{bad}").status_code in (400, 403, 404, 405)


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
    assert c.get(f"/api/session/{sid}/audio/e1-a.wav", params={"k": h["X-Session-Token"]}).status_code == 200


def test_sheet_links_recording_to_sentence(client):
    c, _ = client
    sid, h = setup(c)
    c.post("/api/audio", headers=h, json={"session_id": sid, "event_id": "e1-a", "audio": wav()})
    u = say(c, sid, h, "இதயம் நான்கு அறைகள் கொண்டது", audio="e1-a.wav")
    ans = blank()
    ans[2] = u["sentences"]
    save(c, sid, h, ans, [{"type": "dictate", "q": 2, "u": u["uid"]}])
    page = c.get(f"/sheet/{sid}", params={"k": h["X-Session-Token"]}).text
    assert "/audio/e1-a.wav" in page and "1 of 1 sentences have a voice recording" in page


def test_malformed_events_never_500(client):
    c, _ = client
    sid, h = setup(c)
    for ev in ([{"type": "insert", "q": 0, "after": "z", "u": "x"}], [{"type": "dictate", "q": 0, "sentences": [{}]}]):
        r = save(c, sid, h, blank(), ev)
        assert r.status_code == 200 and not r.json()["integrity"]["ok"]
        assert c.get(f"/sheet/{sid}", params={"k": h["X-Session-Token"]}).status_code == 200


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


def test_recording_must_exist_and_be_unused(client):
    c, _ = client
    sid, h = setup(c)
    assert say(c, sid, h, "இல்லாத பதிவு உள்ள வாக்கியம்", audio="e9-x.wav") is not None
    utts = c.get(f"/api/session/{sid}/file/utterances.jsonl", params={"k": h["X-Session-Token"]}).text
    assert '"audio": null' in utts  # a recording that does not exist is not linked
    c.post("/api/audio", headers=h, json={"session_id": sid, "event_id": "e1-a", "audio": wav()})
    say(c, sid, h, "முதல் வாக்கியம் இதுதான்", audio="e1-a.wav")
    say(c, sid, h, "இரண்டாம் வாக்கியம் இதுதான்", audio="e1-a.wav")
    utts = c.get(f"/api/session/{sid}/file/utterances.jsonl", params={"k": h["X-Session-Token"]}).text
    assert utts.count('"audio": "e1-a.wav"') == 1  # one recording backs one utterance only


def test_unrecorded_sentences_are_marked(client):
    c, _ = client
    sid, h = setup(c)
    u = say(c, sid, h, "பதிவு இல்லாத வாக்கியம்")
    ans = blank()
    ans[0] = u["sentences"]
    save(c, sid, h, ans, [{"type": "dictate", "q": 0, "u": u["uid"]}])
    page = c.get(f"/sheet/{sid}", params={"k": h["X-Session-Token"]}).text
    assert "No voice recordings were kept" in page and "0 of 1 sentences" in page


def test_exam_clock_starts_without_a_start_event(client):
    c, m = client
    sid, h = setup(c, mode="exam")
    say(c, sid, h, "தொடங்காமலே எழுதுகிறேன்")
    cfg = m.read_json(m.session_dir(sid) / "setup.json")
    assert cfg.get("started_server")
    assert c.get(f"/api/session/{sid}", headers=h).json()["seconds_left"] is not None


def test_teacher_side_needs_no_pin(client):
    c, m = client
    sid, h = setup(c)
    u = say(c, sid, h, "ஒரு வாக்கியம் இங்கே")
    save(c, sid, h, [u["sentences"]] + [[]] * (N_Q - 1), [{"type": "dictate", "q": 0, "u": u["uid"]}])
    assert c.get(f"/sheet/{sid}").status_code == 200
    assert c.get("/api/sessions").status_code == 200
    assert c.post("/api/setup", json={"paper_id": "class10_science", "mode": "exam"}).status_code == 200
    assert c.post("/api/teacher/pin", json={"pin": "246810"}).status_code in (404, 405)
    assert "teacher_pin" not in c.get("/api/config").json()


def test_chunked_body_over_limit_rejected(client):
    c, m = client

    def gen():
        for _ in range(20):
            yield b"x" * 1_000_000

    r = c.post("/api/clean", content=gen(), headers={"Content-Type": "application/json"})
    assert r.status_code == 413


def test_welcome_audio_does_not_start_the_clock(client):
    c, m = client
    sid, h = setup(c, mode="exam")
    c.post("/api/audio", headers=h, json={"session_id": sid, "event_id": "e0-w", "audio": wav()})
    assert not m.read_json(m.session_dir(sid) / "setup.json").get("started_server")


def test_closed_tab_exam_is_finalised_when_time_is_over(client):
    c, m = client
    sid, h = setup(c, mode="exam")
    u = say(c, sid, h, "நேரம் முடியும் முன் சொன்னது")
    ans = blank()
    ans[0] = u["sentences"]
    save(c, sid, h, ans, [{"type": "start", "q": 0}, {"type": "dictate", "q": 0, "u": u["uid"]}])
    cfg = m.read_json(m.session_dir(sid) / "setup.json")
    cfg["started_server"] = time.time() - (cfg["minutes"] * 60 + m.GRACE_S + 5)
    m.write_json(m.session_dir(sid) / "setup.json", cfg)
    row = [r for r in c.get("/api/sessions").json() if r["id"] == sid][0]
    assert row["finished"] and row["integrity"]



def test_session_setup_is_rate_limited_per_address(client, monkeypatch):
    c, m = client
    m.SETUPS["testclient"] = [time.time()] * 120
    assert c.post("/api/setup", json={"paper_id": "class10_science"}).status_code == 429


def test_client_log_is_written(client):
    c, m = client
    r = c.post("/api/log", json={"session_id": "none", "page": "/", "events": [{"t": 1, "e": "boot", "d": {"x": 1}}]})
    assert r.status_code == 200 and r.json()["logged"] == 1
    files = list((m.SESSIONS / "_logs").glob("*.jsonl"))
    assert files and '"e": "boot"' in files[0].read_text(encoding="utf-8")
    assert c.post("/api/log", json={"events": [{}] * 201}).status_code == 422


def test_tts_endpoint(client, monkeypatch):
    c, m = client
    monkeypatch.setattr(m.tts, "engine", lambda: None)
    # round 55c: with the pre-made audio here, only this line goes to the browser's voice (404); without it, 204 as before
    assert c.post("/api/tts", json={"text": "வணக்கம்"}).status_code == 404
    monkeypatch.setenv("TTS_PREBAKED", "0")
    assert c.post("/api/tts", json={"text": "வணக்கம்"}).status_code == 204  # browser fallback
    monkeypatch.delenv("TTS_PREBAKED")
    monkeypatch.setattr(m.tts, "engine", lambda: "fake")
    langs = []
    monkeypatch.setattr(m.tts, "synth", lambda text, rate, d, lang="ta": langs.append(lang) or b"RIFF....WAVEfake")
    r = c.post("/api/tts", json={"text": "வணக்கம்", "rate": 1.2})
    assert r.status_code == 200 and r.headers["content-type"] == "audio/wav" and r.content.startswith(b"RIFF")
    assert c.post("/api/tts", json={"text": "Hello", "lang": "en"}).status_code == 200
    assert langs == ["ta", "en"]
    assert c.post("/api/tts", json={"text": "Hello", "lang": "fr"}).status_code == 422
    assert c.post("/api/tts", json={"text": "அ" * 3000}).status_code == 422



def test_groq_understands_short_phrases(client, monkeypatch):
    c, m = client
    monkeypatch.setattr(m.engines, "groq_enabled", lambda: True)
    answers = {
        "இன்னொரு கேள்விக்கு போகலாமா": {"kind": "command", "intent": "next", "n": None, "confidence": 0.95},
        "வால்வு நிலை": {"kind": "answer"},
        "தேர்வை முடிச்சிடலாம்": {"kind": "command", "intent": "finish", "n": None, "confidence": 0.95},
        "நான் இதை சொல்லலாமா": {"kind": "command", "intent": "next", "n": None, "confidence": 0.5},
    }
    calls = []

    def fake(text, situation, question="", pending="", **kw):
        calls.append(text)
        return answers.get(text)
    monkeypatch.setattr(m.engines, "groq_understand", fake)
    ask = lambda t: c.post("/api/intent", json={"text": t, "state": "answer"}).json()
    assert ask("இன்னொரு கேள்விக்கு போகலாமா")["intent"] == {"intent": "next", "n": None}  # run directly
    r = ask("வால்வு நிலை")
    assert r["intent"] is None and r["near_command"] is None  # answer text, no interruption
    r = ask("தேர்வை முடிச்சிடலாம்")  # a known phrase now (round 36): "finish" still asks yes / no before submitting
    assert r["intent"] == {"intent": "finish", "n": None}
    r = ask("நான் இதை சொல்லலாமா")
    assert r["intent"] is None  # low confidence: not run
    long = "இதயம் நான்கு அறைகளைக் கொண்டது அவை இரண்டு ஆரிக்கிள்கள் இரண்டு வென்ட்ரிக்கிள்கள் ஆகும்"
    ask(long)
    assert long not in calls  # long answer text is never sent to the model


def test_groq_chatter_is_not_written_without_asking(client, monkeypatch):
    c, m = client
    monkeypatch.setattr(m.engines, "groq_enabled", lambda: True)
    answers = {"வணக்கம்.": {"kind": "chatter"}, "ஆமாம், சரி.": {"kind": "chatter"},
               "வணக்கம். தொடங்கு.": {"kind": "command", "intent": "start", "n": None, "confidence": 0.9}}
    monkeypatch.setattr(m.engines, "groq_understand", lambda t, *a, **k: answers.get(t))
    for t in answers:
        r = c.post("/api/intent", json={"text": t, "state": "answer"}).json()
        assert r["intent"] is None and r["near_command"] == "chatter", t  # asked "write this?"


def test_write_confirm_replies():
    from app.scribe_core import confirm_reply
    assert confirm_reply("எழுதுங்க", "write")["reply"] == "yes"
    assert confirm_reply("ஆமாம்", "write")["reply"] == "yes"
    assert confirm_reply("எழுத வேண்டாம்", "write")["reply"] == "no"
    assert confirm_reply("வேண்டாம்", "write")["reply"] == "no"


def test_pages_load_versioned_scripts(client):
    import json as _json, re as _re
    c, _ = client
    page = c.get("/").text
    assert _re.search(r'src="/static/app\.js\?v=[0-9a-f]{10}"', page)
    imap = _json.loads(_re.search(r'<script type="importmap">(.*?)</script>', page).group(1))["imports"]
    assert _re.fullmatch(r"/static/prompts_ta\.js\?v=[0-9a-f]{10}", imap["/static/prompts_ta.js"])
    assert page.index("importmap") < page.index("app.js?v=")  # the map must come before the module
    assert c.get(imap["/static/prompts_ta.js"]).status_code == 200


def test_pages_and_scripts_are_revalidated(client):
    c, _ = client
    for path in ("/", "/teacher", "/static/app.js", "/static/prompts_ta.js"):
        assert c.get(path).headers.get("cache-control") == "no-cache", path


def test_groq_failure_falls_back_to_rules(client, monkeypatch):
    c, m = client
    monkeypatch.setattr(m.engines, "groq_enabled", lambda: True)
    monkeypatch.setattr(m.engines, "groq_understand", lambda *a, **k: None)
    r = c.post("/api/intent", json={"text": "நேரம் பார்க்கணும்", "state": "answer"}).json()
    assert r["near_command"] == "time" and r["source"] == "rules"


def test_english_exam_setup(client):
    c, _ = client
    papers = {p["id"]: p for p in c.get("/api/papers").json()}
    assert papers["class10_science"]["langs"] == ["ta", "en"]
    r = c.post("/api/setup", json={"paper_id": "class10_science", "lang": "en"}).json()
    assert r["lang"] == "en"
    ses = c.get(f"/api/session/{r['id']}", headers={"X-Session-Token": r["token"]}).json()
    assert ses["lang"] == "en"
    assert c.post("/api/setup", json={"paper_id": "class10_science", "lang": "fr"}).status_code == 422


def test_english_paper_builder(client):
    c, _ = client
    r = c.post("/api/papers", json={"title": "Class 10 English test", "lang": "en", "minutes": 10,
                                    "text": "What is photosynthesis? | 2\nState Ohm's law. | 2"}).json()
    p = c.get(f"/api/papers/{r['id']}").json()
    assert p["questions"][0]["text_en"] == "What is photosynthesis?" and p["title_en"] == "Class 10 English test"
    listed = next(x for x in c.get("/api/papers").json() if x["id"] == r["id"])
    assert listed["langs"] == ["en"]
    bad = c.post("/api/setup", json={"paper_id": r["id"], "lang": "ta"})
    assert bad.status_code == 400  # no Tamil text: cannot be taken in Tamil


def test_mac_voice_listing(monkeypatch):
    from app import tts
    listing = ("Aman                en_IN    # Hello! My name is Aman.\n"
               "Vani (Tamil (India)) ta_IN    # Hello! My name is Vani.\n"
               "Eddy (English (UK)) en_GB    # Hello! My name is Eddy.\n")
    monkeypatch.setattr(tts, "_mac_voices", lambda: listing)
    assert tts.mac_voice("ta") == "Vani" and tts.mac_voice("en") == "Aman"


def test_paper_builder_can_be_switched_off(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("PAPER_BUILDER", "0")
    for k in ("GROQ_API_KEY", "WISPR_API_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.setenv(k, "")
    import importlib
    import app.main as m
    importlib.reload(m)
    c = TestClient(m.app)
    assert c.post("/api/papers", json={"title": "T", "text": "q"}).status_code in (401, 403)
    assert [p["id"] for p in c.get("/api/papers").json()] == ["class10_science", "class10_science_easy_en", "class10_science_easy_ta"]  # the built-in samples only
    assert c.get("/api/config").json()["paper_builder"] is False


def test_choice_answers(client):
    c, _ = client
    opts = ["acid", "base", "salt", "water"]
    ask = lambda t, **k: c.post("/api/intent", json={"text": t, "state": "answer", "qtype": "choose",
                                                     "options": opts, "lang": "en", **k}).json()
    assert ask("B")["choice"] == 1 and ask("B")["intent"] is None
    assert ask("option C")["choice"] == 2
    assert ask("acid")["choice"] == 0
    assert ask("next question")["intent"]["intent"] == "next"  # commands still work
    assert ask("I am not sure")["choice"] is None
    ta = c.post("/api/intent", json={"text": "ஆ", "state": "answer", "qtype": "choose",
                                     "options": ["அமிலம்", "காரம்", "உப்பு", "நீர்"]}).json()
    assert ta["choice"] == 1


def test_groq_edit_goes_straight_to_the_edit(client, monkeypatch):
    c, m = client
    monkeypatch.setattr(m.engines, "groq_enabled", lambda: True)
    out = {"I want to change the second sentence please": {"kind": "edit", "op": "replace", "target": 2},
           "can you remove what I said at the end": {"kind": "edit", "op": "delete", "target": "end"},
           "take back what I just did": {"kind": "edit", "op": "undo", "target": None},
           "fix something": {"kind": "edit", "op": "replace", "target": "everything"}}
    monkeypatch.setattr(m.engines, "groq_understand", lambda t, *a, **k: out.get(t))
    ask = lambda t: c.post("/api/intent", json={"text": t, "state": "answer", "lang": "en"}).json()
    assert ask("I want to change the second sentence please")["edit"] == {"op": "replace", "target": 2}
    assert ask("can you remove what I said at the end")["edit"] == {"op": "delete", "target": "last"}
    assert ask("take back what I just did")["intent"]["intent"] == "undo"
    r = ask("fix something")
    assert r["edit"] is None and r["near_command"] == "edit"  # unclear target: ask first


def test_groq_edit_on_a_blank_is_the_answer(client, monkeypatch):
    c, m = client
    monkeypatch.setattr(m.engines, "groq_enabled", lambda: True)
    monkeypatch.setattr(m.engines, "groq_understand", lambda *a, **k: {"kind": "edit", "op": "replace", "target": "last"})
    r = c.post("/api/intent", json={"text": "no wait, I mean chloroplasts", "state": "answer", "qtype": "blank"}).json()
    assert r["edit"] is None and r["near_command"] is None and r["intent"] is None  # written as the blank's answer


def test_intent_returns_the_answer_before_a_command(client):
    c, _ = client
    r = c.post("/api/intent", json={"text": "Ohm. Next question.", "state": "answer", "qtype": "blank"}).json()
    assert r["intent"]["intent"] == "next" and r["lead"] == "Ohm."


def test_prebaked_natural_voice_for_fixed_lines(client, monkeypatch):
    c, m = client
    monkeypatch.setattr(m.tts, "engine", lambda: None)  # even with no live engine (no espeak, no say)
    # pre-made in the Sarvam voice (13 Dec), so the whole exam speaks in one voice
    r = c.post("/api/tts", json={"text": "Question 1.", "lang": "en"})
    assert r.status_code == 200 and r.headers["content-type"] == "audio/mpeg" and len(r.content) > 1000
    r = c.post("/api/tts", json={"text": "கேள்வி 1.", "lang": "ta"})
    assert r.status_code == 200 and r.headers["content-type"] == "audio/mpeg" and len(r.content) > 1000
    # other speeds and other lines: that line only goes to the browser's voice (404; round 55c)
    assert c.post("/api/tts", json={"text": "Question 1.", "lang": "en", "rate": 1.2}).status_code == 404
    assert c.post("/api/tts", json={"text": "a sentence nobody pre-made", "lang": "en"}).status_code == 404


def test_expected_blank_word_is_never_small_talk(client, monkeypatch):
    c, m = client
    monkeypatch.setattr(m.engines, "groq_enabled", lambda: True)
    monkeypatch.setattr(m.engines, "groq_understand", lambda *a, **k: {"kind": "chatter"})  # "ஓம்" = yes in Sri Lankan Tamil
    r = c.post("/api/intent", json={"text": "ஓம்தான்.", "state": "answer", "qtype": "blank", "terms": ["ohm", "ஓம்"]}).json()
    assert r["near_command"] is None and r["intent"] is None


@pytest.mark.parametrize("text,lead,intent", [
    ("ஓம் அடுத்தது", "ஓம்", "next"), ("ohm next", "ohm", "next"), ("ohm, next", "ohm", "next"),
    ("hundred next", "hundred", "next"), ("நூறு அடுத்தது", "நூறு", "next"), ("hundred finish exam", "hundred", "finish"),
])
def test_blank_answer_then_one_word_command(client, text, lead, intent):
    c, _ = client
    terms = ["ohm", "ஓம்", "100", "hundred", "நூறு"]
    r = c.post("/api/intent", json={"text": text, "state": "answer", "qtype": "blank", "terms": terms}).json()
    assert r["intent"]["intent"] == intent and r["lead"] == lead


def test_command_first_then_term_is_asked_not_written(client):
    c, _ = client
    r = c.post("/api/intent", json={"text": "repeat question chloroplast", "state": "answer", "qtype": "blank",
                                    "terms": ["chloroplast"]}).json()
    assert r["near_command"] is not None or r["intent"] is not None  # never silently written as the answer


@pytest.mark.parametrize("text,lead", [("நிலைமம். அடுத்த கேள்வி.", "நிலைமம்."), ("ஆ. அடுத்த கேள்வி.", "ஆ.")])
def test_choice_then_command(client, text, lead):
    c, _ = client
    r = c.post("/api/intent", json={"text": text, "state": "answer", "qtype": "choose",
                                    "options": ["நிலைமம்", "ஈர்ப்பு", "உராய்வு", "அழுத்தம்"]}).json()
    assert r["intent"]["intent"] == "next" and r["lead"] == lead


def test_demo_script_lines_without_a_key(client):
    c, _ = client
    ask = lambda t, **k: c.post("/api/intent", json={"text": t, "state": "answer", **k}).json()
    assert ask("Can we move on to the next one?", lang="en")["intent"]["intent"] == "next"
    assert ask("What was the question?", lang="en")["intent"]["intent"] == "repeat"
    assert ask("முடிச்சாச்சு")["intent"]["intent"] == "finish"
    assert ask("கேள்வி ஐந்து")["intent"] == {"intent": "goto", "n": 5}


@pytest.mark.parametrize("text", ["Shall we move on?", "shall we move on", "Let us move on.", "Shall we go to the next question?",
                                  "Shall I go to the next one?", "நாம அடுத்த கேள்விக்கு போகலாமா?", "Could we move on?",
                                  "Can we skip this?"])
def test_move_on_phrases_never_write_words(client, text):
    c, _ = client
    r = c.post("/api/intent", json={"text": text, "state": "answer", "qtype": "blank", "terms": ["ohm"]}).json()
    assert r["intent"]["intent"] == "next" and not r.get("lead")


def test_unpunctuated_tamil_choice_then_command(client):
    c, _ = client
    r = c.post("/api/intent", json={"text": "நிலைமம் அடுத்த கேள்வி", "state": "answer", "qtype": "choose",
                                    "options": ["நிலைமம்", "ஈர்ப்பு", "உராய்வு", "அழுத்தம்"]}).json()
    assert r["intent"]["intent"] == "next" and r["lead"] == "நிலைமம்"


@pytest.mark.parametrize("ans,question,want", [
    ("100 degrees Celsius.", "At sea level, water boils at ________ degrees Celsius.", "100"),
    ("one hundred degrees", "At sea level, water boils at ________ degrees Celsius.", "one hundred"),
    ("degrees", "At sea level, water boils at ________ degrees Celsius.", "degrees"),
    ("நூறு டிகிரி செல்சியஸ்", "கடல் மட்டத்தில் நீரின் கொதிநிலை ________ டிகிரி செல்சியஸ்.", "நூறு"),
    ("chloroplast.", "Photosynthesis in plants takes place in the ________.", "chloroplast"),
])
def test_blank_fill_does_not_repeat_the_printed_words(client, ans, question, want):
    _, m = client
    assert m.blank_fill_text(ans, question) == want


@pytest.mark.parametrize("text,lead", [("ஐந்து இல்லை நான்கு அடுத்த கேள்வி", "ஐந்து இல்லை நான்கு"),
                                       ("three no four next question", "three no four"), ("நான்கு அடுத்த கேள்வி", "நான்கு")])
def test_numeric_option_correction_then_next(client, text, lead):
    c, m = client
    r = c.post("/api/intent", json={"text": text, "state": "answer", "qtype": "choose", "options": ["2", "3", "4", "5"]}).json()
    assert r["intent"] == {"intent": "next", "n": None} and r["lead"] == lead
    assert m.resolve_choice(lead, ["2", "3", "4", "5"]) == 2  # the option "4"


@pytest.mark.parametrize("text", ["The cycle starts again. Repeat.", "நீர் ஆவியாகிறது. மீண்டும்."])
def test_one_word_answer_ending_is_not_a_command(client, text):
    c, _ = client
    r = c.post("/api/intent", json={"text": text, "state": "answer", "qtype": "short"}).json()
    assert r["intent"] is None and not r.get("lead")


def test_groq_chatter_never_holds_back_an_answer_sentence(client, monkeypatch):
    c, m = client
    monkeypatch.setattr(m.engines, "groq_enabled", lambda: True)
    monkeypatch.setattr(m.engines, "groq_understand", lambda *a, **k: {"kind": "chatter"})
    r = c.post("/api/intent", json={"text": "Read the meter to find the current.", "state": "answer"}).json()
    assert r["near_command"] is None and r["intent"] is None


def test_backup_zip_has_every_paper_and_no_session_keys(client, monkeypatch):
    import io
    import zipfile
    c, m = client
    sid, h = setup(c)
    u = say(c, sid, h, "Oxygen")
    save(c, sid, h, [u["sentences"]] + [[]] * (N_Q - 1), [{"type": "dictate", "q": 0, "u": u["uid"]}])
    setup(c)  # an unused practice tab is not a paper
    r = c.get("/api/export.zip")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    z = zipfile.ZipFile(io.BytesIO(r.content))
    names = z.namelist()
    assert {n.split("/")[0] for n in names} == {n.split("/")[0] for n in names if sid in n}
    assert any(n.endswith("session.json") for n in names) and any(n.endswith("utterances.jsonl") for n in names)
    blob = b"".join(z.read(n) for n in names)
    assert b"token_hash" not in blob and h["X-Session-Token"].encode() not in blob




def test_find_a_student_among_all_papers_and_delete_one(client):
    c, m = client
    ids = []
    for name in ("Ravi K", "Meena", "ravi s"):
        r = c.post("/api/setup", json={"paper_id": "class10_science", "mode": "exam", "student": name})
        s = r.json()
        u = say(c, s["id"], {"X-Session-Token": s["token"]}, "Oxygen")
        save(c, s["id"], {"X-Session-Token": s["token"]}, [u["sentences"]] + [[]] * (N_Q - 1),
             [{"type": "dictate", "q": 0, "u": u["uid"]}])
        ids.append(s["id"])
    r = c.get("/api/sessions", params={"q": "ravi", "limit": 1})
    assert r.headers["X-Total-Count"] == "2" and len(r.json()) == 1
    assert c.delete(f"/api/session/{ids[1]}").status_code == 200
    assert c.get(f"/api/session/{ids[1]}").status_code in (401, 404)
    assert c.get("/api/sessions").headers["X-Total-Count"] == "2"
    assert c.delete("/api/session/../../etc").status_code == 404
    assert c.delete(f"/api/session/{ids[1]}").status_code == 404


@pytest.mark.parametrize("text", ["stop", "Stop.", "நிறுத்து", "ஸ்டாப்"])
def test_stop_only_hushes_never_finishes(client, text):
    c, _ = client
    r = c.post("/api/intent", json={"text": text, "state": "answer", "qtype": "long"}).json()
    assert r["intent"]["intent"] == "stop"


@pytest.mark.parametrize("text,is_cmd", [("flag", False), ("Flag.", False), ("flag this question", True),
                                         ("இந்த கேள்வியை குறியிடு", True)])
def test_flag_on_a_blank_is_an_answer_unless_it_names_the_question(client, text, is_cmd):
    c, _ = client
    r = c.post("/api/intent", json={"text": text, "state": "answer", "qtype": "blank"}).json()
    got = (r["intent"] or {}).get("intent") == "flag"
    assert got == is_cmd


def _plain_client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    for k in ("GROQ_API_KEY", "WISPR_API_KEY", "ANTHROPIC_API_KEY", "PAPER_BUILDER"):
        monkeypatch.setenv(k, "")
    import importlib
    import app.main as m
    m = importlib.reload(m)
    from fastapi.testclient import TestClient
    return TestClient(m.app), m




def test_build_preview_save_edit_delete(client):
    c, m = client
    from tests.test_core import DICTATED_EN
    body = {"title": "Unit test 1", "lang": "en", "minutes": 20, "text": DICTATED_EN}
    r = c.post("/api/papers/preview", json=body).json()
    assert r["questions"] == 4 and r["marks"] == 9 and "(correct)" in r["lines"][1]
    assert not any(p["id"] == "unit-test-1" for p in c.get("/api/papers").json())  # preview saves nothing
    pid = c.post("/api/papers", json=body).json()["id"]
    assert "source" not in c.get(f"/api/papers/{pid}").json()  # students never get the dictated text
    assert c.get(f"/api/papers/{pid}/source").json()["text"] == DICTATED_EN
    # an exam taken on it keeps its own copy when the teacher edits or deletes the paper
    ses = c.post("/api/setup", json={"paper_id": pid, "lang": "en", "mode": "practice"}).json()
    h = {"X-Session-Token": ses["token"]}
    edited = DICTATED_EN.replace("Answer: A", "Answer: B")
    r = c.post("/api/papers", json={**body, "text": edited, "replace": pid}).json()
    assert r["id"] == pid and "B) base (correct)" in r["lines"][1]
    assert m.load_paper(pid)["questions"][1]["correct"] == 1
    assert c.delete(f"/api/papers/{pid}").status_code == 200
    assert c.get(f"/api/session/{ses['id']}", headers=h).status_code == 200
    assert m.exam_paper(ses["id"])["questions"][1]["correct"] == 0  # marked on the paper as it was
    # the bundled paper can never be replaced or deleted
    assert c.delete("/api/papers/class10_science").status_code == 404
    assert c.post("/api/papers", json={**body, "replace": "class10_science"}).status_code == 404
    assert c.post("/api/papers/preview", json={**body, "text": "Choose: X? Options: a, b"}).status_code == 400


def test_student_never_gets_the_answer_key(client):
    c, m = client
    p = c.get("/api/papers/class10_science").json()
    for q in p["questions"]:
        assert "correct" not in q and "accept" not in q and "model_answer" not in q
        if q["type"] == "blank":
            assert "key_terms" not in q
    ses = c.post("/api/setup", json={"paper_id": "class10_science", "lang": "en", "mode": "practice"}).json()
    got = c.get(f"/api/session/{ses['id']}", headers={"X-Session-Token": ses["token"]}).json()
    assert "correct" not in got["paper"]["questions"][1] and "accept" not in got["paper"]["questions"][0]
    # the server still knows the blank's words: "ohm next" style splitting keeps working
    r = c.post("/api/intent", json={"text": "oxygen next", "state": "answer", "qtype": "blank",
                                    "session_id": ses["id"], "qi": 0}).json()
    assert r["intent"]["intent"] == "next" and r["lead"] == "oxygen"


def test_no_answer_oracle_for_blanks(client):
    c, m = client
    ses = c.post("/api/setup", json={"paper_id": "class10_science", "lang": "en", "mode": "practice"}).json()
    replies = []
    for guess in ("oxygen", "nitrogen", "helium"):
        r = c.post("/api/intent", json={"text": f"{guess} next", "state": "answer", "qtype": "blank",
                                        "session_id": ses["id"], "qi": 0}).json()
        replies.append((r["intent"], r.get("near_command"), (r.get("lead") or "").replace(guess, "X")))
    assert replies[0] == replies[1] == replies[2]


def test_marks_hidden_from_the_student_until_submitted(tmp_path, monkeypatch):
    c, m = _plain_client(tmp_path, monkeypatch)
    ses = c.post("/api/setup", json={"paper_id": "class10_science", "lang": "en", "mode": "practice"}).json()
    k = ses["token"]
    body = {"id": ses["id"], "paper_id": "class10_science", "answers": [["oxygen"], [], [], []], "events": [], "q": 0}
    c.post("/api/session", json=body, headers={"X-Session-Token": k})
    sheet = c.get(f"/sheet/{ses['id']}", params={"k": k}).text
    assert "✓" not in sheet and "Marked by the app" not in sheet
    assert c.get(f"/api/session/{ses['id']}/file/answer_sheet.txt", params={"k": k}).status_code in (403, 404)
    assert "✓" not in c.get(f"/sheet/{ses['id']}").text  # not even on the teacher's view while the exam is open


def test_practice_is_not_an_answer_oracle(tmp_path, monkeypatch):
    # round 31: anyone can start a practice session; a forged "finished" sheet must not show marks
    c, m = _plain_client(tmp_path, monkeypatch)
    ses = c.post("/api/setup", json={"paper_id": "class10_science", "lang": "en", "mode": "practice"}).json()
    k = ses["token"]
    body = {"id": ses["id"], "paper_id": "class10_science", "answers": [["Oxygen."], ["acid"], [], []],
            "events": [], "q": 0, "finished": True}
    c.post("/api/session", json=body, headers={"X-Session-Token": k})
    sheet = c.get(f"/sheet/{ses['id']}", params={"k": k}).text
    assert "✓" not in sheet and "Marked by the app" not in sheet
    assert c.get(f"/api/session/{ses['id']}/file/answer_sheet.txt", params={"k": k}).status_code == 403
    assert not m.marks_visible(ses["id"])


def test_blank_reply_never_depends_on_the_right_answer_with_ai(client, monkeypatch):
    c, m = client
    monkeypatch.setattr(m.engines, "groq_enabled", lambda: True)
    monkeypatch.setattr(m.engines, "groq_understand", lambda *a, **k: {"kind": "chatter"})
    ses = c.post("/api/setup", json={"paper_id": "class10_science", "lang": "en"}).json()
    out = []
    for guess in ("oxygen", "nitrogen"):
        r = c.post("/api/intent", json={"text": guess, "state": "answer", "qtype": "blank",
                                        "session_id": ses["id"], "qi": 0}).json()
        out.append(r)
    assert out[0] == out[1] and out[0]["near_command"] is None


FORM = [{"type": "choose", "text": "Which turns blue litmus red?", "marks": 1, "options": ["acid", "base", "salt", "water"],
         "correct": 0},
        {"type": "blank", "text": "Water boils at ____ degrees.", "accept": ["100", "hundred"]},
        {"type": "long", "text": "Explain photosynthesis.", "marks": 5, "key_terms": ["light"], "model_answer": "Plants…"}]


def test_typed_form_paper_saves_edits_and_hides_answers(client):
    c, m = client
    r = c.post("/api/papers", json={"title": "Typed", "lang": "en", "questions": FORM})
    assert r.status_code == 200, r.text
    pid = r.json()["id"]
    src = c.get(f"/api/papers/{pid}/source").json()
    assert src["questions"][0]["correct"] == 0 and src["questions"][1]["accept"] == ["100", "hundred"]
    assert src["questions"][2]["model_answer"] == "Plants…"
    pub = c.get(f"/api/papers/{pid}").json()
    assert all("correct" not in q for q in pub["questions"]) and "hundred" not in str(pub) and "Plants" not in str(pub)
    # edit in the form: save over it
    f2 = [dict(q) for q in src["questions"]]
    f2[0]["correct"] = 2
    assert c.post("/api/papers", json={"title": "Typed", "lang": "en", "questions": f2, "replace": pid}).json()["id"] == pid
    assert c.get(f"/api/papers/{pid}/source").json()["questions"][0]["correct"] == 2


@pytest.mark.parametrize("bad,msg", [
    ({"type": "choose", "text": "Q", "options": ["a", "b"], "correct": None}, "correct"),
    ({"type": "choose", "text": "Q", "options": ["a", "A"], "correct": 0}, "same"),
    ({"type": "choose", "text": "Q", "options": ["a"], "correct": 0}, "2 to 6"),
    ({"type": "choose", "text": "Q", "options": ["a", "b"], "correct": 5}, "correct"),
    ({"type": "choose", "text": "Q", "options": ["a", "b"], "correct": True}, "correct"),
    ({"type": "blank", "text": "Sky is ____", "accept": []}, "answer"),
    ({"type": "blank", "text": "____ and ____", "accept": ["x"]}, "one blank"),
    ({"type": "short", "text": "  "}, "empty"),
    ({"type": "short", "text": "Q", "marks": 0}, "1 to 100"),
    ({"type": "short", "text": "Q", "marks": "two"}, "whole number"),
    ({"type": "essay", "text": "Q"}, "kind"),
])
def test_typed_form_names_the_problem(client, bad, msg):
    c, m = client
    r = c.post("/api/papers/preview", json={"title": "T", "lang": "en", "questions": [FORM[0], bad]})
    assert r.status_code == 400 and "question 2" in r.json()["detail"] and msg in r.json()["detail"]


def test_dictation_and_paste_fill_the_form(client):
    c, m = client
    d = c.post("/api/papers/parse", json={"kind": "dictation", "lang": "en",
                                          "text": "Choose: Which? Options: acid, base. Answer: B"}).json()
    assert d["questions"][0]["options"] == ["acid", "base"] and d["questions"][0]["correct"] == 1
    pasted = ("I. Choose the correct answer. 2 x 1 = 2\n1. Which turns blue litmus red?\n(a) acid (b) base (c) salt\n"
              "2. Unit of current\na) volt\nb) ampere\nAns: b\nII. Fill in the blanks\n3. We breathe in ______.\n"
              "III. Answer in detail\n4. Explain photosynthesis. (5 marks)")
    p = c.post("/api/papers/parse", json={"kind": "paste", "lang": "en", "text": pasted}).json()
    assert [q["type"] for q in p["questions"]] == ["choose", "choose", "blank", "long"]
    assert p["questions"][0]["options"] == ["acid", "base", "salt"] and p["questions"][1]["correct"] == 1
    assert p["questions"][3]["marks"] == 5
    assert any("question 1" in n for n in p["notes"]) and any("question 3" in n for n in p["notes"])
    ta = "பகுதி அ - சரியான விடையைத் தேர்ந்தெடுத்து எழுதுக 1 x 1 = 1\n1. எது அமிலம்\nஅ) அமிலம் ஆ) காரம் இ) உப்பு\nவிடை: அ"
    t = c.post("/api/papers/parse", json={"kind": "paste", "lang": "ta", "text": ta}).json()
    assert t["questions"][0]["options"] == ["அமிலம்", "காரம்", "உப்பு"] and t["questions"][0]["correct"] == 0



def _finished(c, student="Kavin"):
    ses = c.post("/api/setup", json={"paper_id": "class10_science", "lang": "en", "student": student}).json()
    body = {"id": ses["id"], "paper_id": "class10_science", "answers": [["oxygen"], [], ["Current flows."], []],
            "events": [], "q": 0}
    h = {"X-Session-Token": ses["token"]}
    c.post("/api/session", json=body, headers=h)
    return ses, body, h


def test_teacher_marks_written_answers_and_gets_a_mark_list(client):
    c, m = client
    ses, body, h = _finished(c, "=cmd|Kavin")
    sid = ses["id"]
    assert c.post(f"/api/session/{sid}/grades", json={"marks": {"2": 1}}).status_code == 409  # still writing
    c.post("/api/session", json={**body, "finished": True}, headers=h)
    assert c.post(f"/api/session/{sid}/grades", json={"marks": {"2": 9}}).status_code == 400
    assert c.post(f"/api/session/{sid}/grades", json={"marks": {"2": 0.3}}).status_code == 400
    assert c.post(f"/api/session/{sid}/grades", json={"marks": {"9": 1}}).status_code == 400
    r = c.post(f"/api/session/{sid}/grades", json={"marks": {"2": 1.5}}).json()
    paper = c.get("/api/papers/class10_science").json()
    out_of = sum(q["marks"] for q in paper["questions"])
    assert r["out_of"] == out_of and r["to_mark"] == 0  # q4 was left empty: 0, nothing to mark
    assert r["total"] == 1 + 1.5  # the blank (provisional) + the teacher's mark
    sheet = c.get(f"/sheet/{sid}").text
    assert 'class="give-in"' in sheet and 'value="1.5"' in sheet
    row = next(x for x in c.get("/api/sessions").json() if x["id"] == sid)
    assert row["marks"] == f"2.5/{out_of}"
    csv_all = c.get("/api/marks.csv").text
    assert "'=cmd|Kavin" in csv_all and "2.5" in csv_all
    csv_one = c.get("/api/marks.csv", params={"paper_id": "class10_science"}).text
    assert "Q1" in csv_one.splitlines()[0] and csv_one.startswith("﻿")
    # clearing a mark gives it back to the teacher to mark
    r = c.post(f"/api/session/{sid}/grades", json={"marks": {"2": None}}).json()
    assert r["to_mark"] == 1


def test_no_marking_while_the_exam_is_open(tmp_path, monkeypatch):
    c, m = _plain_client(tmp_path, monkeypatch)
    ses = c.post("/api/setup", json={"paper_id": "class10_science", "lang": "en", "mode": "exam"}).json()
    assert c.post(f"/api/session/{ses['id']}/grades", json={"marks": {"0": 1}}).status_code == 409
    assert 'class="give-in"' not in c.get(f"/sheet/{ses['id']}", params={"k": ses["token"]}).text


def test_whole_class_with_one_time_join_codes(client):
    c, m = client
    assert c.post("/api/classes", json={"name": "Class 10 A", "students": ["Meena", " meena ", "Arun", ""]}).json()["id"] == "class-10-a"
    cl = c.get("/api/classes").json()
    assert cl[0]["students"] == ["Meena", "meena (2)", "Arun"]  # two students with one name both get a paper
    r = c.post("/api/class-start", json={"paper_id": "class10_science", "lang": "en", "mode": "exam",
                                         "students": cl[0]["students"]}).json()["sessions"]
    assert [x["student"] for x in r] == ["Meena", "meena (2)", "Arun"] and all(re.fullmatch(r"[A-Z2-9]{4}-[A-Z2-9]{4}", x["code"]) for x in r)
    j = c.post("/api/join", json={"code": r[0]["code"].lower().replace("-", " ")}).json()
    assert j["id"] == r[0]["id"] and j["student"] == "Meena"
    assert c.get(f"/api/session/{j['id']}", headers={"X-Session-Token": j["token"]}).status_code == 200
    again = c.post("/api/join", json={"code": r[0]["code"]})
    assert again.status_code == 404 and "used already" in again.json()["detail"]  # once only
    assert c.post("/api/join", json={"code": "nonsense"}).status_code == 404
    # a lost laptop: a new code; the old key stops working, the new one opens the same paper
    code = c.post(f"/api/session/{j['id']}/new-code").json()["code"]
    j2 = c.post("/api/join", json={"code": code}).json()
    assert j2["id"] == j["id"]
    assert c.get(f"/api/session/{j['id']}", headers={"X-Session-Token": j["token"]}).status_code in (401, 403)
    import zipfile, io
    z = zipfile.ZipFile(io.BytesIO(c.get("/api/export.zip").content))
    assert not any("_join" in n or "_classes" in n for n in z.namelist())
    assert c.delete("/api/classes/class-10-a").status_code == 200


def test_join_is_rate_limited(tmp_path, monkeypatch):
    c, m = _plain_client(tmp_path, monkeypatch)
    codes = [c.post("/api/join", json={"code": "ABCD-EFGH"}).status_code for _ in range(65)]
    assert codes[0] == 404 and codes[-1] == 429



def test_round32_class_and_join_edges(client):
    c, m = client
    assert c.post("/api/classes", json={"name": "Class 10 A", "students": ["a"]}).status_code == 200
    assert c.post("/api/classes", json={"name": "Class 10-A", "students": ["b"]}).status_code == 409
    r = c.post("/api/class-start", json={"paper_id": "class10_science", "lang": "en",
                                         "students": ["Kumar", "Kumar", "Kumar "]}).json()["sessions"]
    assert [x["student"] for x in r] == ["Kumar", "Kumar (2)", "Kumar (3)"]
    # an old code no longer works
    f = next(m.JOINS.glob("*.json"))
    d = m.read_json(f); d["created"] -= 3 * 86400; m.write_json(f, d)
    assert "a day old" in c.post("/api/join", json={"code": f.stem}).json()["detail"]
    # deleting a paper removes its unused code
    f2 = next(m.JOINS.glob("*.json"))
    sid = m.read_json(f2)["sid"]
    c.delete(f"/api/session/{sid}")
    assert not f2.exists()


@pytest.mark.parametrize("bad", [{"key_terms": 123}, {"type": ["short"]}, {"options": "a,b", "type": "choose"},
                                 {"options": [["a"], {"k": 1}], "type": "choose", "correct": 0},
                                 {"text": {"a": 1}}, {"marks": True}, {"marks": "５"}, {"model_answer": 5}])
def test_form_rejects_odd_types(client, bad):
    c, m = client
    q = {"type": "short", "text": "Q", **bad}
    r = c.post("/api/papers/preview", json={"title": "T", "lang": "en", "questions": [q]})
    assert r.status_code in (400, 422), r.text


def test_grades_take_numbers_only(client):
    c, m = client
    ses, body, h = _finished(c)
    c.post("/api/session", json={**body, "finished": True}, headers=h)
    for bad in ({"2": True}, {"2": "1"}, {"02": 1}):
        assert c.post(f"/api/session/{ses['id']}/grades", json={"marks": bad}).status_code in (400, 422)
    fresh = c.post("/api/setup", json={"paper_id": "class10_science", "lang": "en"}).json()
    assert c.post(f"/api/session/{fresh['id']}/grades", json={"marks": {"0": 1}}).status_code == 409


def test_round33_key_words_never_reach_the_student(client):
    from app.main import public_paper
    p = {"title": "t", "questions": [{"type": "short", "marks": 2, "text_en": "Why?", "key_terms": ["+1 osmosis"]},
                                     {"type": "choose", "marks": 1, "options": [{"en": "a"}, {"en": "b"}], "correct": 0,
                                      "key_terms": ["a"]}]}
    out = public_paper(p)
    assert all("key_terms" not in q and "correct" not in q for q in out["questions"])


def test_round34_long_question_text_is_accepted_by_intent(client):
    c, m = client
    r = c.post("/api/intent", json={"text": "next question", "question": "word " * 300, "qtype": "short",
                                    "lang": "en", "state": "answer"})
    assert r.status_code == 200 and r.json()["intent"]["intent"] == "next"


def test_round35_absent_students_are_listed_and_damaged_lines_skipped(client):
    c, m = client
    gone = c.post("/api/setup", json={"paper_id": "class10_science", "lang": "en", "mode": "exam", "student": "Zoya"}).json()
    csv_all = c.get("/api/marks.csv").text
    assert "Zoya" in csv_all and "not started" in csv_all
    ses, body, h = _finished(c, "Arun")
    with open(m.utterances_path(ses["id"]), "a", encoding="utf-8") as f:
        f.write('{"uid": "broken", "raw": "half a li')  # a crash in the middle of a write
    r = c.post("/api/clean", json={"text": "Oxygen.", "session_id": ses["id"], "lang": "en"}, headers=h)
    assert r.status_code == 200
    utts = m.load_utterances(ses["id"])
    assert any(u["raw"] == "Oxygen." for u in utts.values())
    assert c.post("/api/session", json={**body, "finished": True}, headers=h).status_code == 200


# ---------------------------------------------------------------- round 37 features
def _age(m, sid, secs):
    """Move the exam's start (and any pause) secs into the past."""
    cfg = m.read_json(m.session_dir(sid) / "setup.json")
    cfg["started_server"] -= secs
    if cfg.get("paused_at"):
        cfg["paused_at"] -= secs
    cfg["pauses"] = [[a - secs, b - secs] for a, b in cfg.get("pauses", [])]
    m.write_json(m.session_dir(sid) / "setup.json", cfg)


def test_pause_stops_the_clock_and_blocks_writes(client):
    c, m = client
    sid, h = setup(c, mode="exam")
    save(c, sid, h, blank(), [{"type": "start", "q": 0}])
    left0 = c.get(f"/api/session/{sid}/clock", headers=h).json()["seconds_left"]
    r = c.post(f"/api/session/{sid}/pause")
    assert r.status_code == 200 and r.json()["paused"]
    assert c.post("/api/clean", json={"text": "words while paused", "session_id": sid}, headers=h).status_code == 423
    assert save(c, sid, h, blank(), [{"type": "start", "q": 0}]).status_code == 423
    _age(m, sid, 600)  # ten minutes pass while paused: no time is used
    clock = c.get(f"/api/session/{sid}/clock", headers=h).json()
    assert clock["paused"] and abs(clock["seconds_left"] - left0) <= 2
    assert [r for r in c.get("/api/sessions").json() if r["id"] == sid][0]["paused"]
    r = c.post(f"/api/session/{sid}/resume")
    assert r.status_code == 200 and not r.json()["paused"] and abs(r.json()["seconds_left"] - left0) <= 2
    u = say(c, sid, h, "இடைநிறுத்தத்திற்குப் பின் சொன்னது")
    ans = blank()
    ans[0] = u["sentences"]
    r = save(c, sid, h, ans, [{"type": "start", "q": 0}, {"type": "dictate", "q": 0, "u": u["uid"]}], finished=True)
    assert r.status_code == 200 and r.json()["integrity"]["ok"]  # the audit still passes across a pause
    sheet = c.get(f"/sheet/{sid}").text
    assert "paused this exam once" in sheet and "no time was lost" in sheet


def test_a_paused_exam_is_never_auto_submitted(client):
    c, m = client
    sid, h = setup(c, mode="exam")
    save(c, sid, h, blank(), [{"type": "start", "q": 0}])
    c.post(f"/api/session/{sid}/pause")
    cfg = m.read_json(m.session_dir(sid) / "setup.json")
    _age(m, sid, cfg["minutes"] * 60 + m.GRACE_S + 60)  # longer than the whole exam, all of it paused
    row = [r for r in c.get("/api/sessions").json() if r["id"] == sid][0]
    assert not row["finished"]
    assert c.post(f"/api/session/{sid}/resume").json()["seconds_left"] > 0


def test_pause_is_only_for_a_running_timed_exam(client):
    c, _ = client
    sid, h = setup(c)  # practice
    assert c.post(f"/api/session/{sid}/pause").status_code == 409
    sid, h = setup(c, mode="exam")
    assert c.post(f"/api/session/{sid}/pause").status_code == 409  # not started yet
    save(c, sid, h, blank(), [{"type": "start", "q": 0}], finished=True)
    assert c.post(f"/api/session/{sid}/pause").status_code == 409  # already submitted
    assert c.post("/api/session/zzzz/pause").status_code in (400, 404)


def test_exam_screen_record_only_goes_up(client):
    c, _ = client
    sid, h = setup(c, mode="exam")
    save(c, sid, h, blank(), [{"type": "start", "q": 0}])
    assert c.post(f"/api/session/{sid}/focus", json={"left": 0, "seconds": 0}).status_code == 403
    assert c.post(f"/api/session/{sid}/focus", json={"left": 0, "seconds": 0}, headers=h).status_code == 200
    assert "reported no switch away" in c.get(f"/sheet/{sid}").text
    c.post(f"/api/session/{sid}/focus", json={"left": 3, "seconds": 41}, headers=h)
    r = c.post(f"/api/session/{sid}/focus", json={"left": 1, "seconds": 5}, headers=h)  # a reset tab cannot lower it
    assert r.json() == {"left": 3, "seconds": 41}
    assert "another window or tab 3 times (about 41 seconds in all)" in c.get(f"/sheet/{sid}").text
    assert [r for r in c.get("/api/sessions").json() if r["id"] == sid][0]["left_screen"] == 3
    assert c.get(f"/api/session/{sid}", headers=h).json()["away"]["left"] == 3


def test_no_screen_claim_without_a_report(client):
    c, _ = client
    sid, h = setup(c, mode="exam")
    save(c, sid, h, blank(), [{"type": "start", "q": 0}])
    assert "Exam screen" not in c.get(f"/sheet/{sid}").text  # never claim "stayed on screen" without data


def test_sample_paper_can_be_copied_but_not_changed(client):
    c, _ = client
    d = c.get("/api/papers/class10_science/source").json()
    assert d["sample"] and len(d["questions"]) == 4
    r = c.post("/api/papers", json={"title": "Copy of " + d["title"], "minutes": d["minutes"], "lang": d["lang"],
                                    "questions": d["questions"]})
    assert r.status_code == 200 and r.json()["id"] != "class10_science"
    assert c.delete("/api/papers/class10_science").status_code == 404
    assert c.post("/api/papers", json={"title": "x", "minutes": 5, "lang": "ta", "questions": d["questions"],
                                       "replace": "class10_science"}).status_code == 404


def test_printed_paper_hides_answers_unless_asked(client):
    c, _ = client
    plain = c.get("/paper/class10_science/print?lang=en")
    assert plain.status_code == 200 and "Ohm" in plain.text and "Section A" in plain.text
    assert "Answer:" not in plain.text and "oxygen" not in plain.text and "for teachers only" not in plain.text
    keyed = c.get("/paper/class10_science/print?lang=en&answers=1").text
    assert "Answer: oxygen / " in keyed and "a) acid" in keyed and "for teachers only" in keyed
    assert c.get("/paper/no_such/print").status_code == 404


def test_a_sample_in_both_languages_is_copied_in_the_one_asked_for(client):
    c, _ = client
    d = c.get("/api/papers/class10_science/source?lang=en").json()
    assert d["lang"] == "en" and d["title"].startswith("Class 10") and "Ohm" in d["questions"][2]["text"]


@pytest.mark.parametrize("said,lang,want", [("acid", "ta", 0), ("base", "ta", 1), ("அமிலம்", "en", 0),
                                             ("அமிலம்", "ta", 0), ("B", "ta", 1)])
def test_an_option_said_in_the_other_language_counts(client, said, lang, want):
    c, _ = client
    r = c.post("/api/intent", json={"text": said, "state": "answer", "qtype": "choose", "lang": lang,
                                    "options": ["அமிலம்", "காரம்", "உப்பு", "நீர்"] if lang == "ta" else ["acid", "base", "salt", "water"],
                                    "alt_options": ["acid", "base", "salt", "water"] if lang == "ta" else ["அமிலம்", "காரம்", "உப்பு", "நீர்"]})
    assert r.json()["choice"] == want


def test_other_language_option_is_marked_right_on_the_sheet(client):
    c, _ = client
    r = c.post("/api/setup", json={"paper_id": "class10_science", "mode": "practice", "lang": "ta"})
    sid, h = r.json()["id"], {"X-Session-Token": r.json()["token"]}
    u = say(c, sid, h, "acid")
    ans = blank()
    ans[1] = u["sentences"]
    save(c, sid, h, ans, [{"type": "start", "q": 0}, {"type": "dictate", "q": 1, "u": u["uid"]}], finished=True)
    assert c.get(f"/api/session/{sid}", headers=h).json()["choices"] == {"1": 0}


def test_a_switch_still_open_at_the_end_is_reported_just_after_it(client):
    c, m = client
    sid, h = setup(c, mode="exam")
    save(c, sid, h, blank(), [{"type": "start", "q": 0}], finished=True)
    assert c.post(f"/api/session/{sid}/focus", json={"left": 1, "seconds": 30}, headers=h).status_code == 200
    s = m.read_json(m.session_dir(sid) / "session.json")
    s["finished"] -= 600
    m.write_json(m.session_dir(sid) / "session.json", s)
    assert c.post(f"/api/session/{sid}/focus", json={"left": 2, "seconds": 40}, headers=h).status_code == 409


def test_sheet_never_claims_the_words_were_spoken(client):
    c, _ = client
    sid, h = setup(c)
    u = say(c, sid, h, "ஓம் விதி")
    ans = blank()
    ans[0] = u["sentences"]
    save(c, sid, h, ans, [{"type": "start", "q": 0}, {"type": "dictate", "q": 0, "u": u["uid"]}], finished=True)
    t = c.get(f"/sheet/{sid}").text
    assert "was spoken during the exam" not in t and "through the student's voice input" in t


# ---------------------------------------------------------------- round 39: last contact, damaged files, durable writes
def _row(c, sid):
    return next(r for r in c.get("/api/sessions").json() if r["id"] == sid)


def test_answer_papers_report_last_contact(client):
    c, m = client
    sid, h = setup(c, "exam")
    assert _row(c, sid)["seen_ago"] is None
    assert c.get(f"/api/session/{sid}/clock", headers=h).status_code == 200
    assert 0 <= _row(c, sid)["seen_ago"] <= 1


def test_a_damaged_session_file_does_not_break_the_lists(client):
    c, m = client
    sid, h = setup(c)
    u = say(c, sid, h, "ஓம் விதி")
    ans = blank()
    ans[0] = u["sentences"]
    assert save(c, sid, h, ans, [{"type": "start", "q": 0}, {"type": "dictate", "q": 0, "u": u["uid"]}]).status_code == 200
    (m.SESSIONS / sid / "session.json").write_text("{ not json", encoding="utf-8")
    rows = c.get("/api/sessions")
    assert rows.status_code == 200 and next(r for r in rows.json() if r["id"] == sid)["damaged"] is True
    assert c.get("/api/marks.csv").status_code == 200
    assert c.get("/api/export.zip").status_code == 200
    assert c.get(f"/api/session/{sid}/clock", headers=h).status_code == 200
    assert c.post(f"/api/session/{sid}/focus", headers=h, json={"left": 1, "seconds": 2}).status_code == 200


def test_a_damaged_setup_file_shows_as_a_damaged_row_and_can_be_deleted(client):
    c, m = client
    sid, h = setup(c)
    say(c, sid, h, "ஓம் விதி")
    (m.SESSIONS / sid / "setup.json").write_text("", encoding="utf-8")
    rows = c.get("/api/sessions")
    assert rows.status_code == 200
    row = next(r for r in rows.json() if r["id"] == sid)
    assert row["damaged"] is True and rows.headers["X-Total-Count"] == "1"
    assert c.get("/api/marks.csv").status_code == 200
    z = c.get("/api/export.zip")
    assert z.status_code == 200
    import io
    import zipfile
    names = zipfile.ZipFile(io.BytesIO(z.content)).namelist()
    assert any(n.startswith(f"damaged_{sid}/") for n in names) and not any(n.endswith("/setup.json") for n in names)
    assert c.delete(f"/api/session/{sid}").status_code == 200


def test_student_recovers_from_a_damaged_session_file(client):
    c, m = client
    sid, h = setup(c)
    u = say(c, sid, h, "ஓம் விதி")
    ans = blank()
    ans[0] = u["sentences"]
    events = [{"type": "start", "q": 0}, {"type": "dictate", "q": 0, "u": u["uid"]}]
    assert save(c, sid, h, ans, events).status_code == 200
    (m.SESSIONS / sid / "session.json").write_text("{ not json", encoding="utf-8")
    got = c.get(f"/api/session/{sid}", headers=h)
    assert got.status_code == 200 and "answers" not in got.json()
    r = save(c, sid, h, ans, events)
    assert r.status_code == 200 and r.json()["integrity"]["ok"]


def test_writes_leave_no_tmp_files(client):
    c, m = client
    sid, h = setup(c)
    u = say(c, sid, h, "ஓம் விதி")
    ans = blank()
    ans[0] = u["sentences"]
    assert save(c, sid, h, ans, [{"type": "start", "q": 0}, {"type": "dictate", "q": 0, "u": u["uid"]}]).status_code == 200
    assert not list((m.SESSIONS / sid).glob("*.tmp"))


def test_each_received_utterance_is_flushed_to_disk(client, monkeypatch):
    c, m = client
    sid, h = setup(c)
    calls = []
    real = m.os.fsync
    monkeypatch.setattr(m.os, "fsync", lambda fd: (calls.append(fd), real(fd))[1])
    say(c, sid, h, "ஓம் விதி மின்னோட்டம்")
    assert calls
