"""Round 45, item 5: screen-reader basics on the teacher page and the answer paper, and the paste notes."""
from pathlib import Path

from app.papers import import_pasted
from tests.test_api import blank, client, save, say, setup, wav  # noqa: F401  (the fixture)

STATIC = Path(__file__).resolve().parent.parent / "static"


def test_dialog_is_named_and_described():
    html = (STATIC / "teacher.html").read_text(encoding="utf-8")
    assert 'aria-labelledby="dlg-h"' in html and 'aria-describedby="dlg-body"' in html
    assert "Show answer papers from" in html


def test_card_buttons_name_their_paper():
    js = (STATIC / "teacher.js").read_text(encoding="utf-8")
    for s in ("`Use ${p.title} for an exam`", "`Edit ${p.title}`", "`Delete ${p.title}`"):
        assert s in js


def test_count_note_is_singular_for_one_question():
    r = import_pasted("1. What is an atom? (2 marks)", "en")
    assert r["notes"][0] == "1 question was found: check that your paper has 1 too"


def test_count_note_is_plural_for_three():
    text = "1. Which gas? (1 mark)\n(a) o (b) c\nAns: b\n2. Capital of Tamil Nadu is ______ . (1 mark)\nAns: Chennai\n3. What is photosynthesis? (2 marks)"
    r = import_pasted(text, "en")
    assert r["notes"][0] == "3 questions were found: check that your paper has 3 too"


def test_recordings_on_the_sheet_name_their_question(client):
    c, _ = client
    sid, h = setup(c)
    c.post("/api/audio", headers=h, json={"session_id": sid, "event_id": "e1-a", "audio": wav()})
    u = say(c, sid, h, "இதயம் நான்கு அறைகள் கொண்டது", audio="e1-a.wav")
    ans = blank()
    ans[2] = u["sentences"]
    save(c, sid, h, ans, [{"type": "dictate", "q": 2, "u": u["uid"]}])
    page = c.get(f"/sheet/{sid}", params={"k": h["X-Session-Token"]}).text
    assert 'aria-label="Recording: question 3' in page
