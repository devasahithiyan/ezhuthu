"""Round 57: the printable answer sheet for each student, with the name and the roll number.

Deva: "a teacher should be able to download the printable answer sheet of the student, and the answer
sheet should have the name of the student along with the roll number."
"""
import html
import json
import re

import pytest

from app import lobby
from tests.test_api import client  # noqa: F401  (the fixture)
from tests.test_sittings import PAPER, join, start_class, write


# ---------------------------------------------------------------- the roll number in a class list
@pytest.mark.parametrize("entry,want", [
    ("12 Kavin", ("Kavin", "12")), ("12. Kavin", ("Kavin", "12")), ("12) Kavin", ("Kavin", "12")),
    ("Kavin (12)", ("Kavin", "12")), ("Kavin [12]", ("Kavin", "12")), ("Kavin, 12", ("Kavin", "12")),
    ("Kavin - 21CS045", ("Kavin", "21CS045")), ("21CS045 Kavin", ("Kavin", "21CS045")),
    ("Kavin roll no 12", ("Kavin", "12")), ("Kavin roll number 12", ("Kavin", "12")), ("Kavin 12", ("Kavin", "12")),
    ("Arun Kumar 7", ("Arun Kumar", "7")), ("A1 Ravi", ("Ravi", "A1")),
    ("12 மீனா", ("மீனா", "12")), ("மீனா (12)", ("மீனா", "12")), ("அருண் குமார், 7", ("அருண் குமார்", "7")),
    ("Meena", ("Meena", "")), ("Arun Kumar", ("Arun Kumar", "")), ("மீனா", ("மீனா", "")),
    ("Meena, 10 A", ("Meena, 10 A", "")), ("10 A Meena", ("10 A Meena", "")), ("", ("", "")),
    ("12", ("", "12")), ("  12   Kavin  ", ("Kavin", "12")),
])
def test_split_roll(entry, want):
    assert lobby.split_roll(entry) == want


def test_the_class_lists_own_second_name_is_not_a_roll_number():
    roster = ["Kumar", "Kumar (2)", "Kumar (3)", "meena", "Meena (2)", "Kavin (12)"]
    assert lobby.split_roll("Kumar (2)", roster) == ("Kumar (2)", "")
    assert lobby.split_roll("Meena (2)", roster) == ("Meena (2)", "")
    assert lobby.split_roll("Kavin (12)", roster) == ("Kavin", "12")
    assert lobby.split_roll("Kumar (2)", ["Kumar (2)"]) == ("Kumar", "2")  # alone, it is a roll number


# ---------------------------------------------------------------- helpers
TA = ("ஆக்சிஜன்", None, "மின்னோட்டம் கம்பியில் பாய்கிறது.", None)
EN = ("oxygen", None, "Current flows through the wire.", None)


def one(c, student, roll="", lang="en", texts=EN, finished=True):
    s = c.post("/api/setup", json={"paper_id": PAPER, "lang": lang, "mode": "exam", "student": student, "roll": roll}).json()
    h = {"X-Session-Token": s["token"]}
    if texts is not None:
        write(c, s["id"], h, texts, finished)
    return s["id"], h


def cells(t):
    """The name box of an answer paper as {label: value}."""
    box = re.search(r'<div class="id-box">(.*?)</div></div>', t, re.S)
    assert box, "no name box"
    out = {}
    for lab, val in re.findall(r'<span class="id-l">(.*?)</span> <span class="id-v hw">(.*?)</span>', box.group(0)):
        if html.unescape(lab) not in ("Total", "மொத்தம்"):  # the total box (round 59) is tested in test_r59_teacher2
            out[html.unescape(lab)] = html.unescape(val).replace("\xa0", "")
    return out


def setup_of(m, sid):
    return json.loads((m.SESSIONS / sid / "setup.json").read_text(encoding="utf-8"))


# ---------------------------------------------------------------- one student
def test_one_student_with_a_roll_number_english(client):
    c, m = client
    sid, _ = one(c, "Meena", "12")
    cfg = setup_of(m, sid)
    assert (cfg["student"], cfg["student_name"], cfg["roll"]) == ("Meena", "Meena", "12")
    for url in (f"/sheet/{sid}", f"/print/answer-paper/{sid}"):
        t = c.get(url).text
        assert cells(t) == {"Name": "Meena", "Roll number": "12", "Date": cells(t)["Date"]}
        assert re.fullmatch(r"\d\d [A-Z][a-z]{2} \d{4}", cells(t)["Date"])
    p = c.get(f"/print/answer-paper/{sid}")
    assert p.status_code == 200 and p.headers["content-type"].startswith("text/html")
    t = p.text
    title = re.search(r"<title>(.*?)</title>", t).group(1)
    assert html.unescape(title) == "Answer sheet - Meena - 12 - Class 10 Science — model exam"
    assert "<audio" not in t and "give-in" not in t and "Suggest a mark" not in t and "<details" not in t
    assert "Current flows through the wire." in t and "oxygen" in t
    assert "print()" in t and "addEventListener" not in t  # the button only, no print window by itself
    assert "Save as PDF" in t


def test_download_opens_the_print_window_by_itself(client):
    c, m = client
    sid, _ = one(c, "Meena", "12")
    t = c.get(f"/print/answer-paper/{sid}", params={"download": 1}).text
    assert 'addEventListener("load", () => setTimeout(() => print(), 400))' in t
    assert c.get(f"/print/answer-paper/{sid}", params={"download": 2}).status_code == 422


def test_tamil_answer_sheet_keeps_tamil_text_whole(client):
    c, m = client
    sid, _ = one(c, "மீனா", "12", lang="ta", texts=TA)
    t = c.get(f"/print/answer-paper/{sid}").text
    assert t.startswith('<!doctype html><html lang="ta">') and '<meta charset="utf-8">' in t
    assert cells(t) == {"பெயர்": "மீனா", "பதிவு எண்": "12", "தேதி": cells(t)["தேதி"]}
    assert "மின்னோட்டம் கம்பியில் பாய்கிறது." in t and "ஆக்சிஜன்" in t
    title = html.unescape(re.search(r"<title>(.*?)</title>", t).group(1))
    assert title.startswith("Answer sheet - மீனா - 12 - ") and "பத்தாம் வகுப்பு" in title
    # every Tamil letter is sent as itself: no stray question marks or replacement characters
    assert "�" not in t and "??" not in re.sub(r"<script.*?</script>", "", t, flags=re.S)
    # the handwriting font has Tamil letters, and Tamil is first-choice for the name box
    css = c.get("/static/sheet.css").text + c.get("/static/style.css").text
    assert '.hw { font-family: "Kavivanar"' in css


def test_no_roll_number_leaves_a_line_and_the_setup_unchanged(client):
    c, m = client
    sid, _ = one(c, "Asha")
    cfg = setup_of(m, sid)
    assert "roll" not in cfg and "student_name" not in cfg  # setups without a roll number are as before
    got = cells(c.get(f"/print/answer-paper/{sid}").text)
    assert got["Name"] == "Asha" and got["Roll number"] == ""
    title = html.unescape(re.search(r"<title>(.*?)</title>", c.get(f"/print/answer-paper/{sid}").text).group(1))
    assert title == "Answer sheet - Asha - Class 10 Science — model exam"
    sid2, _ = one(c, "")
    assert cells(c.get(f"/print/answer-paper/{sid2}").text)["Name"] == ""
    assert "Answer sheet - No name - " in c.get(f"/print/answer-paper/{sid2}").text


def test_roll_typed_with_the_name_in_one_box(client):
    c, m = client
    sid, _ = one(c, "12 Kavin")
    assert setup_of(m, sid)["roll"] == "12" and cells(c.get(f"/sheet/{sid}").text)["Name"] == "Kavin"
    sid, _ = one(c, "Meena, 10 A")  # a class and section, not a roll number
    assert "roll" not in setup_of(m, sid) and cells(c.get(f"/sheet/{sid}").text)["Name"] == "Meena, 10 A"


def test_file_name_has_no_characters_a_file_cannot_have(client):
    c, m = client
    sid, _ = one(c, 'A/B:C*D?"<x>|', "12/A")
    title = html.unescape(re.search(r"<title>(.*?)</title>", c.get(f"/print/answer-paper/{sid}").text).group(1))
    assert not re.search(r'[\\/:*?"<>|]', title) and title.startswith("Answer sheet - A B C D x - 12 A - ")
    t = c.get(f"/print/answer-paper/{sid}").text
    assert "<x>" not in t  # the name is shown as text, never as markup


def test_print_page_refuses_what_has_no_answer_sheet(client):
    c, m = client
    assert c.get("/print/answer-paper/0123456789abcdef").status_code == 404
    assert c.get("/print/answer-paper/..%2Fsecret").status_code == 404
    assert c.get("/print/answer-paper/NOT_AN_ID").status_code == 404
    sid, _ = one(c, "Meena", "12", texts=None)  # set up, never started
    r = c.get(f"/print/answer-paper/{sid}")
    assert r.status_code == 404 and "not started" in r.json()["detail"]


def test_a_paper_still_being_written_prints_without_marks(client):
    c, m = client
    sid, _ = one(c, "Meena", "12", texts=("oxygen", None, None, None), finished=False)
    t = c.get(f"/print/answer-paper/{sid}").text
    assert cells(t)["Roll number"] == "12" and "oxygen" in t and "Marks:" not in t


# ---------------------------------------------------------------- a class and the exam list
def test_class_list_roll_numbers_on_each_sheet_and_in_the_list(client):
    c, m = client
    r = start_class(c, ["12 Kavin", "Meena (7)", "Kumar", "Kumar", "Arun Kumar"], class_name="Class 10 A")
    people = {x["student"]: x for x in r["sessions"]}
    assert list(people) == ["12 Kavin", "Meena (7)", "Kumar", "Kumar (2)", "Arun Kumar"]
    for name, x in people.items():
        sid, h = join(c, x["code"])
        write(c, sid, h, EN, True)
        x["sid"] = sid
    want = {"12 Kavin": ("Kavin", "12"), "Meena (7)": ("Meena", "7"), "Kumar": ("Kumar", ""),
            "Kumar (2)": ("Kumar (2)", ""), "Arun Kumar": ("Arun Kumar", "")}
    for name, (nm, roll) in want.items():
        got = cells(c.get(f"/print/answer-paper/{people[name]['sid']}").text)
        assert (got["Name"], got["Roll number"], got["Class"]) == (nm, roll, "Class 10 A"), name
    rows = {x["student"]: x for x in c.get("/api/sessions", params={"sitting": r["sitting"]}).json()}
    assert (rows["12 Kavin"]["name"], rows["12 Kavin"]["roll"]) == ("Kavin", "12")
    assert "roll" not in rows["Kumar (2)"] and "roll" not in rows["Arun Kumar"]
    # the whole class printed at once carries the roll numbers too
    t = c.get("/print/answer-papers", params={"sitting": r["sitting"]}).text
    assert t.count('<div class="id-box">') == 5 and '<span class="id-v hw">12</span>' in t
    # a student is still found by roll number
    assert [x["student"] for x in c.get("/api/sessions", params={"q": "12"}).json()] == ["12 Kavin"]


def test_exam_list_check_in_carries_the_roll_number(client):
    c, m = client
    ex = c.post("/api/exams", json={"paper_id": PAPER, "lang": "ta", "mode": "exam",
                                    "students": ["Kavin (12)", "மீனா", "Kumar", "Kumar"], "class_name": "Class 10 A"}).json()
    j = c.post(f"/api/exams/{ex['id']}/join", json={"student": "Kavin (12)"}).json()
    cfg = setup_of(m, j["id"])
    assert (cfg["student"], cfg["student_name"], cfg["roll"]) == ("Kavin (12)", "Kavin", "12")
    write(c, j["id"], {"X-Session-Token": j["token"]}, TA, True)
    got = cells(c.get(f"/print/answer-paper/{j['id']}").text)
    assert (got["பெயர்"], got["பதிவு எண்"], got["வகுப்பு"]) == ("Kavin", "12", "Class 10 A")
    j2 = c.post(f"/api/exams/{ex['id']}/join", json={"student": "Kumar (2)"}).json()
    assert "roll" not in setup_of(m, j2["id"])
    # an exam list with no class names: no class line ("Exam list" is not a class)
    ex2 = c.post("/api/exams", json={"paper_id": PAPER, "lang": "en", "mode": "practice", "students": []}).json()
    j3 = c.post(f"/api/exams/{ex2['id']}/join", json={"student": "Divya"}).json()
    write(c, j3["id"], {"X-Session-Token": j3["token"]}, EN, True)
    assert "Class" not in cells(c.get(f"/print/answer-paper/{j3['id']}").text)


# ---------------------------------------------------------------- the teacher page
def test_teacher_page_has_the_roll_box_and_the_download(client):
    c, m = client
    t = c.get("/teacher").text
    assert '<input id="roll" maxlength="24"' in t and 'for="roll">Roll number' in t and 'id="roll-tip"' in t
    js = c.get("/static/teacher.js").text
    assert 'roll: $("roll").value.trim()' in js
    assert "/print/answer-paper/${r.id}?download=1" in js and '"Download"' in js and "Roll number ${r.roll}" in js
    sid, _ = one(c, "Meena", "12")
    assert f'href="/print/answer-paper/{sid}?download=1"' in c.get(f"/sheet/{sid}").text


def test_roll_number_only_student_has_no_name_on_the_sheet(client):
    """Check-in by roll number only (13 Dec): a student stored as the bare number "7" shows Roll number 7
    and an empty Name on the sheet, the download and the teacher's list, never "Name: 7"."""
    c, m = client
    from tests.test_r56_exams import publish
    eid = publish(c, lang="en")["id"]
    assert c.post(f"/api/exams/{eid}/checkin", json={"said": "Roll number 7"}).json()["name"] == "7"
    j = c.post(f"/api/exams/{eid}/join", json={"student": "7"}).json()
    sid, h = j["id"], {"X-Session-Token": j["token"]}
    write(c, sid, h, EN, True)
    cfg = setup_of(m, sid)
    assert cfg["student"] == "7" and cfg["roll"] == "7" and cfg["student_name"] == ""
    for url in (f"/sheet/{sid}", f"/print/answer-paper/{sid}", f"/print/answer-paper/{sid}?download=1"):
        got = cells(c.get(url).text)
        assert got["Name"] == "" and got["Roll number"] == "7", (url, got)
    title = html.unescape(re.search(r"<title>(.*?)</title>", c.get(f"/print/answer-paper/{sid}").text).group(1))
    assert title.startswith("Answer sheet - 7 - ") and "No name" not in title
    row = next(r for r in c.get("/api/sessions").json() if r["id"] == sid)
    assert row["name"] == "" and row["roll"] == "7" and row["student"] == "7"
    # the same with a setup typed by the teacher: roll number only, no name
    sid2, _ = one(c, "", "12")
    got = cells(c.get(f"/print/answer-paper/{sid2}").text)
    assert got["Name"] == "" and got["Roll number"] == "12"
