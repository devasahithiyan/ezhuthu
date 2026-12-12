"""Round 53, K10: the teacher tour. Press every button and open every dialog on the teacher page once.

Invariants, for every page the tour opens (also the print pages it opens in new tabs):
  * no pageerror, no console error, no request that ends in a 5xx (a 4xx is the app saying no, and a
    tour step that expects one asserts it by name);
  * every dialog closes with Esc and gives the focus back to the button that opened it.
Nothing is clicked by position and nothing waits on a sleep: every step waits on the state it expects."""
import json
import re

import pytest

from tests import upload_fixtures as F

from .conftest import FAST, api, new_exam, open_sit_menu, unique

pytestmark = pytest.mark.e2e

PASTE = """1. Which gas do plants take in from the air? (1 mark)
(a) oxygen (b) carbon dioxide (c) nitrogen (d) hydrogen
Ans: b
2. The capital of Tamil Nadu is ______ . (1 mark)
Ans: Chennai
3. What is photosynthesis? (2 marks)
"""


# ------------------------------------------------------------------ the watchers
def watch(page):
    """Console errors and 5xx responses of this page, on the page object. Applied to every tab the tour opens."""
    page.console_errors, page.server_errors, page.client_errors = [], [], []
    # the print pages ask fonts.googleapis.com for handwriting fonts; the harness aborts every other host, so a
    # failed load of a non-local URL is the harness, not the page (the fonts are optional: media=print, onload)
    page.on("console", lambda m: page.console_errors.append(m.text)
            if m.type == "error" and ((m.location or {}).get("url") or "http://127.0.0.1/").split("/")[2].startswith("127.0.0.1") else None)
    page.on("response", lambda r: page.server_errors.append((r.status, r.url)) if r.status >= 500 else None)
    page.on("response", lambda r: page.client_errors.append((r.status, r.url)) if 400 <= r.status < 500 else None)
    return page


def expect_4xx(page, *wanted):
    """A step that the app refuses on purpose: exactly these (status, path) answers happened, Chrome logged one
    console line for each, and nothing else did. They are then forgotten, so clean() sees only the unexpected."""
    got = [(st, re.sub(r"^https?://[^/]+", "", url).split("?")[0]) for st, url in page.client_errors]
    assert got == list(wanted), f"expected refusals {list(wanted)}, saw {got}"
    for _ in wanted:
        page.console_errors.remove(next(m for m in page.console_errors if m.startswith("Failed to load resource")))
    page.client_errors.clear()


def clean(*pages):
    for p in pages:
        assert p.errors == [], f"pageerror: {p.errors}"
        assert p.console_errors == [], f"console errors: {p.console_errors}"
        assert p.server_errors == [], f"5xx responses: {p.server_errors}"


def teacher(new_page, base, hash_="", stub_lan=True):
    """A teacher page. The server's own Wi-Fi address would hide the address box on some machines, so the
    page is told the server does not know it (the same answer a Docker server gives)."""
    page = watch(new_page())
    if stub_lan:
        def config(route):
            r = route.fetch()
            body = r.json()
            body["lan_url"] = None
            route.fulfill(response=r, body=json.dumps(body))
        page.route("**/api/config", config)
    page.goto(f"{base}/teacher{hash_}")
    page.wait_for_function("document.querySelectorAll('#paper option').length > 0")
    return page


# ------------------------------------------------------------------ dialogs
def dlg_open(page):
    page.wait_for_function("document.getElementById('dlg').open", timeout=FAST)


def dlg_closed(page):
    page.wait_for_function("!document.getElementById('dlg').open", timeout=FAST)


def esc_roundtrip(page, trigger, focus=True):
    """Open the dialog `trigger` opens, press Esc: it closes, nothing is done, the focus is back on the trigger.
    focus=False is used only for the buttons of finding R53-A-1 (see test_R53_A1 below), which lose it."""
    trigger.click()
    dlg_open(page)
    title = page.inner_text("#dlg-h")
    page.keyboard.press("Escape")
    dlg_closed(page)
    on_trigger = trigger.evaluate("el => el === document.activeElement")
    assert on_trigger or not focus, f"after Esc on “{title}” the focus did not return to the button that opened it: it is on " + \
        page.evaluate("document.activeElement ? document.activeElement.tagName + '#' + document.activeElement.id + ' ' + (document.activeElement.getAttribute('aria-label') || document.activeElement.textContent.trim().slice(0, 30)) : 'nothing'")
    return title


def dlg_ok(page):
    dlg_open(page)
    page.click("#dlg-ok")
    dlg_closed(page)


def says(page, sel, text, timeout=FAST):
    """Wait until the element's text contains `text`; a failure shows what it said instead."""
    try:
        page.wait_for_function("([s, t]) => document.querySelector(s).textContent.includes(t)", arg=[sel, text], timeout=timeout)
    except Exception as e:
        raise AssertionError(f"{sel} should say {text!r} but says {page.inner_text(sel)!r}") from e


def toast_has(page, text):
    page.wait_for_function("(t) => !document.getElementById('toast').hidden && document.getElementById('toast').textContent.includes(t)", arg=text, timeout=FAST)


def start_clock(base, ex, say="oxygen"):
    """A student has begun (the clock runs, the answer paper exists): the same two calls the student page makes."""
    h = {"X-Session-Token": ex["token"]}
    u = api(base, "POST", "/api/clean", json={"text": say, "session_id": ex["id"]}, headers=h).json()
    ans = [[] for _ in range(4)]
    ans[0] = u["sentences"]
    api(base, "POST", "/api/session", headers=h, json={
        "id": ex["id"], "paper_id": "class10_science", "answers": ans, "finished": False,
        "events": [{"type": "start", "q": 0}, {"type": "dictate", "q": 0, "u": u["uid"]}]})


def row(page, name):
    r = page.locator("#rows tr", has_text=name)
    r.first.wait_for(state="attached")
    page.wait_for_function("(n) => !document.getElementById('find').value || [...document.querySelectorAll('#rows tr')].every(r => r.textContent.includes(n))", arg=name)  # a search has finished redrawing the list
    summary = r.locator("details.more-menu > summary")  # Pause, Open again, New code and Delete sit in the row's "More" menu
    if summary.count() and not summary.first.evaluate("s => s.parentElement.open"):
        summary.first.click()
    return r


# ------------------------------------------------------------------ 1. start an exam, tabs, class lists, address
def test_tabs_class_codes_class_list_and_address(new_page, base):
    page = teacher(new_page, base)

    # the three tabs, by click and by the arrow keys; each shows its own panel and keeps the hash
    for tab, view in (("papers", "view-papers"), ("results", "view-results"), ("exam", "view-exam")):
        page.click(f"#tab-{tab}")
        page.wait_for_function("(v) => !document.getElementById(v).hidden", arg=view)
        assert page.get_attribute(f"#tab-{tab}", "aria-selected") == "true"
        assert page.evaluate("location.hash") == f"#{tab}"
        assert sum(page.get_attribute(f"#tab-{t}", "aria-selected") == "true" for t in ("exam", "papers", "results")) == 1
    page.focus("#tab-exam")
    page.keyboard.press("ArrowRight")
    page.wait_for_function("document.getElementById('tab-papers').getAttribute('aria-selected') === 'true' && document.activeElement.id === 'tab-papers'")
    page.keyboard.press("ArrowLeft")
    page.wait_for_function("document.getElementById('tab-exam').getAttribute('aria-selected') === 'true'")

    # one student: the start button and the "how it works" steps; a bad extra time is refused in the page
    assert page.inner_text("#start") == "Start the exam on this computer"
    assert page.locator("#how-one").is_visible() and page.locator("#how-class").is_hidden()
    page.check('input[name=mode][value=exam]')
    page.fill("#extra", "999")
    page.click("#start")
    says(page, "#exam-err", "0 to 240")
    page.fill("#extra", "0")
    page.check('input[name=mode][value=practice]')
    assert page.locator("#extra-row").is_hidden()
    page.check('input[name=mode][value=exam]')
    page.click("details.more summary")
    page.check('input[name=readback][value=brief]')
    page.check('input[name=readback][value=full]')

    # a whole class: the address box (the server does not know its address), then the codes
    page.check('input[name=who][value=class]')
    page.wait_for_function("!document.getElementById('class-box').hidden")
    assert page.locator("#how-class").is_visible() and page.locator("#addr-box").is_visible()
    page.fill("#addr-in", "not an address!")
    page.click("#addr-check")
    says(page, "#addr-msg", "Type only the address")
    port = base.rsplit(":", 1)[1]
    page.fill("#addr-in", "127.0.0.1:59999")  # nothing answers there
    page.click("#addr-check")
    says(page, "#addr-msg", "Nothing answered at", timeout=10_000)
    # Chrome logs the refused connection of that deliberate check: expected exactly once, and only it
    assert page.console_errors == ["Failed to load resource: net::ERR_CONNECTION_REFUSED"]
    page.console_errors.clear()
    page.fill("#addr-in", f"127.0.0.1:{port}")
    page.click("#addr-check")
    page.wait_for_function("document.getElementById('addr-msg').textContent.startsWith('Saved.')", timeout=10_000)
    assert page.evaluate("[...document.querySelectorAll('.join-url')].every(e => e.textContent === 'http://127.0.0.1:" + port + "/join')")
    page.reload()
    page.wait_for_function("document.querySelectorAll('#paper option').length > 0")
    page.check('input[name=who][value=class]')
    page.wait_for_function("!document.getElementById('addr-saved').hidden")
    page.click("#addr-forget")  # "Type it again"
    page.wait_for_function("document.getElementById('addr-in').value === '' && !document.getElementById('addr-box').hidden")
    assert page.evaluate("document.activeElement.id") == "addr-in"
    assert page.evaluate("[...document.querySelectorAll('.join-url')].every(e => e.textContent.includes('<this computer'))")

    cname = unique("Tour class")
    page.fill("#cls-name", cname)
    page.fill("#cls-names", "Meena\nArun\n\nKavin")
    page.wait_for_function("document.getElementById('start').textContent === 'Make exam codes for 3 students'")
    page.fill("#cls-names", "")
    page.click("#start")  # no names: said in the page, no dialog
    says(page, "#exam-err", "Type the students")
    page.fill("#cls-names", "Meena\nArun\nKavin")
    page.fill("#cls-name", "")
    page.click("#start")
    says(page, "#exam-err", "name")
    page.fill("#cls-name", cname)
    title = esc_roundtrip(page, page.locator("#start"))
    assert title == "Make exam codes for 3 students?"
    assert page.locator("#codes").is_hidden()
    page.click("#start")
    dlg_ok(page)
    page.wait_for_function("!document.getElementById('codes').hidden")
    assert page.locator("#code-grid .code-card").count() == 3
    assert re.fullmatch(r"[A-Z0-9]{4}-[A-Z0-9]{4}", page.locator("#code-grid .code").first.inner_text())
    # the codes can be printed (the browser's print dialog is stubbed: only the press is checked)
    page.evaluate("() => { window.__printed = 0; window.print = () => { window.__printed += 1; }; }")
    page.click("#cls-print")
    assert page.evaluate("window.__printed") == 1
    # a second press for the same class and paper warns that codes were made already
    page.click("#start")
    dlg_open(page)
    assert "already made" in page.inner_text("#dlg-h")
    page.keyboard.press("Escape")
    dlg_closed(page)
    # follow this exam: goes to Answer papers with the class exam chosen
    page.click("#follow-btn")
    page.wait_for_function("!document.getElementById('view-results').hidden")
    page.wait_for_function("document.getElementById('sitting').value !== ''")
    page.wait_for_function("document.getElementById('sitting-sum').textContent.includes('3 codes not used yet')", timeout=FAST)

    # the saved class list comes back; deleting it asks first
    page.click("#tab-exam")
    page.reload()
    page.wait_for_function("(n) => [...document.querySelectorAll('#cls option')].some(o => o.textContent.startsWith(n))", arg=cname)
    page.check('input[name=who][value=class]')
    page.select_option("#cls", label=f"{cname} (3 students)")
    page.wait_for_function("document.getElementById('cls-names').value.split('\\n').length === 3")
    assert page.locator("#cls-name-row").is_hidden() and page.locator("#cls-del").is_visible()
    esc_roundtrip(page, page.locator("#cls-del"))
    assert page.locator("#cls option", has_text=cname).count() == 1
    page.click("#cls-del")
    dlg_ok(page)
    toast_has(page, "Class list deleted.")
    assert page.locator("#cls option", has_text=cname).count() == 0
    page.check('input[name=who][value=one]')
    page.wait_for_function("!document.getElementById('one-box').hidden")

    # the guide link and the check link are on this tab
    assert page.get_attribute("#guide-open", "href") == "/static/guide.html"
    assert page.get_attribute("#check-open", "href") == "/static/check.html"
    clean(page)


# ------------------------------------------------------------------ 2. question papers
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def new_popup(page, click):
    """Run `click`, return the new tab it opens (watched like the teacher page)."""
    with page.context.expect_page() as pi:
        click()
    p = pi.value
    watch(p)
    p.errors = []
    p.on("pageerror", lambda e: p.errors.append(str(e)))
    p.wait_for_load_state("domcontentloaded")
    return p


def test_question_papers_tab(new_page, base):
    page = teacher(new_page, base, "#papers")
    sample = next(p for p in api(base, "GET", "/api/papers").json() if not p["by_teacher"])
    cards = page.locator("#sample-papers .paper-card", has_text=sample["title"])
    cards.first.wait_for()

    # a sample: print it (Esc first), with and without the answers; make a copy and leave it unsaved
    print_btn = cards.first.get_by_role("button", name=f"Print {sample['title']}")
    assert esc_roundtrip(page, print_btn).startswith("Print")
    print_btn.click()
    page.wait_for_selector("#print-key", state="visible")
    page.check("#print-key")
    pop = new_popup(page, lambda: page.click("#dlg-ok"))
    assert "answers=1" in pop.url and pop.locator("body").inner_text().strip()
    clean(pop)
    pop.close()
    dlg_closed(page)
    copy_btn = cards.first.get_by_role("button", name=f"Make a copy of {sample['title']} to change")
    copy_btn.click()
    page.wait_for_selector("#editor", state="visible")
    assert page.inner_text("#editor-h") == "Copy of a question paper" and page.locator("#pdelete").is_hidden()
    assert page.input_value("#ptitle").startswith("Copy of")
    back = page.locator("#back-to-papers")
    assert esc_roundtrip(page, back) == "Leave without saving?" and page.locator("#editor").is_visible()
    back.click()
    dlg_ok(page)
    page.wait_for_selector("#papers-list", state="visible")

    # a new paper: the form's own checks first
    page.click("#new-paper")
    page.wait_for_selector("#editor", state="visible")
    assert page.inner_text("#editor-h") == "New question paper" and page.locator("fieldset.pq").count() == 1
    page.click("#psave")
    says(page, "#pmsg", "Give the paper a title.")
    assert page.evaluate("document.activeElement.id") == "ptitle"
    title = unique("Tour paper")
    page.fill("#ptitle", title)
    page.fill("#pminutes", "0")
    page.click("#psave")
    says(page, "#pmsg", "Time allowed should be a number of minutes")
    page.fill("#pminutes", "20")
    page.click("#psave")  # the one empty question
    page.wait_for_function("document.querySelector('#pmsg.bad') !== null")
    page.check("input[name=plang][value=en]")

    # paste: the toggle opens and closes, an empty paste is refused, then the paste fills the form
    toggle = page.locator("#paste-toggle")
    toggle.click()
    assert toggle.get_attribute("aria-expanded") == "true" and page.locator("#paste-body").is_visible()
    page.click("#pfrompaste")
    says(page, "#pmsg", "Paste the paper into the box first.")
    page.fill("#ppastetext", PASTE)
    page.click("#pfrompaste")
    page.wait_for_function("document.querySelectorAll('fieldset.pq').length === 3")
    says(page, "#pmsg", "We found 3 questions")
    assert toggle.get_attribute("aria-expanded") == "false" and page.locator("#paste-body").is_hidden()

    # every kind of question can be added; a kind can be changed; the order and the removal buttons work
    for kind in ("blank", "choose", "match", "short", "long"):
        page.click(f'[data-add="{kind}"]')
    assert page.locator("fieldset.pq").count() == 8
    assert page.locator("#pq5 .pq-add-left").count() == 1  # a match-the-following got its two columns
    page.locator("#pq6 .pq-kind").select_option("choose")
    page.wait_for_function("document.querySelectorAll('#pq6 .pq-opt').length === 4")
    page.locator("#pq6 .pq-add-opt").click()
    page.wait_for_function("document.querySelectorAll('#pq6 .pq-opt').length === 5")
    page.get_by_role("button", name="Remove option E").click()
    page.wait_for_function("document.querySelectorAll('#pq6 .pq-opt').length === 4")
    page.locator("#pq5 .pq-add-left").click()
    page.locator("#pq5 .pq-add-right").click()
    page.get_by_role("button", name="Move question 8 up").click()
    page.get_by_role("button", name="Move question 7 down").click()
    page.wait_for_function("document.querySelectorAll('fieldset.pq').length === 8")
    assert "8 questions" in page.inner_text("#q-summary")
    for _ in range(5):  # the five empty ones go without a question
        page.get_by_role("button", name="Delete question 4").click()
    page.wait_for_function("document.querySelectorAll('fieldset.pq').length === 3")
    assert page.locator("#dlg").evaluate("d => d.open") is False
    # a question with words in it asks first: Esc keeps it, then it goes
    page.fill("#pq2-text", "What is a catalyst?")
    del_q = page.get_by_role("button", name="Delete question 3")
    assert esc_roundtrip(page, del_q) == "Delete question 3?" and page.locator("fieldset.pq").count() == 3
    del_q.click()
    dlg_ok(page)
    page.wait_for_function("document.querySelectorAll('fieldset.pq').length === 2")
    toast_has(page, "Question 3 deleted.")

    # upload a Word file: it asks before replacing what is there (Esc keeps the form), then it does
    page.set_input_files("#pfile", files=[{"name": "paper.docx", "mimeType": DOCX_MIME, "buffer": F.DOCX_EN}])
    dlg_open(page)
    assert page.inner_text("#dlg-h") == "Replace the questions?"
    page.keyboard.press("Escape")
    dlg_closed(page)
    page.wait_for_function("document.getElementById('pfile').value === ''")  # the file is forgotten, nothing replaced
    assert page.locator("fieldset.pq").count() == 2
    page.set_input_files("#pfile", files=[{"name": "paper.docx", "mimeType": DOCX_MIME, "buffer": F.DOCX_EN}])
    dlg_ok(page)
    page.wait_for_function("document.querySelectorAll('fieldset.pq').length === 6")
    says(page, "#pmsg", "From “paper.docx”: we found 6 questions")
    # a file Ezhuthu refuses leaves the form alone and says why
    page.set_input_files("#pfile", files=[{"name": "old.docx", "mimeType": DOCX_MIME, "buffer": F.DOCX_BAMINI}])
    dlg_ok(page)
    page.wait_for_selector("#pmsg.bad")
    assert page.locator("fieldset.pq").count() == 6
    # as the paper was in the form before the refused file: put the three-question paper back from the paste
    page.click("#paste-toggle")
    page.fill("#ppastetext", PASTE)
    page.click("#pfrompaste")
    dlg_ok(page)
    page.wait_for_function("document.querySelectorAll('fieldset.pq').length === 3")

    # preview, then save: the paper is a card, "Use for an exam" opens the exam tab with it chosen
    page.click("#pcheck")
    page.wait_for_function("document.querySelectorAll('#pview li').length === 4")
    says(page, "#pmsg", "Looks good: 3 questions, 4 marks in all")
    page.click("#psave")
    toast_has(page, "Saved")
    card = page.locator("#my-papers .paper-card", has_text=title)
    card.wait_for()
    pid = next(p["id"] for p in api(base, "GET", "/api/papers").json() if p["title"] == title)
    card.get_by_role("button", name=f"Use {title} for an exam").click()
    page.wait_for_function("!document.getElementById('view-exam').hidden")
    assert page.input_value("#paper") == pid
    expect_4xx(page, (400, "/api/papers"), (400, "/api/papers/upload"))  # the empty question, the old-font file

    # edit it, and delete it from the editor (Esc keeps it)
    page.click("#tab-papers")
    card.get_by_role("button", name=f"Edit {title}").click()
    page.wait_for_selector("#editor", state="visible")
    assert page.inner_text("#editor-h") == "Edit question paper" and page.input_value("#ptitle") == title
    assert page.locator("fieldset.pq").count() == 3 and page.locator("#pdelete").is_visible()
    assert esc_roundtrip(page, page.locator("#pdelete")) == f"Delete “{title}”?"
    page.click("#pdelete")
    dlg_ok(page)
    toast_has(page, "deleted.")
    page.wait_for_selector("#papers-list", state="visible")
    assert page.locator("#my-papers .paper-card", has_text=title).count() == 0
    assert not any(p["title"] == title for p in api(base, "GET", "/api/papers").json())
    clean(page)


# ------------------------------------------------------------------ 3. answer papers
def join_laptop(base, code):
    """What the invigilator does on the student's laptop: type the code. Returns {id, token}."""
    return api(base, "POST", "/api/join", json={"code": code}).json()


def submit(base, ex):
    h = {"X-Session-Token": ex["token"]}
    u = api(base, "POST", "/api/clean", json={"text": "oxygen", "session_id": ex["id"]}, headers=h).json()
    ans = [[] for _ in range(4)]
    ans[0] = u["sentences"]
    r = api(base, "POST", "/api/session", headers=h, json={
        "id": ex["id"], "paper_id": "class10_science", "answers": ans, "finished": True,
        "events": [{"type": "start", "q": 0}, {"type": "dictate", "q": 0, "u": u["uid"]}, {"type": "finish"}]}).json()
    assert r["finished"] and r["integrity"]["ok"]


def live_card(page, name):
    return page.locator(f'#live .live-card[aria-label="{name}"]')


def test_answer_papers_tab(new_page, base, tmp_path):
    cname = unique("Tour exam")
    names = [unique("Writer"), unique("Done"), unique("Unused")]
    cls = api(base, "POST", "/api/class-start", json={
        "paper_id": "class10_science", "mode": "exam", "lang": "en", "students": names, "class_name": cname}).json()
    sitting = cls["sitting"]
    by_name = {s["student"]: s for s in cls["sessions"]}
    writer = {**by_name[names[0]], **join_laptop(base, by_name[names[0]]["code"])}
    done = {**by_name[names[1]], **join_laptop(base, by_name[names[1]]["code"])}
    start_clock(base, writer)
    submit(base, done)
    solo = new_exam(base, unique("Solo"), lang="en")  # one student on the exam computer
    start_clock(base, solo)
    solo_name = api(base, "GET", f"/api/session/{solo['id']}", headers={"X-Session-Token": solo["token"]}).json().get("student") \
        or next(r["student"] for r in api(base, "GET", "/api/sessions?limit=1000").json() if r["id"] == solo["id"])

    page = teacher(new_page, base, "#results")
    row(page, solo_name).wait_for()

    # find a student; the three filters; the list is the default view
    page.fill("#find", "Writer")
    page.wait_for_function("(n) => [...document.querySelectorAll('#rows tr')].every(r => r.textContent.includes(n))", arg=names[0])
    says(page, "#count", f"1 answer paper for “Writer”")
    page.fill("#find", "")
    page.wait_for_function("document.querySelectorAll('#rows tr').length > 3")
    for value, expect in (("writing", solo_name), ("mark", None), ("all", solo_name)):
        page.check(f'input[name=filter][value={value}]')
        page.wait_for_function("(v) => document.getElementById('count').textContent.includes(v === 'all' ? 'answer paper' : 'shown')", arg=value)
        if expect:
            row(page, expect).wait_for()
    assert page.locator("#live").is_hidden() and page.locator(".table-wrap").is_visible()

    # the class exam: its bar says how far the class has got and has four actions
    page.select_option("#sitting", value=sitting)
    page.wait_for_function("!document.getElementById('sitting-bar').hidden")
    says(page, "#sitting-sum", "3 students")
    sum_ = page.inner_text("#sitting-sum")
    assert "1 code not used yet" in sum_ and "1 writing" in sum_ and "1 submitted" in sum_, sum_
    open_sit_menu(page)  # class exam actions sit in a menu since round 59
    codes_btn = page.locator("#sit-codes")
    codes_btn.click()
    page.wait_for_function("!document.getElementById('view-exam').hidden && !document.getElementById('codes').hidden")
    assert "not used yet" in page.inner_text("#codes-h") and page.locator("#code-grid .code-card").count() == 1
    assert page.locator("#code-grid .who").inner_text() == names[2]
    page.click("#tab-results")
    with page.expect_download() as dl:
        open_sit_menu(page)
        page.click("#sit-csv")
    assert dl.value.suggested_filename.endswith(".csv")
    marks = open(dl.value.path(), encoding="utf-8-sig").read()
    assert names[1] in marks and "Answers verified" in marks.splitlines()[0]
    pop = new_popup(page, lambda: (open_sit_menu(page), page.click("#sit-marks")))
    assert "/print/marks?sitting=" in pop.url and names[1] in pop.inner_text("body")
    clean(pop)
    pop.close()
    pop = new_popup(page, lambda: (open_sit_menu(page), page.click("#sit-papers")))
    assert "/print/answer-papers?sitting=" in pop.url and pop.inner_text("body").strip()
    clean(pop)
    pop.close()

    # the live view: a card for each student; pause and resume the writer (the clock stops and starts)
    page.check('input[name=view-mode][value=live]')
    live_card(page, names[0]).wait_for()
    text = live_card(page, names[0]).inner_text()
    assert "oxygen" not in page.inner_text("#live").lower() and "Question 1 of 4" in text and "1 of 4 answered" in text
    assert "Code not used yet" in live_card(page, names[2]).inner_text()  # an unused code: a calm card, no buttons
    assert live_card(page, names[2]).get_by_role("button", name=re.compile("Pause|Resume")).count() == 0
    pause = live_card(page, names[0]).get_by_role("button", name=f"Pause the exam of {names[0]}")
    esc_roundtrip(page, pause)
    assert not row_state(base, writer["id"])["paused"]  # Esc paused nothing
    pause.click()
    dlg_ok(page)
    page.wait_for_function("(n) => document.querySelector(`#live .live-card[aria-label=\"${n}\"]`).textContent.includes('Paused')", arg=names[0], timeout=FAST)
    assert row_state(base, writer["id"])["paused"] is True
    live_card(page, names[0]).get_by_role("button", name=f"Start the clock again for {names[0]}").click()
    page.wait_for_function("(n) => !document.querySelector(`#live .live-card[aria-label=\"${n}\"]`).textContent.includes('Paused')", arg=names[0], timeout=FAST)
    assert row_state(base, writer["id"])["paused"] is False
    page.check('input[name=view-mode][value=list]')
    page.locator(".table-wrap").wait_for(state="visible")

    # a new code for the laptop that broke: Esc keeps the old one, then the new code is shown
    new_code = row(page, names[0]).get_by_role("button", name=f"New exam code for {names[0]}")
    assert esc_roundtrip(page, new_code).startswith("New exam code for")
    new_code.click()
    dlg_ok(page)
    dlg_open(page)
    code = page.inner_text(".big-code")
    assert re.fullmatch(r"[A-Z0-9]{4}-[A-Z0-9]{4}", code) and "/join" in page.inner_text("#dlg-body")
    page.click("#dlg-ok")  # "Done"
    dlg_closed(page)
    assert row(page, names[0]).get_by_role("button", name="Open again").count() == 0  # a class laptop uses a new code
    # a submitted paper has no clock to pause and no code to renew
    assert row(page, names[1]).get_by_role("button", name=re.compile("Pause|Resume|New exam code")).count() == 0

    # the marks box and the backup copy
    opener = page.locator("#marks-open")
    opener.click()
    assert opener.get_attribute("aria-expanded") == "true" and page.locator("#marks-box").is_visible()
    assert page.evaluate("document.activeElement.id") == "mlpaper" and page.locator("#marks-print").is_disabled()
    with page.expect_download() as dl:
        page.click("#marks-csv")
    assert dl.value.suggested_filename == "marks.csv" or dl.value.suggested_filename.endswith(".csv")
    page.select_option("#mlpaper", value="class10_science")
    assert page.locator("#marks-print").is_enabled()
    pop = new_popup(page, lambda: page.click("#marks-print"))
    assert "/print/marks?paper_id=class10_science" in pop.url
    clean(pop)
    pop.close()
    opener.click()
    assert opener.get_attribute("aria-expanded") == "false" and page.locator("#marks-box").is_hidden()
    with page.expect_download() as dl:
        page.click("#export")
    import zipfile
    assert zipfile.is_zipfile(dl.value.path()) and dl.value.suggested_filename.endswith(".zip")

    # the answer paper opens from its row, and the browser's Back button returns to the teacher page
    page.select_option("#sitting", value="")
    page.wait_for_function("document.getElementById('sitting-bar').hidden")
    page.fill("#find", names[1])
    row(page, names[1]).get_by_role("link", name=f"Open the answer paper of {names[1]}").click()
    page.wait_for_url(re.compile(r"/sheet/[0-9a-f]{16}"))
    page.wait_for_selector("text=Answers verified", state="attached")  # under Details since round 59
    page.go_back()
    page.wait_for_function("document.querySelectorAll('#paper option').length > 0")

    # delete: a finished paper asks once; a paper still being written needs its box ticked
    page.click("#tab-results")
    page.fill("#find", names[1])
    del_done = row(page, names[1]).get_by_role("button", name=f"Delete the answer paper of {names[1]}")
    assert esc_roundtrip(page, del_done).startswith("Delete the answer paper of")
    del_done.click()
    dlg_ok(page)
    toast_has(page, f"Deleted the answer paper of {names[1]}")
    page.fill("#find", names[0])
    del_live = row(page, names[0]).get_by_role("button", name=f"Delete the answer paper of {names[0]}")
    assert esc_roundtrip(page, del_live).endswith("Delete it anyway?")
    del_live.click()
    dlg_open(page)
    assert page.locator("#dlg-ok").is_disabled()
    page.check("#dlg-confirm")
    assert page.locator("#dlg-ok").is_enabled()
    page.click("#dlg-ok")
    dlg_closed(page)
    toast_has(page, f"Deleted the answer paper of {names[0]}")

    # a student on the exam computer: "Open again" asks first; Esc keeps things as they are, then it opens the exam
    page.fill("#find", solo_name)
    again = row(page, solo_name).get_by_role("button", name=f"Open the exam of {solo_name} again on this computer")
    esc_roundtrip(page, again)
    again.click()
    dlg_ok(page)
    page.wait_for_url(re.compile(rf"/\?session={solo['id']}&k="))
    assert row_state(base, solo["id"])["id"] == solo["id"]
    # the student page it opened loads without a script error (exam path: only looked at, never changed)
    page.wait_for_selector("body.student")
    expect_4xx(page)
    clean(page)
    api(base, "DELETE", f"/api/session/{solo['id']}")  # leave the shared server as it was found
    api(base, "DELETE", f"/api/session/{by_name[names[2]]['id']}")


def row_state(base, sid):
    return next(r for r in api(base, "GET", "/api/sessions?limit=1000").json() if r["id"] == sid)


# ------------------------------------------------------------------ findings (strict xfail: a fix turns them red, remove the mark then)
A1 = ("R53-A-1: busy() (static/teacher.js:46) disables the button that opened a confirm dialog for as long as the dialog is "
      "open ({start}; used at teacher.js:1065 for #start, :891/:971 for Pause, :894 for Open again). Esc closes the dialog, but the browser cannot give the focus "
      "back to a disabled button, so it falls to <body>: a keyboard or screen-reader teacher loses their place. Teacher page only, "
      "not the exam path. Fix: do not disable the trigger while a dialog is open (disable after it is confirmed), or focus the "
      "trigger again when the dialog closes.")


def test_R53_A1_focus_after_esc_on_make_exam_codes(new_page, base):
    page = teacher(new_page, base)
    page.check('input[name=who][value=class]')
    page.fill("#cls-name", unique("Focus class"))
    page.fill("#cls-names", "Meena\nArun")
    esc_roundtrip(page, page.locator("#start"))


def test_R53_A1_focus_after_esc_on_pause(new_page, base):
    name = unique("Focus")
    ex = new_exam(base, name, lang="en")
    start_clock(base, ex)
    page = teacher(new_page, base, "#results")
    row(page, name).wait_for()
    esc_roundtrip(page, row(page, name).get_by_role("button", name=f"Pause the exam of {name}"))
    api(base, "DELETE", f"/api/session/{ex['id']}")
