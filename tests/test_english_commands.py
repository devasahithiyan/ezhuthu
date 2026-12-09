"""Round 48, item 3: common Indian-English command forms work without Groq. No bare "finished"/"completed"."""
import pytest

from app.scribe_core import direct_edit, has_content_words, parse_intent


def intent(s, state="answer"):
    it = parse_intent(s, state)
    return it["intent"] if it else None


@pytest.mark.parametrize("s", ["I've finished.", "I have finished the exam.", "I've completed the exam.",
                               "I'd like to submit."])
def test_finish(s):
    assert intent(s) == "finish"


@pytest.mark.parametrize("s", ["Read what I've written.", "Could you read what I've written?", "Can you read it back?"])
def test_readback(s):
    assert intent(s) == "readback"


@pytest.mark.parametrize("s", ["Speak slowly.", "Slow down.", "Speak a little slower.", "Can you speak a bit slower?"])
def test_slower(s):
    assert intent(s) == "slower"


@pytest.mark.parametrize("s", ["Speed up.", "Speak a bit faster."])
def test_faster(s):
    assert intent(s) == "faster"


@pytest.mark.parametrize("s", ["Go to 3.", "Go to number 3.", "Go to Q3.", "Q3.", "Q.3"])
def test_goto_3(s):
    assert parse_intent(s, "answer") == {"intent": "goto", "n": 3}


def test_delete_sentence_number():
    assert direct_edit("Delete sentence number 2.") == {"op": "delete", "target": 2}


@pytest.mark.parametrize("s", ["Number 3.", "It is finished.", "The reaction is completed.",
                               "The water slowly evaporates.", "q = 3", "Finished.", "Completed."])
def test_still_answer_text(s):
    assert parse_intent(s, "answer") is None


def test_contraction_fragments_are_not_fillers():
    assert has_content_words("I'll go with D")
