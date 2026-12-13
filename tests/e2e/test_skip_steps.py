"""Skip (13 Dec, the demo has no 4 minutes): a button and the word 'skip' move the exam list on at once;
the check-in itself cannot be skipped."""
import re

import pytest

from .conftest import FAST, PAPER, api, heard, wait_boot, wait_heard
from .test_roll_only import only_exam, say  # noqa: F401

pytestmark = pytest.mark.e2e


def state(page):
    return page.evaluate("document.body.dataset.state")


def test_skip_button_and_word_walk_from_the_check_in_to_the_exam(new_page, base, only_exam):
    page = new_page()
    page.goto(f"{base}/?debug=1")
    page.wait_for_url("**/exams*")
    page.keyboard.press("x")
    wait_heard(page, "Press the number of your exam")
    # one exam open: the button can pick it
    page.wait_for_selector("#skip:visible")
    page.click("#skip")
    wait_heard(page, "say your roll number")
    assert page.locator("#skip").is_hidden()          # the check-in cannot be skipped
    page.fill("#said", "skip")                        # and the word does not skip it either
    page.wait_for_timeout(1500)
    assert state(page) == "name"
    say(page, "seven", "Roll number 7. Is that right?")
    page.click("#skip")                               # accepts the roll number
    wait_heard(page, "Welcome, roll number 7")
    page.click("#skip")                               # skips the sound check
    wait_heard(page, "Here is your exam")
    page.fill("#said", "skip")                        # the word, from the instructions: straight into the exam
    page.wait_for_url(re.compile(r".*[?&]session=[0-9a-f]+.*"), timeout=30_000)
    wait_boot(page)
    assert page.errors == []
