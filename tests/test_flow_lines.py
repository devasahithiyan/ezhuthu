"""Round 48, item 4: Wispr Flow's line breaks are sentence breaks (the pure function, in node)."""
import json

import pytest

from app.scribe_core import clean_utterance
from tests.test_js import extract_fn, run, pytestmark  # noqa: F401


def flow(*cases):
    js = extract_fn("flowLines") + f"\nconsole.log(JSON.stringify({json.dumps(list(cases), ensure_ascii=False)}.map(flowLines)));"
    return run(js)


def test_a_list_becomes_sentences():
    got = flow("The steps are:\n1. Light absorption\n2. Water splitting\n3. Carbon fixation")[0]
    assert got == "The steps are: 1. Light absorption. 2. Water splitting. 3. Carbon fixation"
    assert len(clean_utterance(got)["sentences"]) == 3


def test_tamil_line_break_is_a_full_stop():
    assert flow("ஆக்சிஜன்\nஅடுத்த கேள்வி")[0] == "ஆக்சிஜன். அடுத்த கேள்வி"


def test_a_comma_before_the_break_is_kept():
    assert flow("first,\nsecond")[0] == "first, second"


def test_a_command_after_a_break_is_its_own_sentence():
    assert flow("Oxygen\nThank you")[0] == "Oxygen. Thank you"


def test_a_leading_break_is_dropped():
    assert flow("\nNext question")[0] == "Next question"


def test_many_breaks_make_one():
    assert flow("a\n\n\nb")[0] == "a. b"


LINES = [
    "கார்பன் டை ஆக்சைடு, இல்ல இல்ல, ஆக்சிஜன்", "Next question.", "ரெண்டாவது sentence-ஐ delete பண்ணுங்க",
    "நீக்காதீங்க", "Read my answer.", "I am done.",
    "Carbon dioxide, no wait, I mean oxygen.", "What was the question?", "Base, no, acid.",
    "Ohm's law states that current is directly proportional to voltage. The resistance stays the same.",
    "Delete the last sentence.", "No, don't delete it.", "Yes.", "a  b\t c",
]


@pytest.mark.parametrize("s", LINES)
def test_without_a_line_break_it_is_the_old_expression(s):
    import re
    assert flow(s)[0] == re.sub(r"\s+", " ", s).strip()
