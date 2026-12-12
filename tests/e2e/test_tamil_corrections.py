"""Round 42, item 1: the Tamil run-sheet lines on a real Tamil exam."""
import pytest

from .conftest import begin, heard, new_exam, open_exam, session_row, speak, st, unique, wait_heard

pytestmark = pytest.mark.e2e


def test_tamil_corrections_and_colloquial_commands(new_page, base):
    ex = new_exam(base, unique("Tamil"), lang="ta")
    page = new_page()
    open_exam(page, base, ex["id"], ex["token"])
    begin(page, "வேண்டாம்")

    mark = len(heard(page))
    speak(page, "கார்பன் டை ஆக்சைடு, இல்ல இல்ல, ஆக்சிஜன்.")
    assert st(page)["answers"][0] == ["ஆக்சிஜன்."]
    assert not any("கார்பன்" in t for t in heard(page)[mark:])

    speak(page, "அடுத்த கேள்வி")
    speak(page, "ஆசிட் தான்")
    ch = st(page)["choices"]
    assert ch.get("1") == 0 or ch.get(1) == 0

    speak(page, "அடுத்த கேள்வி")
    speak(page, "Current voltage-க்கு நேர் விகிதத்தில் இருக்கும். Resistance அதிகமானால் current குறையும்.")
    assert len(st(page)["answers"][2]) == 2
    since = len(heard(page))
    speak(page, "ரெண்டாவது sentence-அ delete பண்ணுங்க")
    wait_heard(page, "நீக்கவா", since=since)
    assert len(st(page)["answers"][2]) == 2  # asked, not yet done
    speak(page, "நீக்காதீங்க")
    assert len(st(page)["answers"][2]) == 2

    since = len(heard(page))
    speak(page, "முடிஞ்சுது")
    wait_heard(page, "சமர்ப்பிக்கவா", since=since)
    speak(page, "ஆமாம்")
    page.wait_for_function("() => window.__ezhuthu.state().state === 'finished'")
    assert session_row(base, ex["id"])["finished"]

    page.goto(f"{base}/sheet/{ex['id']}")
    page.click("details.sheet-details > summary")  # the records are under Details since round 59
    body = page.inner_text("body")
    assert "கேட்டது:" in body and "இல்ல இல்ல" in body and "Answers verified" in body
    assert "ஆக்சிஜன்" in page.locator(".qp-item").first.inner_text()
    assert page.errors == []
