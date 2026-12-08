"""The "You said / Understood as" lines on the student screen: sighted helpers see what the app made
of the words; code-mixed words are underlined. Nothing here is spoken."""
import pytest

from .conftest import begin, heard, new_exam, open_exam, speak, unique

pytestmark = pytest.mark.e2e


def understood(page):
    return page.inner_text("#understood")


def test_english_blank_and_command(new_page, base):
    ex = new_exam(base, unique("Und"))
    page = new_page()
    open_exam(page, base, ex["id"], ex["token"])
    begin(page)
    speak(page, "Carbon dioxide, no wait, I mean oxygen")
    assert "written in the blank" in understood(page)
    assert page.locator("#mixchip").is_hidden()
    assert page.locator("#heard span.mix").count() == 0
    speak(page, "next question")
    assert "Command: next question" in understood(page)
    assert page.locator("#understood-en").is_hidden()  # no gloss on an English exam
    # the understood line is for the screen only: it is never spoken
    assert not any("Understood as" in t or "Command: next question" in t for t in heard(page))
    assert page.errors == []


def test_markup_is_shown_as_text(new_page, base):
    ex = new_exam(base, unique("Und"))
    page = new_page()
    open_exam(page, base, ex["id"], ex["token"])
    begin(page)
    speak(page, "<b>x</b>")
    assert page.inner_text("#heard") == "<b>x</b>"
    assert page.locator("#heard b").count() == 0
    assert page.errors == []


def go_to_q3(page):
    speak(page, "ஆக்சிஜன்")
    speak(page, "next question")
    speak(page, "next question")


def test_tamil_exam_code_mixed_edit(new_page, base):
    ex = new_exam(base, unique("Und"), lang="ta")
    page = new_page()
    open_exam(page, base, ex["id"], ex["token"])
    begin(page)
    go_to_q3(page)
    speak(page, "Current voltage-க்கு நேர் விகிதத்தில் இருக்கும்")
    speak(page, "Resistance மாறாது")
    s = page.evaluate("window.__ezhuthu.state().answers[2].length")
    assert s == 2
    speak(page, "ரெண்டாவது sentence-ஐ delete பண்ணுங்க")
    mixed = page.locator("#heard span.mix[lang=en]").all_inner_texts()
    assert "sentence" in mixed and "delete" in mixed
    assert page.locator("#mixchip").is_visible()
    assert "வாக்கியம் 2" in understood(page)
    assert "delete sentence 2" in page.inner_text("#understood-en")
    speak(page, "நீக்காதீங்க")
    assert page.evaluate("window.__ezhuthu.state().answers[2].length") == 2
    assert page.errors == []
