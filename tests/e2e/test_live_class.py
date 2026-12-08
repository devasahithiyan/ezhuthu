"""Round 41, A1: the teacher watches the class live: a card for each student, with no answer text."""
import pytest

from .conftest import FAST, begin, new_exam, open_exam, session_row, speak, st, unique

pytestmark = pytest.mark.e2e


def card(t, name):
    return t.locator(f'#live .live-card[aria-label="{name}"]')


def test_live_cards_follow_a_student_and_never_show_the_answer(new_page, base):
    name = unique("Livia")
    ex = new_exam(base, name)
    s = new_page()
    open_exam(s, base, ex["id"], ex["token"])
    begin(s)
    speak(s, "oxygen")
    speak(s, "next question")
    assert st(s)["q"] == 1

    t = new_page()
    t.goto(f"{base}/teacher#live")
    c = card(t, name)
    c.wait_for(state="visible")
    # the server hears about the new position when the student's page saves: allow a refresh or two
    t.wait_for_function("(n) => { const c = document.querySelector(`#live .live-card[aria-label=\"${n}\"]`); return c && c.textContent.includes('Question 2 of 4'); }",
                        arg=name, timeout=FAST)
    text = c.inner_text()
    assert name in text and "Question 2 of 4" in text and "1 of 4 answered" in text
    assert "Spoke just now" in text or "Last spoke" in text
    assert "min left" in text
    assert t.locator("#live").is_visible() and not t.locator(".table-wrap").is_visible()
    assert t.locator('input[name="view-mode"][value="live"]').is_checked()
    assert "oxygen" not in t.inner_text("#live").lower()
    assert "idle" not in t.inner_text("#live").lower() and "inactive" not in t.inner_text("#live").lower()

    # pause from the card, then resume
    c.get_by_role("button", name=f"Pause the exam of {name}").click()
    t.locator("#dlg-ok").click()
    t.wait_for_function("(n) => { const c = document.querySelector(`#live .live-card[aria-label=\"${n}\"]`); return c && c.textContent.includes('Paused'); }",
                        arg=name, timeout=FAST)
    assert session_row(base, ex["id"])["paused"] is True
    s.wait_for_function("() => window.__ezhuthu.state().paused === true", timeout=FAST + 5000)
    card(t, name).get_by_role("button", name=f"Start the clock again for {name}").click()
    t.wait_for_function("(n) => { const c = document.querySelector(`#live .live-card[aria-label=\"${n}\"]`); return c && !c.textContent.includes('Paused') && c.textContent.includes('Question 2 of 4'); }",
                        arg=name, timeout=FAST)
    assert session_row(base, ex["id"])["paused"] is False
    s.wait_for_function("() => window.__ezhuthu.state().paused === false", timeout=FAST + 5000)

    # the choice is remembered; the list is one click away and still works
    t.reload()
    card(t, name).wait_for(state="visible")
    t.locator('label:has(input[name="view-mode"][value="list"])').click()
    t.locator(".table-wrap").wait_for(state="visible")
    assert not t.locator("#live").is_visible()
    assert name in t.inner_text("#rows")
    assert t.evaluate("location.hash") == "#results"
    assert t.errors == [] and s.errors == []


def test_a_student_who_has_not_started_has_a_calm_card(new_page, base):
    name = unique("Nila")
    new_exam(base, name)
    t = new_page()
    t.goto(f"{base}/teacher#live")
    c = card(t, name)
    c.wait_for(state="visible")
    text = c.inner_text()
    assert "Not started" in text and "Has not spoken yet" in text
    assert c.get_by_role("button", name="Pause").count() == 0  # nothing to pause before the clock runs
    assert t.errors == []
