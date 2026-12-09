"""Round 42, item 4: help that fits the question, and the how-to-answer sentence said once per kind."""
import pytest

from .conftest import begin, heard, heard_now, new_exam, open_exam, speak, unique, wait_heard

pytestmark = pytest.mark.e2e


def test_help_fits_the_question_and_how_is_said_once_per_kind(new_page, base):
    ex = new_exam(base, unique("Helen"))
    page = new_page()
    open_exam(page, base, ex["id"], ex["token"])
    begin(page)

    # 1. help on the blank question: the short list, then the full list when asked again
    mark = heard_now(page)
    speak(page, "help")
    wait_heard(page, "word for the blank", since=mark)
    assert not any("To fix:" in t for t in heard(page)[mark:])
    mark = heard_now(page)
    speak(page, "help")
    wait_heard(page, "To fix:", since=mark)

    # 2. the first choose question says how to answer
    mark = heard_now(page)
    speak(page, "next question")
    wait_heard(page, "Say the letter", since=mark)

    # 3. coming back to the blank question: no how sentence, until "repeat" asks for it
    mark = heard_now(page)
    speak(page, "previous question")
    wait_heard(page, "Question 1", since=mark)
    assert not any("Say the word that fills the blank" in t for t in heard(page)[mark:])
    mark = heard_now(page)
    speak(page, "repeat")
    wait_heard(page, "Say the word that fills the blank", since=mark)

    # 4. the last question says how to finish
    speak(page, "question 4")
    mark = heard_now(page)
    speak(page, "next question")
    wait_heard(page, "Say 'I am done'", since=mark)

    # 5. the finish confirmation says what yes and no do
    mark = heard_now(page)
    speak(page, "I am done")
    wait_heard(page, "Say yes to submit, or no to keep writing", since=mark)
    assert page.errors == []
