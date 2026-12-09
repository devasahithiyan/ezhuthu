"""Round 46, item 1: "Read this paper aloud" on the answer paper (the e2e server has no server voice, so the
speech goes to window.__spoken through the stub)."""
import pytest

from .conftest import api, begin, new_exam, open_exam, speak, unique, wait_heard

pytestmark = pytest.mark.e2e


def submitted_exam(base, new_page):
    ex = new_exam(base, unique("Read"))
    page = new_page()
    open_exam(page, base, ex["id"], ex["token"])
    begin(page)
    speak(page, "Carbon dioxide, no wait, I mean oxygen")
    speak(page, "I am done")
    wait_heard(page, "submit")
    speak(page, "yes")
    wait_heard(page, "Exam submitted")
    return ex


def spoken(t):
    return t.evaluate("window.__spoken")


def test_reads_the_paper_in_order_and_never_by_itself(new_page, base):
    ex = submitted_exam(base, new_page)
    t = new_page()
    t.goto(f"{base}/sheet/{ex['id']}")
    assert t.locator("#read-bar").is_hidden()
    t.wait_for_timeout(1000)
    assert t.evaluate("window.__spoken.length") == 0
    t.click("#read-aloud")
    t.wait_for_function("document.getElementById('read-at').textContent.includes('Finished reading')", timeout=30_000)
    said = spoken(t)
    want = ["Answer paper.", "Question 1.", "Answer: oxygen.", "Heard: Carbon dioxide, no wait, I mean oxygen", "End of the answer paper."]
    at = -1
    for w in want:
        at = next(i for i in range(at + 1, len(said)) if said[i] == w)
    assert t.inner_text("#read-aloud") == "Read this paper aloud"
    assert t.errors == []


def test_stop_and_next(new_page, base):
    ex = submitted_exam(base, new_page)
    t = new_page()
    t.goto(f"{base}/sheet/{ex['id']}")
    t.evaluate("() => { speechSynthesis.speak = (u) => { window.__spoken.push(u.text); window.__held = u; }; }")
    t.click("#read-aloud")
    t.wait_for_function("window.__spoken.length >= 1")
    assert t.inner_text("#read-aloud") == "Stop reading"
    t.click("#read-next")
    t.wait_for_function("/question 1 of/.test(document.getElementById('read-at').textContent)")
    t.keyboard.press("Escape")
    t.wait_for_function("document.getElementById('read-aloud').textContent === 'Read this paper aloud'")
    assert t.inner_text("#read-at").startswith("Stopped at")
    n = t.evaluate("window.__spoken.length")
    t.wait_for_timeout(1500)
    assert t.evaluate("window.__spoken.length") == n
    assert t.errors == []


def test_marking_still_works_next_to_it(new_page, base):
    ex = submitted_exam(base, new_page)
    t = new_page()
    t.goto(f"{base}/sheet/{ex['id']}")
    t.fill('.give-in[data-q="2"]', "1")
    t.keyboard.press("Enter")
    t.wait_for_function("document.getElementById('give-msg').textContent.includes('Saved question 3')")
    assert t.locator("#read-aloud").count() == 1
    assert t.errors == []


def test_no_horizontal_scroll_with_the_bar_shown(new_page, base):
    ex = submitted_exam(base, new_page)
    t = new_page()
    t.goto(f"{base}/sheet/{ex['id']}")
    t.set_viewport_size({"width": 800, "height": 900})
    t.click("#read-aloud")
    t.wait_for_function("document.getElementById('read-bar').hidden === false")
    assert t.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")
    t.keyboard.press("Escape")
    assert t.errors == []
