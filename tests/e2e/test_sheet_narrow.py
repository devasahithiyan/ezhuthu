"""Round 47, item 4: the marking band takes less of a narrow answer-paper pane."""
import pytest

from .conftest import begin, new_exam, open_exam, speak, unique, wait_heard

pytestmark = pytest.mark.e2e


def test_give_bar_is_compact_on_a_narrow_pane(new_page, base):
    ex = new_exam(base, unique("Narrow"))
    page = new_page()
    open_exam(page, base, ex["id"], ex["token"])
    begin(page)
    speak(page, "oxygen")
    speak(page, "I am done")
    wait_heard(page, "submit")
    speak(page, "yes")
    wait_heard(page, "Exam submitted")

    t = new_page()
    t.set_viewport_size({"width": 540, "height": 600})
    t.goto(f"{base}/sheet/{ex['id']}")
    t.wait_for_selector(".give-bar")
    h = t.evaluate("document.querySelector('.give-bar').getBoundingClientRect().height")
    print("give-bar height at 540x600:", h)
    assert h <= 80
    assert t.evaluate("getComputedStyle(document.querySelector('.give-bar')).position") == "sticky"
    assert t.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1")

    t.fill('.give-in[data-q="2"]', "1")
    t.press('.give-in[data-q="2"]', "Enter")
    t.wait_for_function("document.getElementById('give-msg').textContent.includes('Saved question 3')")

    t.set_viewport_size({"width": 1242, "height": 698})
    assert t.evaluate("getComputedStyle(document.getElementById('give-msg')).fontSize") == "18px"
    assert t.errors == []
