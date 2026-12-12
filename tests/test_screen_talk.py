"""Screening written answers for talk to the app, before the student submits."""
import pytest

from app.scribe_core import looks_like_talk
from tests.test_api import blank, client, save, setup  # noqa: F401

POSITIVE = [
    "Did I attend all the questions?", "Can you read my answer?", "How much time is left?",
    "Have I answered everything?", "Should I submit now?", "Is it time to finish?",
    "எனக்கு இன்னும் எவ்வளவு நேரம் இருக்கு?", "எல்லா கேள்விக்கும் பதில் சொல்லிட்டேனா?",
    "இன்னும் எத்தனை கேள்வி இருக்கு?", "தேர்வை முடிக்கலாமா?",
]
NEGATIVE = [
    "Photosynthesis is the process by which plants make food.", "What is photosynthesis?",
    "Why do leaves look green?", "Did Newton discover gravity?", "How many chambers does the heart have?",
    "Plants take in carbon dioxide and release oxygen.", "Oxygen",
    "ஒளிச்சேர்க்கை என்றால் என்ன?", "பச்சையம் என்ன நிறம்?", "நீர் ஆவியாகிறது.", "",
]


@pytest.mark.parametrize("t", POSITIVE)
def test_talk_is_flagged(t):
    assert looks_like_talk(t, "ta" if any("஀" <= ch <= "௿" for ch in t) else "en")


@pytest.mark.parametrize("t", NEGATIVE)
def test_content_is_not_flagged(t):
    assert not looks_like_talk(t, "en")


def test_a_sentence_repeating_the_question_is_never_flagged():
    q = "What is photosynthesis? Explain the time plants take to make food."
    assert looks_like_talk("How much time do plants take?", "en")
    assert not looks_like_talk("How much time do plants take to make food?", "en", q)


def test_endpoint_returns_flagged_sentences_only(client):
    c, _ = client
    sid, h = setup(c)
    ans = blank()
    ans[3] = ["Photosynthesis makes food.", "Plants use sunlight.", "Did I attend all the questions?"]
    assert save(c, sid, h, ans, []).status_code == 200
    r = c.post(f"/api/session/{sid}/screen", headers=h)
    assert r.status_code == 200
    assert r.json() == [{"q": 4, "n": 3, "text": "Did I attend all the questions?"}]


def test_endpoint_needs_the_token_and_is_empty_when_clean(client):
    c, _ = client
    sid, h = setup(c)
    assert c.post(f"/api/session/{sid}/screen").status_code == 403
    ans = blank()
    ans[3] = ["Photosynthesis makes food."]
    save(c, sid, h, ans, [])
    assert c.post(f"/api/session/{sid}/screen", headers=h).json() == []


def test_groq_failure_falls_back_to_the_rules(client, monkeypatch):
    c, m = client
    sid, h = setup(c)
    ans = blank()
    ans[3] = ["Can you read my answer?", "Plants use sunlight."]
    save(c, sid, h, ans, [])
    monkeypatch.setenv("GROQ_API_KEY", "x")
    monkeypatch.setattr(m.engines, "groq_screen", lambda s, lang="ta": None)
    assert [f["n"] for f in c.post(f"/api/session/{sid}/screen", headers=h).json()] == [1]
    monkeypatch.setattr(m.engines, "groq_screen", lambda s, lang="ta": {1})  # also flags an odd one
    assert [f["n"] for f in c.post(f"/api/session/{sid}/screen", headers=h).json()] == [1, 2]
