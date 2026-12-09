"""Round 45, item 1: a mark typed on the answer paper is saved, or visibly not saved, when the teacher leaves at once."""
import re

import pytest

from .conftest import api, begin, new_exam, open_exam, speak, unique, wait_heard

pytestmark = pytest.mark.e2e


def submitted(new_page, base):
    ex = new_exam(base, unique("Mark"))
    s = new_page()
    open_exam(s, base, ex["id"], ex["token"])
    begin(s)
    speak(s, "oxygen")
    speak(s, "I am done")
    wait_heard(s, "submit")
    speak(s, "yes")
    wait_heard(s, "Exam submitted")
    return ex["id"]


def test_typed_mark_survives_back(new_page, base):
    sid = submitted(new_page, base)
    t = new_page()
    t.goto(f"{base}/sheet/{sid}")
    t.locator('.give-in[data-q="2"]').fill("1")  # no blur: the link click does it
    t.locator(".no-print-head a", has_text="Back to answer papers").click()
    t.wait_for_url("**/teacher*")
    assert re.search(r'data-q="2"[^>]*\bvalue="1"', api(base, "GET", f"/sheet/{sid}").text)
    assert t.errors == []


def test_failed_save_keeps_the_teacher_on_the_paper(new_page, base):
    sid = submitted(new_page, base)
    t = new_page()
    t.goto(f"{base}/sheet/{sid}")
    t.route("**/grades", lambda r: r.fulfill(status=500, json={"detail": "test failure"}))
    t.locator('.give-in[data-q="3"]').fill("2")
    t.locator(".no-print-head a", has_text="Back to answer papers").click()
    t.wait_for_function("() => document.getElementById('give-msg').textContent.includes('NOT saved')")
    assert "/sheet/" in t.url
    assert t.errors == []


def test_unsaved_mark_is_guarded_on_leaving(new_page, base):
    sid = submitted(new_page, base)
    t = new_page()
    t.goto(f"{base}/sheet/{sid}")
    guard = "() => { const e = new Event('beforeunload', {cancelable: true}); window.dispatchEvent(e); return e.defaultPrevented; }"
    t.locator('.give-in[data-q="2"]').fill("0.5")
    assert t.evaluate(guard) is True
    t.keyboard.press("Tab")
    t.wait_for_function("() => document.getElementById('give-msg').textContent.includes('Saved question 3')")
    assert t.evaluate(guard) is False
    assert t.errors == []
