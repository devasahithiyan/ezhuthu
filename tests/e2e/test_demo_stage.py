"""The one-click demo stage (/static/demo.html): a student pane and a teacher pane on one page."""
import time

import pytest

from .conftest import FAST, begin, new_exam, session_row, settle, speak, unique, wait_boot, wait_heard

pytestmark = pytest.mark.e2e


class FramePage:
    """The student frame, used like a page: the frame's own calls, the keyboard from the page."""

    def __init__(self, page, frame):
        self._page, self._frame = page, frame
        self.keyboard = page.keyboard

    def __getattr__(self, name):
        return getattr(self._frame, name)


def student_frame(page):
    page.wait_for_function("() => { const f = document.getElementById('student'); return f && f.src.includes('session='); }")
    # the src is set before the frame has navigated, so wait for the frame itself to reach the exam
    deadline = time.time() + 15
    while True:
        fr = next((f for f in page.frames if "session=" in f.url), None)
        if fr or time.time() > deadline:
            break
        page.wait_for_timeout(100)
    assert fr, "student frame never reached the exam page"
    fr.wait_for_load_state("domcontentloaded")
    return FramePage(page, fr)


def test_demo_stage_runs_a_whole_exam(new_page, base):
    page = new_page()
    page.goto(f"{base}/static/demo.html?debug=1")
    page.click("#demo-en")
    page.wait_for_function("() => window.__demo && window.__demo.id")
    demo = page.evaluate("window.__demo")
    row = session_row(base, demo["id"])
    assert row and row["student"] == "Demo student"
    assert f"session={demo['id']}" in page.get_attribute("#student", "src")
    assert page.get_attribute("#teacher", "src").endswith(f"/teacher?only={demo['id']}#live")

    stu = student_frame(page)
    wait_boot(stu)
    begin(stu)
    speak(stu, "oxygen")
    speak(stu, "I am done")
    wait_heard(stu, "submit")
    speak(stu, "yes")
    page.wait_for_function("(id) => document.getElementById('teacher').src.includes('/sheet/' + id)",
                           arg=demo["id"], timeout=15_000)
    page.wait_for_function("(id) => [...document.querySelectorAll('iframe')].some(f => f.contentWindow.location.pathname.includes('/sheet/' + id))",
                           arg=demo["id"], timeout=15_000)
    teacher = next(f for f in page.frames if f"/sheet/{demo['id']}" in f.url)
    teacher.wait_for_selector("text=Answers verified", state="attached", timeout=FAST)  # the records sit under Details since round 59
    assert "Answer paper ready" in page.inner_text("#demo-status")

    page.reload()
    page.wait_for_function("() => window.__demo && window.__demo.id")
    assert page.evaluate("window.__demo.id") == demo["id"]
    assert page.errors == []


def test_demo_teacher_pane_shows_only_the_demo_exam(new_page, base):
    other = new_exam(base, unique("Other"))
    page = new_page()
    page.goto(f"{base}/static/demo.html?debug=1")
    page.click("#demo-en")
    page.wait_for_function("() => window.__demo && window.__demo.id")
    t = page.frame_locator("#teacher")
    t.locator(".live-card").first.wait_for()
    text = t.locator("#live").inner_text()
    assert "Demo student" in text and other["student"] not in text
    assert t.locator(".live-card").count() == 1
