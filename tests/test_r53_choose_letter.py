"""R53-B-2: on a choose question the option letter A before a command is the lead, like B."""
import pytest
from app.scribe_core import split_trailing_command

OPTS = ["acid", "base", "salt", "water"]


@pytest.mark.parametrize("letter", ["A"])
@pytest.mark.parametrize("tpl,intent", [("{x}, next", "next"), ("{x} next", "next"), ("The answer is {x} next question", "next"),
                                        ("Option {x} next question", "next"), ("Answer {x} repeat", "repeat")])
def test_letter_lead_kept(letter, tpl, intent):
    r = split_trailing_command(tpl.format(x=letter), OPTS)
    assert r and r[1]["intent"] == intent and letter.lower() in r[0].lower().split()[-1].lower(), r


def test_ma_am_a_where_am_i():
    r = split_trailing_command("Ma'am, A. where am I", OPTS)
    assert r and r[1]["intent"] == "status" and r[0].lower().rstrip(".").endswith("a")


def test_article_untouched_without_options():
    assert split_trailing_command("A next", ()) is None
    r = split_trailing_command("Option A next question", ())
    assert r and r[0] == "Option"


def test_article_in_answer_sentence_stays():
    assert split_trailing_command("a cell. next question", OPTS)[0] == "a cell."


def test_tamil_letter():
    r = split_trailing_command("அ, அடுத்த கேள்வி", OPTS)
    assert r and r[0] == "அ" and r[1]["intent"] == "next"


def test_endpoint(monkeypatch):
    from fastapi.testclient import TestClient
    import app.main as m
    c = TestClient(m.app)
    for t in ["A, next", "A next", "The answer is A next question", "Option A next question", "Ma'am, A. where am I"]:
        j = c.post("/api/intent", json={"text": t, "state": "answer", "qtype": "choose", "lang": "en", "options": OPTS}).json()
        assert j["intent"] and "a" in (j.get("lead") or "").lower().replace(".", " ").replace(",", " ").split(), (t, j)
