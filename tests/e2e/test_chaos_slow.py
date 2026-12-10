"""K9, browser chaos, slow tier (run with EZHUTHU_SLOW=1 or -m slow; under 5 minutes in all).

Reloads at random points of a whole exam, two tabs on one session, the network lost at "yes, submit",
every page at four widths with a sharp screen, and a whole short exam over a slow server.
Seeded: EZHUTHU_SEED (default 53). Failures print the seed. Same console rule as test_chaos.py."""
import json
import os
import random
import time

import pytest

from .conftest import (FAST, SPEECH_STUB, api, begin, heard, heard_now, new_exam, open_exam, session_row, settle, speak, st,
                       unique, wait_heard)
from .test_chaos import SHORT, Watch, server_lines, server_session, token_headers, wait_idle

pytestmark = [pytest.mark.e2e, pytest.mark.slow]
SEED = int(os.environ.get("EZHUTHU_SEED", "53"))
LONG = "Photosynthesis is the process by which green plants make food using sunlight water and carbon dioxide"

# a whole exam, one utterance at a time: (what is said, what must hold afterwards in the page state)
SCRIPT = ["oxygen", "next question", "acid", "next question", SHORT, "next question", LONG, "I am done", "yes"]


def wake(page):
    """After a reload: wait for the page, wake it with a key that types, hear 'Welcome back'."""
    page.wait_for_function("window.__ezhuthu !== undefined && window.__ezhuthu.state().paper !== null")
    if st(page)["state"] == "finished":
        return  # a submitted exam has no 'Welcome back'; a key only says it is closed
    mark = heard_now(page)
    page.keyboard.press("b")
    wait_heard(page, "Welcome back", since=mark)
    settle(page)


def test_reloads_at_ten_random_points_of_a_full_exam(new_page, base):
    rng = random.Random(SEED)
    ex = new_exam(base, unique("Reloads"))
    page = new_page()
    w = Watch(page)
    open_exam(page, base, ex["id"], ex["token"])
    begin(page)
    # ten reload points among the boundaries between steps (0 = right after the exam began; len = after the last step)
    # (not between "I am done" and "yes": a reload there drops the pending submit, see the xfail test below)
    points = sorted(rng.choices([i for i in range(len(SCRIPT) + 1) if i != SCRIPT.index("yes")], k=10))
    done = 0
    for i in range(len(SCRIPT) + 1):
        for _ in range(points.count(i)):
            before = st(page)
            page.reload()
            wake(page)
            after = st(page)
            done += 1
            assert after["answers"] == before["answers"], f"[seed {SEED}] reload {done} at step {i}: answers {before['answers']} -> {after['answers']}"
            assert after["q"] == before["q"] and after["choices"] == before["choices"], f"[seed {SEED}] reload {done} at step {i}: place lost"
        if i < len(SCRIPT) and st(page)["state"] != "finished":
            speak(page, SCRIPT[i])
    assert done == 10
    try:
        page.wait_for_function("() => window.__ezhuthu.state().state === 'finished'", timeout=20_000)
    except Exception:
        raise AssertionError(f"[seed {SEED}] reload points {points}: the exam did not finish; state {st(page)}; heard {heard(page)[-4:]}")
    row = session_row(base, ex["id"])
    assert row["finished"] and row["integrity"] is True and row["answered"] == 4, f"[seed {SEED}] {row}"
    ses = server_session(base, ex)
    assert ses["choices"].get("1") == 0 or ses["choices"].get(1) == 0
    assert ses["answers"][0] == ["oxygen."] or any("oxygen" in t for t in ses["answers"][0])
    assert any("conductor" in t for t in ses["answers"][2]) and any("hotosynthesis" in t for t in ses["answers"][3])
    # nothing was said twice: each answer sentence group exists exactly once on the server
    texts = [u["raw"] for u in server_lines(base, ex, "utterances.jsonl")]
    assert texts.count("oxygen") == 1 and texts.count(SHORT) == 1 and texts.count(LONG) == 1, f"[seed {SEED}] {texts}"
    assert len([e for e in server_lines(base, ex, "audit.jsonl") if e.get("type") == "start"]) == 1
    w.assert_clean()


def test_two_tabs_on_one_session(new_page, base):
    """Two tabs share one session key. Records what the server does when a stale tab saves (R53-C2): the
    paper must stay consistent and verified, and no page may fail."""
    ex = new_exam(base, unique("Tabs"))
    a, b = new_page(), new_page()
    wa, wb = Watch(a), Watch(b)
    open_exam(a, base, ex["id"], ex["token"])
    open_exam(b, base, ex["id"], ex["token"])
    begin(a)
    begin(b)  # B opened before A said anything: it does not know what A will write
    speak(a, "oxygen")
    a.wait_for_function("""async () => { const u = new URL(location.href);
        const r = await (await fetch('/api/session/' + u.searchParams.get('session'), { headers: { 'X-Session-Token': u.searchParams.get('k') } })).json();
        return (r.answers[0] || []).length === 1; }""")
    speak(b, "next question")  # B now saves its own, older picture of the paper
    b.wait_for_function("() => window.__ezhuthu.state().q === 1")
    time.sleep(1.0)
    ses = server_session(base, ex)
    row = session_row(base, ex["id"])
    assert row["integrity"] is True, "the two tabs left the paper unverifiable"
    assert len(server_lines(base, ex, "utterances.jsonl")) == 1  # the server's own record never loses a word
    # whatever the answers now are, they are one tab's complete picture, not a blend of both
    assert ses["answers"][0] in ([], ["oxygen."]), ses["answers"][0]
    wa.assert_clean()
    wb.assert_clean()


@pytest.mark.xfail(strict=True, reason="R53-C2: a stale second tab's save replaces answers the first tab already had acknowledged; "
                   "the words stay in utterances.jsonl but leave the paper")
def test_two_tabs_keep_every_acknowledged_answer(new_page, base):
    ex = new_exam(base, unique("Tabs2"))
    a, b = new_page(), new_page()
    open_exam(a, base, ex["id"], ex["token"])
    open_exam(b, base, ex["id"], ex["token"])
    begin(a)
    begin(b)
    speak(a, "oxygen")
    a.wait_for_function("""async () => { const u = new URL(location.href);
        const r = await (await fetch('/api/session/' + u.searchParams.get('session'), { headers: { 'X-Session-Token': u.searchParams.get('k') } })).json();
        return (r.answers[0] || []).length === 1; }""")
    speak(b, "next question")
    time.sleep(1.0)
    assert server_session(base, ex)["answers"][0], "the answer tab A had saved is gone from the paper"


def _ready_to_submit(new_page, base):
    ex = new_exam(base, unique("Submit"))
    page = new_page()
    w = Watch(page)
    open_exam(page, base, ex["id"], ex["token"])
    begin(page)
    for line in SCRIPT[:7]:
        speak(page, line)
    speak(page, "I am done")
    wait_heard(page, "submit")
    return ex, page, w


def test_no_connection_when_the_student_says_yes_to_submit(new_page, base):
    """The whole connection is gone when the student answers the submit question: they are told to say it again,
    nothing is submitted or half-written, and 'yes' works once the connection is back."""
    ex, page, w = _ready_to_submit(new_page, base)
    ctx = page.context
    with w.chaos():
        ctx.set_offline(True)
        mark = heard_now(page)
        speak(page, "yes")
        wait_heard(page, "Connection problem", since=mark)
        assert not session_row(base, ex["id"]).get("finished"), "the paper was submitted without the page reaching the server"
        assert st(page)["state"] != "finished"
        ctx.set_offline(False)
    speak(page, "yes")
    page.wait_for_function("() => window.__ezhuthu.state().state === 'finished'", timeout=20_000)
    row = session_row(base, ex["id"])
    assert row["finished"] and row["integrity"] is True and row["answered"] == 4
    assert sum(1 for t in heard(page) if t.startswith("Exam submitted")) == 1
    w.assert_clean()


def test_connection_drops_while_the_submit_is_being_saved(new_page, base):
    """'Yes' is understood, then the connection dies as the paper is saved: 'not submitted yet', retried by itself,
    and 'Exam submitted' is said once, only when the server has it."""
    ex, page, w = _ready_to_submit(new_page, base)
    ctx = page.context
    armed = {"on": True}

    def drop_on_save(route):
        if armed["on"] and route.request.method == "POST":
            armed["on"] = False
            ctx.set_offline(True)
            return route.abort()
        return route.continue_()
    with w.chaos():
        page.route("**/api/session", drop_on_save)
        mark = heard_now(page)
        page.fill("#wispr-box", "yes")
        wait_heard(page, "not submitted yet", since=mark, timeout=30_000)
        assert st(page)["submitPending"] is True
        assert not session_row(base, ex["id"]).get("finished"), "the paper was submitted while the page could not reach the server"
        page.wait_for_timeout(6000)  # it keeps trying by itself, and keeps failing quietly
        assert st(page)["submitPending"] is True and not session_row(base, ex["id"]).get("finished")
        ctx.set_offline(False)
        wait_heard(page, "Exam submitted", since=mark, timeout=30_000)
        page.unroute("**/api/session")
    page.wait_for_function("() => !window.__ezhuthu.state().submitPending", timeout=20_000)
    row = session_row(base, ex["id"])
    assert row["finished"] and row["integrity"] is True and row["answered"] == 4
    assert sum(1 for t in heard(page) if t.startswith("Exam submitted")) == 1, "the submit was announced more than once"
    w.assert_clean()


@pytest.mark.xfail(strict=True, reason="R53-C13: a reload between 'I am done' and 'yes' drops the pending submit question; "
                   "the next 'yes' is then offered as answer text ('Shall I write it into your answer?') instead of submitting")
def test_reload_while_the_submit_question_is_waiting(new_page, base):
    ex, page, w = _ready_to_submit(new_page, base)
    page.reload()
    wake(page)
    mark = heard_now(page)
    speak(page, "yes")
    page.wait_for_function("() => window.__ezhuthu.state().state === 'finished'", timeout=20_000)
    assert not any("write it into your answer" in t for t in heard(page)[mark:])


# ------------------------------------------------------------------------------------------------ widths
WIDTHS = [(1366, 768), (1024, 768), (768, 1024), (375, 667)]
OVERLAP_JS = """() => {
  const vw = document.documentElement.clientWidth;
  const wide = [...document.querySelectorAll('body *')].filter((el) => {
      const r = el.getBoundingClientRect(); const cs = getComputedStyle(el);
      if (!r.width || cs.display === 'none' || cs.visibility === 'hidden' || el.closest('[hidden]')) return false;
      if (cs.position === 'fixed' || el.closest('table, pre, .scroll, .table-wrap, [style*="overflow"]')) return false;
      let p = el.parentElement; while (p) { const o = getComputedStyle(p).overflowX; if (o === 'auto' || o === 'scroll' || o === 'hidden') return false; p = p.parentElement; }
      return r.right > vw + 1 || r.left < -1; })
    .map((el) => el.tagName.toLowerCase() + (el.id ? '#' + el.id : '') + (el.className && typeof el.className === 'string' ? '.' + el.className.split(' ')[0] : ''));
  const fixed = [...document.querySelectorAll('body *')].filter((el) => {
      const cs = getComputedStyle(el); const r = el.getBoundingClientRect();
      return (cs.position === 'fixed' || cs.position === 'sticky') && r.width > 0 && r.height > 0 && cs.display !== 'none'
        && cs.visibility !== 'hidden' && !el.closest('[hidden]'); });
  const over = [];
  for (let i = 0; i < fixed.length; i++) for (let j = i + 1; j < fixed.length; j++) {
    if (fixed[i].contains(fixed[j]) || fixed[j].contains(fixed[i])) continue;
    const a = fixed[i].getBoundingClientRect(), b = fixed[j].getBoundingClientRect();
    const w = Math.min(a.right, b.right) - Math.max(a.left, b.left), h = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
    if (w > 2 && h > 2) over.push((fixed[i].id || fixed[i].tagName) + ' x ' + (fixed[j].id || fixed[j].tagName));
  }
  return { scrollW: document.documentElement.scrollWidth, vw, bodyW: document.body.scrollWidth, wide: wide.slice(0, 6), overlaps: over };
}"""


@pytest.fixture
def sharp_page(browser, server):
    ctxs = []

    def make(w, h):
        ctx = browser.new_context(viewport={"width": w, "height": h}, device_scale_factor=2)
        ctxs.append(ctx)

        def local_only(route):
            host = route.request.url.split("/")[2].split(":")[0] if "://" in route.request.url else ""
            if route.request.url.startswith(("data:", "blob:", "about:")) or host == "127.0.0.1":
                return route.continue_()
            return route.abort()
        ctx.route("**/*", local_only)
        ctx.add_init_script(SPEECH_STUB)
        page = ctx.new_page()
        page.set_default_timeout(FAST)
        page.set_default_navigation_timeout(45_000)
        page.errors = []
        page.on("pageerror", lambda e: page.errors.append(str(e)))
        return page
    yield make
    for c in ctxs:
        c.close()


def test_every_page_at_four_widths_has_no_sideways_scroll_and_no_overlapping_bars(sharp_page, base):
    ex = new_exam(base, unique("Widths"), mode="practice")
    # a submitted paper, so the answer sheet has something on it
    p0 = sharp_page(1100, 800)
    open_exam(p0, base, ex["id"], ex["token"])
    begin(p0, practice="no")
    speak(p0, "oxygen")
    speak(p0, "I am done")
    wait_heard(p0, "submit")
    speak(p0, "yes")
    p0.wait_for_function("() => window.__ezhuthu.state().state === 'finished'", timeout=20_000)
    api(base, "POST", "/api/class-start", json={"paper_id": "class10_science", "lang": "en", "students": ["Asha", "Ravi"]})
    pages = {
        "student": f"/?session={ex['id']}&k={ex['token']}&debug=1",
        "teacher": "/teacher", "teacher results": "/teacher#results", "teacher papers": "/teacher#papers", "join": "/join",
        "check": "/static/check.html", "sheet": f"/sheet/{ex['id']}", "demo": "/static/demo.html",
    }
    problems = []
    for (w_, h_) in WIDTHS:
        page = sharp_page(w_, h_)
        for name, url in pages.items():
            page.goto(base + url, wait_until="domcontentloaded")
            page.wait_for_timeout(700)
            if "teacher" in name:
                page.wait_for_function("() => document.readyState === 'complete'")
            r = page.evaluate(OVERLAP_JS)
            if r["scrollW"] > r["vw"] + 1 or r["wide"]:
                problems.append(f"{name} at {w_}: sideways scroll (scrollWidth {r['scrollW']} > {r['vw']}) {r['wide']}")
            if r["overlaps"]:
                problems.append(f"{name} at {w_}: overlapping fixed bars {r['overlaps']}")
            if page.errors:
                problems.append(f"{name} at {w_}: pageerror {page.errors}")
                page.errors.clear()
    # known findings are asserted by their own strict xfail tests below; anything else fails here
    unknown = [x for x in problems if not any(x.startswith(k) for k in KNOWN_LAYOUT)]
    assert not unknown, f"[seed {SEED}] " + "; ".join(unknown)


KNOWN_LAYOUT = ("teacher results at 375: sideways scroll",)  # R53-C14


def test_teacher_results_tab_fits_a_phone(sharp_page, base):
    api(base, "POST", "/api/class-start", json={"paper_id": "class10_science", "lang": "en", "students": ["Asha", "Ravi"]})
    page = sharp_page(375, 667)
    page.goto(base + "/teacher#results", wait_until="domcontentloaded")
    page.wait_for_timeout(800)
    r = page.evaluate(OVERLAP_JS)
    assert r["scrollW"] <= r["vw"] + 1, r


def test_a_whole_short_exam_over_a_slow_server(new_page, base):
    """Every request takes 1.5 s longer (Chrome's own network emulation, so requests overlap as on slow Wi-Fi)."""
    ex = new_exam(base, unique("Slow"))
    page = new_page()
    w = Watch(page)
    open_exam(page, base, ex["id"], ex["token"])
    cdp = page.context.new_cdp_session(page)
    cdp.send("Network.enable")
    cdp.send("Network.emulateNetworkConditions", {"offline": False, "latency": 1500, "downloadThroughput": -1, "uploadThroughput": -1})
    begin(page)
    for line in ["oxygen", "next question", "acid", "next question", SHORT, "I am done"]:
        speak(page, line, timeout=40_000)
    wait_heard(page, "submit", timeout=40_000)
    speak(page, "yes", timeout=40_000)
    page.wait_for_function("() => window.__ezhuthu.state().state === 'finished'", timeout=60_000)
    cdp.send("Network.emulateNetworkConditions", {"offline": False, "latency": 0, "downloadThroughput": -1, "uploadThroughput": -1})
    row = session_row(base, ex["id"])
    assert row["finished"] and row["integrity"] is True, row
    texts = [u["raw"] for u in server_lines(base, ex, "utterances.jsonl")]
    assert texts == ["oxygen", "acid", SHORT], f"[seed {SEED}] {texts}"
    ses = server_session(base, ex)
    assert ses["answers"] == st(page)["answers"]
    assert sum(1 for t in heard(page) if t.startswith("Exam submitted")) == 1
    w.assert_clean()
