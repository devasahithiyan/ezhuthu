"""K9, browser chaos, default tier (4 tests, under 60 s): the student page when the network, the page
itself or the keyboard misbehaves, and what the student would have heard.

Every test fails on a `pageerror`, and on any console error. The only console errors tolerated are the
browser's own report of a request that the test itself broke, and only inside `with watch.chaos():`
(the window in which the test is breaking the network); an aborted request to another host (the harness
blocks them) is never an app error."""
import json
import random
import re
from contextlib import contextmanager

import pytest

from .conftest import FAST, api, begin, heard, heard_now, new_exam, open_exam, session_row, settle, speak, st, unique, wait_heard

pytestmark = pytest.mark.e2e

SHORT = "Ohm's law says the current through a conductor is proportional to the voltage across it"
NET_NOISE = re.compile(r"^(Failed to load resource: net::ERR_(INTERNET_DISCONNECTED|FAILED|ABORTED|TIMED_OUT)"
                       r"|Error: /api/[\w/.\-]+: (Failed to fetch|timed out|signal is aborted.*|Load failed))")


class Watch:
    """Collects pageerrors and console errors; `chaos()` marks a window in which broken-network noise is expected."""

    def __init__(self, page):
        self.page, self.bad, self.in_chaos = page, [], False
        page.on("console", self._console)

    def _console(self, m):
        if m.type != "error":
            return
        url = (m.location or {}).get("url", "")
        if m.text.startswith("Failed to load resource") and url and "127.0.0.1" not in url:
            return  # the harness blocks other hosts on purpose
        if self.in_chaos and NET_NOISE.match(m.text):
            return
        self.bad.append(m.text[:200])

    @contextmanager
    def chaos(self):
        self.in_chaos = True
        try:
            yield
        finally:
            self.in_chaos = False

    def assert_clean(self):
        assert self.page.errors == [], f"pageerror: {self.page.errors}"
        assert self.bad == [], f"console errors: {self.bad}"


def token_headers(ex):
    return {"X-Session-Token": ex["token"]}


def server_session(base, ex) -> dict:
    return api(base, "GET", f"/api/session/{ex['id']}", headers=token_headers(ex)).json()


def server_lines(base, ex, name):
    text = api(base, "GET", f"/api/session/{ex['id']}/file/{name}").text
    return [json.loads(x) for x in text.splitlines() if x.strip()]


def wait_idle(page, timeout=FAST):
    page.wait_for_function("() => { const S = window.__ezhuthu.state(); return !S.busy && !document.body.classList.contains('speaking'); }",
                           timeout=timeout)


# ------------------------------------------------------------------------------------------------
def test_offline_mid_answer_then_online(new_page, base):
    ex = new_exam(base, unique("Off"))
    page = new_page()
    w = Watch(page)
    open_exam(page, base, ex["id"], ex["token"])
    begin(page)
    speak(page, "oxygen")
    speak(page, "next question")
    ctx = page.context

    # 1. the connection is gone before the student speaks: they are told, nothing is half-written
    n_before = len(server_lines(base, ex, "utterances.jsonl"))
    with w.chaos():
        ctx.set_offline(True)
        mark = heard_now(page)
        speak(page, "acid")
        wait_heard(page, "Connection problem", since=mark)
        assert st(page)["choices"].get("1") is None and st(page)["choices"].get(1) is None, "an answer was accepted that the server never saw"
        ctx.set_offline(False)
    assert len(server_lines(base, ex, "utterances.jsonl")) == n_before
    speak(page, "acid")  # the student says it again, as they were told
    assert st(page)["choices"].get("1") == 0 or st(page)["choices"].get(1) == 0
    speak(page, "next question")

    # 2. the connection drops exactly when the answer is being saved: kept here, tried again, "Saved" heard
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
        speak(page, SHORT)
        wait_heard(page, "Could not save just now", since=mark)
        ctx.set_offline(False)
        wait_heard(page, "Saved. Your answers are safe now", since=mark, timeout=20_000)
        page.unroute("**/api/session")
    settle(page)
    mine = st(page)["answers"]
    ses = server_session(base, ex)
    assert ses["answers"] == mine and any("conductor" in t for t in ses["answers"][2]), "the answer is not on the server"
    assert session_row(base, ex["id"])["integrity"] is True
    w.assert_clean()


def test_reload_between_two_turns_restores_state_without_a_second_start(new_page, base):
    ex = new_exam(base, unique("Reload"))
    page = new_page()
    w = Watch(page)
    open_exam(page, base, ex["id"], ex["token"])
    begin(page)
    speak(page, "oxygen")
    speak(page, "next question")
    speak(page, "acid")
    before = st(page)
    # the server has this position before the tab goes
    page.wait_for_function("""async () => { const u = new URL(location.href);
        const r = await (await fetch('/api/session/' + u.searchParams.get('session'), { headers: { 'X-Session-Token': u.searchParams.get('k') } })).json();
        return r.q === 1 && (r.answers[1] || []).length >= 0 && r.events.length >= 3; }""")
    starts = lambda: [e for e in server_lines(base, ex, "audit.jsonl") if e.get("type") == "start"]
    assert len(starts()) == 1
    for round_ in range(2):  # twice: a reload of a reloaded page
        mark_utts = len(server_lines(base, ex, "utterances.jsonl"))
        page.reload()
        page.wait_for_function("window.__ezhuthu !== undefined && window.__ezhuthu.state().paper !== null")
        s = st(page)
        assert s["q"] == before["q"] and s["answers"] == before["answers"], f"round {round_}: the page did not restore its place"
        assert s["choices"] == before["choices"]
        page.keyboard.press("b")  # wakes the page, as in round 40: the key must not become an answer ("b" would pick option B)
        wait_heard(page, "Welcome back")
        settle(page)
        assert st(page)["answers"] == before["answers"], "the waking key became an answer"
        assert len(server_lines(base, ex, "utterances.jsonl")) == mark_utts, "waking the page recorded a phantom utterance"
        assert len(starts()) == 1, f"round {round_}: a second 'start' was logged"
    speak(page, "next question")  # and the exam goes on from where it was
    speak(page, SHORT)
    page.wait_for_function("""async () => { const u = new URL(location.href);
        const r = await (await fetch('/api/session/' + u.searchParams.get('session'), { headers: { 'X-Session-Token': u.searchParams.get('k') } })).json();
        return r.q === 2 && (r.answers[2] || []).length === 1; }""")
    ses = server_session(base, ex)
    assert "conductor" in ses["answers"][2][0] and ses["answers"][0] == before["answers"][0]
    assert len(starts()) == 1
    assert session_row(base, ex["id"])["integrity"] is True
    w.assert_clean()


def test_a_slow_intent_call_does_not_write_twice(new_page, base):
    ex = new_exam(base, unique("Slow"))
    page = new_page()
    w = Watch(page)
    open_exam(page, base, ex["id"], ex["token"])
    begin(page)
    speak(page, "oxygen")
    speak(page, "next question")
    speak(page, "acid")
    speak(page, "next question")  # Q3, a short answer
    held = []

    def hold_first(route):
        if not held:
            held.append(route)  # released by the test after three seconds
        else:
            route.continue_()

    page.route("**/api/intent", hold_first)
    before = len(server_lines(base, ex, "utterances.jsonl"))
    page.fill("#wispr-box", SHORT)
    page.keyboard.press("Enter")
    page.wait_for_function("() => window.__ezhuthu.state().busy === true")
    for _ in range(6):  # an impatient Enter, repeatedly, and the same words typed again while the call hangs
        page.keyboard.press("Enter")
        page.wait_for_timeout(500)
    assert held, "the intent call was never made"
    assert len(server_lines(base, ex, "utterances.jsonl")) == before, "something was recorded before the intent call returned"
    held[0].continue_()
    page.unroute("**/api/intent")
    wait_idle(page, 30_000)
    settle(page)
    lines = server_lines(base, ex, "utterances.jsonl")
    assert len(lines) == before + 1, f"one utterance was recorded {len(lines) - before} times"
    ans = st(page)["answers"][2]
    assert len(ans) == 1 and "conductor" in ans[0], ans
    assert server_session(base, ex)["answers"][2] == ans
    assert not any("Connection problem" in t for t in heard(page))
    assert session_row(base, ex["id"])["integrity"] is True
    w.assert_clean()


NON_TEXT_KEYS = ["Enter", "Escape", "Tab", "Shift+Tab", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "Home", "End", "PageUp",
                 "PageDown", "Backspace", "Delete", "Control+a", "Control+z", "Control+y", "Meta+a", "Meta+z", "Alt+ArrowLeft", "F1",
                 "F2", "F7", "F8", "F9", "F10", "F12", "CapsLock", "Insert", "Shift", "Control", "Alt", "Meta", "ContextMenu"]
LETTERS = "abcdefghijklmnopqrstuvwxyz"


def test_key_mashing_while_speaking_writes_no_answer_from_the_keys(new_page, base):
    ex = new_exam(base, unique("Mash"))
    page = new_page()
    w = Watch(page)
    page.context.add_init_script("""(() => { const s = window.speechSynthesis; if (!s) return;
        s.speak = (u) => { window.__spoken.push(u.text);
          setTimeout(() => u.onstart && u.onstart({}), 5);
          setTimeout(() => u.onend && u.onend({}), window.__lineMs || 5); }; })();""")
    open_exam(page, base, ex["id"], ex["token"])
    begin(page)
    speak(page, "oxygen")
    speak(page, "next question")
    speak(page, "acid")
    speak(page, "next question")  # Q3: a short answer, where any stray text would be written
    rng = random.Random(53)
    base_state = st(page)
    n_utts = len(server_lines(base, ex, "utterances.jsonl"))

    def mash(keys, label):
        page.evaluate("() => { window.__lineMs = 1500; }")
        page.fill("#wispr-box", "repeat")  # the app now speaks (slowly): the keys arrive while it does
        page.wait_for_function("() => window.__ezhuthu.state().busy === true || document.body.classList.contains('speaking')")
        for k in keys:
            page.keyboard.press(k)
        page.evaluate("() => { window.__lineMs = 5; }")
        page.wait_for_function("() => { const S = window.__ezhuthu.state(); return !S.busy && !document.body.classList.contains('speaking') && !document.getElementById('wispr-box').value; }",
                               timeout=45_000)
        s = st(page)
        assert s["answers"] == base_state["answers"], f"{label}: keys changed the answers: {s['answers']}"
        assert s["choices"] == base_state["choices"], f"{label}: keys changed a choice"
        assert s["state"] == "answer" and s["q"] == base_state["q"] and not s["submitPending"], f"{label}: keys moved the exam: {s['state']} q={s['q']}"
        assert len(server_lines(base, ex, "utterances.jsonl")) == n_utts, f"{label}: keys made the server record an utterance"
        assert page.input_value("#wispr-box") == "", f"{label}: text is left in the box"

    # A: 200 random keys that type nothing (arrows, Enter, Escape, Tab, F-keys, shortcuts)
    mash([rng.choice(NON_TEXT_KEYS) for _ in range(200)], "non-text keys")
    page.keyboard.press("Escape")
    # B: keys that type letters go into the dictation box, as Wispr's typing does: they become ONE utterance
    # of exactly those letters, never a command, never twice, never lost
    typed = "".join(rng.choice(LETTERS) for _ in range(40))
    page.fill("#wispr-box", "")
    page.evaluate("() => { window.__lineMs = 5; }")
    page.focus("#wispr-box")
    turns = st(page)["turns"]
    for ch in typed:
        page.keyboard.press(ch)
    page.wait_for_function("(n) => (window.__ezhuthu.state().turns || 0) > n", arg=turns, timeout=15_000)
    wait_idle(page, 30_000)
    settle(page)
    lines = server_lines(base, ex, "utterances.jsonl")
    assert len(lines) == n_utts + 1, f"{len(lines) - n_utts} utterances from one burst of typing"
    assert lines[-1]["raw"].replace(" ", "") == typed, (lines[-1]["raw"], typed)
    s = st(page)
    assert s["state"] == "answer" and s["q"] == base_state["q"], "typing letters moved the exam"
    assert session_row(base, ex["id"])["integrity"] is True
    w.assert_clean()
