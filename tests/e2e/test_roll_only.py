"""Check-in by roll number only (13 Dec): a student with no class list says "seven" on the exam list,
is called "roll number 7" (never a name), writes the exam, and the teacher's list and the downloaded
answer sheet show Roll number 7 with an empty Name, never "Name: 7"."""
import re

import pytest

from .conftest import FAST, PAPER, api, begin, heard, speak, st, wait_boot, wait_heard

pytestmark = pytest.mark.e2e


@pytest.fixture
def only_exam(base):
    """One open English exam with no class list; whatever else was open is opened again afterwards."""
    was = [e["id"] for e in api(base, "GET", "/api/exams").json()]
    for i in was:
        api(base, "POST", f"/api/exams/{i}/open", json={"open": False})
    ex = api(base, "POST", "/api/exams", json={"paper_id": PAPER, "mode": "exam", "lang": "en", "students": []}).json()
    yield ex
    api(base, "DELETE", f"/api/exams/{ex['id']}")
    for i in was:
        api(base, "POST", f"/api/exams/{i}/open", json={"open": True})


def say(page, text, expect, timeout=FAST * 2):
    n = len(heard(page))
    page.fill("#said", text)
    wait_heard(page, expect, timeout=timeout, since=n)


def test_roll_number_only_student_from_check_in_to_the_answer_sheet(new_page, base, only_exam):
    page = new_page()
    page.goto(f"{base}/?debug=1")
    page.wait_for_url("**/exams*")
    page.keyboard.press("x")
    wait_heard(page, "Press the number of your exam")
    say(page, "one", "say your roll number")
    say(page, "seven", "Roll number 7. Is that right?")  # a number in words, as Wispr Flow may type it
    say(page, "yes", "Welcome, roll number 7")
    say(page, "testing the sound", "I heard: testing the sound")
    say(page, "yes", "Here is your exam")
    page.fill("#said", "start")
    page.wait_for_url(re.compile(r".*[?&]session=[0-9a-f]+.*"), timeout=30_000)
    wait_boot(page)
    sid = re.search(r"session=([0-9a-f]+)", page.url).group(1)
    begin(page)  # the exam page works for a student with no name
    speak(page, "oxygen")
    assert st(page)["answers"][0] and "oxygen" in st(page)["answers"][0][0].lower()
    assert not any(re.search(r"\bname\b", line, re.I) for line in heard(page)), "the student was asked for or called by a name"
    assert page.errors == []

    row = next(r for r in api(base, "GET", "/api/sessions?limit=1000").json() if r["id"] == sid)
    assert row["student"] == "7" and row["roll"] == "7" and row["name"] == ""

    # the teacher's list: "Roll number 7" as the student, not a blank name and not a bare "7"
    t = new_page()
    t.goto(f"{base}/teacher#results")
    link = t.locator(f'#rows a[href="/sheet/{sid}"]')
    link.wait_for()
    tr = link.locator("xpath=ancestor::tr")
    assert tr.locator(".c-who .who").inner_text().strip() == "Roll number 7"
    assert tr.locator(".roll-line").count() == 0  # said once, not twice
    assert link.get_attribute("aria-label") == "Open the answer paper of Roll number 7"
    dl = tr.locator(f'a[href="/print/answer-paper/{sid}?download=1"]')
    assert dl.get_attribute("aria-label") == "Download the answer sheet of Roll number 7 as a PDF"
    assert t.errors == []

    # the downloaded answer sheet: Roll number 7, and an empty Name to write on
    s = new_page()
    s.goto(f"{base}/print/answer-paper/{sid}?download=1")
    assert s.locator(".id-roll .id-v").inner_text().strip() == "7"
    assert s.locator(".id-name .id-v").inner_text().strip() == ""
    assert "No name" not in s.title() and s.title().startswith("Answer sheet - 7 - ")
