"""Tests for the no-network core: guard, intents, edit parser, audit replay, paper builder."""
import re
import json
from pathlib import Path

import pytest

from app.papers import PaperError, build_paper, parse_paper_text, slugify
from app.scribe_core import (ReplayError, clean_utterance, cleanup_rules, parse_command, parse_intent,
                             replay, split_sentences, trace_check, verify_session)

RAW = "ம்ம் ஒளிச்சேர்க்கை என்பது தாவரங்கள் உணவு தயாரிக்கும் செயல் ஆகும் இதில் நீரும் பயன்படுகிறது"
PAPER = json.loads((Path(__file__).parent.parent / "data/papers/class10_science.json").read_text(encoding="utf-8"))


# ---------------------------------------------------------------- guard + cleanup
def test_cleanup_drops_fillers_and_passes_guard():
    out = cleanup_rules(RAW)
    assert "ம்ம்" not in out
    assert trace_check(RAW, out)[0]


def test_hesitation_phrase_dropped_only_at_start():
    assert cleanup_rules("அது வந்து நீர் ஆவியாகிறது").startswith("நீர்")
    mid = cleanup_rules("மழை நீர் அது வந்து சேர்ந்தது")
    assert "அது வந்து" in mid  # real words in the middle of a sentence are kept


def test_guard_blocks_added_swapped_and_reordered_words():
    assert not trace_check(RAW, cleanup_rules(RAW) + " எனவே")[0]
    assert trace_check("நான் பள்ளிக்கு சென்றேன்", "நான் கல்லூரிக்கு சென்றேன்")[1] == ["கல்லூரிக்கு"]
    assert not trace_check("அ ஆ இ", "இ ஆ அ")[0]


def test_guard_allows_punctuation_and_case():
    assert trace_check("a b c", "A, b. C!")[0]


def test_clean_utterance_splits_sentences():
    c = clean_utterance("இதயத்தில் நான்கு அறைகள் உள்ளன. இது இரத்தத்தைச் செலுத்துகிறது.")
    assert c["guard_ok"] and len(c["sentences"]) == 2


def test_decimal_point_is_not_a_sentence_end():
    assert split_sentences("ஈர்ப்பு முடுக்கம் 9.8 மீட்டர் ஆகும். பை மதிப்பு 3.14") == \
        ["ஈர்ப்பு முடுக்கம் 9.8 மீட்டர் ஆகும்.", "பை மதிப்பு 3.14"]


def test_symbols_and_formulas_survive_cleanup():
    assert "V = IR" in clean_utterance("ஓம் விதி V = IR ஆகும்")["clean"]
    assert "H2 + O2 → H2O" in clean_utterance("H2 + O2 → H2O")["clean"]
    assert clean_utterance("ஆ என்ற எழுத்து")["clean"].startswith("ஆ")


def test_abbreviation_is_not_a_sentence_end():
    assert len(split_sentences("எ.கா. நீர் ஒரு சேர்மம். அது திரவம்.")) == 2


def test_zero_width_only_input_gives_nothing():
    assert clean_utterance("​ ‌")["sentences"] == []


# ---------------------------------------------------------------- intents
@pytest.mark.parametrize("text,intent,n", [
    ("தொடங்கு", "start", None),
    ("அடுத்த கேள்வி", "next", None),
    ("முந்தைய கேள்வி", "prev", None),
    ("கேள்வி மூன்று", "goto", 3),
    ("மூன்றாவது கேள்வி", "goto", 3),
    ("மூணாவது கேள்விக்கு போ", "goto", 3),
    ("question 4", "goto", 4),
    ("திருத்தம்", "edit", None),
    ("முடிஞ்சது", "finish", None),
    ("மறுபடி", "repeat", None),
    ("எழுத்துக்கூட்டு இரண்டு", "spell", 2),
    ("spell last", "spell", -1),
    ("நேரம்", "time", None),
    ("நிலை", "status", None),
    ("நான் எங்கே இருக்கேன்", "status", None),
    ("பழையபடி", "undo", None),
    ("என் பதிலை படி", "readback", None),
    ("நேரம் எவ்வளவு", "time", None),
    ("மறுபடியும் சொல்லு", "repeat", None),
    ("நான் எங்க இருக்கேன்", "status", None),
    ("திருத்தம் செய்", "edit", None),
    ("நெக்ஸ்ட் கொஸ்டின்", "next", None),
    ("படிங்க", "readback", None),
    ("ஹெல்ப்", "help", None),
    ("2வது கேள்வி", "goto", 2),
    ("கேள்வியை மறுபடியும் படிங்க", "repeat", None),
    ("கேள்வி எண் மூன்று", "goto", 3),
    ("கொஞ்சம் மெதுவா பேசுங்க", "slower", None),
    ("ஒரு நிமிஷம்", "wait", None),
    ("தேர்வை முடிக்கணும்", "finish", None),
    ("கேள்வி", "repeat", None),
])
def test_intents(text, intent, n):
    it = parse_intent(text)
    assert it is not None and it["intent"] == intent and it["n"] == n


@pytest.mark.parametrize("text,intent", [
    ("ஆமாம்", "yes"), ("சரி", "yes"), ("இல்லை", "no"), ("இல்ல வேண்டாம்", "no"), ("தப்பு", "no"), ("ரத்து", "no"),
    ("ஆம்", "yes"), ("ஆமாங்க", "yes"), ("சரிங்க", "yes"), ("ஓகே", "yes"), ("இல்லைங்க", "no"), ("வேணாம்", "no"),
])
def test_yes_no_only_outside_answer_mode(text, intent):
    assert parse_intent(text, "confirm")["intent"] == intent
    assert parse_intent(text, "answer") is None  # a one-word true/false answer stays answer text


@pytest.mark.parametrize("text", [
    "நிலைமம் என்பது",              # inertia is... (Q4's own key term)
    "ஓய்வு நிலை",                  # state of rest
    "மாற்றம் இல்லை",               # no change
    "சூரிய ஒளியின் உதவியுடன்",       # with the help of sunlight
    "போர் முடிந்தது",              # the war ended
    "அடுத்த படியாக நீர் ஆவியாகி மேகங்களாக மாறுகிறது",
    "feedback", "somewhere",
    "முதல் நிலை", "இரண்டாம் நிலை", "மூன்றாம் படி", "1 டன்", "correct answer",
])
def test_answer_words_are_never_commands(text):
    assert parse_intent(text) is None


def test_bundled_paper_key_terms_are_never_commands():
    for q in PAPER["questions"]:
        for term in q["key_terms"]:
            assert parse_intent(term) is None, term


# ---------------------------------------------------------------- edit commands
@pytest.mark.parametrize("text,op,target", [
    ("இரண்டாவது வாக்கியத்தை மாற்று", "replace", 2),
    ("ரெண்டாவது வாக்கியத்த மாத்து", "replace", 2),
    ("மூணாவது வாக்கியத்த மாத்து", "replace", 3),
    ("பதினொன்றாவது வாக்கியத்தை நீக்கு", "delete", 11),
    ("கடைசி வாக்கியத்தை நீக்கு", "delete", "last"),
    ("அந்த வாக்கியத்தை அழி", "delete", "current"),
    ("ஒரு வரி சேர்", "append", "end"),
    ("இதற்குப் பிறகு சேர்", "append", "current"),
    ("மூன்றாவது வாக்கியத்திற்குப் பிறகு சேர்", "append", 3),
    ("பழையபடி", "undo", None),
    ("change sentence 2", "replace", 2),
    ("அதுக்கு அப்புறம் சேர்", "append", "current"),
    ("இதுக்கு அப்புறம் ஒன்னு சேர்க்கணும்", "append", "current"),
    ("2வது வாக்கியத்தை மாற்று", "replace", 2),
    ("மூன்றாவதை நீக்கு", "delete", 3),
    ("வாக்கியம் மூன்று நீக்கு", "delete", 3),
    ("மூணாவது லைனை டெலீட் பண்ணு", "delete", 3),
])
def test_edit_commands(text, op, target):
    assert parse_command(text) == {"op": op, "target": target}


def test_edit_parser_rejects_plain_answer():
    assert parse_command("இது ஒரு பதில்") is None


# ---------------------------------------------------------------- audit replay (server records)
UTTS = {
    "u1": {"uid": "u1", "sentences": ["அ ஆ.", "இ ஈ."], "audio": "e1.wav"},
    "u2": {"uid": "u2", "sentences": ["உ ஊ."], "audio": "e2.wav"},
    "u3": {"uid": "u3", "sentences": ["எ."], "audio": "e3.wav"},
}
EVENTS = [
    {"type": "start", "q": 0},
    {"type": "dictate", "q": 0, "u": "u1"},
    {"type": "replace", "q": 0, "n": 2, "u": "u2"},
    {"type": "insert", "q": 0, "after": 2, "u": "u3"},
    {"type": "delete", "q": 0, "n": 1},
    {"type": "undo", "q": 0},
]
FINAL = [["அ ஆ.", "உ ஊ.", "எ."], []]


def test_replay_rebuilds_answers_and_sources():
    ans, src = replay(EVENTS, 2, UTTS)
    assert ans[0] == FINAL[0] and src[0] == ["e1.wav", "e2.wav", "e3.wav"]


def test_verify_session_ok():
    v = verify_session({"events": EVENTS, "answers": FINAL}, UTTS)
    assert v["ok"], v["problems"]


def test_verify_catches_edited_answer():
    assert not verify_session({"events": EVENTS, "answers": [["அ ஆ.", "உ ஊ.", "எ. ஏ"], []]}, UTTS)["ok"]


def test_forged_words_are_rejected():
    forged = [{"type": "dictate", "q": 0, "u": "not-from-server", "sentences": ["teacher wrote this."]}]
    assert not verify_session({"events": forged, "answers": [["teacher wrote this."], []]}, UTTS)["ok"]


def test_utterance_cannot_be_reused():
    twice = [{"type": "dictate", "q": 0, "u": "u2"}, {"type": "dictate", "q": 1, "u": "u2"}]
    assert not verify_session({"events": twice, "answers": [["உ ஊ."], ["உ ஊ."]]}, UTTS)["ok"]


def test_malformed_events_do_not_crash():
    for bad in ([{"type": "insert", "q": 0, "after": "z", "u": "u1"}], [{"type": "delete", "q": 9, "n": 1}],
                ["junk"], [{"type": "replace", "q": 0, "n": 5, "u": "u1"}], [{"type": "undo", "q": 0}]):
        assert not verify_session({"events": bad, "answers": [[], []]}, UTTS)["ok"]
        with pytest.raises(ReplayError):
            replay(bad, 2, UTTS)


# ---------------------------------------------------------------- paper builder
def test_parse_paper_text():
    qs = parse_paper_text("ஒளிச்சேர்க்கை என்றால் என்ன? | 2 | ஒளிச்சேர்க்கை, பச்சையம்\n\nஓம் விதி | 3\nநீர் சுழற்சி")
    assert [q["marks"] for q in qs] == [2, 3, 2]  # a line with no kind or marks is a 2-mark short answer
    assert qs[0]["key_terms"] == ["ஒளிச்சேர்க்கை", "பச்சையம்"]


@pytest.mark.parametrize("text", ["q | two", "q | -5", "q | 0", "q | 99999999999999999999"])
def test_bad_marks_rejected(text):
    with pytest.raises(PaperError):
        parse_paper_text(text)


def test_build_paper_validates():
    with pytest.raises(PaperError):
        build_paper("", 10, "q | 1")
    with pytest.raises(PaperError):
        build_paper("T", 10, "")
    assert build_paper("T", None, "q")["minutes"] is None


def test_tamil_titles_get_distinct_ids():
    assert slugify("அறிவியல் தேர்வு") != slugify("கணிதத் தேர்வு")
    assert slugify("Science Unit 1") == "science-unit-1"


def test_near_command_detection():
    from app.scribe_core import near_command
    assert near_command("நேரம் பார்க்கணும்") == "time"
    assert not near_command("நிலைமம் என்பது ஒரு பண்பு")
    assert not near_command("முதல் நிலை என்பது திடம் ஆகும் என்று படித்தோம்")
    assert parse_intent("முடி") is None  # "hair" is a valid one-word answer


@pytest.mark.parametrize("text,expect", [
    ("எத்தனை நிமிடம் இருக்கு", "time"), ("இன்னும் எத்தனை நிமிடங்கள்", "time"),
    ("ஒரு நிமிஷம்", "wait"), ("இல்லை இல்லை தவறு", "undo"), ("நான் சொன்னது தவறு", "undo"),
    ("எத்தனை நிமிடம் மீதி", "time"), ("சமர்ப்பிக்கவும்", "finish"), ("தேர்வை முடிக்கவும்", "finish"),
])

def test_time_and_change_of_mind(text, expect):
    assert parse_intent(text)["intent"] == expect


@pytest.mark.parametrize("text,op,target", [
    ("கடைசி வாக்கியத்தை நீக்கு", "delete", "last"),
    ("அதை மாத்து", "replace", "current"),
    ("இரண்டாவது வாக்கியத்தை மாற்று", "replace", 2),
    ("ரெண்டாவது லைன் டெலீட்", "delete", 2),
])
def test_direct_edit_in_answer_mode(text, op, target):
    from app.scribe_core import direct_edit
    assert direct_edit(text) == {"op": op, "target": target}


@pytest.mark.parametrize("text", [
    "மழை நீர் கடலில் சேர்கிறது", "நீக்கு", "சர்க்கரை சேர்த்து கலக்கவும்",
    "இலைகளில் மாற்றம் நிகழ்கிறது", "ஆற்றல் மாற்றப்படுகிறது என்பது விதி",
    # round 7: answers that contain targets/ordinals next to edit-like words
    "இரண்டாவது வேறுபாடு காரம் லிட்மஸை மாற்றும்", "இந்த அமிலம் உலோகங்களை அழிக்கும்",
    "இந்த சேர்மம் நீரில் கரையும்", "அந்த கரைசலில் உப்பு சேர்க்கவும்",
    "இந்த வினையில் ஆற்றல் மாற்றம் நிகழ்கிறது", "முதல் விதி மாற்றம் இல்லை", "கடைசியாக நீர் கடலில் சேர்கிறது",
])
def test_answers_with_edit_like_words_stay_answers(text):
    from app.scribe_core import direct_edit
    assert direct_edit(text) is None


def test_bare_false_is_an_answer_and_fillers_do_not_block_yes():
    assert parse_intent("தவறு", "answer") is None
    assert parse_intent("ம் ஆமா", "confirm")["intent"] == "yes"


@pytest.mark.parametrize("text", [
    "இந்த நிலை", "அடுத்த நிலை", "முந்தைய நிலை", "கடைசி நிலை", "ஒரு நிலை", "நிலை இல்லை", "கடைசி படி",
    "அதை படி", "இந்த நேரம்", "உதவி இல்லை", "தவறு இல்லை", "சரி தவறு", "தவறு சரி",
])
def test_round8_short_answers_are_not_commands(text):
    assert parse_intent(text, "answer") is None


@pytest.mark.parametrize("text", [
    "முதல் நிலை ஒளி வினை", "முதல் நிலை", "முதல் படி ஆவியாதல்", "இரண்டாவது படி குளிர்தல்",
    "நீர் மீண்டும் கடலுக்குச் செல்கிறது", "இரத்தம் திரும்ப செல்லாது", "நீர் வேகமாக ஆவியாகும்",
    "பச்சையம் உதவி செய்கிறது", "சுழற்சி முடிந்தது", "பத்து நிமிடம் ஆகும்", "இது தவறு", "சேர்",
])
def test_round8_answers_do_not_trigger_did_you_mean(text):
    from app.scribe_core import near_command
    assert parse_intent(text, "answer") is None
    assert near_command(text) is None, text


@pytest.mark.parametrize("text,intent", [
    ("நிலை", "status"), ("என் பதிலை படி", "readback"), ("நேரம்", "time"), ("நேரம் எவ்வளவு", "time"),
    ("உதவி", "help"), ("ஒரு நிமிஷம்", "wait"), ("இன்னும் ஒரு நிமிடம்", "wait"), ("மறுபடி", "repeat"),
    ("நான் சொன்னது தவறு", "undo"), ("இல்லை இல்லை தவறு", "undo"), ("பழையபடி", "undo"),
])
def test_round8_real_commands_still_work(text, intent):
    assert parse_intent(text, "answer")["intent"] == intent


@pytest.mark.parametrize("text,action,expect", [
    # yes
    ("ஆமாம்", "delete", "yes"), ("ஆமா நீக்குங்க", "delete", "yes"), ("ஆமா அதுதான்", "delete", "yes"),
    ("ஆமா சரியா இருக்கு", "replace", "yes"), ("சரி மாத்திடுங்க", "replace", "yes"), ("ம் ஆமா", "delete", "yes"),
    ("நீக்குங்க", "delete", "yes"), ("மாத்திடுங்க", "replace", "yes"), ("சரிங்க", "insert", "yes"),
    ("சரி பண்ணுங்க", "replace", "yes"), ("ஆமா சமர்ப்பிக்கலாம்", "finish", "yes"), ("ஆமாம் சமர்ப்பி", "finish", "yes"),
    # no, including negative verb forms (round 10 blocker)
    ("இல்லை", "delete", "no"), ("இல்ல வேண்டாம்", "delete", "no"), ("இல்லைங்க", "delete", "no"),
    ("நீக்காதீங்க", "delete", "no"), ("நீக்க வேண்டாம்", "delete", "no"), ("மாத்த வேண்டாம்", "replace", "no"),
    ("சேர்க்காதீங்க", "insert", "no"), ("இப்ப வேண்டாம்", "delete", "no"), ("இப்போ இல்ல", "delete", "no"),
    ("அது சரி இல்ல", "replace", "no"), ("அய்யோ வேண்டாம்", "delete", "no"), ("சரி வேண்டாம்", "delete", "no"),
    ("okay no", "delete", "no"), ("வேண்டாம் அப்படியே இருக்கட்டும்", "delete", "no"),
    ("இல்ல தப்பா இருக்கு", "replace", "no"), ("இல்லை இன்னும் எழுதணும்", "finish", "no"),
    ("நான் இன்னும் முடிக்கல", "finish", "no"), ("இன்னும் முடியல", "finish", "no"), ("முடியாது", "finish", "no"),
    ("சமர்ப்பிக்காதீங்க", "finish", "no"), ("சரியில்லை", "replace", "no"),
    # submitting needs an explicit yes
    ("சமர்ப்பி", "finish", "unclear"), ("முடி", "finish", "unclear"),
    # moving on / unclear
    ("சூரிய வெப்பத்தால் கடல் நீர் ஆவியாகிறது", "delete", "move"), ("அடுத்த கேள்வி", "delete", "move"),
    ("ஆவியாதல்", "delete", "unclear"), ("போதும்", "delete", "no"),
])
def test_confirm_reply(text, action, expect):
    from app.scribe_core import confirm_reply
    assert confirm_reply(text, action)["reply"] == expect


def test_confirm_reply_keeps_the_rest():
    from app.scribe_core import confirm_reply
    r = confirm_reply("இல்லை இதயம் நான்கு அறைகளைக் கொண்டது", "maybeCommand")
    assert r == {"reply": "no", "rest": "இதயம் நான்கு அறைகளைக் கொண்டது"}
    r = confirm_reply("ஆமாம் வால்வுகள் இரத்தம் பின்னோக்கி செல்வதைத் தடுக்கின்றன", "maybeCommand")
    assert r["reply"] == "yes" and r["rest"].startswith("வால்வுகள்")
    r = confirm_reply("இல்ல மூணாவது வாக்கியத்தை நீக்குங்க", "delete")
    assert r["reply"] == "no" and r["rest"] == "மூணாவது வாக்கியத்தை நீக்குங்க"
    assert confirm_reply("ஆமாம் இன்னும் ஒரு வாக்கியம் சொல்லணும்", "finish")["reply"] == "unclear"


@pytest.mark.parametrize("text", ["இல்ல இல்ல அது தப்பு", "ஐயோ தப்பா சொல்லிட்டேன்", "மன்னிக்கவும் அது தவறு"])
def test_scratch_that_phrases(text):
    assert parse_intent(text, "answer")["intent"] == "undo"


@pytest.mark.parametrize("text", ["மெதுவாக நகரும்", "வேகமாக ஓடும்"])
def test_future_tense_fragments_do_not_trigger_did_you_mean(text):
    from app.scribe_core import near_command
    assert near_command(text) is None


@pytest.mark.parametrize("text,action,reply,rest", [
    ("சரி ஆனா வேண்டாம்", "delete", "no", ""), ("ஆமா ஆனா நீக்க வேண்டாம்", "delete", "no", ""),
    ("இல்லை இன்னும் எழுதணும்", "finish", "no", ""), ("நான் முடிக்கலை", "finish", "no", ""),
    ("இல்ல பழைய வாக்கியமே சரி", "replace", "no", ""), ("இல்லை அந்த வாக்கியம் சரிதான்", "delete", "no", ""),
    ("எதுவும் செய்ய வேண்டாம்", "delete", "no", ""), ("அப்படியே இருக்கட்டும்", "delete", "no", ""),
    ("ஒண்ணும் வேண்டாம்", "delete", "no", ""), ("இல்லை நான் தப்பா சொல்லிட்டேன்", "delete", "no", ""),
    ("not yet", "finish", "no", ""), ("no keep it", "delete", "no", ""), ("illa sir", "delete", "no", ""),
    ("ஆமா சேருங்க", "insert", "yes", ""), ("aama", "delete", "yes", ""), ("முடிஞ்சது", "finish", "yes", ""),
    ("ஆமா அது தேவையில்லை", "delete", "no", ""),
    # real dictation after a yes/no is kept as "rest"
    ("இல்லை இதயம் இடது பக்கம் அமைந்துள்ளது", "maybeCommand", "no", "இதயம் இடது பக்கம் அமைந்துள்ளது"),
])
def test_round11_replies(text, action, reply, rest):
    from app.scribe_core import confirm_reply
    r = confirm_reply(text, action)
    assert r["reply"] == reply and r["rest"] == rest, r


@pytest.mark.parametrize("text,dictation", [
    ("சூரிய வெப்பத்தால் கடல் நீர் ஆவியாகிறது", True), ("இதயம் நான்கு அறைகளைக் கொண்டது", True),
    ("இன்னும் எழுதணும்", False), ("பழைய வாக்கியமே சரி", False), ("அந்த வாக்கியம் சரிதான்", False),
    ("நான் முடிக்கலை", False), ("keep it", False),
])
def test_looks_like_dictation(text, dictation):
    from app.scribe_core import looks_like_dictation
    assert looks_like_dictation(text) is dictation


@pytest.mark.parametrize("text,action,reply", [
    ("ஆமா நீக்கி விடுங்க", "delete", "yes"), ("ஆமா மாத்தி விடுங்க", "replace", "yes"),
    ("ஆமா சேர்த்து விடுங்க", "insert", "yes"), ("நீக்கிவிடுங்க", "delete", "yes"), ("நீக்கி விட்டுடுங்க", "delete", "yes"),
    ("சரி விடுங்க", "delete", "no"), ("அப்படியே விடுங்க", "delete", "no"), ("அதை விடுங்க", "delete", "no"),
    ("விடுங்க", "delete", "no"), ("இல்லீங்க", "delete", "no"), ("வேணாங்க", "replace", "no"),
    ("சரி ஆனா அடுத்ததை நீக்குங்க", "delete", "unclear"),
])
def test_round12_replies(text, action, reply):
    from app.scribe_core import confirm_reply
    assert confirm_reply(text, action)["reply"] == reply


@pytest.mark.parametrize("text,n", [("கேள்வி மூணுக்கு போ", 3), ("கேள்வி ஒன்னுக்கு போ", 1),
                                     ("ரெண்டாவது கேள்விக்கு போகணும்", 2), ("கேள்வி நம்பர் மூணு", 3)])
def test_round12_navigation(text, n):
    assert parse_intent(text, "answer") == {"intent": "goto", "n": n}


@pytest.mark.parametrize("text,op,target", [
    ("கடைசி வாக்கியம் வேண்டாம்", "delete", "last"), ("கடைசி வாக்கியத்தை எடுத்துடுங்க", "delete", "last"),
    ("அதை அழிச்சிடுங்க", "delete", "current"), ("கடைசியா சொன்னதை நீக்குங்க", "delete", "last"),
])
def test_round12_edits(text, op, target):
    from app.scribe_core import direct_edit
    assert direct_edit(text) == {"op": op, "target": target}


def test_cough_is_not_text():
    assert clean_utterance("லொக் லொக்")["sentences"] == []


@pytest.mark.parametrize("text,intent", [("சுருக்கமா", "brief"), ("சுருக்கமா சொல்லுங்க", "brief"), ("முழுசா", "full"),
                                         ("முழுசா படிங்க", "full")])
def test_readback_mode_commands(text, intent):
    assert parse_intent(text, "answer")["intent"] == intent


def test_brief_word_inside_an_answer_is_answer_text():
    assert parse_intent("ஒளிச்சேர்க்கையை சுருக்கமாக விளக்கலாம் என்பது என் கருத்து", "answer") is None


# ---------------------------------------------------------------- English exams
from app.scribe_core import confirm_reply, direct_edit  # noqa: E402

EN_COMMANDS = [("next question","next"),("next","next"),("go to the next question","next"),("previous question","prev"),
     ("repeat the question","repeat"),("read the question again","repeat"),("say that again","repeat"),
     ("read my answer","readback"),("read back my answer","readback"),("how much time is left","time"),("what is the time","time"),
     ("time left","time"),("where am I","status"),("help","help"),("I need help","help"),("go to question three","goto"),
     ("question 4","goto"),("slower please","slower"),("speak faster","faster"),("I am done","finish"),("submit the exam","finish"),
     ("finish the exam","finish"),("edit","edit"),("undo","undo"),("undo that","undo"),("spell the last sentence","spell"),
     ("wait","wait"),("give me a minute","wait"),("start","start"),("brief","brief"),("full read back","full")]
EN_ANSWERS = ["The heart has four chambers.","Plants make food using sunlight.","Newton's first law states that a body stays at rest.",
     "Help other people.","The next step is evaporation.","Time is a dimension.","It is the first state of matter.","Water","Yes","No"]
EN_REPLIES = [("yes","delete","yes"),("yes please","delete","yes"),("sure","delete","yes"),("go ahead","delete","yes"),("do it","delete","yes"),
   ("no","delete","no"),("don't delete it","delete","no"),("no wait","delete","no"),("not yet","finish","no"),
   ("yes","finish","yes"),("no, keep it","delete","no"),("yeah","replace","yes"),("nope","delete","no"),("cancel","delete","no"),
   ("write it","write","yes"),("don't write it","write","no"),("correct","replace","yes")]
EN_EDITS = [("delete the last sentence",{"op":"delete","target":"last"}),("delete sentence two",{"op":"delete","target":2}),
   ("change sentence 3",{"op":"replace","target":3}),("replace the second sentence",{"op":"replace","target":2}),
   ("remove this sentence",{"op":"delete","target":"current"}),("add after sentence one",{"op":"append","target":1})]


@pytest.mark.parametrize("text,want", EN_COMMANDS)
def test_english_commands(text, want):
    r = parse_intent(text, "answer")
    assert r and r["intent"] == want


@pytest.mark.parametrize("text", EN_ANSWERS)
def test_english_answers_are_not_commands(text):
    assert parse_intent(text, "answer") is None


@pytest.mark.parametrize("text,action,want", EN_REPLIES)
def test_english_replies(text, action, want):
    assert confirm_reply(text, action)["reply"] == want


@pytest.mark.parametrize("text,want", EN_EDITS)
def test_english_edits(text, want):
    assert direct_edit(text) == want


# ---------------------------------------------------------------- rewriting a whole answer
@pytest.mark.parametrize("text", [
    "I want to change my answer", "clear my answer", "delete my whole answer", "rewrite the answer",
    "I want to change the answer again", "let me redo my answer", "பதிலை முழுசா நீக்குங்க",
    "என் பதிலை மாத்தணும்", "முழு பதிலையும் அழிச்சிடுங்க", "பதிலை மறுபடி எழுதணும்",
])
def test_clear_whole_answer(text):
    assert parse_intent(text, "answer") == {"intent": "clear", "n": None}


@pytest.mark.parametrize("text", [
    "read my answer", "delete the last sentence", "change sentence two",
    "The answer is that plants change light into food.", "பதில் என்னவென்றால் நீர் ஆவியாகிறது",
])
def test_not_clear_whole_answer(text):
    r = parse_intent(text, "answer")
    assert not r or r["intent"] != "clear"


def test_replay_clear_and_undo():
    utts = {"a": {"sentences": ["One.", "Two."], "audio": None}, "b": {"sentences": ["New."], "audio": None}}
    ev = [{"type": "dictate", "q": 0, "u": "a"}, {"type": "clear", "q": 0}, {"type": "dictate", "q": 0, "u": "b"}]
    assert replay(ev, 1, utts)[0][0] == ["New."]
    ev2 = [{"type": "dictate", "q": 0, "u": "a"}, {"type": "clear", "q": 0}, {"type": "undo", "q": 0}]
    assert replay(ev2, 1, utts)[0][0] == ["One.", "Two."]


def test_clear_confirm_replies():
    assert confirm_reply("yes", "clear")["reply"] == "yes"
    assert confirm_reply("delete it", "clear")["reply"] == "yes"
    assert confirm_reply("no keep it", "clear")["reply"] == "no"
    assert confirm_reply("ஆமா நீக்குங்க", "clear")["reply"] == "yes"
    assert confirm_reply("வேண்டாம்", "clear")["reply"] == "no"


# ---------------------------------------------------------------- choose-the-answer questions
from app.scribe_core import resolve_choice  # noqa: E402

EN_OPTS, TA_OPTS, NUM_OPTS = ["acid", "base", "salt", "water"], ["அமிலம்", "காரம்", "உப்பு", "நீர்"], ["2", "3", "4", "5"]


@pytest.mark.parametrize("text,opts,want", [
    ("B", EN_OPTS, 1), ("option B.", EN_OPTS, 1), ("b)", EN_OPTS, 1), ("Bee", EN_OPTS, 1), ("acid", EN_OPTS, 0),
    ("It is acid.", EN_OPTS, 0), ("the second one", EN_OPTS, 1), ("no I mean option A", EN_OPTS, 0),
    ("change it to C", EN_OPTS, 2), ("sorry, D", EN_OPTS, 3), ("ஆ", TA_OPTS, 1), ("பி", TA_OPTS, 1),
    ("இரண்டாவது", TA_OPTS, 1), ("காரம்", TA_OPTS, 1), ("விடை அமிலம்", TA_OPTS, 0), ("B இல்ல அ", TA_OPTS, 0),
    ("4", NUM_OPTS, 2), ("four", NUM_OPTS, 2), ("C", NUM_OPTS, 2),
    ("It's C.", NUM_OPTS, 2), ("Si.", NUM_OPTS, 2), ("I'd say B", NUM_OPTS, 1), ("maybe A", NUM_OPTS, 0),
    ("I'll go with D", NUM_OPTS, 3), ("D", NUM_OPTS, 3), ("Option D", NUM_OPTS, 3), ("it should be acid", EN_OPTS, 0),
    ("I am not sure", EN_OPTS, None), ("acid and base", EN_OPTS, None), ("next question", EN_OPTS, None), ("no", EN_OPTS, None),
])
def test_resolve_choice(text, opts, want):
    assert resolve_choice(text, opts) == want


def test_bundled_paper_has_sections_and_types():
    secs = {s["id"]: s["type"] for s in PAPER["sections"]}
    assert secs == {"A": "blank", "B": "choose", "C": "short", "D": "long"}
    for q in PAPER["questions"]:
        assert q["section"] in secs and q["type"] == secs[q["section"]] and q["text_ta"] and q["text_en"]
        if q["type"] == "blank":
            assert "____" in q["text_ta"] and "____" in q["text_en"]
        if q["type"] == "choose":
            assert len(q["options"]) == 4 and all(o["ta"] and o["en"] for o in q["options"])


# ---------------------------------------------------------------- natural phrases with no AI key
from app.scribe_core import has_content_words, is_chatter  # noqa: E402


@pytest.mark.parametrize("text,want", [
    ("What was the question?", "repeat"), ("um what was the question", "repeat"), ("go back", "prev"),
    ("next one", "next"), ("move on", "next"), ("skip", "next"), ("Can we move on?", "next"),
    ("how many minutes left", "time"), ("what did I write", "readback"), ("I finished", "finish"),
    ("That's all.", "finish"), ("one minute", "wait"), ("Where am I?", "status"),
    ("என்ன கேட்டாங்க", "repeat"), ("இன்னொரு கேள்விக்கு போகலாமா", "next"), ("முடிச்சாச்சு", "finish"),
    ("நான் என்ன எழுதினேன்", "readback"),
])
def test_natural_phrases_without_ai(text, want):
    r = parse_intent(text, "answer")
    assert r and r["intent"] == want


@pytest.mark.parametrize("text", ["hello", "okay", "yes", "let me think", "Okay, let me think.", "வணக்கம்",
                                  "ஆமாம் சரி", "thank you", "I am ready"])
def test_chatter_is_recognised(text):
    assert is_chatter(text)


@pytest.mark.parametrize("text", ["Water evaporates.", "chloroplast", "the heart has four chambers", "acid"])
def test_answers_are_not_chatter(text):
    assert not is_chatter(text)


@pytest.mark.parametrize("text,content", [
    ("Go to the next stage.", True), ("read the meter again", True), ("can we go to the next one", False),
    ("please read my answer", False), ("next question please", False), ("அடுத்த கேள்விக்கு போகலாமா", False),
    ("அடுத்த படியாக நீர் ஆவியாகிறது", True),
])
def test_content_words_guard(text, content):
    assert has_content_words(text) is content


# ---------------------------------------------------------------- review 13 fixes
from app.scribe_core import blank_answer  # noqa: E402


@pytest.mark.parametrize("raw,want", [
    ("no wait, I mean chloroplasts", "chloroplasts"), ("இல்ல இல்ல பசுங்கணிகம்", "பசுங்கணிகம்"),
    ("The answer is ohm.", "ohm."), ("chloroplast", "chloroplast"), ("I think it is the chloroplast.", "chloroplast."),
    ("100 degrees", "100 degrees"), ("no", "no"),
])
def test_blank_answer_keeps_the_corrected_words(raw, want):
    assert blank_answer(raw) == want
    assert trace_check(raw, blank_answer(raw))[0]  # never adds a word


@pytest.mark.parametrize("text,want", [("Be.", 1), ("the last one", 3), ("D for dog", 3), ("B as in ball", 1)])
def test_more_choice_forms(text, want):
    assert resolve_choice(text, NUM_OPTS) == want


def test_undo_after_changing_a_choice_restores_it():
    utts = {"a": {"sentences": ["B."], "audio": None}, "b": {"sentences": ["C."], "audio": None}}
    ev = [{"type": "dictate", "q": 0, "u": "a"}, {"type": "clear", "q": 0}, {"type": "dictate", "q": 0, "u": "b"},
          {"type": "undo", "q": 0}, {"type": "undo", "q": 0}]
    assert replay(ev, 1, utts)[0][0] == ["B."]


def test_bool_question_index_is_rejected():
    with pytest.raises(ReplayError):
        replay([{"type": "dictate", "q": True, "u": "a"}], 2, {"a": {"sentences": ["x."]}})


@pytest.mark.parametrize("text,action,want", [
    ("wait", "delete", "unclear"), ("ஒரு நிமிஷம்", "replace", "unclear"), ("one minute", "finish", "unclear"),
    ("absolutely", "finish", "yes"), ("of course", "finish", "yes"), ("yes I'm done", "finish", "yes"),
    ("கண்டிப்பா", "finish", "yes"), ("yes but wait", "finish", "unclear"),
])
def test_confirm_review13(text, action, want):
    assert confirm_reply(text, action)["reply"] == want


# ---------------------------------------------------------------- review 14 fixes
@pytest.mark.parametrize("text,want", [
    ("let's go to the next question", "next"), ("what's the time", "time"), ("how much time do I have left?", "time"),
    ("one second", "wait"), ("wait a second", "wait"), ("I am done with the exam", "finish"),
    ("take me to question five", "goto"), ("what have I written so far", "readback"), ("that's it", "finish"),
    ("I made a mistake", "undo"), ("sorry, what?", "repeat"), ("what are the options", "repeat"),
    ("பின்னாடி போங்க", "prev"), ("எட்டுக்கு போங்க", "goto"), ("கேள்வி புரியல", "repeat"),
    ("என்ன கேள்வி சொன்னீங்க", "repeat"),
])
def test_review14_phrases(text, want):
    r = parse_intent(text, "answer")
    assert r and r["intent"] == want, (text, r)


def test_number_goto_carries_the_number():
    assert parse_intent("எட்டுக்கு போங்க", "answer") == {"intent": "goto", "n": 8}
    assert parse_intent("take me to question five", "answer") == {"intent": "goto", "n": 5}


@pytest.mark.parametrize("text", ["வணக்கம் சார்", "good morning", "okay sir"])
def test_review14_chatter(text):
    assert is_chatter(text)


@pytest.mark.parametrize("raw,want", [
    ("It is the chloroplast, actually I am not sure", "chloroplast"),
    ("chloroplast. no wait, what was the question", "chloroplast."),
    ("I think it's chloroplast", "chloroplast"),
])
def test_review14_blanks(raw, want):
    assert blank_answer(raw) == want


@pytest.mark.parametrize("text", ["Repeat.", "say that again", "திரும்ப சொல்லுங்க", "what?"])
def test_repeat_during_yes_no_asks_again(text):
    assert confirm_reply(text, "delete")["reply"] == "unclear"


def test_option_please():
    assert resolve_choice("option A please", EN_OPTS) == 0


# ---------------------------------------------------------------- review 15 fixes
from app.scribe_core import is_question_to_app  # noqa: E402


@pytest.mark.parametrize("raw,want", [
    ("Ohm, wait a minute.", "Ohm"), ("Ohm. No, wait, let me think.", "Ohm."),
    ("Mitochondria, wait, no, I mean, what was the question?", "Mitochondria"),
    ("Ohm. Sorry, can you repeat the question?", "Ohm."), ("100 degrees. Wait, what time is it?", "100 degrees."),
    ("Chloroplast. Sorry, I said it wrong.", "Chloroplast."), ("Ohm, no doubt.", "Ohm"),
    ("பசுங்கணிகம், இல்ல இருங்க யோசிக்கிறேன்", "பசுங்கணிகம்"), ("Volt. Is that right?", "Volt."),
    ("Okay, ohm.", "ohm."), ("Chloroplast, right?", "Chloroplast"), ("Is it ohm?", "ohm?"),
    ("no wait, I mean chloroplasts", "chloroplasts"), ("100 degrees", "100 degrees"),
])
def test_blank_last_content_segment(raw, want):
    assert blank_answer(raw) == want
    assert trace_check(raw, blank_answer(raw))[0]


@pytest.mark.parametrize("text,want", [
    ("What time is it?", "time"), ("Could you repeat that?", "repeat"), ("What did you say?", "repeat"),
    ("I did not understand", "repeat"), ("Sorry I didn't hear", "repeat"), ("What question is this?", "status"),
    ("How many questions are left?", "status"), ("Is this the last question?", "status"),
    ("I want to skip this question", "next"), ("Can we go back", "prev"), ("I am finished with the exam", "finish"),
    ("one more time", "repeat"), ("அவ்வளவுதான்", "finish"), ("புரியல", "repeat"), ("என்ன", "repeat"),
])
def test_review15_phrases(text, want):
    r = parse_intent(text, "answer")
    assert r and r["intent"] == want, (text, r)


@pytest.mark.parametrize("text", ["Go to the last question", "the final question", "last question", "கடைசி கேள்வி"])
def test_last_question(text):
    assert parse_intent(text, "answer") == {"intent": "goto", "n": -1}


@pytest.mark.parametrize("text,want", [
    ("What should I do now?", True), ("Is there more time?", True), ("can you help me", True),
    ("What is photosynthesis? It is how plants make food.", False), ("Is evaporation the first step?", False),
    ("Water evaporates.", False), ("எத்தனை கேள்வி இருக்கு?", True),
])
def test_question_to_app(text, want):
    assert is_question_to_app(text) is want


# ---------------------------------------------------------------- review 16 fixes
from app.scribe_core import split_trailing_command  # noqa: E402


@pytest.mark.parametrize("raw,want", [
    ("Chloroplast. That's the answer.", "Chloroplast."), ("பசுங்கணிகம். அதுதான் பதில்.", "பசுங்கணிகம்."),
    ("பசுங்கணிகம், அது தான் என் பதில்", "பசுங்கணிகம்"), ("Chloroplast. That's right.", "Chloroplast."),
    ("Ohm. Ohm is the answer.", "Ohm."), ("Carbon dioxide, water and sunlight.", "Carbon dioxide, water and sunlight."),
    ("கார்பன் டை ஆக்சைடு, நீர்", "கார்பன் டை ஆக்சைடு, நீர்"),
])
def test_blank_closing_remarks_and_commas(raw, want):
    assert blank_answer(raw) == want


@pytest.mark.parametrize("text,lead,intent", [
    ("Ohm. Next question.", "Ohm.", "next"), ("Chloroplast, next question.", "Chloroplast", "next"),
    ("பசுங்கணிகம். அடுத்த கேள்வி.", "பசுங்கணிகம்.", "next"), ("Water evaporates. Read my answer.", "Water evaporates.", "readback"),
])
def test_answer_then_command(text, lead, intent):
    got = split_trailing_command(text)
    assert got and got[0] == lead and got[1]["intent"] == intent


@pytest.mark.parametrize("text", ["next question", "The next step is evaporation.", "Evaporation, then condensation.",
                                  "Water goes up. Then it comes back again."])
def test_not_answer_then_command(text):
    assert split_trailing_command(text) is None


# ---------------------------------------------------------------- review 17 fixes
@pytest.mark.parametrize("raw,want", [
    ("அது வந்து பசுங்கணிகம்", "பசுங்கணிகம்"), ("Metre per second.", "Metre per second."), ("Group one", "Group one"),
    ("Switched on.", "Switched on."), ("The right answer is chloroplast.", "chloroplast."),
    ("It is not volt. It is ohm.", "ohm."), ("Ohm. No problem.", "Ohm."), ("The answer is not volt, it's ohm.", "ohm."),
])
def test_review17_blanks(raw, want):
    assert blank_answer(raw) == want


@pytest.mark.parametrize("text,lead,intent,n", [
    ("Four. Next question.", "Four.", "next", None), ("100. Next question.", "100.", "next", None),
    ("நாலு. அடுத்த கேள்வி.", "நாலு.", "next", None), ("Four. Go to question seven.", "Four.", "goto", 7),
    ("Three. Next.", "Three.", "next", None), ("Ohm next question", "Ohm", "next", None),
    ("பசுங்கணிகம் அடுத்த கேள்வி", "பசுங்கணிகம்", "next", None),
])
def test_review17_answer_then_command(text, lead, intent, n):
    got = split_trailing_command(text)
    assert got and got[0] == lead and got[1]["intent"] == intent and got[1]["n"] == n


@pytest.mark.parametrize("text", ["It is repeated, again.", "This is called evaporation, slower.",
                                  "The plant prepares food. Undo.", "Water goes up. Then it comes back again.",
                                  "Water goes up then it comes back again", "Evaporation happens again and again"])
def test_review17_not_split(text):
    assert split_trailing_command(text) is None


@pytest.mark.parametrize("text,reply", [("Yes. Next question.", "yes"), ("No. Next question.", "no")])
def test_command_after_yes_no_is_kept(text, reply):
    r = confirm_reply(text, "delete")
    assert r["reply"] == reply and r["rest"] == "Next question."


# ---------------------------------------------------------------- review 18 fixes
@pytest.mark.parametrize("raw,want", [
    ("Chloroplast. Not mitochondria.", "Chloroplast."), ("hundred, not ninety", "hundred"),
    ("Potential energy, not kinetic energy", "Potential energy"), ("nitrogen not oxygen", "nitrogen"),
    ("Not applicable", "Not applicable"), ("Mean free path", "Mean free path"),
    ("பசுங்கணிகம், மைட்டோகாண்ட்ரியா இல்ல", "பசுங்கணிகம்"), ("It is not volt. It is ohm.", "ohm."),
    ("The answer is not volt, it's ohm.", "ohm."),
])
def test_review18_blanks(raw, want):
    assert blank_answer(raw) == want
    assert trace_check(raw, blank_answer(raw))[0]


@pytest.mark.parametrize("text,lead", [("A. Next question.", "A."), ("A next question", "A")])
def test_letter_a_before_a_command(text, lead):
    got = split_trailing_command(text)
    assert got and got[0] == lead and got[1]["intent"] == "next"


def test_i_dont_know_is_asked_about():
    assert is_chatter("I don't know")
    assert split_trailing_command("I don't know. Next question.") == ("", {"intent": "next", "n": None})


@pytest.mark.parametrize("text,action,rest", [
    ("Yes, next question", "maybeCommand", ""), ("ஆமா, அடுத்த கேள்வி", "maybeCommand", ""),
    ("Yes, delete sentence three", "delete", ""), ("Yes, undo it", "undo", ""),
    ("Yes. Next question.", "delete", "Next question."),
])
def test_yes_repeating_the_command_is_just_yes(text, action, rest):
    r = confirm_reply(text, action)
    assert r["reply"] == "yes" and r["rest"] == rest


# ---------------------------------------------------------------- review 19 fixes
@pytest.mark.parametrize("raw,want", [
    ("Ohm, I'm not sure.", "Ohm"), ("Ohm, I am not sure.", "Ohm"), ("Hundred, I'm not sure.", "Hundred"),
    ("Ohm, isn't it?", "Ohm"), ("Is it not chloroplast?", "chloroplast?"),
    ("குளோரோபிளாஸ்ட் இல்லை என்றால் பசுங்கணிகம்", "பசுங்கணிகம்"),
])
def test_review19_blank_hedges(raw, want):
    assert blank_answer(raw) == want


@pytest.mark.parametrize("text,want", [("B, not C.", 1), ("It is B, not A.", 1), ("B. Not A.", 1),
                                        ("Option B, not option A.", 1), ("Not A. It is B.", 1)])
def test_review19_choice_not(text, want):
    assert resolve_choice(text, EN_OPTS) == want


@pytest.mark.parametrize("text,lead", [("The answer is A. Next question.", "The answer is A."),
                                        ("The answer is 4. Next question.", "The answer is 4."),
                                        ("விடை ஆ. அடுத்த கேள்வி.", "விடை ஆ.")])
def test_review19_lead_in_before_command(text, lead):
    got = split_trailing_command(text)
    assert got and got[0] == lead


def test_small_talk_before_a_command_just_runs_it():
    assert split_trailing_command("Yes. Next question.") == ("", {"intent": "next", "n": None})


# ---------------------------------------------------------------- provisional marking
from app.scribe_core import mark_objective  # noqa: E402


def test_mark_objective_english():
    ans = [["Oxygen."], ["B."], ["x"], []]
    m = mark_objective(PAPER, ans, "en")
    assert m["per"] == {0: True, 1: False} and (m["got"], m["possible"]) == (1, 2)


def test_mark_objective_tamil_with_case_endings():
    ans = [["ஆக்சிஜன்தான்."], ["அமிலம்."], [], []]
    m = mark_objective(PAPER, ans, "ta")
    assert m["got"] == 2 and m["per"] == {0: True, 1: True}


def test_mark_objective_no_false_matches():
    m = mark_objective(PAPER, [["ஆக்"], ["உப்பு"], [], []], "ta")
    assert m["got"] == 0


# ---------------------------------------------------------------- review 20: strict marking
from app.scribe_core import _mark_blank  # noqa: E402

CHLORO = ["chloroplast", "chloroplasts", "பசுங்கணிகம்", "குளோரோபிளாஸ்ட்"]
HUNDRED = ["100", "hundred", "one hundred", "நூறு"]


@pytest.mark.parametrize("ans,accept,want", [
    ("chloroplast.", CHLORO, True), ("in the chloroplast", CHLORO, True), ("பசுங்கணிகத்தில்.", CHLORO, True),
    ("not chloroplast", CHLORO, False), ("பசுங்கணிகம் அல்ல", CHLORO, False),
    ("mitochondria or chloroplast", CHLORO, None),
    ("100 degrees.", HUNDRED, True), ("100°C", HUNDRED, True), ("one hundred", HUNDRED, True), ("நூறு டிகிரி", HUNDRED, True),
    ("two hundred", HUNDRED, False), ("hundred and ten", HUNDRED, False), ("1000", HUNDRED, False), ("110", HUNDRED, False),
])
def test_strict_blank_marking(ans, accept, want):
    assert _mark_blank(ans, accept) is want


@pytest.mark.parametrize("text,opts,want", [
    ("not acid", EN_OPTS, None), ("The answer is not acid, it is base", EN_OPTS, 1),
    ("அமிலம் இல்ல, காரம்", TA_OPTS, 1), ("அமிலம் இல்ல", TA_OPTS, None),
])
def test_choice_negations(text, opts, want):
    assert resolve_choice(text, opts) == want


@pytest.mark.parametrize("raw,want", [("பசுங்கணிகம் இல்ல", "பசுங்கணிகம் இல்ல"), ("hmm, let me think, chloroplast", "chloroplast")])
def test_review20_blanks(raw, want):
    assert blank_answer(raw) == want


# ---------------------------------------------------------------- review 21 fixes
@pytest.mark.parametrize("ans,want", [
    ("100 degrees centigrade", True), ("hundred degree centigrade", True), ("நூறு டிகிரி செல்சியஸ் ஆகும்", True),
    ("நூறு டிகிரி சென்டிகிரேட்", True), ("water boils at hundred degrees Celsius", None),
    ("100 degree Celsius at sea level", None), ("two hundred", False), ("hundred and ten", False), ("1000", False),
])
def test_number_marking(ans, want):
    assert _mark_blank(ans, HUNDRED) is want


@pytest.mark.parametrize("text,opts,want", [
    ("Option B is not correct, A is correct", EN_OPTS, 0), ("B is not the answer, A", EN_OPTS, 0),
    ("Option one", EN_OPTS, 0), ("option number two", EN_OPTS, 1), ("Number two", EN_OPTS, 1), ("ஒன்று", TA_OPTS, 0),
    ("அமிலம்தான்", TA_OPTS, 0), ("four", NUM_OPTS, 2), ("the fourth one", NUM_OPTS, 3),
    ("இவை எதுவும் இல்லை", ["ஒன்று", "இரண்டு", "மூன்று", "இவை எதுவும் இல்லை"], 3),
])
def test_review21_choices(text, opts, want):
    assert resolve_choice(text, opts) == want


def test_polite_tamil_negation_marks_wrong():
    assert _mark_blank("பசுங்கணிகம் இல்லீங்க", CHLORO) is False


# ---------------------------------------------------------------- review 22 fixes
OHM = ["ohm", "ohms", "ஓம்"]


@pytest.mark.parametrize("ans,accept,want", [
    ("ஓம்தான்", OHM, True), ("ஓம்ங்க", OHM, True), ("ஓம்ஸ்", OHM, True), ("நூறுதான்", HUNDRED, True),
    ("நூறுங்க", HUNDRED, True), ("க்ளோரோபிளாஸ்ட்", CHLORO, None), ("குளோரோப்ளாஸ்ட்", CHLORO, None),
    ("mitochondria", CHLORO, False), ("not chloroplst", CHLORO, False),
])
def test_review22_marking(ans, accept, want):
    assert _mark_blank(ans, accept) is want


@pytest.mark.parametrize("text,opts,want", [
    ("definitely not base", EN_OPTS, None), ("it can not be base", EN_OPTS, None), ("not the first one", EN_OPTS, None),
    ("base is wrong", EN_OPTS, None), ("Base is incorrect", EN_OPTS, None), ("wrong answer is base", EN_OPTS, None),
    ("காரம் தவறு", TA_OPTS, None), ("காரம் தப்பு", TA_OPTS, None), ("2 is wrong", NUM_OPTS, None),
    ("Not A. It is B.", EN_OPTS, 1), ("not acid, base", EN_OPTS, 1), ("base is wrong, acid", EN_OPTS, 0),
    ("காரம் இல்லைங்க அமிலம்", TA_OPTS, 0), ("அமிலம், காரம் இல்லை", TA_OPTS, 0),
])
def test_review22_rejections(text, opts, want):
    assert resolve_choice(text, opts) == want


# ---------------------------------------------------------------- review 23 fixes
@pytest.mark.parametrize("ans,want", [("chloroplasm", False), ("chloroplastid", False), ("குளோரோபில்", False),
                                      ("க்ளோரோபிளாஸ்ட்", None), ("குளோரோப்ளாஸ்ட்", None)])
def test_near_spelling_needs_same_ending(ans, want):
    assert _mark_blank(ans, CHLORO) is want


@pytest.mark.parametrize("text,opts,want", [
    ("not sure but acid", EN_OPTS, 0), ("base no acid", EN_OPTS, 0), ("base, no, acid", EN_OPTS, 0),
    ("base. No. Acid.", EN_OPTS, 0), ("2 no 4", NUM_OPTS, 2), ("no idea", EN_OPTS, None),
])
def test_review23_choice_corrections(text, opts, want):
    assert resolve_choice(text, opts) == want


def test_time_question_after_an_answer():
    assert split_trailing_command("chloroplast how much time left") == ("chloroplast", {"intent": "time", "n": None})


# ---------------------------------------------------------------- flag / unflag / review
@pytest.mark.parametrize("text,intent", [
    ("flag this question", "flag"), ("Flag.", "flag"), ("ஃபிளாக்", "flag"), ("இந்த கேள்வியை குறியிடுங்க", "flag"),
    ("unflag this question", "unflag"), ("unflag", "unflag"),
    ("review", "review"), ("review my answers", "review"), ("சரிபார்", "review"),
])
def test_flag_review_commands(text, intent):
    assert parse_intent(text, "answer")["intent"] == intent


@pytest.mark.parametrize("text", [
    "the flag of india", "let us review the experiment", "the answers are correct", "flag 2 is red",
])
def test_flag_review_words_inside_answers_are_answers(text):
    assert parse_intent(text, "answer") is None


@pytest.mark.parametrize("text,n", [("remove the flag", None), ("take the flag off question 2", 2),
                                    ("குறியை நீக்கு", None), ("delete the flag", None)])
def test_unflag_phrases(text, n):
    assert parse_intent(text, "answer") == {"intent": "unflag", "n": n}


def test_flag_question_number_and_flag_words_in_answers():
    from app.scribe_core import near_command
    assert parse_intent("flag question 3", "answer") == {"intent": "flag", "n": 3}
    for t in ("national flag", "black flag", "ப்ளாக் ஹோல்"):
        assert parse_intent(t, "answer") is None and near_command(t) is None


def test_checking_is_not_yes():
    from app.scribe_core import confirm_reply
    assert confirm_reply("சரி பார்க்கணும்", "delete")["reply"] == "unclear"
    assert confirm_reply("சரி", "delete")["reply"] == "yes"


@pytest.mark.parametrize("text", ["சரி, பார்", "சரி... பார்க்கலாம்", "சரி. பார்"])
def test_punctuated_sari_paar_is_never_a_yes(text):
    from app.scribe_core import confirm_reply
    assert confirm_reply(text, "delete")["reply"] == "unclear"


def test_flag_with_a_number():
    it = parse_intent("flag 3", "answer")
    assert it["intent"] == "flag" and it["n"] == 3


@pytest.mark.parametrize("text", ["stop", "நிறுத்து", "நிறுத்துங்க", "ஸ்டாப்"])
def test_stop_during_a_yes_no_changes_nothing(text):
    from app.scribe_core import confirm_reply
    assert confirm_reply(text, "delete")["reply"] == "no"


DICTATED_EN = """Blank, 1 mark: The gas we breathe in to stay alive is blank. Answer: oxygen, ஆக்சிஜன் or பிராணவாயு
2. Choose: Which turns blue litmus red? Options: A) acid, B) base, C) salt, D) water. Answer: A
Short, 2 marks: State Ohm's law. Key words: current, voltage, resistance
Long, five marks: What is photosynthesis? Explain its steps."""
DICTATED_TA = """கோடிட்ட இடம்: நாம் உயிர்வாழ சுவாசிக்கும் வாயு கோடிட்ட இடம். விடை: ஆக்சிஜன்
தேர்ந்தெடு, 1 மதிப்பெண்: நீல லிட்மஸ் தாளைச் சிவப்பாக மாற்றுவது. தேர்வுகள்: அமிலம், காரம், உப்பு, நீர். விடை: அமிலம்
சுருக்கமாக, இரண்டு மதிப்பெண்: ஓம் விதியைக் கூறுக.
விரிவாக, 5 மதிப்பெண்: ஒளிச்சேர்க்கை என்றால் என்ன? முக்கியச் சொற்கள்: பச்சையம், குளுக்கோஸ்"""


@pytest.mark.parametrize("text,lang", [(DICTATED_EN, "en"), (DICTATED_TA, "ta")])
def test_dictated_paper_has_all_four_kinds(text, lang):
    p = build_paper("T", 30, text, lang)
    qs = p["questions"]
    assert [q["type"] for q in qs] == ["blank", "choose", "short", "long"]
    assert [q["marks"] for q in qs] == [1, 1, 2, 5]
    assert "________" in qs[0][f"text_{lang}"] and qs[0]["accept"][0] in ("oxygen", "ஆக்சிஜன்")
    assert qs[1]["correct"] == 0 and len(qs[1]["options"]) == 4 and all(lang in o for o in qs[1]["options"])
    assert [s["type"] for s in p["sections"]] == ["blank", "choose", "short", "long"]
    assert all(q["section"] for q in qs) and p["source"] == text
    from app.scribe_core import mark_objective
    right = [["oxygen" if lang == "en" else "ஆக்சிஜன்"], ["acid" if lang == "en" else "அமிலம்"], [], []]
    assert mark_objective(p, right, lang)["got"] == 2


@pytest.mark.parametrize("text", [
    "Choose: X? Options: a, b. Answer: c",          # answer not an option
    "Choose: X? Options: a, b",                     # no answer
    "Choose: X? Options: a. Answer: a",             # one option
    "Choose: X? Options: a, a. Answer: a",          # same option twice
    "Blank: The sky is blank.",                     # no answer for the blank
    "Short: X? Options: a, b",                      # options on a written answer
    "Long, 500 marks: X?",
])
def test_dictated_mistakes_are_named(text):
    with pytest.raises(PaperError):
        build_paper("T", None, text, "en")


@pytest.mark.parametrize("answer,k", [("B", 1), ("option b", 1), ("2", 1), ("base", 1), ("ஆ", 1), ("D.", 3)])
def test_choice_answer_by_letter_number_or_word(answer, k):
    p = build_paper("T", None, f"Choose: Q? Options: acid, base, salt, water. Answer: {answer}", "en")
    assert p["questions"][0]["correct"] == k


def test_question_with_a_colon_is_not_a_header():
    q = build_paper("T", None, "Explain the short circuit in this sentence: the wire melts.", "en")["questions"][0]
    assert q["type"] == "short" and q["text_en"].startswith("Explain the short circuit")


def test_blank_goes_at_the_end_when_not_said():
    q = build_paper("T", None, "Blank: The SI unit of current is. Answer: ampere", "en")["questions"][0]
    assert q["text_en"].endswith("________")


# ---------------------------------------------------------------- round 29: how teachers really dictate
@pytest.mark.parametrize("text,kind,marks", [
    ("Question 1: Fill in the blank, 1 mark: the gas is blank. Answer: oxygen", "blank", 1),
    ("Blank. one mark. The gas is blank. Answer: oxygen", "blank", 1),
    ("Short, fifteen marks: Define x.", "short", 15),
    ("Choose the correct answer, 1 mark: Q? Options: a1, b1. Answer: b1", "choose", 1),
    ("2 marks: Define force.", "short", 2),
    ("கேள்வி 3 - விரிவாக, ஐந்து மதிப்பெண்கள்: ஒளிச்சேர்க்கை என்றால் என்ன?", "long", 5),
])
def test_headers_as_teachers_say_them(text, kind, marks):
    q = build_paper("T", None, text, "ta" if "கேள்வி" in text else "en")["questions"][0]
    assert (q["type"], q["marks"]) == (kind, marks)
    assert not re.match(r"(?i)question|கேள்வி \d", q["text_en"] or q["text_ta"])


@pytest.mark.parametrize("text", [
    "Name the long river of India: the Ganga",
    "Write a short note on: Photosynthesis",
    "Long ago, people lived in caves. Describe their life.",
    "Short: Which answer is correct for this?",
])
def test_kind_words_inside_a_question_are_not_headers(text):
    q = build_paper("T", None, text, "en")["questions"][0]
    assert q["type"] == "short" and q["marks"] == 2
    assert q["text_en"].split()[-1].rstrip(".?") in text


def test_two_questions_on_one_line_are_split():
    qs = build_paper("T", None, "Blank, 1 mark: x is blank. Answer: y. Short, 2 marks: Define z.", "en")["questions"]
    assert [(q["type"], q["marks"]) for q in qs] == [("blank", 1), ("short", 2)]
    assert qs[0]["accept"] == ["y"]


@pytest.mark.parametrize("text", [
    "Short, 1.5 marks: Define x.",
    "Short, marks: Define x.",
    "Blank 1 mark The gas is blank Answer oxygen",   # no colon after Answer: an error, never silent
    "Blank: x is blank. Options: a, b. Answer: a",
    "Choose, 1 mark: Q? Answer: A",
])
def test_unclear_dictation_is_an_error_not_a_guess(text):
    with pytest.raises(PaperError):
        build_paper("T", None, text, "en")


@pytest.mark.parametrize("text,k", [
    ("Choose: Which? Options: 3, 4, 5, 6. Answer: 4", 1),       # the option "4", not option D
    ("Choose: Which? Options: B, A. Answer: A", 1),
    ("Choose: Q? Options are acid, base, salt. The answer is base", 1),
    ("தேர்ந்தெடு, ஒரு மார்க்: கேள்வி? ஆப்ஷன்ஸ்: அமிலம், காரம். ஆன்சர்: ஆ", 1),
])
def test_choice_answers_as_said(text, k):
    q = build_paper("T", None, text, "ta" if "தேர்" in text else "en")["questions"][0]
    assert q["correct"] == k


def test_oxford_and_is_not_part_of_an_option():
    q = build_paper("T", None, "Choose: Q? Options: acid, base, salt, and water. Answer: A", "en")["questions"][0]
    assert [o["en"] for o in q["options"]] == ["acid", "base", "salt", "water"]


def test_model_answer_is_kept_for_the_teacher():
    q = build_paper("T", None, "Short, 2 marks: State Ohm's law. Model answer: V equals I R.", "en")["questions"][0]
    assert q["model_answer"] == "V equals I R." and q["text_en"] == "State Ohm's law."


def test_interleaved_kinds_keep_the_teacher_order():
    p = build_paper("T", None, "Blank: a is blank. Answer: x\nChoose: Q? Options: p, q. Answer: p\nBlank: b is blank. Answer: y", "en")
    assert [q["section"] for q in p["questions"]] == ["A", "B", "C"]


# ---------------------------------------------------------------- round 30
@pytest.mark.parametrize("text,expect", [
    ("Blank, 1 mark: Gandhi was born in blank. Answer: 1869. Long, 5 marks: Write about him.", [("blank", 1), ("long", 5)]),
    ("Short, 2 marks: Define Class 10. Long, 5 marks: Explain it.", [("short", 2), ("long", 5)]),
    ("Question 1, blank, 1 mark. The gas is blank. Answer: oxygen.", [("blank", 1)]),
    ("Question one. Blank, 1 mark: The gas is blank. Answer: oxygen", [("blank", 1)]),
    ("கோடிட்ட இடம்: தலைநகரம் கோடிட்ட இடம். விடை: டெல்லி. சுருக்கமாக. இரண்டு மதிப்பெண். ஓம் விதி என்ன?", [("blank", 1), ("short", 2)]),
    ("சுருக்கமாக, பதினொன்று மார்க்: ஓம் விதி", [("short", 11)]),
])
def test_round30_dictations(text, expect):
    p = build_paper("T", None, text, "ta" if "விதி" in text else "en")
    assert [(q["type"], q["marks"]) for q in p["questions"]] == expect
    if expect[0][0] == "blank":
        assert len(p["questions"][0]["accept"]) == 1


@pytest.mark.parametrize("text", ["சுருக்கமாக, ஒன்றரை மார்க்: ஓம் விதி", "சுருக்கமாக, மார்க்: ஓம் விதி",
                                  "Choose: Q? Options: 6, 7, 8, 9. Answer: 3"])
def test_round30_errors(text):
    with pytest.raises(PaperError):
        build_paper("T", None, text, "ta")


def test_many_alternating_kinds_still_save():
    p = build_paper("T", None, "\n".join(["Blank: a is blank. Answer: x", "Choose: Q? Options: p, q. Answer: p"] * 5), "en")
    assert len(p["questions"]) == 10 and len(p["sections"]) == 2


@pytest.mark.parametrize("text", [
    "Short, 2 marks: Define atom. 3 marks: Define ion.",
    "Short, 2 marks: Define atom Long, 5 marks: Explain ions.",
    "Short, 2 marks: Define atom. Blank. Sky is blank. Answer: blue.",
    "Blank, 1 mark: Gandhi was born in blank. Answer: 1869. 2 marks: Who was Gandhi?",
    "Blank, 1 mark: Gandhi was born in blank. Answer: 1869 Short, 2 marks: Who was Gandhi?",
    "Blank, 1 mark: Sky is blank. Answer: blue. Answer in one word.",
    "Choose: pick. Options: x, y, a, b. Answer: a",
    "Blank: Cities are blank and blank. Answer: Delhi, Mumbai",
    "Short:",
])
def test_builder_refuses_what_it_would_have_to_guess(text):
    from app.papers import build_paper, PaperError
    with pytest.raises(PaperError):
        build_paper("t", 30, text, "en")


@pytest.mark.parametrize("text,lang,kinds", [
    ("Question 1: Blank, 1 mark: sky is blank. Answer: blue. Question 2: Short, 2 marks: Define sky.", "en",
     ["blank", "short"]),
    ("Short, 2 marks: Define atom. And long, 5 marks: Explain ions.", "en", ["short", "long"]),
    ("1. Blank, 1 mark: Sky is blank. Answer: blue 2. Blank, 1 mark: Grass is blank. Answer: green", "en",
     ["blank", "blank"]),
    ("கேள்வி எண் 1. கோடிட்ட இடம். ஒரு மதிப்பெண். சூரியன் கோடிட்ட இடம் உதிக்கும். விடை: கிழக்கு", "ta", ["blank"]),
    ("முதல் கேள்வி. கோடிட்ட இடம். ஒரு மதிப்பெண். சூரியன் கோடிட்ட இடம் உதிக்கும். விடை: கிழக்கு", "ta", ["blank"]),
    ("சுருக்கமாக, 2 மதிப்பெண்: ஓம் விதி என்ன. மற்றும் விரிவாக, 5 மதிப்பெண்: மின்னோட்டம் விளக்குக.", "ta",
     ["short", "long"]),
    ("Blank, 1 mark: The constitution was drafted by blank. Answer: Dr. B. R. Ambedkar", "en", ["blank"]),
])
def test_builder_splits_spoken_question_numbers(text, lang, kinds):
    from app.papers import build_paper
    p = build_paper("t", 30, text, lang)
    assert [q["type"] for q in p["questions"]] == kinds
    if kinds == ["blank", "blank"]:
        assert p["questions"][0]["accept"] == ["blue"]


STATE_BOARD = """பகுதி - அ
I. சரியான விடையைத் தேர்ந்தெடுத்து எழுதுக. 5 x 1 = 5
1. தமிழின் முதல் எழுத்து
அ) அ ஆ) ஆ இ) இ ஈ) ஈ
2. திருக்குறளின் ஆசிரியர் யார்?
அ) கம்பர்
ஆ) திருவள்ளுவர்
இ) பாரதியார்
ஈ) ஒளவையார்
3. Which is a noun? (a) run (b) Chennai (c) quickly (d) blue
4. Choose: (i) one (ii) two (iii) three
II. கோடிட்ட இடங்களை நிரப்புக. 3 x 1 = 3
5. தமிழ்நாட்டின் தலைநகரம் ______ ஆகும்.
6. ____ ஆம் ஆண்டு ____ நடந்தது.
III. பொருத்துக.
7. பொருத்துக:
1. நூல் - அ. கம்பர்
2. ஆசிரியர் - ஆ. இராமாயணம்
IV. சரியா தவறா எழுதுக.
8. பூமி உருண்டை. (True / False)
V. Answer any five of the following 5 x 2 = 10
9. What is a noun? (2)
10. Define photosynthesis in 2 marks.
VI. விரிவாக விடையளி 1 x 8 = 8
11. சுற்றுச்சூழல் பற்றி எழுதுக.
12. 2+2 =
1) 3 2) 4 3) 5 4) 6
"""


def test_paste_reads_a_state_board_paper():
    from app.papers import import_pasted
    r = import_pasted(STATE_BOARD, "ta")
    qs = r["questions"]
    assert [q["type"] for q in qs] == ["choose"] * 4 + ["blank", "blank", "match", "choose", "short", "short",
                                                         "long", "choose"]
    assert qs[1]["options"][1] == "திருவள்ளுவர்" and qs[3]["options"] == ["one", "two", "three"]
    assert qs[7]["options"] == ["சரி", "தவறு"] and qs[11]["options"] == ["3", "4", "5", "6"]
    assert qs[9]["marks"] == 2 and qs[9]["text"] == "Define photosynthesis" and qs[10]["marks"] == 8
    assert "III" not in qs[5]["text"] and "IV" not in qs[6]["text"]
    joined = " ".join(r["notes"])
    assert qs[6]["left"] == ["நூல்", "ஆசிரியர்"] and qs[6]["right"] == ["கம்பர்", "இராமாயணம்"]
    assert "12 questions" in joined and "matching item" in joined and "more than one blank" in joined
    assert "any five" in joined


# ---- match the following (round 33)
def test_match_form_expands_to_choice_questions_and_round_trips():
    from app.papers import build_paper_from_form, form_questions
    item = {"type": "match", "text": "Match the authors", "marks": 1, "left": ["Kambar", "Valluvar"],
            "right": ["Thirukkural", "Ramayanam", "Kuyil Pattu"], "correct": [1, 0]}
    p = build_paper_from_form("T", None, [item, {"type": "short", "text": "Why?", "marks": 2}], "en")
    qs = p["questions"]
    assert [q["type"] for q in qs] == ["choose", "choose", "short"]
    assert qs[0]["correct"] == 1 and qs[1]["correct"] == 0
    assert "Kambar" in qs[0]["text_en"] and p["sections"][0]["title_en"].endswith("Match the following")
    back = form_questions(p)
    assert back[0]["type"] == "match" and back[0]["left"] == ["Kambar", "Valluvar"] and back[0]["correct"] == [1, 0]
    assert back[0]["right"] == ["Thirukkural", "Ramayanam", "Kuyil Pattu"] and back[1]["type"] == "short"
    assert build_paper_from_form("T", None, back, "en")["questions"] == qs


@pytest.mark.parametrize("bad, msg", [
    ({"left": ["a"], "right": ["x", "y"], "correct": [0]}, "2 to 6 items on the left"),
    ({"left": ["a", "b", "c"], "right": ["x", "y"], "correct": [0, 1, 0]}, "3 to 6 items on the right"),
    ({"left": ["a", "b"], "right": ["x", "y"], "correct": [0, None]}, "the matching item for “b”"),
    ({"left": ["a", "b"], "right": ["x", "y"], "correct": [0, 0]}, "same match"),
    ({"left": ["a", "b"], "right": ["x", "X"], "correct": [0, 1]}, "same"),
    ({"left": ["a", "b"], "right": ["x", "y"], "correct": "01"}, "matching item for each"),
    ({"left": ["a", "b"], "right": ["x", "y"], "correct": [0, 1], "marks": True}, "whole number"),
])
def test_match_form_errors(bad, msg):
    from app.papers import build_paper_from_form, PaperError
    with pytest.raises(PaperError, match=re.escape(msg)):
        build_paper_from_form("T", None, [{"type": "match", **bad}], "en")


def test_match_pasted_tamil_and_english():
    from app.papers import import_pasted
    ta = "III. பொருத்துக. 2 x 1 = 2\n7. பொருத்துக:\n1. நூல் - ஆ. கம்பர்\n2. ஆசிரியர் - அ. இராமாயணம்\nIV. சரியா தவறா எழுதுக.\n8. பூமி உருண்டை."
    r = import_pasted(ta, "ta")
    q = r["questions"][0]
    assert q["type"] == "match" and q["left"] == ["நூல்", "ஆசிரியர்"] and q["right"] == ["இராமாயணம்", "கம்பர்"]
    assert q["correct"] == [None, None] and q["marks"] == 1
    assert any("matching item" in n for n in r["notes"]) and r["questions"][1]["type"] == "choose"
    en = ("5. Match the following:\n1. Kambar - (a) Thirukkural\n2. Valluvar - (b) Ramayanam\n"
          "Ans: 1-b, 2-a\n6. What is a noun? (2)")
    r = import_pasted(en, "en")
    assert r["questions"][0]["correct"] == [1, 0] and r["questions"][1]["type"] == "short"
    assert not any("matching" in n for n in r["notes"])


def test_round33_paste_inline_answers_numbering_and_limit():
    from app.papers import import_pasted
    r = import_pasted("Q1) What is 2+2? a) 3 b) 4 c) 5 Ans: b\nQ2) Capital of India? Ans: Delhi", "en")
    q1, q2 = r["questions"]
    assert q1["options"] == ["3", "4", "5"] and q1["correct"] == 1
    assert "Delhi" not in q2["text"] and q2["model_answer"] == "Delhi"
    q = import_pasted("Q.6 What is a noun? Ans: a naming word (2)", "en")["questions"][0]
    assert (q["text"], q["marks"], q["model_answer"]) == ("What is a noun?", 2, "a naming word")
    r = import_pasted("1. நீரின் வாய்பாடு? (அ) H2O (ஆ) CO2 விடை: அ", "ta")
    assert r["questions"][0]["correct"] == 0 and "விடை" not in r["questions"][0]["text"]
    r = import_pasted("1 What is the capital?\n2: Name a river.\n(3) Define mass.\nQuestion 4. Define atom.\n"
                      "Q.5 Define ion.\nQ. No. 6) Why?\nகேள்வி 7 ஏன்?", "en")
    assert [q["text"] for q in r["questions"]] == ["What is the capital?", "Name a river.", "Define mass.",
                                                   "Define atom.", "Define ion.", "Why?", "ஏன்?"]
    r = import_pasted("\n".join(f"{i}. Define thing {i}." for i in range(1, 71)), "en")
    assert len(r["questions"]) == 60 and "only the first 60" in r["notes"][1]
    # a continuation line that starts with a number is not a question
    r = import_pasted("1. Explain the water cycle\n2 marks are for the diagram", "en")
    assert len(r["questions"]) == 1


def test_unnumbered_paste_skips_its_heading():
    from app.papers import import_pasted
    r = import_pasted("I. Choose the correct answer. 2 x 1 = 2\nWhat is H2O?\nWhy is the sky blue?", "en")
    assert [q["text"] for q in r["questions"]] == ["What is H2O?", "Why is the sky blue?"]


# ---- round 34: the student side of teacher-made papers
def test_sixth_option_has_a_letter():
    from app.scribe_core import resolve_choice, option_letter
    opts = ["a1", "b1", "c1", "d1", "e1", "Steam engine"]
    assert option_letter(5, "en") == "F" and option_letter(5, "ta") == "ஊ"
    assert resolve_choice("F", opts) == 5 and resolve_choice("option F", opts) == 5 and resolve_choice("ஊ", opts) == 5


def test_yes_no_option_then_a_command_keeps_the_answer():
    from app.scribe_core import split_trailing_command
    assert split_trailing_command("Yes, next question.", ["yes", "no"])[0] == "Yes"
    assert split_trailing_command("no. next", ["yes", "no"])[0].startswith("no")
    assert split_trailing_command("ஆம். அடுத்த கேள்வி", ["ஆம்", "இல்லை"])[0].startswith("ஆம்")
    assert split_trailing_command("Yes, next question.")[0] == ""  # without such an option: just go on
    assert split_trailing_command("Yes. Done.", ["yes", "no"]) == ("Yes.", {"intent": "finish", "n": None})
    assert split_trailing_command("Yes. Done.") is None
    for t in ("yes next", "Yes, next", "no, next", "Yes, finish"):  # round 35: no full stop
        assert split_trailing_command(t, ["Yes", "No"])[0].lower() in ("yes", "no"), t
    for t in ("ஆம் அடுத்தது", "இல்லை அடுத்தது"):
        assert split_trailing_command(t, ["ஆம்", "இல்லை"])[0] in ("ஆம்", "இல்லை"), t
    assert split_trailing_command("yes no", ["Yes", "No"]) is None


def test_blank_whose_only_answer_is_a_command_is_refused():
    from app.papers import build_paper_from_form, PaperError
    with pytest.raises(PaperError, match="voice command"):
        build_paper_from_form("T", None, [{"type": "blank", "text": "x ____", "accept": ["next"]}], "en")
    build_paper_from_form("T", None, [{"type": "blank", "text": "x ____", "accept": ["next", "following"]}], "en")


def test_match_instruction_is_heard_once():
    from app.papers import build_paper_from_form
    p = build_paper_from_form("T", None, [{"type": "match", "text": "Match the scientists with inventions",
                                           "left": ["Edison", "Bell"], "right": ["bulb", "phone"], "correct": [0, 1]}], "en")
    assert p["questions"][0]["text_en"].startswith("Match the scientists with inventions. ")
    assert "scientists" not in p["questions"][1]["text_en"]


# ---- round 36: Tamil voice exam
@pytest.mark.parametrize("text, edit", [
    ("ரெண்டாவது sentence-ஐ delete பண்ணுங்க.", {"op": "delete", "target": 2}),
    ("ரெண்டாவது லைனை மாத்துங்க.", {"op": "replace", "target": 2}),
    ("last sentence-ஐ நீக்கிடு", {"op": "delete", "target": "last"}),
    ("ஃபர்ஸ்ட் சென்டென்ஸ் டெலீட் பண்ணு", {"op": "delete", "target": 1}),
    ("முந்தைய வாக்கியத்தை நீக்கு", {"op": "delete", "target": "last"}),
    ("இப்ப சொன்னதை நீக்கிடுங்க", {"op": "delete", "target": "last"}),
    ("வாக்கியம் இரண்டை நீக்கு", {"op": "delete", "target": 2}),
])
def test_tamil_code_mixed_edit_commands(text, edit):
    from app.scribe_core import direct_edit, parse_command
    assert direct_edit(text) == edit and parse_command(text) == edit


@pytest.mark.parametrize("text, intent", [
    ("நான் எழுதியதைப் படிங்க", "readback"), ("என் ஆன்சரை படிங்க", "readback"),
    ("நான் எந்த கேள்வியில் இருக்கேன்", "status"), ("ஐ ஆம் டன்", "finish"), ("தேர்வை முடிச்சிடலாம்", "finish"),
    ("ஆப்ஷன்ஸ் மறுபடியும் சொல்லுங்க", "repeat"),
])
def test_tamil_phrases_for_commands(text, intent):
    from app.scribe_core import parse_intent
    assert parse_intent(text, "answer")["intent"] == intent


def test_tamil_script_english_yes_no():
    from app.scribe_core import confirm_reply
    assert confirm_reply("யெஸ்")["reply"] == "yes" and confirm_reply("கரெக்ட்")["reply"] == "yes"
    assert confirm_reply("கேன்சல்")["reply"] == "no"


@pytest.mark.parametrize("answer", ["இந்த சேர்மம் நீரில் கரையும்", "இரண்டாவது வேறுபாடு காரம் லிட்மஸை மாற்றும்",
                                    "ஒளிச்சேர்க்கை என்பது தாவரங்கள் உணவு தயாரிக்கும் முறை", "டன்"])
def test_round36_answers_stay_answers(answer):
    from app.scribe_core import parse_intent, direct_edit
    assert parse_intent(answer, "answer") is None and direct_edit(answer) is None


def test_options_said_another_way():
    from app.scribe_core import resolve_choice
    o = ["0 டிகிரி", "100 டிகிரி", "50 டிகிரி", "37 டிகிரி"]
    assert resolve_choice("நூறு டிகிரி", o) == 1 and resolve_choice("நூறு", o) == 1 and resolve_choice("100", o) == 1
    assert resolve_choice("ட்ரூ", ["True", "False"]) == 0 and resolve_choice("ஃபால்ஸ்", ["True", "False"]) == 1
    assert resolve_choice("4", ["3", "4", "5", "6"]) == 1 and resolve_choice("B", o) == 1


@pytest.mark.parametrize("said,opts,want", [("ட்ரூ", ["சரி", "தவறு"], 0), ("true", ["சரி", "தவறு"], 0), ("ஃபால்ஸ்", ["சரி", "தவறு"], 1),
                                            ("கரெக்ட்", ["சரி", "தவறு"], 0), ("தவறு", ["சரி", "தவறு"], 1), ("false", ["True", "False"], 1)])
def test_round37_true_false_said_either_way(said, opts, want):
    assert resolve_choice(said, opts) == want


@pytest.mark.parametrize("said,want", [
    ("Provided the temperature stays the same, no wait, I mean provided the temperature is constant.",
     ["Provided the temperature is constant."]),
    ("Current is directly proportional to resistance, no wait, I mean current is inversely proportional to resistance.",
     ["Current is inversely proportional to resistance."]),
    ("ஒளிச்சேர்க்கை இரவில் நடக்கும் இல்ல இல்ல ஒளிச்சேர்க்கை பகலில் நடக்கும்.", ["ஒளிச்சேர்க்கை பகலில் நடக்கும்."]),
    ("There is no wait time in this reaction.", ["There is no wait time in this reaction."]),
    ("The voltage, no wait, current increases.", ["The voltage, no wait, current increases."]),  # unsure: kept as said
])
def test_round37_restart_inside_a_written_answer(said, want):
    from app.scribe_core import clean_utterance
    assert clean_utterance(said)["sentences"] == want


@pytest.mark.parametrize("said,intent", [("Actually scratch that.", "undo"), ("இந்த கேள்வியை குறி வை", "flag"),
                                         ("மறுபார்வை", "review")])
def test_round37_more_ways_to_say_commands(said, intent):
    from app.scribe_core import parse_intent
    assert parse_intent(said, "answer")["intent"] == intent


def test_round37_tens_in_options():
    from app.scribe_core import resolve_choice
    assert resolve_choice("தொண்ணூறு டிகிரி", ["45 டிகிரி", "90 டிகிரி", "180 டிகிரி"]) == 1


# ---------------------------------------------------------------- round 39: numbers 16 to 99 in words
@pytest.mark.parametrize("text,want", [
    ("go to question seventeen", ("goto", 17)),
    ("question twenty one", ("goto", 21)),
    ("question twenty-one", ("goto", 21)),
    ("கேள்வி பதினேழு", ("goto", 17)),
    ("கேள்வி இருபத்தொன்று", ("goto", 21)),
    ("கேள்வி இருபத்தி ஒன்னு", ("goto", 21)),
    ("நாற்பத்தைந்துக்கு போ", ("goto", 45)),
    ("இருபத்தி ஒன்னுக்கு போங்க", ("goto", 21)),
    ("flag question sixteen", ("flag", 16)),
])
def test_question_numbers_in_words(text, want):
    got = parse_intent(text, "answer")
    assert got and (got["intent"], got["n"]) == want


def test_numbers_in_words_pick_options():
    from app.scribe_core import resolve_choice
    assert resolve_choice("நாற்பத்தைந்து", ["35", "45", "55", "65"]) == 1
    assert resolve_choice("forty five", ["35", "45", "55", "65"]) == 1
    assert resolve_choice("forty five", ["forty five", "fifty five"]) == 0
    assert resolve_choice("45", ["forty five", "fifty five"]) == 0
    assert resolve_choice("twenty", ["20", "21"]) == 0


def test_numbers_in_an_answer_stay_an_answer():
    assert parse_intent("The answer is twenty one.") is None


def test_generated_tamil_numbers_are_real_spellings():
    from app.scribe_core import CARD, token_number
    for word, n in [("இருபத்தொன்று", 21), ("நாற்பத்தைந்து", 45), ("இருபத்திமூணு", 23), ("ஐம்பத்தாறு", 56),
                    ("தொண்ணூற்றொன்பது", 99), ("பதினேழு", 17)]:
        assert CARD[word] == n and token_number(word) == n
