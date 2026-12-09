"""Round 42, item 1: the run-sheet lines as a contract. If a parser change would break the demo, this fails."""
import pytest

from app.scribe_core import (blank_answer, clean_utterance, confirm_reply, direct_edit, parse_intent,
                             resolve_choice_any)

OPTS = ["அமிலம்", "காரம்", "உப்பு", "நீர்"]
ALT = ["acid", "base", "salt", "water"]


@pytest.mark.parametrize("said,want", [
    ("கார்பன் டை ஆக்சைடு, இல்ல இல்ல, ஆக்சிஜன்", "ஆக்சிஜன்"),
    ("கார்பன் டை ஆக்சைடு, இல்ல இல்ல, ஆக்சிஜன்.", "ஆக்சிஜன்."),
    ("கார்பன் டை ஆக்சைடு. இல்ல இல்ல, ஆக்சிஜன்.", "ஆக்சிஜன்."),
    ("கார்பன் டை ஆக்சைடு இல்ல இல்ல ஆக்சிஜன்", "ஆக்சிஜன்"),
    ("Carbon dioxide, இல்ல இல்ல, oxygen", "oxygen"),
    ("பசுங்கணிகம், மைட்டோகாண்ட்ரியா இல்ல", "பசுங்கணிகம்"),
])
def test_blank_corrections(said, want):
    assert blank_answer(said) == want


def test_a_lone_negation_stays_as_said():
    assert "மைட்டோகாண்ட்ரியா" in blank_answer("மைட்டோகாண்ட்ரியா இல்ல")


@pytest.mark.parametrize("said,want", [
    ("Acid தான்", 0), ("ஆசிட் தான்", 0), ("ஆசிட்", 0), ("அசிட்", 0), ("அமிலம்", 0), ("அ", 0), ("பேஸ்", 1),
    ("வாட்டர்", 3),
])
def test_choice_words(said, want):
    assert resolve_choice_any(said, OPTS, ALT) == want


@pytest.mark.parametrize("said", [
    "ரெண்டாவது sentence-ஐ delete பண்ணுங்க", "ரெண்டாவது sentence-அ delete பண்ணுங்க",
    "ரெண்டாவது sentence ஐ delete பண்ணுங்க", "ரெண்டாவது சென்டென்ஸை டிலீட் பண்ணுங்க",
])
def test_delete_second_sentence(said):
    assert direct_edit(said) == {"op": "delete", "target": 2}


def test_lone_filler_is_not_an_edit():
    assert direct_edit("அ") is None
    assert direct_edit("அ delete") is None


@pytest.mark.parametrize("said", ["நீக்காதீங்க", "நீக்க வேண்டாம்", "டெலீட் பண்ணாதீங்க"])
def test_delete_confirm_no(said):
    assert confirm_reply(said, "delete")["reply"] == "no"


@pytest.mark.parametrize("said", ["முடிஞ்சது", "முடிஞ்சுது", "முடிந்தது", "முடிஞ்சிடுச்சு"])
def test_finish_spellings(said):
    assert parse_intent(said, "answer")["intent"] == "finish"


def test_finish_word_inside_an_answer_stays_text():
    assert parse_intent("வேலை முடிஞ்சுது", "answer") is None
    assert parse_intent("ஒளிச்சேர்க்கை பகலில் முடிஞ்சுது.", "answer") is None


@pytest.mark.parametrize("said", ["ஆமாம்", "ஆமா.", "ஆமாங்க", "முடிஞ்சுது"])
def test_finish_confirm_yes(said):
    assert confirm_reply(said, "finish")["reply"] == "yes"


def test_next_question():
    assert parse_intent("அடுத்த கேள்வி", "answer")["intent"] == "next"


def test_q3_sentences():
    one = clean_utterance("Current voltage-க்கு நேர் விகிதத்தில் இருக்கும். Resistance அதிகமானால் current குறையும்.")
    assert len(one["sentences"]) == 2
    # documented: without any punctuation it is one sentence, so say it in two holds
    two = clean_utterance("Current voltage-க்கு நேர் விகிதத்தில் இருக்கும் Resistance அதிகமானால் current குறையும்")
    assert len(two["sentences"]) == 1


# round 44: spellings Flow may use on stage
@pytest.mark.parametrize("said", ["ரெண்டாவது sentence-ஐ டெலிட் பண்ணுங்க.", "ரெண்டாவது சென்டென்ஸ டிலிட் பண்ணுங்க",
                                  "ரெண்டாவது sentence-ஐ டிலிட் பண்ணுங்க"])
def test_delete_short_i_spellings(said):
    assert direct_edit(said) == {"op": "delete", "target": 2}


@pytest.mark.parametrize("said", ["நீக்காதிங்க", "நீக்காதிங்க.", "டெலிட் பண்ணாதிங்க"])
def test_delete_confirm_no_short_i(said):
    assert confirm_reply(said, "delete")["reply"] == "no"


def test_delete_confirm_yes_short_i():
    assert confirm_reply("டெலிட் பண்ணுங்க", "delete")["reply"] == "yes"


def test_acid_with_e():
    assert resolve_choice_any("ஏசிட் தான்", OPTS, ALT) == 0
