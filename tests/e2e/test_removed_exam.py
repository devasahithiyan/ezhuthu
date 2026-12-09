"""Round 43, item 2 (student page): a removed exam is told truthfully, and an idle old tab hears that
the exam moved to another computer."""
import httpx
import pytest

from .conftest import begin, heard_now, new_exam, open_exam, speak, st, unique, wait_heard

pytestmark = pytest.mark.e2e


def test_a_removed_exam_is_said_not_a_connection_problem(new_page, base):
    ex = new_exam(base, unique("Gone"))
    page = new_page()
    open_exam(page, base, ex["id"], ex["token"])
    begin(page)
    speak(page, "oxygen")

    mark = heard_now(page)
    httpx.delete(f"{base}/api/session/{ex['id']}", timeout=15).raise_for_status()
    wait_heard(page, "removed from the exam computer", since=mark, timeout=10_000)

    mark = heard_now(page)
    speak(page, "nitrogen")
    wait_heard(page, "removed from the exam computer", since=mark)
    spoken = page.evaluate("(m) => (window.__spoken || []).slice(m)", mark)
    assert not any("Connection problem" in t for t in spoken)
    assert st(page)["state"] != "finished"
    assert page.errors == []


def test_an_idle_old_tab_hears_the_exam_moved(new_page, base):
    ex = new_exam(base, unique("Moved"))
    page = new_page()
    open_exam(page, base, ex["id"], ex["token"])
    begin(page)
    speak(page, "oxygen")

    mark = heard_now(page)
    code = httpx.post(f"{base}/api/session/{ex['id']}/new-code", timeout=15).json()["code"]
    httpx.post(f"{base}/api/join", json={"code": code}, timeout=15).raise_for_status()
    wait_heard(page, "opened on another computer", since=mark, timeout=15_000)
    assert page.errors == []
