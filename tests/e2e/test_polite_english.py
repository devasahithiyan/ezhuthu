"""Round 48, item 1: polite English around a command (English-medium seat, no Groq)."""
import pytest

from .conftest import begin, heard, heard_now, new_exam, open_exam, session_row, speak, st, unique, wait_heard

pytestmark = pytest.mark.e2e

OHM = "Ohm's law states that current is directly proportional to voltage."


def test_politeness_is_never_written(new_page, base):
    ex = new_exam(base, unique("Polite"), lang="en")
    page = new_page()
    open_exam(page, base, ex["id"], ex["token"])
    begin(page)
    speak(page, "oxygen")
    speak(page, "Kindly go to the next question.")
    s = st(page)
    assert s["q"] == 1 and s["answers"][0] == ["oxygen."]
    speak(page, "Acid.")
    speak(page, "Next question, thank you.")
    assert st(page)["q"] == 2
    speak(page, OHM)
    speak(page, "Read my answer. Thank you.")
    assert len(st(page)["answers"][2]) == 1
    assert "Command: read my answer" in page.inner_text("#understood")
    since = heard_now(page)
    speak(page, "I'm done. Thank you.")
    wait_heard(page, "submit", since=since)
    r = heard_now(page)
    speak(page, "Yes, thank you.")
    page.wait_for_function("() => window.__ezhuthu.state().state === 'finished'")
    assert not any("submit?" in t for t in heard(page)[r:])
    assert session_row(base, ex["id"])["finished"]
    assert page.errors == []
