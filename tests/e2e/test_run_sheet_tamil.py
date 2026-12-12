"""Round 42, item 2: the whole Tamil finale run-sheet in the one-click demo stage."""
import json

import pytest

from .conftest import FAST, begin, heard, speak, st, wait_boot, wait_heard
from .test_demo_stage import student_frame

pytestmark = pytest.mark.e2e

PREFS = "ezhuthu:prefs:demo student"


def test_tamil_run_sheet_in_the_demo_stage(new_page, base):
    page = new_page()
    page.goto(f"{base}/static/demo.html?debug=1")
    # leftovers of an earlier rehearsal: the demo must not inherit them
    page.evaluate("([k]) => localStorage.setItem(k, JSON.stringify({ practiced: false, rate: 0.8 }))", [PREFS])
    page.click("#demo-ta")
    page.wait_for_function("() => window.__demo && window.__demo.id")
    demo = page.evaluate("window.__demo")

    stu = student_frame(page)
    wait_boot(stu)
    begin(stu, "வேண்டாம்")
    assert not any("பயிற்சி வேண்டுமா" in t for t in heard(stu))
    assert json.loads(page.evaluate("([k]) => localStorage.getItem(k)", [PREFS])) == {"practiced": True}

    # Q1: the correction is understood, the blank holds the last word
    speak(stu, "கார்பன் டை ஆக்சைடு, இல்ல இல்ல, ஆக்சிஜன்.")
    assert "கோடிட்ட" in stu.inner_text("#understood")
    assert stu.locator("#mixchip").is_hidden()
    assert st(stu)["answers"][0] == ["ஆக்சிஜன்."]
    # Q2: "Acid" picks the first option, and the mixed-language chip lights
    speak(stu, "அடுத்த கேள்வி")
    speak(stu, "Acid தான்")
    assert st(stu)["choices"].get("1") == 0 or st(stu)["choices"].get(1) == 0
    assert stu.locator("#mixchip").is_visible()
    # Q3: two holds, one sentence each
    speak(stu, "அடுத்த கேள்வி")
    speak(stu, "Current voltage-க்கு நேர் விகிதத்தில் இருக்கும்.")
    speak(stu, "Resistance மாறாது.")
    assert len(st(stu)["answers"][2]) == 2
    # delete the second sentence: asked first, and "நீக்காதீங்க" keeps both
    speak(stu, "ரெண்டாவது sentence-ஐ delete பண்ணுங்க")
    wait_heard(stu, "நீக்கவா")
    speak(stu, "நீக்காதீங்க")
    assert len(st(stu)["answers"][2]) == 2
    # finish
    speak(stu, "முடிஞ்சது")
    wait_heard(stu, "சமர்ப்பிக்கவா")
    speak(stu, "ஆமாம்")
    page.wait_for_function("(id) => document.getElementById('teacher').src.includes('/sheet/' + id)",
                           arg=demo["id"], timeout=15_000)
    page.wait_for_function("(id) => [...document.querySelectorAll('iframe')].some(f => f.contentWindow.location.pathname.includes('/sheet/' + id))",
                           arg=demo["id"], timeout=15_000)
    teacher = next(f for f in page.frames if f"/sheet/{demo['id']}" in f.url)
    teacher.wait_for_selector("text=Answers verified", state="attached", timeout=FAST)  # the records sit under Details since round 59
    assert "கேட்டது:" in teacher.content()
    assert page.errors == []
