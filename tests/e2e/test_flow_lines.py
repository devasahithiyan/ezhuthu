"""Round 48, item 4: line breaks typed by Wispr Flow become sentence breaks."""
import pytest

from .conftest import begin, new_exam, open_exam, speak, st, unique

pytestmark = pytest.mark.e2e


def test_flow_line_breaks_are_sentence_breaks(new_page, base):
    ex = new_exam(base, unique("Lines"))
    page = new_page()
    open_exam(page, base, ex["id"], ex["token"])
    begin(page)
    speak(page, "Go to question 4.")
    speak(page, "The steps are:\n1. Light absorption\n2. Water splitting\n3. Carbon fixation")
    assert st(page)["answers"][3] == ["The steps are: 1. Light absorption.", "2. Water splitting.", "3. Carbon fixation."]
    speak(page, "Go to question 1.")
    speak(page, "oxygen\nNext question")
    s = st(page)
    assert s["answers"][0] == ["oxygen."] and s["q"] == 1
    assert page.errors == []
