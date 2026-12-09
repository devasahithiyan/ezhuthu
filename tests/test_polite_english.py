"""Round 48, item 1: polite English around a command is never written as the answer."""
import pytest

from app.scribe_core import (blank_answer, clean_utterance, confirm_reply, direct_edit, is_chatter,
                             parse_intent, split_trailing_command, trace_check)

NEXT = {"intent": "next", "n": None}


@pytest.mark.parametrize("s", [
    "Kindly go to the next question.", "Just go to the next question.", "And go to the next question.",
    "Then go to the next question.", "Actually go to the next question.", "Ok then go to the next question.",
    "Ma'am go to the next question.", "I'd like to go to the next question.", "Proceed to the next question.",
])
def test_lead_in_talk_is_not_written(s):
    assert split_trailing_command(s) == ("", NEXT)


def test_excuse_me_read_my_answer():
    lead, it = split_trailing_command("Excuse me, read my answer.")
    assert lead == "" and it["intent"] == "readback"


@pytest.mark.parametrize("s,want", [
    ("Next question. Thank you.", "next"), ("Next question, thank you.", "next"),
    ("Next question, thank you ma'am.", "next"), ("Next question. Thank you so much.", "next"),
    ("Next question. Thanks.", "next"),
    ("Read my answer. Thank you.", "readback"), ("Kindly read my answer.", "readback"),
    ("Just read my answer.", "readback"),
    ("Kindly repeat the question.", "repeat"), ("Repeat the question, thank you.", "repeat"),
    ("I'm done. Thank you.", "finish"), ("I am done, thank you.", "finish"),
])
def test_parse_intent_ignores_politeness(s, want):
    it = parse_intent(s, "answer")
    assert it and it["intent"] == want


def test_goto_with_ma_am():
    assert parse_intent("Go to question 3, ma'am.", "answer") == {"intent": "goto", "n": 3}


def test_answer_then_command_then_thanks():
    assert split_trailing_command("Oxygen. Next question. Thank you.") == ("Oxygen.", NEXT)


def test_direct_edit_with_thanks():
    assert direct_edit("Delete the last sentence. Thank you.") == {"op": "delete", "target": "last"}


@pytest.mark.parametrize("s,want", [
    ("Yes, thank you.", "yes"), ("Yes. Thank you.", "yes"), ("Yes, thank you ma'am.", "yes"),
    ("No, thank you.", "no"), ("Thank you.", "unclear"), ("Yes, thank you, but wait", "unclear"),
])
def test_finish_reply(s, want):
    assert confirm_reply(s, "finish")["reply"] == want


@pytest.mark.parametrize("raw,want", [("Oxygen, thank you.", "Oxygen"), ("Oxygen. Thank you.", "Oxygen.")])
def test_blank_answer_drops_thanks(raw, want):
    out = blank_answer(raw)
    assert out == want
    assert trace_check(raw, out)[0] is True


def test_still_answer_text():
    assert split_trailing_command("Ohm next question") == ("Ohm", NEXT)
    assert split_trailing_command("Just Ohm next question")[0] == "Just Ohm"
    assert parse_intent("Thank you.") is None
    assert is_chatter("Thank you.")
    assert len(clean_utterance("Photosynthesis happens in leaves. Thank you.")["sentences"]) == 2


def test_drop_thanks_leaves_pure_thanks():
    from app.scribe_core import drop_thanks
    assert drop_thanks("Thank you.") == "Thank you."
    assert drop_thanks("Next question. Thank you.").strip() == "Next question."
