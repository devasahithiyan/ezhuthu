"""A whole exam day through the real page: what a student does, what they hear, what the teacher gets.
The teacher side is driven only through the API, /join and /sheet."""
import csv
import io

import pytest

from .conftest import (FAST, api, begin, heard, heard_now, new_exam, open_exam, session_row, settle, speak, st, unique,
                       wait_heard)

pytestmark = pytest.mark.e2e

SHORT = "Ohm's law says the current through a conductor is proportional to the voltage across it"
LONG = "Photosynthesis is the process by which green plants make food using sunlight water and carbon dioxide"


def answer_paper(page):
    """Q1 blank, Q2 choice, Q3 short, Q4 long."""
    speak(page, "oxygen")
    speak(page, "next question")
    speak(page, "acid")
    speak(page, "next question")
    speak(page, SHORT)
    speak(page, "next question")
    speak(page, LONG)


def submit(page):
    speak(page, "I am done")
    wait_heard(page, "submit")
    speak(page, "yes")


def csv_rows(base):
    text = api(base, "GET", "/api/marks.csv").content.decode("utf-8")
    assert text.startswith("﻿")
    return list(csv.DictReader(io.StringIO(text.lstrip("﻿"))))


def test_timed_exam_start_to_submit_and_marking(new_page, base):
    name = unique("Meena")
    ex = new_exam(base, name)
    page = new_page()
    open_exam(page, base, ex["id"], ex["token"])
    begin(page)
    answer_paper(page)
    s = st(page)
    assert s["q"] == 3 and s["choices"].get("1") == 0 or s["choices"].get(1) == 0
    submit(page)
    wait_heard(page, "Exam submitted")
    page.wait_for_function("() => window.__ezhuthu.state().state === 'finished'")
    row = session_row(base, ex["id"])
    assert row["finished"] and row["integrity"] is True and row["answered"] == 4

    page.goto(f"{base}/sheet/{ex['id']}")
    assert "Answers verified" in page.content()
    inputs = page.locator(".give-in[data-q]")
    assert inputs.count() == 4
    for q, v in (("2", "2"), ("3", "4")):
        box = page.locator(f'.give-in[data-q="{q}"]')
        with page.expect_response(lambda r: "/grades" in r.url and r.request.method == "POST"):
            box.fill(v)
            box.dispatch_event("change")
    page.wait_for_function("() => document.getElementById('give-total').textContent.trim().startsWith('8')")
    mine = [r for r in csv_rows(base) if r["Student"] == name]
    assert len(mine) == 1 and mine[0]["Total"] == "8" and mine[0]["Out of"] == "9"


def test_pause_and_resume(new_page, base):
    ex = new_exam(base)
    page = new_page()
    open_exam(page, base, ex["id"], ex["token"])
    begin(page)
    mark = heard_now(page)
    api(base, "POST", f"/api/session/{ex['id']}/pause")
    wait_heard(page, "paused the exam", since=mark)  # the page checks the clock every 5 s
    assert st(page)["paused"] is True
    speak(page, "oxygen")
    assert st(page)["answers"][0] == []
    mark = heard_now(page)
    api(base, "POST", f"/api/session/{ex['id']}/resume")
    wait_heard(page, "started again", since=mark)
    assert st(page)["paused"] is False
    speak(page, "oxygen")
    assert st(page)["answers"][0] == ["oxygen"] or any("oxygen" in a.lower() for a in st(page)["answers"][0])


def test_reload_mid_exam_keeps_answers_and_wake_key_is_not_an_answer(new_page, base):
    ex = new_exam(base)
    page = new_page()
    open_exam(page, base, ex["id"], ex["token"])
    begin(page)
    speak(page, "oxygen")
    speak(page, "next question")
    assert st(page)["q"] == 1
    # let the server have the position before the tab goes
    page.wait_for_function("async () => (await (await fetch(location.pathname.replace(/[^/]*$/, '') + 'api/session/' + new URL(location.href).searchParams.get('session'), { headers: { 'X-Session-Token': new URL(location.href).searchParams.get('k') } })).json()).q === 1")
    page.reload()
    page.wait_for_function("window.__ezhuthu !== undefined && window.__ezhuthu.state().paper !== null")
    # the key that wakes the page types into the box, as Wispr would
    page.keyboard.press("b")
    wait_heard(page, "Welcome back")
    settle(page)
    page.wait_for_timeout(1500)
    s = st(page)
    assert s["choices"].get("1") is None and s["choices"].get(1) is None
    assert s["answers"][1] == [] and s["answers"][0], "the first answer is kept, the wake key is not an answer"
    assert page.input_value("#wispr-box") == ""
    speak(page, "acid")
    s = st(page)
    assert s["choices"].get("1") == 0 or s["choices"].get(1) == 0


def test_submit_while_offline_is_sent_when_back_online(new_page, base):
    ex = new_exam(base)
    page = new_page()
    open_exam(page, base, ex["id"], ex["token"])
    begin(page)
    speak(page, "oxygen")
    speak(page, "I am done")
    wait_heard(page, "submit")
    page.route("**/api/session", lambda route: route.abort())
    speak(page, "yes")
    wait_heard(page, "not submitted yet")
    assert st(page)["submitPending"] is True
    assert not session_row(base, ex["id"]).get("finished")
    page.unroute("**/api/session")
    wait_heard(page, "Exam submitted", timeout=12_000)
    page.wait_for_function("() => !window.__ezhuthu.state().submitPending", timeout=12_000)
    assert session_row(base, ex["id"])["finished"]


def test_whole_class_with_join_codes(new_page, base):
    names = [unique("Kala"), unique("Ravi"), unique("Zoya")]
    out = api(base, "POST", "/api/class-start", json={"paper_id": "class10_science", "lang": "en", "students": names}).json()
    sessions = out["sessions"]
    assert len(sessions) == 3
    for item in sessions[:2]:
        page = new_page()
        page.goto(f"{base}/join")
        page.fill("#code", item["code"])
        page.click("#join-btn")
        page.wait_for_function("location.search.includes('session=')", timeout=12_000)
        page.goto(page.url + "&debug=1")
        page.wait_for_function("window.__ezhuthu !== undefined && window.__ezhuthu.state().paper !== null")
        begin(page)
        speak(page, "oxygen")
        submit(page)
        wait_heard(page, "Exam submitted")
        assert session_row(base, item["id"])["finished"]
    page = new_page()
    page.goto(f"{base}/join")
    page.fill("#code", sessions[0]["code"])
    page.click("#join-btn")
    page.wait_for_function("() => /used already/.test(document.getElementById('join-msg').textContent)")
    by = {r["Student"]: r for r in csv_rows(base)}
    assert by[names[2]]["Started"] == "" and "not started" in by[names[2]].values()
    assert by[names[0]]["Total"] != ""


def test_exam_screen_has_no_way_out(new_page, base):
    ex = new_exam(base)
    page = new_page()
    open_exam(page, base, ex["id"], ex["token"])
    assert page.is_hidden("#reset")
    assert page.locator('a[href="/teacher"]:visible').count() == 0
    # a click that sneaks through would still do nothing
    page.evaluate("document.getElementById('reset').click()")
    assert "session=" in page.url
    # the chooser practice (no session yet) still has it
    p2 = new_page()
    p2.goto(f"{base}/?debug=1")
    p2.wait_for_selector("#chooser")
    p2.keyboard.press("e")
    p2.wait_for_function("window.__ezhuthu !== undefined && window.__ezhuthu.state().paper !== null")
    assert st(p2)["mode"] == "practice"
    assert p2.is_visible("#reset")


def test_practice_round_practises_yes(new_page, base):
    ex = new_exam(base)
    page = new_page()
    open_exam(page, base, ex["id"], ex["token"])
    begin(page, practice=None)
    speak(page, "yes")
    speak(page, "My name is Meena")
    speak(page, "delete the last sentence")
    wait_heard(page, "Shall I delete this sentence")
    assert st(page)["practice"] == 3
    speak(page, "yes")
    wait_heard(page, "Done, deleted")
    speak(page, "what was the question")
    wait_heard(page, "Question 1")  # the exam itself starts
    page.wait_for_function("() => window.__ezhuthu.state().state === 'answer'")
    # nothing of the practice reached the exam
    assert st(page)["answers"] == [[], [], [], []]


def test_tamil_exam_smoke(new_page, base):
    ex = new_exam(base, unique("Tamil"), lang="ta")
    page = new_page()
    open_exam(page, base, ex["id"], ex["token"])
    begin(page)
    speak(page, "ஆக்சிஜன்")
    speak(page, "முடிஞ்சது")
    speak(page, "ஆமா")
    page.wait_for_function("() => window.__ezhuthu.state().state === 'finished'")
    row = session_row(base, ex["id"])
    assert row["finished"] and row["integrity"] is True


def test_class_exam_on_the_teacher_page(new_page, base):
    """The invigilator's side of a class exam: its own list, who has joined, the codes again, marking
    paper after paper, and the class's print pages."""
    cls = unique("10B")
    names = [unique("Anbu"), unique("Bala"), unique("Chitra")]
    out = api(base, "POST", "/api/class-start",
              json={"paper_id": "class10_science", "lang": "en", "students": names, "class_name": cls}).json()
    sit, sessions = out["sitting"], out["sessions"]
    # two students write and submit; the third never types the code
    for item in sessions[:2]:
        page = new_page()
        page.goto(f"{base}/join")
        page.fill("#code", item["code"])
        page.click("#join-btn")
        page.wait_for_function("location.search.includes('session=')", timeout=12_000)
        page.goto(page.url + "&debug=1")
        page.wait_for_function("window.__ezhuthu !== undefined && window.__ezhuthu.state().paper !== null")
        begin(page)
        speak(page, "oxygen")
        speak(page, "next question")
        speak(page, "next question")
        speak(page, SHORT)
        submit(page)
        wait_heard(page, "Exam submitted")

    t = new_page()
    t.goto(f"{base}/teacher#results")
    t.wait_for_function(f"() => [...document.querySelectorAll('#sitting option')].some(o => o.value === '{sit}')",
                        timeout=FAST)
    t.select_option("#sitting", sit)
    t.wait_for_function("() => !document.getElementById('sitting-bar').hidden")
    t.wait_for_function(f"() => document.getElementById('rows').textContent.includes('{names[2]}')")
    rows = t.inner_text("#rows")
    assert names[0] in rows and names[1] in rows and names[2] in rows
    assert "Code not used yet" in rows
    assert sessions[2]["code"] in rows  # the invigilator can read the code out
    assert "3 students" in t.inner_text("#sitting-sum")
    # another class exam's papers are not in this list
    assert "Kala" not in rows and "Meena" not in rows
    # the unused codes come back after a reload of the teacher page
    t.reload()
    t.wait_for_function(f"() => [...document.querySelectorAll('#sitting option')].some(o => o.value === '{sit}')")
    t.select_option("#sitting", sit)
    t.wait_for_function("() => !document.getElementById('sitting-bar').hidden")
    t.click("#sit-more > summary")  # class exam actions sit in a menu since round 59
    t.click("#sit-codes")
    t.wait_for_function(f"() => document.getElementById('code-grid').textContent.includes('{sessions[2]['code']}')")
    grid = t.inner_text("#code-grid")
    assert names[2] in grid and sessions[0]["code"] not in grid

    # marking: the first paper links to the next one, and Enter moves from box to box
    first = sorted(sessions[:2], key=lambda s: s["student"].casefold())
    m = new_page()
    m.goto(f"{base}/sheet/{first[0]['id']}")
    link = m.locator("a.next-mark")
    assert first[1]["student"] in link.inner_text()
    boxes = m.locator(".give-in")
    boxes.first.fill(boxes.first.get_attribute("max") or "1")
    boxes.first.press("Enter")
    m.wait_for_function("() => document.activeElement && document.activeElement !== document.querySelectorAll('.give-in')[0]")

    # the class's print pages
    pm = new_page()
    pm.goto(f"{base}/print/marks?sitting={sit}")
    text = pm.inner_text("body")
    assert all(n in text for n in names) and "not started" in text
    pa = new_page()
    pa.goto(f"{base}/print/answer-papers?sitting={sit}")
    body = pa.inner_text("body")
    assert names[0] not in body and names[1] not in body  # no student name on the printed papers (13 Dec)
    assert "Not submitted" in body and names[2] in body
    assert pa.locator(".page-break").count() == 1
    assert pa.locator("audio, .give-in").count() == 0
