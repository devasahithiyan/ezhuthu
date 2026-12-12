"""Talk written into an answer is asked about before submitting; nothing is deleted without a yes."""
import pytest

from .conftest import begin, heard, new_exam, open_exam, speak, st, unique, wait_heard

pytestmark = pytest.mark.e2e

TALK = "Have I finished writing all the answers?"


def write_answer(page):
    speak(page, "go to question 4")
    wait_heard(page, "Question 4")
    speak(page, "Plants make food using sunlight.")
    speak(page, TALK)
    return page.evaluate("window.__ezhuthu.state().answers[3]")


def test_talk_in_an_answer_is_asked_about_then_deleted_on_yes(new_page, base):
    ex = new_exam(base, unique("Screen"))
    page = new_page()
    open_exam(page, base, ex["id"], ex["token"])
    begin(page)
    ans = write_answer(page)
    assert len(ans) == 2 and "finished writing" in ans[1], ans
    n = len(heard(page))
    speak(page, "I am done")
    wait_heard(page, "Before you submit: question 4, sentence 2", since=n)
    assert not any("Finish and submit" in t for t in heard(page)[n:])
    n = len(heard(page))
    speak(page, "yes")
    wait_heard(page, "Finish and submit", since=n)
    assert page.evaluate("window.__ezhuthu.state().answers[3]") == ["Plants make food using sunlight."]
    speak(page, "no")  # keep writing; nothing was submitted
    assert st(page)["state"] == "answer"
    assert page.errors == []


def test_no_keeps_the_sentence_and_clean_answers_are_not_asked(new_page, base):
    ex = new_exam(base, unique("ScreenNo"))
    page = new_page()
    open_exam(page, base, ex["id"], ex["token"])
    begin(page)
    write_answer(page)
    n = len(heard(page))
    speak(page, "I am done")
    wait_heard(page, "Before you submit", since=n)
    speak(page, "no")
    wait_heard(page, "Finish and submit", since=n)
    assert len(page.evaluate("window.__ezhuthu.state().answers[3]")) == 2
    speak(page, "no")
    speak(page, "go to question 3")
    wait_heard(page, "Question 3")
    ex2 = new_exam(base, unique("ScreenClean"))
    p2 = new_page()
    open_exam(p2, base, ex2["id"], ex2["token"])
    begin(p2)
    speak(p2, "oxygen")
    m = len(heard(p2))
    speak(p2, "I am done")
    wait_heard(p2, "Finish and submit", since=m)
    assert not any("Before you submit" in t for t in heard(p2))
    assert page.errors == [] and p2.errors == []
