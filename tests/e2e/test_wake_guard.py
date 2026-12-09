"""Round 43, item 1 (student page): after the computer slept past the deadline, nothing is submitted
until the exam computer has been asked."""
import time

import pytest

from .conftest import begin, new_exam, open_exam, session_row, speak, st, unique

pytestmark = pytest.mark.e2e


def test_waking_past_the_deadline_waits_for_the_exam_computer(new_page, base):
    ex = new_exam(base, unique("Wake"))
    page = new_page()
    open_exam(page, base, ex["id"], ex["token"])
    begin(page)
    speak(page, "oxygen")

    page.evaluate("() => { const S = window.__ezhuthu.state(); S.clockOk = true; S.tickAt = Date.now() - 900000; S.deadline = Date.now() - 600000; }")
    time.sleep(1.5)
    assert st(page)["state"] != "finished"
    assert not any("Time is up" in t for t in page.evaluate("window.__spoken || []"))

    page.wait_for_function("() => { const S = window.__ezhuthu.state(); return S.deadline > Date.now() + 60000 && !S.clockStale; }", timeout=15_000)
    assert not session_row(base, ex["id"])["finished"]
    assert st(page)["state"] != "finished"
    assert not any("Time is up" in t for t in page.evaluate("window.__spoken || []"))
    assert page.errors == []
