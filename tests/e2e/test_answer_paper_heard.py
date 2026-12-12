"""Round 41, A2: the answer paper shows the words exactly as the voice app typed them, under cleaned answers."""
import pytest

from .conftest import begin, new_exam, open_exam, session_row, settle, speak, unique, wait_heard

pytestmark = pytest.mark.e2e


def test_sheet_shows_as_heard_under_a_corrected_blank_and_a_cleaned_sentence(new_page, base):
    ex = new_exam(base, unique("Hari"))
    page = new_page()
    open_exam(page, base, ex["id"], ex["token"])
    begin(page)
    speak(page, "Carbon dioxide, no wait, I mean oxygen")
    speak(page, "next question")
    speak(page, "next question")
    speak(page, "Um, Ohm's law says the current is proportional to the voltage")
    speak(page, "I am done")
    wait_heard(page, "submit")
    speak(page, "yes")
    wait_heard(page, "Exam submitted")
    assert session_row(base, ex["id"])["integrity"] is True

    page.goto(f"{base}/sheet/{ex['id']}")
    page.click("details.sheet-details > summary")  # the records are under Details since round 59
    body = page.inner_text("body")
    assert "Answers verified" in body
    assert "oxygen" in page.locator(".qp-item").first.inner_text()
    heard = page.locator(".as-heard")
    assert heard.count() == 2
    texts = heard.all_inner_texts()
    assert any("no wait" in x and x.startswith("Heard:") for x in texts)
    assert any(x.startswith("Sentence 1 as heard:") and "Um," in x for x in texts)
    assert "Nothing was added." in body
    # the lines stay inside the paper at a narrow width
    page.set_viewport_size({"width": 800, "height": 900})
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")
    assert page.errors == []
