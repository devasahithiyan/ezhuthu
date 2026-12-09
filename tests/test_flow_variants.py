"""Round 47, items 1 and 3: Flow's digit-with-ending forms run as commands; a dash never ends up in a blank's answer."""
import pytest

from app.scribe_core import (blank_answer, clean_utterance, direct_edit, near_command, parse_command,
                             parse_intent, split_trailing_command, trace_check, words)
from tests.test_api import client  # noqa: F401


@pytest.mark.parametrize("said,n", [
    ("கேள்வி 3-க்கு போங்க", 3), ("கேள்வி 3-க்கு போ", 3), ("3-வது கேள்வி", 3),
    ("3-வது கேள்விக்கு போங்க", 3), ("2-ஆவது கேள்வி", 2), ("கேள்வி 2-க்குப் போங்க", 2),
    ("கேள்வி 5-க்கு", 5), ("Question 3-க்கு போங்க", 3),
])
def test_goto_with_joined_ending(said, n):
    assert parse_intent(said, "answer") == {"intent": "goto", "n": n}


@pytest.mark.parametrize("said", ["Next question-க்கு போங்க", "next question-க்கு போங்க"])
def test_next_with_english_word_and_ending(said):
    assert parse_intent(said, "answer")["intent"] == "next"


def test_edits_with_joined_ending():
    assert direct_edit("2-வது sentence-ஐ delete பண்ணுங்க") == {"op": "delete", "target": 2}
    assert direct_edit("3-வது வாக்கியத்தை நீக்குங்க")["target"] == 3
    assert direct_edit("வாக்கியம் 2-க்கு பிறகு சேர்") == {"op": "append", "target": 2}
    assert parse_command("2-வது வாக்கியத்தை மாத்துங்க") == {"op": "replace", "target": 2}


@pytest.mark.parametrize("said", ["என்னோட ஆன்சர் படிங்க", "என் ஆன்சர் படிங்க"])
def test_readback_variants(said):
    assert parse_intent(said, "answer")["intent"] == "readback"


def test_start_with_joined_consonant():
    assert parse_intent("தேர்வைத் தொடங்கு", "welcome")["intent"] == "start"


@pytest.mark.parametrize("said", ["நியூட்டனின் 3-ஆம் விதி", "10-ஆம் வகுப்பு", "நீர் 100-ல் கொதிக்கும்", "1-வது",
                                  "ஆன்சர்", "Current voltage-க்கு நேர் விகிதத்தில் இருக்கும்."])
def test_still_answer_text(said):
    assert parse_intent(said, "answer") is None
    assert direct_edit(said) is None
    assert near_command(said) is None


def test_stored_text_unchanged():
    assert "3-க்கு" in clean_utterance("கேள்வி 3-க்கு போங்க")["clean"]
    assert words("3-க்கு") == ["3", "க்கு"]


def test_answer_then_command():
    assert split_trailing_command("ஆக்சிஜன். கேள்வி 3-க்கு போங்க.") == ("ஆக்சிஜன்.", {"intent": "goto", "n": 3})


def test_api_intent(client):  # noqa: F811
    c, _ = client
    r = c.post("/api/intent", json={"text": "கேள்வி 3-க்கு போங்க", "state": "answer", "qtype": "blank", "lang": "ta"})
    assert r.json()["intent"] == {"intent": "goto", "n": 3}


DASH_CASES = [
    ("Carbon dioxide — no wait — oxygen.", "oxygen."),
    ("Carbon dioxide—no wait—oxygen.", "oxygen."),
    ("கார்பன் டை ஆக்சைடு — இல்ல இல்ல — ஆக்சிஜன்", "ஆக்சிஜன்"),
    ("கார்பன் டை ஆக்சைடு – இல்ல இல்ல – ஆக்சிஜன்", "ஆக்சிஜன்"),
    ("Oxygen —", "Oxygen"),
    ("ஆக்சிஜன் — அதுதான்", "ஆக்சிஜன்"),
    ("pH 7 — neutral", "pH 7 — neutral"),
    ("x-ray", "x-ray"),
]


@pytest.mark.parametrize("raw,want", DASH_CASES)
def test_blank_answer_dashes(raw, want):
    out = blank_answer(raw)
    assert out == want
    assert trace_check(raw, " ".join(clean_utterance(out)["sentences"]))[0] is True


@pytest.mark.parametrize("said,want", [
    ("கார்பன் டை ஆக்சைடு, இல்ல இல்ல, ஆக்சிஜன்", "ஆக்சிஜன்"),
    ("கார்பன் டை ஆக்சைடு, இல்ல இல்ல, ஆக்சிஜன்.", "ஆக்சிஜன்."),
    ("கார்பன் டை ஆக்சைடு. இல்ல இல்ல, ஆக்சிஜன்.", "ஆக்சிஜன்."),
    ("கார்பன் டை ஆக்சைடு இல்ல இல்ல ஆக்சிஜன்", "ஆக்சிஜன்"),
    ("Carbon dioxide, இல்ல இல்ல, oxygen", "oxygen"),
    ("பசுங்கணிகம், மைட்டோகாண்ட்ரியா இல்ல", "பசுங்கணிகம்"),
])
def test_run_sheet_blank_lines_unchanged(said, want):
    assert blank_answer(said) == want
