"""Round 59: the teacher side, second overhaul: one source of truth for marks, quick Full / Zero, comments,
Previous / Next student, and a clean printed answer sheet."""
import re

from tests.test_after_exam import class_of, grade
from tests.test_api import client  # noqa: F401  (the fixture)

REMOVED = ["Marked by the app", "Written by voice", "Answers verified", "Exam screen", "(said:", "Language:",
           "answered", "Records", "exam-record", "sheet-audit", "no recording", "Suggest a mark", "give-in",
           'class="en"', "Exam mode", "Practice mode"]


def box(t, q):
    return re.search(rf'<input type="number" class="give-in" data-q="{q}"[^>]*\bvalue="([^"]*)"', t).group(1)


def test_header_questions_and_total_always_agree(client):
    c, m = client
    sit, people = class_of(c, ["Arun"])
    sid = people[0][1]
    t = c.get(f"/sheet/{sid}").text
    assert "Marked by the app" not in t  # the old header line that disagreed with the boxes
    assert box(t, 0) == "1" and box(t, 1) == "0"  # the app's marks are pre-filled in the boxes
    assert 'id="give-total">1 / 9<' in t and 'id="give-done">3<' in t and "of 4 questions marked" in t
    # the teacher disagrees with the app on question 1: box, total and count all follow
    r = grade(c, sid, {"0": 0, "2": 1.5, "3": 4})
    t = c.get(f"/sheet/{sid}").text
    assert box(t, 0) == "0" and box(t, 2) == "1.5" and box(t, 3) == "4"
    assert f'id="give-total">{r["total"]:g} / 9<' in t and r["total"] == 5.5 and r["marked"] == r["count"] == 4
    assert r["per"] == {"0": 0, "1": 0, "2": 1.5, "3": 4}
    assert "(all marked)" in t
    # an emptied box falls back to the app's mark, and the answer says so
    r = grade(c, sid, {"0": None})
    assert r["per"]["0"] == 1 and r["total"] == 6.5


def test_quick_buttons_and_autosave_are_on_every_question(client):
    c, m = client
    sit, people = class_of(c, ["Arun"])
    t = c.get(f"/sheet/{people[0][1]}").text
    assert len(re.findall(r'class="q-set" data-q="\d" data-v="0"', t)) == 4
    assert re.findall(r'class="q-set" data-q="(\d)" data-v="(\d)"', t)[0] == ("0", "1")
    assert 'data-q="3" data-v="5"' in t  # Full marks is the question's own maximum
    assert 'step="0.5"' in t and "setTimeout" in m.MARKING_JS and "All changes saved" in t


def test_comments_round_trip_and_marks_api_stays_compatible(client):
    c, m = client
    sit, people = class_of(c, ["Arun"])
    sid = people[0][1]
    url = f"/api/session/{sid}/grades"
    assert c.post(url, json={"marks": {"2": 1}}).status_code == 200  # the old request shape
    r = c.post(url, json={"comments": {"2": "  Good  start,  add the unit. "}})
    assert r.status_code == 200 and r.json()["total"] == 2
    t = c.get(f"/sheet/{sid}").text
    assert 'class="cmt-in" data-q="2" maxlength="300" value="Good start, add the unit."' in t
    assert box(t, 2) == "1"
    grade(c, sid, {"2": 2})  # saving a mark keeps the comment
    assert "Good start, add the unit." in c.get(f"/sheet/{sid}").text
    c.post(url, json={"comments": {"2": ""}})  # an empty comment removes it
    assert "Good start" not in c.get(f"/sheet/{sid}").text
    assert c.post(url, json={"comments": {"9": "x"}}).status_code == 400
    assert c.post(url, json={"comments": {"0": "x" * 301}}).status_code == 400
    assert c.post(url, json={"marks": {"2": 2.25}}).status_code == 400
    assert c.post(url, json={"marks": {"2": 3}}).status_code == 400  # more than the question's marks
    assert c.post(url, json={}).status_code == 200


def test_previous_and_next_student(client):
    c, m = client
    sit, people = class_of(c, ["Chitra", "Arun", "Bala"])
    ids = {n: s for n, s, _h in people}
    a = c.get(f"/sheet/{ids['Arun']}").text
    assert "nav-prev" not in a and f'class="leave nav-next" href="/sheet/{ids["Bala"]}"' in a and "Student 1 of 3" in a
    b = c.get(f"/sheet/{ids['Bala']}").text
    assert f'class="leave nav-prev" href="/sheet/{ids["Arun"]}"' in b and f'href="/sheet/{ids["Chitra"]}"' in b
    z = c.get(f"/sheet/{ids['Chitra']}").text
    assert "nav-next" not in z and "Student 3 of 3" in z
    assert 'a.leave' in m.MARKING_JS  # leaving saves first


def test_details_hold_the_records_on_the_sheet(client):
    c, m = client
    sit, people = class_of(c, ["Arun"])
    t = c.get(f"/sheet/{people[0][1]}").text
    body = t.split('<details class="sheet-details"', 1)[1]
    assert "Answers verified" in body and "Answer paper as text" in body
    assert "Answers verified" not in t.split('<details class="sheet-details"', 1)[0]


def test_the_printed_sheet_has_only_the_answers(client):
    c, m = client
    sit, people = class_of(c, ["12 Arun"])
    sid = people[0][1]
    grade(c, sid, {"2": 1.5})
    for url in (f"/print/answer-paper/{sid}", f"/print/answer-papers?sitting={sit}"):
        t = c.get(url).text
        paper = t[t.index('<main class="qpaper sheet-paper">'):]
        for bad in REMOVED:
            assert bad not in paper, (url, bad)
        assert "Answer sheet" in paper and "Marks: 1.5 / 2" in paper and "Total" in paper and "/ 9" in paper and "(A) acid" in paper
        assert "[2]" in paper and "oxygen" in paper and "Current flows." in paper
        assert 'id="give' not in paper and "<audio" not in paper and "<details" not in paper
        assert "நாம்" not in paper  # the question is shown in the exam's language only
    one = c.get(f"/print/answer-paper/{sid}").text
    head = one.split('<main class="qpaper sheet-paper">')[0]
    assert "no-print-head" in head and "Print / Save as PDF" in head and "@media print" not in one  # screen-only helpers sit outside the sheet
    assert "fonts.googleapis" not in one  # nothing from the internet


def test_the_printed_sheet_of_a_paper_not_yet_marked_shows_no_total(client):
    c, m = client
    sit, people = class_of(c, ["Arun"])
    t = c.get(f"/print/answer-paper/{people[0][1]}").text
    assert "to mark" not in t and "Total" in t


def test_total_box_in_the_header_blank_when_nothing_is_marked(client):
    from tests.test_sittings import join, start_class, write
    c, m = client
    r = start_class(c, ["Dev"])
    sid, h = join(c, r["sessions"][0]["code"])
    write(c, sid, h, ("oxygen", None, None, None), finished=False)
    t = c.get(f"/print/answer-paper/{sid}").text
    assert '<span class="id-l">Total</span> <span class="id-v hw">___ / 9</span>' in t
    assert 'class="cp-opts"' in t and "(A) acid" in t
    sit, people = class_of(c, ["Arun"])
    t = c.get(f"/print/answer-paper/{people[0][1]}").text
    assert '<span class="id-v hw">1 / 9</span>' in t
    grade(c, people[0][1], {"2": 2, "3": 5})
    assert '<span class="id-v hw">8 / 9</span>' in c.get(f"/print/answer-paper/{people[0][1]}").text
