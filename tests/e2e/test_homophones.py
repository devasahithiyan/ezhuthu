"""A word the speech engine heard wrongly ("ice" for "eyes", owner's test, 13 Dec): the spelled read-back lets the
student catch it, spelling the word corrects it, and the check before submit may ask "did you mean ...?"."""
import json

import pytest

from .conftest import begin, heard, new_exam, open_exam, speak, unique, wait_heard

pytestmark = pytest.mark.e2e


def start(new_page, base, lang="en"):
    ex = new_exam(base, unique("Hom"), lang=lang)
    page = new_page()
    open_exam(page, base, ex["id"], ex["token"])
    begin(page)
    return page


def answers(page, q=0):
    """The saved sentences, lower case and without the final full stop the app adds."""
    return [a.lower().rstrip(".") for a in page.evaluate(f"window.__ezhuthu.state().answers[{q}]")]


def test_a_one_word_answer_is_read_back_with_its_letters(new_page, base):
    page = start(new_page, base)
    speak(page, "ice")
    wait_heard(page, "Spelled: I, C, E")
    assert answers(page) == ["ice"], answers(page)


def test_saying_the_letters_corrects_the_word(new_page, base):
    page = start(new_page, base)
    speak(page, "ice")
    for said in ("E Y E S", "no, e, y, e, s", "e-y-e-s"):
        speak(page, said)
        assert answers(page) == ["eyes"], (said, answers(page))
        wait_heard(page, "Spelled: E, Y, E, S")
        speak(page, "ice")
    assert page.errors == []


def test_ordinary_words_and_sentences_are_not_taken_for_spelling(new_page, base):
    page = start(new_page, base)
    speak(page, "oxygen")
    assert answers(page) == ["oxygen"]
    speak(page, "a b")  # two letters: still spelling (a two-letter word is possible)
    assert answers(page) == ["ab"]


def test_did_you_mean_before_submit_replaces_the_word_on_yes(new_page, base):
    page = start(new_page, base)
    speak(page, "ice")
    text = page.evaluate("window.__ezhuthu.state().answers[0][0]")
    page.route("**/api/session/*/screen", lambda route: route.fulfill(
        status=200, content_type="application/json",
        body=json.dumps([{"q": 1, "n": 1, "text": text, "kind": "mishear", "heard": "ice", "alt": "eyes"}])))
    n = len(heard(page))
    speak(page, "I am done")
    wait_heard(page, "I heard 'ice'. Did you mean 'eyes'?", since=n)
    n = len(heard(page))
    speak(page, "yes")
    wait_heard(page, "Finish and submit", since=n)
    assert answers(page) == ["eyes"], answers(page)
    assert page.errors == []


def test_did_you_mean_no_keeps_the_word(new_page, base):
    page = start(new_page, base)
    speak(page, "ice")
    text = page.evaluate("window.__ezhuthu.state().answers[0][0]")
    page.route("**/api/session/*/screen", lambda route: route.fulfill(
        status=200, content_type="application/json",
        body=json.dumps([{"q": 1, "n": 1, "text": text, "kind": "mishear", "heard": "ice", "alt": "eyes"}])))
    n = len(heard(page))
    speak(page, "I am done")
    wait_heard(page, "Did you mean 'eyes'?", since=n)
    n = len(heard(page))
    speak(page, "no")
    wait_heard(page, "Finish and submit", since=n)
    assert page.evaluate("window.__ezhuthu.state().answers[0]") == [text]
