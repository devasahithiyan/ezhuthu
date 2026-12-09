"""Round 48, item 2: a 4,500-character English dictation is saved, and the exam can be submitted."""
import pytest

from .conftest import api, begin, heard, heard_now, new_exam, open_exam, session_row, speak, st, unique, wait_heard

pytestmark = pytest.mark.e2e

EN = "Photosynthesis is the process by which green plants make their own food using sunlight, water and carbon dioxide. "
TEXT = (EN * 50)[:4500].strip()


def test_one_long_dictation_does_not_stop_saving(new_page, base):
    ex = new_exam(base, unique("Long"))
    page = new_page()
    open_exam(page, base, ex["id"], ex["token"])
    begin(page)
    speak(page, "Go to question 3.")
    mark = heard_now(page)
    speak(page, TEXT, timeout=60_000)
    assert len(st(page)["answers"][2]) == 40
    page.wait_for_timeout(1500)  # let the save go out
    assert not any("Could not save" in t for t in heard(page)[mark:])
    speak(page, "I am done.")
    wait_heard(page, "submit")
    speak(page, "Yes.")
    page.wait_for_function("() => window.__ezhuthu.state().state === 'finished'", timeout=30_000)
    for _ in range(40):
        if session_row(base, ex["id"]).get("finished"):
            break
        page.wait_for_timeout(250)
    assert session_row(base, ex["id"])["finished"]
    sheet = api(base, "GET", f"/sheet/{ex['id']}?k={ex['token']}").text
    assert "carbon dioxide" in sheet
    assert page.errors == []
