"""After submitting, the student's screen hands the computer back to the teacher."""
import pytest

from .conftest import begin, heard, new_exam, open_exam, speak, unique, wait_heard

pytestmark = pytest.mark.e2e


def test_teacher_link_after_submit(new_page, base):
    ex = new_exam(base, unique("Done"))
    page = new_page()
    open_exam(page, base, ex["id"], ex["token"])
    begin(page)
    assert page.locator("#done-teacher").is_hidden()
    speak(page, "oxygen")
    speak(page, "I am done")
    wait_heard(page, "submit")
    speak(page, "yes")
    wait_heard(page, "Exam submitted")
    link = page.locator("#done-teacher a")
    assert link.is_visible()
    assert link.get_attribute("href") == "/teacher#exam"
    assert page.locator("#reset").is_hidden()
    assert any("tell your teacher" in t for t in heard(page))
    # a reload of the finished exam still shows the way back
    page.reload()
    page.wait_for_selector("#done-teacher a", state="visible")
    assert page.errors == []
