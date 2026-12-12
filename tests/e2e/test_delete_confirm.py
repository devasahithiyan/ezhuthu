"""Round 43, item 2 (teacher): deleting a paper that is still being written needs a stronger confirm."""
import httpx
import pytest

from .conftest import begin, new_exam, open_exam, open_more, speak, unique, wait_heard

pytestmark = pytest.mark.e2e


def start_writing(new_page, base, name):
    ex = new_exam(base, name)
    s = new_page()
    open_exam(s, base, ex["id"], ex["token"])
    begin(s)
    speak(s, "oxygen")
    return ex, s


def test_a_writing_paper_needs_the_tick(new_page, base):
    name = unique("Writing")
    ex, _s = start_writing(new_page, base, name)
    t = new_page()
    t.goto(f"{base}/teacher#results")
    open_more(t, name)
    btn = t.locator(f'[aria-label="Delete the answer paper of {name}"]')
    btn.wait_for(state="visible")
    btn.click()
    t.wait_for_selector("#dlg-ok", state="visible")
    assert "is still writing" in t.inner_text("#dlg-h")
    assert t.is_disabled("#dlg-ok")
    t.check("#dlg-confirm")
    assert t.is_enabled("#dlg-ok")
    t.click("#dlg-ok")
    t.locator("#rows tr", has_text=name).wait_for(state="detached")
    assert httpx.get(f"{base}/api/session/{ex['id']}", headers={"X-Session-Token": ex["token"]}, timeout=10).status_code == 404
    assert t.errors == []


def test_cancel_keeps_the_row_and_resets_the_button(new_page, base):
    name = unique("Cancel")
    ex, _s = start_writing(new_page, base, name)
    t = new_page()
    t.goto(f"{base}/teacher#results")
    open_more(t, name).locator(f'[aria-label="Delete the answer paper of {name}"]').click()
    t.wait_for_selector("#dlg-ok", state="visible")
    assert t.is_disabled("#dlg-ok")
    t.click("#dlg-cancel")
    t.wait_for_selector("#dlg", state="hidden")
    assert t.locator("#rows tr", has_text=name).count() == 1
    open_more(t, name)
    pause = t.locator(f'[aria-label="Pause the exam of {name}"]')
    pause.wait_for(state="visible")
    pause.click()
    t.wait_for_selector("#dlg-ok", state="visible")
    assert t.is_enabled("#dlg-ok")
    t.click("#dlg-cancel")
    assert t.errors == []


def test_a_finished_paper_keeps_the_old_dialog(new_page, base):
    name = unique("Done")
    ex, s = start_writing(new_page, base, name)
    speak(s, "I am done")
    wait_heard(s, "submit")
    speak(s, "yes")
    wait_heard(s, "Exam submitted")
    t = new_page()
    t.goto(f"{base}/teacher#results")
    open_more(t, name).locator(f'[aria-label="Delete the answer paper of {name}"]').click()
    t.wait_for_selector("#dlg-ok", state="visible")
    assert t.inner_text("#dlg-h") == f"Delete the answer paper of {name}?"
    assert t.locator("#dlg-confirm").count() == 0
    assert t.is_enabled("#dlg-ok")
    t.click("#dlg-cancel")
    assert t.errors == []
