"""Tests for the no-network core: guard, intents, edit parser, audit replay, paper builder."""
import pytest

from app.papers import PaperError, build_paper, parse_paper_text
from app.scribe_core import (clean_utterance, cleanup_rules, parse_command, parse_intent, replay,
                             replay_sources, split_sentences, trace_check, verify_session)

RAW = "ம்ம் ஒளிச்சேர்க்கை என்பது தாவரங்கள் உணவு தயாரிக்கும் செயல் ஆகும் அது வந்து இதில் நீரும் பயன்படுகிறது"


# ---------------------------------------------------------------- guard
def test_cleanup_drops_fillers_and_passes_guard():
    out = cleanup_rules(RAW)
    assert "ம்ம்" not in out and "வந்து" not in out
    assert trace_check(RAW, out)[0]


def test_guard_blocks_added_swapped_and_reordered_words():
    assert not trace_check(RAW, cleanup_rules(RAW) + " எனவே")[0]
    assert trace_check("நான் பள்ளிக்கு சென்றேன்", "நான் கல்லூரிக்கு சென்றேன்")[1] == ["கல்லூரிக்கு"]
    assert not trace_check("அ ஆ இ", "இ ஆ அ")[0]


def test_guard_allows_punctuation_and_case():
    assert trace_check("a b c", "A, b. C!")[0]


def test_clean_utterance_splits_sentences():
    c = clean_utterance("இதயத்தில் நான்கு அறைகள் உள்ளன. இது இரத்தத்தைச் செலுத்துகிறது.")
    assert c["guard_ok"] and len(c["sentences"]) == 2


def test_split_sentences_keeps_marks():
    assert split_sentences("ஒன்று. இரண்டு? மூன்று") == ["ஒன்று.", "இரண்டு?", "மூன்று"]


# ---------------------------------------------------------------- intents
@pytest.mark.parametrize("text,intent,n", [
    ("தொடங்கு", "start", None),
    ("அடுத்த கேள்வி", "next", None),
    ("முந்தைய கேள்வி", "prev", None),
    ("கேள்வி மூன்று", "goto", 3),
    ("மூன்றாவது கேள்வி", "goto", 3),
    ("question 4", "goto", 4),
    ("திருத்தம்", "edit", None),
    ("ஆமாம்", "yes", None),
    ("இல்லை", "no", None),
    ("முடிஞ்சது", "finish", None),
    ("மறுபடி", "repeat", None),
    ("எழுத்துக்கூட்டு இரண்டு", "spell", 2),
    ("spell last", "spell", -1),
    ("நேரம்", "time", None),
    ("நிலை", "status", None),
    ("நான் எங்கே இருக்கேன்", "status", None),
])
def test_intents(text, intent, n):
    it = parse_intent(text)
    assert it is not None and it["intent"] == intent and it["n"] == n


def test_long_answer_is_never_a_command():
    # 'அடுத்த' (next) inside a real answer sentence must stay answer text
    assert parse_intent("அடுத்த படியாக நீர் ஆவியாகி மேகங்களாக மாறுகிறது") is None


# ---------------------------------------------------------------- edit commands
@pytest.mark.parametrize("text,op,target", [
    ("இரண்டாவது வாக்கியத்தை மாற்று", "replace", 2),
    ("கடைசி வாக்கியத்தை நீக்கு", "delete", "last"),
    ("அந்த வாக்கியத்தை அழி", "delete", "current"),
    ("ஒரு வரி சேர்", "append", "end"),
    ("மூன்றாவது வாக்கியத்திற்குப் பிறகு சேர்", "append", 3),
    ("ரத்து", "undo", None),
    ("change sentence 2", "replace", 2),
])
def test_edit_commands(text, op, target):
    c = parse_command(text)
    assert c == {"op": op, "target": target}


def test_edit_parser_rejects_plain_answer():
    assert parse_command("இது ஒரு பதில்") is None


# ---------------------------------------------------------------- audit replay + integrity
def session(events, answers):
    return {"events": events, "answers": answers}


EVENTS = [
    {"type": "start", "q": 0},
    {"type": "dictate", "q": 0, "raw": "அ ஆ. இ ஈ.", "sentences": ["அ ஆ.", "இ ஈ."], "audio": "e1.wav"},
    {"type": "replace", "q": 0, "n": 2, "raw": "உ ஊ", "sentences": ["உ ஊ."], "audio": "e2.wav"},
    {"type": "insert", "q": 0, "after": 2, "raw": "எ", "sentences": ["எ."], "audio": "e3.wav"},
    {"type": "delete", "q": 0, "n": 1},
    {"type": "undo", "q": 0, "restore": ["அ ஆ.", "உ ஊ.", "எ."]},
]
FINAL = [["அ ஆ.", "உ ஊ.", "எ."], []]


def test_replay_rebuilds_answers():
    assert replay(EVENTS, 2) == {0: FINAL[0], 1: []}


def test_replay_sources_follow_edits_and_undo():
    assert replay_sources(EVENTS, 2)[0] == ["e1.wav", "e2.wav", "e3.wav"]


def test_verify_session_ok():
    v = verify_session(session(EVENTS, FINAL))
    assert v["ok"], v["problems"]


def test_verify_catches_edited_answer():
    v = verify_session(session(EVENTS, [["அ ஆ.", "உ ஊ.", "எ. ஏ"], []]))
    assert not v["ok"]


def test_verify_catches_words_not_spoken():
    bad = [dict(e) for e in EVENTS]
    bad[1] = {**bad[1], "sentences": ["அ ஆ.", "இ ஈ. சரியான"]}
    v = verify_session(session(bad, FINAL))
    assert not v["ok"]


# ---------------------------------------------------------------- paper builder
def test_parse_paper_text():
    qs = parse_paper_text("ஒளிச்சேர்க்கை என்றால் என்ன? | 2 | ஒளிச்சேர்க்கை, பச்சையம்\n\nஓம் விதி | 3\nநீர் சுழற்சி")
    assert [q["marks"] for q in qs] == [2, 3, 1]
    assert qs[0]["key_terms"] == ["ஒளிச்சேர்க்கை", "பச்சையம்"]


def test_build_paper_validates():
    with pytest.raises(PaperError):
        build_paper("", 10, "q | 1")
    with pytest.raises(PaperError):
        build_paper("T", 10, "")
    with pytest.raises(PaperError):
        build_paper("T", 10, "q | two")
    assert build_paper("T", None, "q")["minutes"] is None
