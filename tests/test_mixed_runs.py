"""Which words of a heard line are in the other script than the exam's language (shown underlined
on screen). Run in node; skipped when node is not installed."""
import json

import pytest

from tests.test_js import extract, pytestmark, run  # noqa: F401  (pytestmark skips without node)


def runs(text, lang):
    js = extract("scriptRuns") + f"console.log(JSON.stringify(scriptRuns({json.dumps(text, ensure_ascii=False)}, {json.dumps(lang)})));"
    return run(js)


def flagged(text, lang):
    return [r["t"] for r in runs(text, lang) if r["other"]]


def test_english_words_inside_tamil_are_flagged():
    assert flagged("ரெண்டாவது sentence-ஐ delete பண்ணுங்க", "ta") == ["sentence", "delete"]


def test_plain_english_on_an_english_exam_flags_nothing():
    assert flagged("Carbon dioxide, no wait, I mean oxygen.", "en") == []


def test_tamil_words_inside_english_are_flagged():
    assert flagged("The answer is ஆக்சிஜன் I think", "en") == ["ஆக்சிஜன்"]


def test_digits_and_punctuation_are_never_flagged():
    assert flagged("2, 3! (4) ... ?", "ta") == []
    assert flagged("2, 3! (4) ... ?", "en") == []


def test_runs_rebuild_the_original_text():
    t = "Current voltage-க்கு நேர் விகிதம், 5 ohm."
    assert "".join(r["t"] for r in runs(t, "ta")) == t


def test_markup_is_just_text_in_the_runs():
    assert "".join(r["t"] for r in runs("<b>x</b>", "en")) == "<b>x</b>"
