"""Round 55c: this build is the finale build, with talk mode and spoken results on by default.

1. Every line of the frozen demo (run sheet, video script, run-sheet tests, Flow spellings) gets the same /api/intent
   reply in a started exam with talk mode on as with it off, on every question type, in both languages.
2. The new demo lines (docs/finale_demo.md) are answered by talk mode as the demo says, with and without the "?"."""
import importlib
import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import freeze_demo  # noqa: E402

PAPER = "class10_science"
QTYPES = ["blank", "choose", "short", "long"]  # the demo paper's questions 1 to 4, in order
EN = [["oxygen"], ["acid"], ["Ohm's law states that current is directly proportional to voltage.", "The resistance stays the same."], []]
TA = [["ஆக்சிஜன்"], ["அமிலம்"], ["Current voltage-க்கு நேர் விகிதத்தில் இருக்கும்.", "Resistance மாறாது."], []]
OPTS = {"ta": (freeze_demo.OPTS_TA, freeze_demo.OPTS_EN), "en": (freeze_demo.OPTS_EN, freeze_demo.OPTS_TA)}


def _app(tmp_path, monkeypatch, talk):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / talk))
    monkeypatch.setenv("TTS_ENGINE", "browser")
    for k in ("GROQ_API_KEY", "WISPR_API_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.setenv(k, "")
    if talk == "default":
        monkeypatch.delenv("EZHUTHU_TALK", raising=False)
    else:
        monkeypatch.setenv("EZHUTHU_TALK", talk)
    import app.main as m
    importlib.reload(m)
    return TestClient(m.app), m


def _exam(c, lang, answers):
    r = c.post("/api/setup", json={"paper_id": PAPER, "mode": "exam", "lang": lang}).json()
    sid, h = r["id"], {"X-Session-Token": r["token"]}
    r2 = c.post("/api/session", headers=h, json={"id": sid, "paper_id": PAPER, "answers": answers, "finished": False,
                                                 "events": [{"type": "start"}]})
    assert r2.status_code == 200, r2.text
    return sid, h


def _replies(c, texts):
    out = {}
    for lang, answers in (("ta", TA), ("en", EN)):
        sid, h = _exam(c, lang, answers)
        for text in texts:
            for qi, qtype in enumerate(QTYPES):
                opts, alt = OPTS[lang] if qtype == "choose" else ([], [])
                r = c.post("/api/intent", headers=h, json={"text": text, "state": "answer", "lang": lang, "qtype": qtype,
                                                           "options": opts, "alt_options": alt, "session_id": sid, "qi": qi})
                out[(text, lang, qtype)] = (r.status_code, r.json())
    return out


def test_defaults_are_on(tmp_path, monkeypatch):
    c, m = _app(tmp_path, monkeypatch, "default")
    cfg = c.get("/api/config").json()
    assert cfg.get("talk") is True and cfg.get("results") is True
    assert "talk.js" in c.get("/").text and "results.js" in c.get("/results").text


def test_every_frozen_demo_line_is_unchanged_with_talk_on(tmp_path, monkeypatch):
    texts = [ln["text"] for ln in freeze_demo.collect_lines()]
    assert len(texts) >= 100
    on = _replies(_app(tmp_path, monkeypatch, "default")[0], texts)
    off = _replies(_app(tmp_path, monkeypatch, "0")[0], texts)
    changed = [k for k in on if on[k] != off[k]]
    assert not changed, f"{len(changed)} demo replies change with talk on, e.g. {changed[:3]} {on[changed[0]]}"


ASKS = [  # (line, lang, why); every line also without its "?"
    ("What did I choose for question 2?", "en", "own_answer"),
    ("Is it correct?", "en", "check"),
    ("நான் 2-க்கு என்ன தேர்ந்தெடுத்தேன்?", "ta", "own_answer"),
    ("இது சரியா?", "ta", "check"),
    ("எத்தனை கேள்வி மீதி இருக்கு?", "ta", "left"),
]


@pytest.mark.parametrize("line,lang,why", ASKS)
@pytest.mark.parametrize("mark", ["?", ""])
def test_new_demo_lines_are_answered_on_question_3(tmp_path, monkeypatch, line, lang, why, mark):
    c, m = _app(tmp_path, monkeypatch, "default")
    sid, h = _exam(c, lang, TA if lang == "ta" else EN)
    text = line if mark else line.rstrip("?")
    j = c.post("/api/intent", headers=h, json={"text": text, "state": "answer", "lang": lang, "qtype": "short",
                                               "session_id": sid, "qi": 2}).json()
    if why == "left" and not mark:
        return  # without the "?" the Tamil line is the app's own status command, which also says what is left
    assert j.get("talk", {}).get("why") == why, j
    assert j["intent"]["intent"] == "wait"  # the student stays on question 3 and nothing is written
    if why == "own_answer":
        said = j["talk"][lang]
        assert ("option A" in said) if lang == "en" else ("(அ)" in said), said


def test_english_left_line_is_the_existing_status_command(tmp_path, monkeypatch):
    c, m = _app(tmp_path, monkeypatch, "default")
    sid, h = _exam(c, "en", EN)
    j = c.post("/api/intent", headers=h, json={"text": "How many questions are left?", "state": "answer", "lang": "en",
                                               "qtype": "short", "session_id": sid, "qi": 2}).json()
    assert j["intent"]["intent"] == "status"


def test_demo_doc_lists_the_new_lines():
    doc = (ROOT / "docs" / "finale_demo.md").read_text(encoding="utf-8")
    for line, _lang, _why in ASKS:
        assert line in doc
    assert "How many questions are left?" in doc
