"""Round 53, K11: the in-house accessibility rules (tests/e2e/a11y_rules.py) on the student, teacher (each tab and
state), join, check, answer-paper and guide pages, in light and dark colours.

Clean pages must have no violation. Where a page has a real problem, the test pins it (it fails if a NEW violation
appears, and also if a known one disappears: then remove it from KNOWN_*) and a strict-xfail test next to it states
what clean would look like (R53-A-n). The student page is exam path: it is only looked at here, never changed."""
import pytest

from .a11y_rules import run_rules
from .conftest import api, begin, new_exam, open_exam, unique

pytestmark = pytest.mark.e2e

TEACHER_LIVE = ["#toast", "#exam-err", "#addr-msg", "#count", "#sitting-sum", "#disk-warn"]
STUDENT_LIVE = ["#paused-note"]  # the one region app.js shows without speaking it

# what is known to be wrong today (substrings of the rule's messages); see the strict-xfail tests below
KNOWN_TEACHER = []  # R53-A-2 and R53-A-8 are fixed
KNOWN_CHECK = []  # R53-A-6 is fixed
KNOWN_SHEET = ["headings: 0 visible h1", "headings: h3 follows no heading"]  # R53-A-7
KNOWN_STUDENT_CHOOSER = ["lang: Tamil text without lang=ta  <h1.brand", "lang: Tamil text without lang=ta  <label.choose-say",
                         "lang: Tamil text without lang=ta  <p.hint"]
KNOWN_STUDENT_EXAM = ["headings: 0 visible h1", "headings: h2 follows no heading", "lang: Tamil text without lang=ta  <p.brand-s",
                      "contrast: contrast 2.82:1", "[dark] contrast: contrast 2.97:1"]  # R53-A-5: the EXAM pill (light), the empty “—” lines (dark)


def split(violations, known):
    """(unexpected violations, known findings that are no longer there)."""
    unexpected = [v for v in violations if not any(k in v for k in known)]
    gone = [k for k in known if not any(k in v for v in violations)]
    return unexpected, gone


def pinned(violations, known, where):
    unexpected, gone = split(violations, known)
    assert not unexpected, f"{where}: new accessibility violations:\n  " + "\n  ".join(unexpected)
    assert not gone, f"{where}: a known finding is fixed (remove it from the KNOWN list and its xfail mark): {gone}"


def both_schemes(page, live=()):
    """The violations in the page's light colours, then in dark (the exam pages follow the system's choice)."""
    out = []
    for scheme in ("light", "dark"):
        page.emulate_media(color_scheme=scheme)
        # colours change with a CSS transition: measure when it has finished, not part-way
        page.wait_for_function("document.getAnimations().length === 0")
        out += [f"[{scheme}] {v}" if v.startswith("contrast") else v for v in run_rules(page, live)]
    page.emulate_media(color_scheme="light")
    return sorted(set(out))


def teacher(new_page, base, hash_=""):
    page = new_page()
    page.goto(f"{base}/teacher{hash_}")
    page.wait_for_function("document.querySelectorAll('#paper option').length > 0")
    return page


# ------------------------------------------------------------------ pages that must be clean
@pytest.mark.parametrize("path,live", [("/static/guide.html", []), ("/join", ["#join-msg"]),
                                       ("/static/check.html", ["#summary"])])
def test_guide_join_and_check_pages_are_clean(new_page, base, path, live):
    page = new_page()
    page.goto(f"{base}{path}")
    assert both_schemes(page, live) == [], path
    assert page.errors == []


def test_check_page_while_it_runs(new_page, base):
    page = new_page()
    page.goto(f"{base}/static/check.html")
    page.click("#check-start")
    page.wait_for_function("!document.getElementById('voice-step').hidden || !document.getElementById('flow-step').hidden")
    page.wait_for_selector("#results .badge")  # the first verdict (the network step) is in the list
    pinned(both_schemes(page, ["#summary", "#voice-step"]), KNOWN_CHECK, "the check page while it runs")
    assert page.errors == []


def finished_exam(base):
    ex = new_exam(base, unique("Sheet"), lang="en")
    h = {"X-Session-Token": ex["token"]}
    u = api(base, "POST", "/api/clean", json={"text": "oxygen", "session_id": ex["id"]}, headers=h).json()
    ans = [[] for _ in range(4)]
    ans[0] = u["sentences"]
    api(base, "POST", "/api/session", headers=h, json={
        "id": ex["id"], "paper_id": "class10_science", "answers": ans, "finished": True,
        "events": [{"type": "start", "q": 0}, {"type": "dictate", "q": 0, "u": u["uid"]}, {"type": "finish"}]})
    return ex


def test_answer_paper_page_pinned(new_page, base):
    ex = finished_exam(base)
    page = new_page()
    page.goto(f"{base}/sheet/{ex['id']}?k={ex['token']}")
    page.wait_for_selector("text=Answers verified")
    pinned(both_schemes(page, ["#give-msg"]), KNOWN_SHEET, "the answer paper")
    assert page.errors == []
    api(base, "DELETE", f"/api/session/{ex['id']}")


@pytest.mark.xfail(strict=True, reason="R53-A-7: the answer paper (/sheet/<id>) has grey text that is too faint on its cream paper: "
                   "“No answer” #999 is 2.80:1 and the .en glosses #777 are 4.40:1 (need 4.5:1; app/main.py sheet CSS / "
                   "static/sheet.css), it has no h1 (the title is a <p class=qp-title>), and its first heading is an h3 "
                   "(.qp-sec). Teacher side, not exam path. Fix: darker greys (#6b6b6b or darker), an h1 for the paper title, "
                   "and h2 for the sections.")
def test_R53_A7_answer_paper_is_readable_and_has_headings(new_page, base):
    ex = finished_exam(base)
    try:
        page = new_page()
        page.goto(f"{base}/sheet/{ex['id']}?k={ex['token']}")
        page.wait_for_selector("text=Answers verified")
        assert both_schemes(page, ["#give-msg"]) == []
    finally:
        api(base, "DELETE", f"/api/session/{ex['id']}")


# ------------------------------------------------------------------ the teacher page, each tab and state
def test_teacher_page_every_tab_and_state(new_page, base):
    page = teacher(new_page, base)
    seen = {}
    seen["start, one student"] = both_schemes(page, TEACHER_LIVE)
    page.click("details.more summary")
    seen["start, more options"] = both_schemes(page, TEACHER_LIVE)
    page.check("input[name=who][value=class]")
    seen["start, a whole class"] = both_schemes(page, TEACHER_LIVE)
    page.fill("#cls-name", unique("A11y class"))
    page.fill("#cls-names", "Meena\nArun")
    page.click("#start")
    page.wait_for_function("document.getElementById('dlg').open")
    seen["a confirm dialog"] = both_schemes(page, TEACHER_LIVE)
    page.click("#dlg-ok")
    page.wait_for_function("!document.getElementById('codes').hidden")
    seen["exam codes"] = both_schemes(page, TEACHER_LIVE)
    page.click("#tab-papers")
    seen["question papers"] = both_schemes(page, TEACHER_LIVE)
    page.click("#new-paper")
    page.click("#paste-toggle")
    for kind in ("choose", "match", "short", "long"):
        page.click(f'[data-add="{kind}"]')
    seen["paper editor, every kind"] = both_schemes(page, TEACHER_LIVE)
    page.click("#back-to-papers")
    page.wait_for_function("document.getElementById('dlg').open")
    seen["leave-without-saving dialog"] = both_schemes(page, TEACHER_LIVE)
    page.keyboard.press("Escape")
    page.click("#tab-results")
    seen["answer papers, list"] = both_schemes(page, TEACHER_LIVE)
    page.click("#marks-open")
    seen["answer papers, marks box"] = both_schemes(page, TEACHER_LIVE)
    page.check("input[name=view-mode][value=live]")
    seen["answer papers, live"] = both_schemes(page, TEACHER_LIVE)
    everything = [v for vs in seen.values() for v in vs]
    # only the known findings (R53-A-2) may be on the page, in the states that show a Tamil paper title or hint
    unexpected, _ = split(everything, KNOWN_TEACHER)
    assert not unexpected, "new accessibility violations:\n  " + "\n  ".join(
        f"{state}: {v}" for state, vs in seen.items() for v in vs if v in unexpected)
    _, gone = split(everything, KNOWN_TEACHER)
    assert not gone, f"a known finding is fixed (remove it from KNOWN_TEACHER and its xfail mark): {gone}"
    assert page.errors == []


def test_R53_A2_teacher_page_marks_tamil_with_lang(new_page, base):
    page = teacher(new_page, base, "#papers")
    page.click("#new-paper")
    bad = [v for v in run_rules(page, TEACHER_LIVE) if v.startswith("lang")]
    page.click("#back-to-papers")
    bad += [v for v in run_rules(page, TEACHER_LIVE) if v.startswith("lang")]
    assert bad == []


# ------------------------------------------------------------------ the student page (exam path: findings only)
def test_student_page_chooser_pinned(new_page, base):
    page = new_page()
    page.goto(f"{base}/")
    page.wait_for_selector("#chooser", state="visible")
    pinned(both_schemes(page, STUDENT_LIVE), KNOWN_STUDENT_CHOOSER, "the language chooser")
    assert page.errors == []


def test_student_page_exam_pinned(new_page, base):
    ex = new_exam(base, unique("A11y"), lang="en")
    page = new_page()
    open_exam(page, base, ex["id"], ex["token"])
    welcome = both_schemes(page, STUDENT_LIVE)
    begin(page)
    answering = both_schemes(page, STUDENT_LIVE)
    pinned(welcome, KNOWN_STUDENT_EXAM, "the student page before it starts")
    pinned(answering, KNOWN_STUDENT_EXAM, "the student page, answering")
    assert page.errors == []
    api(base, "DELETE", f"/api/session/{ex['id']}")


@pytest.mark.xfail(strict=True, reason="R53-A-3: on the student page the language chooser (static/index.html:20-36) and the exam header "
                   "(index.html:49) show Tamil words with no lang=ta: <h1 class=brand> “எழுத்து”, the label “…say English or "
                   "தமிழ்”, the hint “…· ஏதேனும் ஒரு விசையை…”, and <p class=brand-s> “எழுத்து”. Exam path (read-only finding). "
                   "Fix: wrap each Tamil run in <span lang=ta>.")
def test_R53_A3_student_page_marks_tamil_with_lang(new_page, base):
    page = new_page()
    page.goto(f"{base}/")
    page.wait_for_selector("#chooser", state="visible")
    assert [v for v in run_rules(page, STUDENT_LIVE) if v.startswith("lang")] == []


@pytest.mark.xfail(strict=True, reason="R53-A-4: the student's exam view has no visible h1 (the only h1 is in the hidden chooser, "
                   "index.html:21) and its first heading is the h2 question (#qta, index.html:63): a screen reader's heading "
                   "list has no page title and starts at level 2. Exam path (read-only finding). Fix: an h1 (the paper title) "
                   "in the exam header.")
def test_R53_A4_student_exam_view_has_one_h1(new_page, base):
    ex = new_exam(base, unique("A11y"), lang="en")
    page = new_page()
    open_exam(page, base, ex["id"], ex["token"])
    try:
        assert [v for v in run_rules(page, STUDENT_LIVE) if v.startswith("headings")] == []
    finally:
        api(base, "DELETE", f"/api/session/{ex['id']}")


@pytest.mark.xfail(strict=True, reason="R53-A-5: on the student page the EXAM pill (#mode, text colour --live #ff5a4f) is 2.82:1 on the "
                   "light theme's pale background, and the empty “—” in #heard and #understood is #666 on the dark theme's "
                   "#191c23, 2.97:1 (need 4.5:1; static/style.css). Exam path (read-only finding). Fix: a darker red for the "
                   "light scheme, a lighter grey for the dark one.")
def test_R53_A5_student_mode_pill_contrast(new_page, base):
    ex = new_exam(base, unique("A11y"), lang="en")
    page = new_page()
    open_exam(page, base, ex["id"], ex["token"])
    try:
        assert [v for v in both_schemes(page, STUDENT_LIVE) if "contrast" in v] == []
    finally:
        api(base, "DELETE", f"/api/session/{ex['id']}")


def test_R53_A6_check_page_contrast_and_lang(new_page, base):
    page = new_page()
    page.goto(f"{base}/static/check.html")
    page.click("#check-start")
    page.wait_for_function("!document.getElementById('voice-step').hidden || !document.getElementById('flow-step').hidden")
    page.wait_for_selector("#results .badge")  # the first verdict (the network step) is in the list
    assert both_schemes(page, ["#summary", "#voice-step"]) == []


def test_R53_A8_live_cards_do_not_skip_a_heading_level(new_page, base):
    ex = new_exam(base, unique("Live"), lang="en")
    try:
        page = teacher(new_page, base, "#live")
        page.wait_for_selector("#live .live-card")
        assert [v for v in run_rules(page, TEACHER_LIVE) if v.startswith("headings")] == []
    finally:
        api(base, "DELETE", f"/api/session/{ex['id']}")
