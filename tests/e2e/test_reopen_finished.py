"""A submitted exam that is reopened answers a key press with one true sentence."""
import pytest

from .conftest import begin, heard, heard_now, new_exam, open_exam, session_row, speak, st, wait_boot, wait_heard

pytestmark = pytest.mark.e2e


def test_reopened_submitted_exam_says_it_is_over(new_page, base):
    ex = new_exam(base)
    page = new_page()
    open_exam(page, base, ex["id"], ex["token"])
    begin(page)
    speak(page, "oxygen")
    speak(page, "I am done")
    wait_heard(page, "submit")
    speak(page, "yes")
    wait_heard(page, "Exam submitted")

    page.reload()
    wait_boot(page)
    page.wait_for_selector("#done-teacher a", state="visible")
    mark = heard_now(page)
    page.keyboard.press("Enter")
    wait_heard(page, "already over", since=mark)
    after = heard(page)[mark:]
    assert not any("welcome back" in t.lower() or "question 1" in t.lower() for t in after)
    assert st(page)["state"] == "finished"

    mark = heard_now(page)
    # the box is hidden once submitted, but Wispr can still type into it
    page.evaluate("() => { const b = document.getElementById('wispr-box'); b.value = 'oxygen'; b.dispatchEvent(new Event('input', { bubbles: true })); }")
    page.wait_for_timeout(1500)
    assert not any("welcome back" in t.lower() for t in heard(page)[mark:])
    assert session_row(base, ex["id"])["finished"]
    assert page.errors == []
