"""Round 59: marking in the browser: Full / Zero, autosave with a visible Saved state, comments, Next student,
the records under Details, and the "More" menu on the answer papers list."""
import re

import pytest

from .conftest import begin, new_exam, open_exam, speak, unique, wait_heard

pytestmark = pytest.mark.e2e


def submitted(new_page, base, name=None):
    ex = new_exam(base, name or unique("Mark"))
    s = new_page()
    open_exam(s, base, ex["id"], ex["token"])
    begin(s)
    speak(s, "oxygen")
    speak(s, "I am done")
    wait_heard(s, "submit")
    speak(s, "yes")
    wait_heard(s, "Exam submitted")
    return ex["id"]


def saved(t, text):
    t.wait_for_function("(x) => document.getElementById('give-msg').textContent.includes(x)", arg=text)


def test_full_and_zero_buttons_save_and_update_the_total(new_page, base):
    sid = submitted(new_page, base)
    t = new_page()
    t.goto(f"{base}/sheet/{sid}")
    assert t.locator("#give-total").inner_text().startswith("1 / ")  # the app's mark for the blank is already in
    t.locator('.q-set[data-q="3"][data-v="5"]').click()
    saved(t, "Saved question 4")
    assert t.locator('.give-in[data-q="3"]').input_value() == "5"
    assert t.locator("#give-total").inner_text() == "6 / 9"
    t.locator('.q-set[data-q="3"][data-v="0"]').click()
    saved(t, "Saved question 4. Total 1 / 9")
    t.reload()
    assert t.locator('.give-in[data-q="3"]').input_value() == "0" and t.locator("#give-total").inner_text() == "1 / 9"
    assert t.errors == []


def test_typing_saves_by_itself_and_shows_saved(new_page, base):
    sid = submitted(new_page, base)
    t = new_page()
    t.goto(f"{base}/sheet/{sid}")
    assert t.locator("#give-msg").inner_text() == "All changes saved"
    t.locator('.give-in[data-q="2"]').fill("1.5")  # no blur, no Enter
    saved(t, "Saved question 3")
    assert t.locator("#give-total").inner_text() == "2.5 / 9"
    t.locator('.give-in[data-q="2"]').fill("2.25")
    t.keyboard.press("Tab")
    saved(t, "halves allowed")
    assert t.locator("#give-total").inner_text() == "2.5 / 9"  # the bad value was not saved
    assert t.errors == []


def test_a_comment_is_saved_and_comes_back(new_page, base):
    sid = submitted(new_page, base)
    t = new_page()
    t.goto(f"{base}/sheet/{sid}")
    t.locator('#q2 .cmt summary').click()
    t.locator('.cmt-in[data-q="2"]').fill("Name the law, then give the formula.")
    saved(t, "Saved the comment for question 3")
    t.reload()
    assert t.locator('.cmt-in[data-q="2"]').input_value() == "Name the law, then give the formula."
    assert t.locator("#q2 .cmt").get_attribute("open") is not None  # a question with a comment shows it
    assert t.errors == []


def test_next_student_saves_first_and_records_sit_under_details(new_page, base):
    a, b = submitted(new_page, base), submitted(new_page, base)
    t = new_page()
    t.goto(f"{base}/sheet/{a}")
    assert not t.locator("details.sheet-details").evaluate("d => d.open")
    assert not t.get_by_text("Answers verified").first.is_visible()
    t.locator("details.sheet-details > summary").click()
    assert t.get_by_text("Answers verified").first.is_visible()
    t.locator('.give-in[data-q="2"]').fill("1")  # not saved yet when the link is clicked
    nav = t.locator("a.nav-next, a.nav-prev").first
    nav.click()
    t.wait_for_url(re.compile(r"/sheet/(?!%s)" % a))
    t.goto(f"{base}/sheet/{a}")
    assert t.locator('.give-in[data-q="2"]').input_value() == "1"
    assert t.errors == []


def test_more_menu_on_the_answer_papers_list(new_page, base):
    name = unique("Menu")
    submitted(new_page, base, name)
    t = new_page()
    t.goto(f"{base}/teacher#results")
    t.fill("#find", name)
    row = t.locator("#rows tr", has_text=name)
    row.wait_for()
    delete = row.get_by_role("button", name=f"Delete the answer paper of {name}")
    assert not delete.is_visible()  # a rare action is not on the row
    row.locator("summary").click()
    assert delete.is_visible()
    t.keyboard.press("Escape")
    assert not delete.is_visible()
    assert t.errors == []
