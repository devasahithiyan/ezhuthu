"""Round 48, item 3: Fallback A (the English demo script, no Groq) on the demo stage."""
import pytest

from .conftest import begin, heard, heard_now, speak, st, wait_boot, wait_heard
from .test_demo_stage import student_frame

pytestmark = pytest.mark.e2e


def test_english_fallback_script(new_page, base):
    page = new_page()
    page.goto(f"{base}/static/demo.html?debug=1")
    page.click("#demo-en")
    page.wait_for_function("() => window.__demo && window.__demo.id")
    demo = page.evaluate("window.__demo")
    stu = student_frame(page)
    wait_boot(stu)
    begin(stu)

    speak(stu, "Carbon dioxide, no wait, I mean oxygen.")
    assert st(stu)["answers"][0] == ["oxygen."]
    assert any("Blank filled with: oxygen" in t for t in heard(stu))
    speak(stu, "Next question.")
    assert st(stu)["q"] == 1
    mark = heard_now(stu)
    speak(stu, "What was the question?")
    assert any("litmus" in t.lower() for t in heard(stu)[mark:])
    speak(stu, "Base, no, acid.")
    ch = st(stu)["choices"]
    assert ch.get("1") == 0 or ch.get(1) == 0
    assert any("You chose A: acid" in t for t in heard(stu))
    speak(stu, "Next question.")
    assert st(stu)["q"] == 2
    speak(stu, "Ohm's law states that current is directly proportional to voltage. The resistance stays the same.")
    assert len(st(stu)["answers"][2]) == 2
    mark = heard_now(stu)
    speak(stu, "Delete the last sentence.")
    assert any("Delete it?" in t for t in heard(stu)[mark:])
    mark = heard_now(stu)
    speak(stu, "No, don't delete it.")
    assert any("OK, nothing changed." in t for t in heard(stu)[mark:])
    assert len(st(stu)["answers"][2]) == 2
    mark = heard_now(stu)
    speak(stu, "Read my answer.")
    assert any("resistance stays the same" in t.lower() for t in heard(stu)[mark:])
    mark = heard_now(stu)
    speak(stu, "I am done.")
    wait_heard(stu, "You have answered 3 of 4", since=mark)
    speak(stu, "Yes.")
    page.wait_for_function("(id) => document.getElementById('teacher').src.includes('/sheet/' + id)",
                           arg=demo["id"], timeout=15_000)
    page.wait_for_function("(id) => [...document.querySelectorAll('iframe')].some(f => f.contentWindow.location.pathname.includes('/sheet/' + id))",
                           arg=demo["id"], timeout=15_000)
    teacher = next(f for f in page.frames if f"/sheet/{demo['id']}" in f.url)
    teacher.wait_for_selector("text=Answers verified", state="attached", timeout=15_000)  # under Details since round 59
    assert page.errors == []
