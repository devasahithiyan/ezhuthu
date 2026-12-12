"""Round 45, item 5: teacher screen-reader basics, calmer paste notes, and the 1366x768 answer-papers list.

1366x768 measurement (a timed exam, a 30-character student name, the #results table):
  before any CSS change: table-wrap scrollWidth 1177 > clientWidth 1130 (the test failed; the Delete button sat off the visible table)
  after: scrollWidth 1130 == clientWidth 1130, no sideways scroll (after the `@media (min-width: 901px)` rule in teacher.css)
"""
import httpx
import pytest

from .conftest import begin, new_exam, open_exam, open_more, speak, unique

pytestmark = pytest.mark.e2e

PERFECT = """1. Which gas do plants take in from the air? (1 mark)
(a) oxygen (b) carbon dioxide (c) nitrogen (d) hydrogen
Ans: b
2. The capital of Tamil Nadu is ______ . (1 mark)
Ans: Chennai
3. What is photosynthesis? (2 marks)
"""


def test_dialog_is_named_by_its_title_and_body(new_page, base):
    name = unique("Dlg")
    ex = new_exam(base, name)
    s = new_page()
    open_exam(s, base, ex["id"], ex["token"])
    begin(s)
    speak(s, "oxygen")
    t = new_page()
    t.goto(f"{base}/teacher#results")
    open_more(t, name).locator(f'[aria-label="Pause the exam of {name}"]').click()
    t.wait_for_selector("#dlg-ok", state="visible")
    assert t.evaluate("document.getElementById('dlg').getAttribute('aria-labelledby')") == "dlg-h"
    assert t.evaluate("document.getElementById('dlg').getAttribute('aria-describedby')") == "dlg-body"
    assert t.errors == []


def test_paper_card_buttons_name_their_paper(new_page, base):
    title = unique("Card paper")
    body = {"title": title, "minutes": 10, "text": "What is an atom? | 2 | a small particle"}
    r = httpx.post(base + "/api/papers", json=body, timeout=15)
    assert r.status_code == 200, r.text
    t = new_page()
    t.goto(f"{base}/teacher#papers")
    t.get_by_role("button", name=f"Edit {title}").wait_for()
    assert t.get_by_role("button", name=f"Use {title} for an exam").count() == 1
    assert t.get_by_role("button", name=f"Delete {title}").count() == 1
    assert t.errors == []


def test_a_perfect_paste_does_not_cry_wolf(new_page, base):
    t = new_page()
    t.goto(f"{base}/teacher#papers")
    t.click("#new-paper")
    t.check('input[name=plang][value=en]')
    t.click("#paste-toggle")
    t.fill("#ppastetext", PERFECT)
    t.click("#pfrompaste")
    t.wait_for_function("() => document.getElementById('pmsg').textContent.includes('We found 3 questions')")
    txt = t.inner_text("#pmsg")
    assert "A few still need" not in txt
    assert "3 questions were found" in txt
    assert t.errors == []


def test_answer_papers_list_fits_1366x768(new_page, base):
    name = "N" * 30
    ex = new_exam(base, name)
    s = new_page()
    open_exam(s, base, ex["id"], ex["token"])
    begin(s)
    speak(s, "oxygen")
    t = new_page()
    t.set_viewport_size({"width": 1366, "height": 768})
    t.goto(f"{base}/teacher#results")
    open_more(t, name)
    btn = t.locator(f'[aria-label="Delete the answer paper of {name}"]')
    btn.wait_for(state="visible")
    m = t.evaluate("() => { const w = document.querySelector('#view-results .table-wrap'); return [w.scrollWidth, w.clientWidth]; }")
    print("table-wrap scrollWidth/clientWidth:", m)
    assert m[0] <= m[1] + 1, m
    assert btn.bounding_box()["x"] + btn.bounding_box()["width"] <= 1366
    assert t.errors == []
