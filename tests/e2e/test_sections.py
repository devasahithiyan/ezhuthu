"""'Go to section B' / 'பகுதி ஆ' (13 Dec): the section's first question, with its heading said again."""
import pytest

from .conftest import PAPER, begin, heard, new_exam, open_exam, speak, unique, wait_heard

pytestmark = pytest.mark.e2e


def q_index(page):
    return page.evaluate("window.__ezhuthu.state().q")


def first_of(page, sec):
    return page.evaluate(f"window.__ezhuthu.state().paper.questions.findIndex(q => q.section === '{sec}')")


def test_go_to_section_english(new_page, base):
    ex = new_exam(base, unique("Sec"), lang="en")
    page = new_page()
    open_exam(page, base, ex["id"], ex["token"])
    begin(page)
    n = len(heard(page))
    speak(page, "go to section C")
    wait_heard(page, "Section C", since=n)
    assert q_index(page) == first_of(page, "C")
    n = len(heard(page))
    speak(page, "section a")
    wait_heard(page, "Section A", since=n)
    assert q_index(page) == 0
    n = len(heard(page))
    speak(page, "go to section F")  # this paper has no section F: said so, nothing moves, nothing written
    wait_heard(page, "There is no section F", since=n)
    assert q_index(page) == 0
    assert page.evaluate("window.__ezhuthu.state().answers[0]") == []
    assert page.errors == []


def test_go_to_section_tamil(new_page, base):
    ex = new_exam(base, unique("Sec"), lang="ta")
    page = new_page()
    open_exam(page, base, ex["id"], ex["token"])
    begin(page)
    speak(page, "ஆ பகுதிக்குப் போ")
    page.wait_for_function(f"window.__ezhuthu.state().q === {first_of(page, 'B')}")
    assert page.errors == []
