"""Round 48, item 3: Indian-English command forms in the English-medium seat (no Groq)."""
import pytest

from .conftest import begin, new_exam, open_exam, session_row, speak, st, unique, wait_heard, heard_now

pytestmark = pytest.mark.e2e


def test_indian_english_commands(new_page, base):
    ex = new_exam(base, unique("Cmds"), lang="en")
    page = new_page()
    open_exam(page, base, ex["id"], ex["token"])
    begin(page)
    speak(page, "Go to Q3.")
    assert st(page)["q"] == 2
    assert "Command: go to question 3" in page.inner_text("#understood")
    speak(page, "Ohm's law states that current is directly proportional to voltage.")
    speak(page, "Speak slowly.")
    assert "Command: speak slower" in page.inner_text("#understood")
    assert len(st(page)["answers"][2]) == 1
    speak(page, "Read what I've written.")
    assert "Command: read my answer" in page.inner_text("#understood")
    since = heard_now(page)
    speak(page, "I've finished.")
    wait_heard(page, "submit", since=since)
    speak(page, "Yes.")
    page.wait_for_function("() => window.__ezhuthu.state().state === 'finished'")
    assert session_row(base, ex["id"])["finished"]
    assert page.errors == []
