"""Round 47: Flow's digit-with-ending forms, "yes, submit" in Tamil, and dashes in a blank, on real exams."""
import pytest

from .conftest import begin, heard, heard_now, new_exam, open_exam, session_row, speak, st, unique, wait_heard

pytestmark = pytest.mark.e2e


def test_tamil_flow_forms(new_page, base):
    ex = new_exam(base, unique("Flow"), lang="ta")
    page = new_page()
    open_exam(page, base, ex["id"], ex["token"])
    begin(page, "வேண்டாம்")

    mark = heard_now(page)
    speak(page, "கார்பன் டை ஆக்சைடு — இல்ல இல்ல — ஆக்சிஜன்")
    assert st(page)["answers"][0] == ["ஆக்சிஜன்."]
    assert not any("—" in t for t in heard(page)[mark:])

    speak(page, "கேள்வி 3-க்கு போங்க")
    assert st(page)["q"] == 2
    assert st(page)["answers"][0] == ["ஆக்சிஜன்."]

    speak(page, "Current voltage-க்கு நேர் விகிதத்தில் இருக்கும்.")
    speak(page, "Resistance மாறாது.")
    assert len(st(page)["answers"][2]) == 2

    since = heard_now(page)
    speak(page, "2-வது sentence-ஐ delete பண்ணுங்க")
    wait_heard(page, "நீக்கவா", since=since)
    speak(page, "ஆமாம்")
    assert len(st(page)["answers"][2]) == 1

    since = heard_now(page)
    speak(page, "முடிஞ்சது")
    wait_heard(page, "சமர்ப்பிக்கவா", since=since)
    r = heard_now(page)
    speak(page, "ஆமாம், சப்மிட் பண்ணுங்க.")
    page.wait_for_function("() => window.__ezhuthu.state().state === 'finished'")
    assert not any("சமர்ப்பிக்கவா" in t for t in heard(page)[r:])
    assert session_row(base, ex["id"])["finished"]
    assert page.errors == []


def test_english_dash_in_blank(new_page, base):
    ex = new_exam(base, unique("FlowEn"), lang="en")
    page = new_page()
    open_exam(page, base, ex["id"], ex["token"])
    begin(page, "no")
    speak(page, "Carbon dioxide—no wait—oxygen.")
    assert st(page)["answers"][0] == ["oxygen."]
    assert page.errors == []
