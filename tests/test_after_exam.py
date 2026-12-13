"""Round 40, item 3: mark paper after paper, print a whole class (answer papers and the mark list)."""
import re

from tests.test_api import client  # noqa: F401  (the fixture)
from tests.test_sittings import PAPER, join, start_class, submit, write


def class_of(c, names, submit_all=True, class_name="Class 10 A"):
    r = start_class(c, names, class_name=class_name)
    out = []
    for x in r["sessions"]:
        sid, h = join(c, x["code"])
        if submit_all:
            submit(c, sid, h)
        out.append((x["student"], sid, h))
    return r["sitting"], out


def grade(c, sid, marks):
    r = c.post(f"/api/session/{sid}/grades", json={"marks": marks})
    assert r.status_code == 200, r.text
    return r.json()


# ---------------------------------------------------------------- the sheet itself
def test_sheet_keeps_its_parts(client):
    c, m = client
    sit, people = class_of(c, ["Arun"])
    sid = people[0][1]
    t = c.get(f"/sheet/{sid}").text
    assert "Answers verified" in t and 'class="give-in"' in t and 'data-q="2"' in t
    assert 'id="give-total"' in t and 'id="join' not in t
    assert '<details class="no-print">' in t and "Answer paper as text" in t
    assert 'class="qpaper sheet-paper"' in t and "Download PDF" in t and "/teacher#results" in t
    assert 'class="qp-audio"' in t or "<audio" not in t
    # a paper still being written has no marking boxes, no next-paper line
    ses = c.post("/api/setup", json={"paper_id": PAPER, "lang": "en", "student": "W", "mode": "exam"}).json()
    write(c, ses["id"], {"X-Session-Token": ses["token"]}, finished=False)
    t2 = c.get(f"/sheet/{ses['id']}", params={"k": ses["token"]}).text
    assert "give-in" not in t2 and "next-line" not in t2 and "<details" in t2


def test_exam_record_lines_still_on_the_sheet(client):
    c, m = client
    sit, people = class_of(c, ["Arun"])
    sid, h = people[0][1], people[0][2]
    c.post(f"/api/session/{sid}/focus", headers=h, json={"left": 1, "seconds": 30})
    t = c.get(f"/sheet/{sid}").text
    assert 'class="exam-record"' in t and "Exam screen" in t


def test_next_paper_to_mark_follows_name_order_then_all_marked(client):
    c, m = client
    sit, people = class_of(c, ["Chitra", "Arun", "Bala"])
    ids = {n: s for n, s, _h in people}
    t = c.get(f"/sheet/{ids['Arun']}").text
    assert f'class="next-mark" href="/sheet/{ids["Bala"]}"' in t and "Next paper to mark: Bala" in t
    assert "(1 more in this exam)" in t
    t = c.get(f"/sheet/{ids['Bala']}").text
    assert f'href="/sheet/{ids["Chitra"]}"' in t and "Next paper to mark: Chitra" in t
    t = c.get(f"/sheet/{ids['Chitra']}").text  # the last one comes round to the first
    assert "Next paper to mark: Arun" in t
    grade(c, ids["Bala"], {"2": 1})
    t = c.get(f"/sheet/{ids['Arun']}").text
    assert "Next paper to mark: Chitra" in t and "more in this exam" not in t
    grade(c, ids["Chitra"], {"2": 2})
    t = c.get(f"/sheet/{ids['Arun']}").text
    assert "Every other paper in this exam is marked." in t and 'class="next-mark"' not in t
    assert f"/print/marks?sitting={sit}" in t
    assert t.count("Every other paper in this exam is marked.") == 1


def test_next_paper_says_so_when_someone_has_not_submitted(client):
    c, m = client
    r = start_class(c, ["Arun", "Bala"])
    sid, h = join(c, r["sessions"][0]["code"])
    submit(c, sid, h)
    grade(c, sid, {"2": 1})
    t = c.get(f"/sheet/{sid}").text
    assert "Every other paper in this exam is marked" not in t
    assert "1 paper is not submitted yet" in t and "Print the mark list" in t


def test_next_paper_without_a_class_exam_uses_the_same_paper_and_day(client):
    c, m = client
    ids = []
    for name in ("Zoya", "Abi"):
        s = c.post("/api/setup", json={"paper_id": PAPER, "lang": "en", "student": name, "mode": "exam"}).json()
        submit(c, s["id"], {"X-Session-Token": s["token"]})
        ids.append(s["id"])
    t = c.get(f"/sheet/{ids[0]}").text
    assert "Next paper to mark: Abi" in t
    other = start_class(c, ["Mala"])  # a class exam is a different group
    sid, h = join(c, other["sessions"][0]["code"])
    submit(c, sid, h)
    assert "Mala" not in c.get(f"/sheet/{ids[0]}").text
    lone = c.post("/api/setup", json={"paper_id": PAPER, "lang": "en", "student": "Solo", "mode": "practice"}).json()
    submit(c, lone["id"], {"X-Session-Token": lone["token"]})
    assert "next-line" not in c.get(f"/sheet/{lone['id']}").text  # nobody to go on to


def test_next_paper_names_are_escaped(client):
    c, m = client
    sit, people = class_of(c, ["Arun", "<b>Bold</b> & co"])
    sid = next(s for n, s, _ in people if n == "Arun")
    t = c.get(f"/sheet/{sid}").text
    assert "<b>Bold</b>" not in t and "&lt;b&gt;Bold&lt;/b&gt; &amp; co" in t


def test_the_sheet_script_has_the_enter_handler(client):
    c, m = client
    sit, people = class_of(c, ["Arun"])
    t = c.get(f"/sheet/{people[0][1]}").text
    assert 'ev.key !== "Enter"' in t and "ev.preventDefault()" in t and '.next-mark' in t
    assert "give-in" in t and "api/session/" + people[0][1] + "/grades" in t
    assert "q-set" in m.MARKING_JS and "setTimeout" in m.MARKING_JS  # Full / Zero buttons and autosave


# ---------------------------------------------------------------- print every answer paper
def test_print_all_answer_papers(client):
    c, m = client
    sit, people = class_of(c, ["Meena", "Arun", "Kavin"])
    r = start_class(c, ["Dev", "Esha"], class_name="Class 10 A")  # not submitted: one on the laptop, one not started
    join(c, r["sessions"][0]["code"])
    # make the third class exam's papers belong to another sitting: they must not appear
    for n, sid, h in people:
        grade(c, sid, {"2": 1})
    t = c.get("/print/answer-papers", params={"sitting": sit}).text
    assert t.count('class="page-break"') == 2  # three papers: two breaks
    assert t.count('class="qpaper sheet-paper"') == 3
    assert "<audio" not in t and "give-in" not in t and "give-total" not in t and "<details" not in t
    for n in ("Meena", "Arun", "Kavin"):
        assert n not in t  # no student name on a printed answer paper (13 Dec): the roll number only
    assert "Dev" not in t and "3 answer papers" in t and "Class 10 A" in t
    assert "Answers verified" not in t and "Marks: " in t and "Print / Save as PDF" in t
    assert "no recording" not in t


def test_print_all_answer_papers_names_the_students_not_submitted(client):
    c, m = client
    r = start_class(c, ["Meena", "Arun", "Kavin"])
    sid, h = join(c, r["sessions"][0]["code"])
    submit(c, sid, h)
    join(c, r["sessions"][1]["code"])
    t = c.get("/print/answer-papers", params={"sitting": r["sitting"]}).text
    assert "Not submitted: Arun (not started), Kavin (not started)" in t or "Not submitted: Arun" in t
    assert "Kavin" in t and t.count('class="page-break"') == 0 and "1 answer paper" in t


def test_print_answer_papers_needs_a_filter_and_a_good_id(client):
    c, m = client
    assert c.get("/print/answer-papers").status_code == 400
    assert c.get("/print/marks").status_code == 400
    assert c.get("/print/answer-papers", params={"sitting": "bad"}).status_code == 400
    assert c.get("/print/marks", params={"sitting": "a" * 12}).status_code == 404
    assert c.get("/print/answer-papers", params={"paper_id": PAPER}).status_code == 200  # nobody yet: still a page


def test_print_by_paper_covers_every_class_exam(client):
    c, m = client
    class_of(c, ["Meena"], class_name="A")
    class_of(c, ["Arun"], class_name="B")
    t = c.get("/print/answer-papers", params={"paper_id": PAPER}).text
    assert "Meena" not in t and "Arun" not in t and t.count('class="page-break"') == 1
    mk = c.get("/print/marks", params={"paper_id": PAPER}).text
    assert "Meena" in mk and "Arun" in mk


def test_print_papers_show_the_marks_given(client):
    c, m = client
    sit, people = class_of(c, ["Arun"])
    sid = people[0][1]
    grade(c, sid, {"2": 1.5})
    t = c.get("/print/answer-papers", params={"sitting": sit}).text
    assert "Marks: 1.5 / " in t and "2.5 / 9" in t and "Total" in t
    assert "still to mark" not in t
    sit2, p2 = class_of(c, ["Bala"], class_name="Other")
    t2 = c.get("/print/answer-papers", params={"sitting": sit2}).text
    assert "still to mark" not in t2 and "___ / " not in t2  # Bala has app marks, so a total is printed


# ---------------------------------------------------------------- the printable mark list
def test_marks_list_totals_and_notes(client):
    c, m = client
    r = start_class(c, ["Meena", "Arun", "Kavin", "Dev"], class_name="Class 10 A")
    s = r["sessions"]
    i1, h1 = join(c, s[0]["code"])
    submit(c, i1, h1)  # Meena: submitted, q3 still to mark
    i2, h2 = join(c, s[1]["code"])
    submit(c, i2, h2)
    grade(c, i2, {"2": 1.5})  # Arun: fully marked
    i3, h3 = join(c, s[2]["code"])
    write(c, i3, h3, ("oxygen", None, None, None), finished=False)  # Kavin: still writing
    # Dev never started
    t = c.get("/print/marks", params={"sitting": r["sitting"]}).text
    assert '<table class="marklist">' in t and t.count("<tr>") == 5
    rows = {re.search(r"<td>([^<]*)</td>", x).group(1): x for x in re.findall(r"<tr><td class=\"n\">.*?</tr>", t)}
    assert list(rows) == ["Arun", "Dev", "Kavin", "Meena"]
    cell = lambda row: re.findall(r"<td[^>]*>(.*?)</td>", row)
    out_of = int(cell(rows["Arun"])[-2])
    assert cell(rows["Arun"])[2:] == ["1", "0", "1.5", "0", "<b>2.5</b>", str(out_of), ""]
    assert cell(rows["Meena"])[2:] == ["1", "0", "—", "0", "<b>1</b>", str(out_of), "1 to mark"]
    assert cell(rows["Kavin"])[-1] == "not submitted yet" and cell(rows["Dev"])[-1] == "not started"
    assert "<th>Q1</th>" in t and "<th>Q4</th>" in t and "Class 10 A" in t and "4 students" in t
    assert "Print / Save as PDF" in t


def test_marks_list_escapes_and_keeps_tamil_names(client):
    c, m = client
    sit, people = class_of(c, ["மீனா", "<script>alert(1)</script>", "\"><img src=x onerror=1>"], class_name="வகுப்பு <b>10</b>")
    t = c.get("/print/marks", params={"sitting": sit}).text
    assert "மீனா" in t and "<script>alert" not in t and "&lt;script&gt;alert(1)&lt;/script&gt;" in t
    assert "<img src=x" not in t and "&lt;img src=x onerror=1&gt;" in t
    assert "வகுப்பு &lt;b&gt;10&lt;/b&gt;" in t and "<b>10</b>" not in t
    pa = c.get("/print/answer-papers", params={"sitting": sit}).text
    assert "<script>alert" not in pa and "<img src=x" not in pa and "மீனா" not in pa


# ---------------------------------------------------------------- marks.csv did not change
def test_marks_csv_is_unchanged_for_paper_and_for_all(client):
    c, m = client
    ses = c.post("/api/setup", json={"paper_id": PAPER, "lang": "en", "student": "Kavin", "mode": "practice"}).json()
    h = {"X-Session-Token": ses["token"]}
    submit(c, ses["id"], h)
    grade(c, ses["id"], {"2": 1.5})
    allv = c.get("/api/marks.csv")
    assert allv.headers["content-disposition"] == 'attachment; filename="marks_all.csv"'
    lines = allv.text.lstrip("﻿").splitlines()
    assert lines[0] == "Student,Started,Paper,Kind,Answers verified,Total,Out of,Answers still to mark"
    assert lines[1].startswith("Kavin,") and ",Practice,yes,2.5," in lines[1]
    one = c.get("/api/marks.csv", params={"paper_id": PAPER})
    assert one.headers["content-disposition"] == f'attachment; filename="marks_{PAPER}.csv"'
    head = one.text.lstrip("﻿").splitlines()[0]
    assert head.startswith("Student,Started,Paper,Kind,Answers verified,Q1,Q2,Q3,Q4,Total,Out of,Answers still to mark")
    assert ",1,0,1.5,0,2.5," in one.text
