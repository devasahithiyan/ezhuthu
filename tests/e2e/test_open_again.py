"""Round 42, item 5: the teacher opens a one-student exam again with one click and a confirm."""
import pytest

from .conftest import begin, new_exam, open_exam, open_more, speak, st, unique, wait_boot, wait_heard

pytestmark = pytest.mark.e2e


def test_open_again_continues_the_exam(new_page, base):
    name = unique("Again")
    ex = new_exam(base, name)
    old = new_page()
    open_exam(old, base, ex["id"], ex["token"])
    begin(old)
    speak(old, "oxygen")
    assert st(old)["answers"][0] == ["oxygen."]

    t = new_page()
    t.goto(f"{base}/teacher#results")
    open_more(t, name)  # "Open again" sits in the row's More menu since round 59
    btn = t.locator(f'[aria-label="Open the exam of {name} again on this computer"]')
    btn.wait_for(state="visible")
    btn.click()
    t.wait_for_selector("#dlg-ok", state="visible")
    t.click("#dlg-ok")
    t.wait_for_function("location.search.includes('session=')", timeout=20_000)
    t.goto(t.url + "&debug=1")
    wait_boot(t)
    assert st(t)["answers"][0] == ["oxygen."]

    # the old tab can no longer save
    speak(old, "next question")
    wait_heard(old, "opened on another computer")
    assert t.errors == [] and old.errors == []


def test_no_button_for_a_finished_paper(new_page, base):
    name = unique("Finished")
    ex = new_exam(base, name)
    page = new_page()
    open_exam(page, base, ex["id"], ex["token"])
    begin(page)
    speak(page, "oxygen")
    speak(page, "I am done")
    wait_heard(page, "submit")
    speak(page, "yes")
    wait_heard(page, "Exam submitted")
    t = new_page()
    t.goto(f"{base}/teacher#results")
    t.locator("#rows tr", has_text=name).wait_for(state="visible")
    assert t.locator(f'[aria-label="Open the exam of {name} again on this computer"]').count() == 0
    assert t.errors == []
