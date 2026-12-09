"""Round 51: a spoken answer must not be lost to a trailing "next question" (rules only, Groq off)."""
import pytest
from fastapi.testclient import TestClient

from app import engines
from app.main import app


@pytest.fixture(autouse=True)
def _no_groq(monkeypatch):
    monkeypatch.setattr(engines, "groq_enabled", lambda: False)


def post(text, qtype="blank", lang="en"):
    r = TestClient(app).post("/api/intent", json={"text": text, "state": "answer", "qtype": qtype, "lang": lang})
    j = r.json()
    return (j["intent"] or {}).get("intent"), (j.get("lead") if j["intent"] else None)


# chatter before a command is never written: it could overwrite a filled blank (round 52)
@pytest.mark.parametrize("text,intent,lead", [
    ("காலை அடுத்த கேள்வி", "next", "காலை"),
    ("Right next question", "next", "Right"),
    ("Good next question", "next", "Good"),
    ("Time. Next question.", "next", "Time."),
    ("காலை கேள்வி 3-க்கு போங்க", "goto", "காலை"),
    ("Right. Next question.", "next", ""),
    ("Good. Next question.", "next", ""),
    ("Fine. Next question.", "next", ""),
    ("Ready. Next question.", "next", ""),
    ("Well. Next question.", "next", ""),
    ("காலை. அடுத்த கேள்வி.", "next", ""),
    ("நன்றி. அடுத்த கேள்வி.", "next", ""),
    ("Oxygen. Previous question.", "prev", "Oxygen."),
])
def test_blank_word_then_command_keeps_the_word(text, intent, lead):
    assert post(text) == (intent, lead)


@pytest.mark.parametrize("text", ["Thank you. Next question.", "ஓகே. அடுத்த கேள்வி.", "சரிங்க. அடுத்த கேள்வி.",
                                  "Got it. Next question.", "Okay thank you. Next question."])
def test_chatter_before_command_never_leads(text):
    intent, lead = post(text)
    assert intent == "next" and lead == ""


@pytest.mark.parametrize("text", ["I don't know. Next question.", "OK. Next question.", "சரி. அடுத்த கேள்வி.",
                                  "Okay next question", "Please. Next question.", "Hello. Next question."])
def test_blank_acknowledgement_stays_command_only(text):
    intent, lead = post(text)
    assert intent == "next" and not lead


@pytest.mark.parametrize("text", ["Same as the previous question.", "This was explained in the previous question.",
                                  "The water cycle continues in the next question", "I have explained it in the last question."])
@pytest.mark.parametrize("qtype", ["short", "long", "blank"])
def test_answer_ending_in_a_question_phrase_is_text(text, qtype):
    assert post(text, qtype)[0] is None


@pytest.mark.parametrize("text,intent", [("Go to the previous question", "prev"), ("Previous question", "prev")])
@pytest.mark.parametrize("qtype", ["short", "blank"])
def test_real_navigation_still_navigates(text, intent, qtype):
    assert post(text, qtype)[0] == intent


def test_unchanged_neighbours():
    assert post("A next question", "short")[:1] == ("next",)
    assert post("Plants need sunlight. Next question.", "short") == ("next", "Plants need sunlight.")
    assert post("My own typed question") == ("repeat", "My own typed")
