"""Round 42, item 3 (student page): time up is not submitted while the exam computer cannot be
reached, and time the server gave back is announced."""
import json
import time

import httpx
import pytest

from .conftest import begin, heard_now, new_exam, open_exam, session_row, speak, st, unique, wait_heard

pytestmark = pytest.mark.e2e


def test_time_up_is_not_submitted_while_the_exam_computer_cannot_be_reached(new_page, base):
    ex = new_exam(base, unique("Gita"))
    page = new_page()
    open_exam(page, base, ex["id"], ex["token"])
    begin(page)
    speak(page, "oxygen")

    page.route("**/api/session/*/clock", lambda route: route.abort())
    page.wait_for_function("() => window.__ezhuthu.state().clockOk === false", timeout=20_000)
    mark = heard_now(page)
    page.evaluate("() => { window.__ezhuthu.state().deadline = Date.now() - 20000; }")
    wait_heard(page, "cannot reach the exam computer", since=mark, timeout=15_000)
    time.sleep(2.5)  # the guard must hold on later ticks too
    assert st(page)["state"] == "answer"
    assert not session_row(base, ex["id"])["finished"]
    assert page.evaluate("() => window.__spoken.filter(t => t.includes('cannot reach the exam computer')).length") == 1

    page.unroute("**/api/session/*/clock")
    page.wait_for_function("() => window.__ezhuthu.state().clockOk === true", timeout=20_000)
    left = session_row(base, ex["id"])["seconds_left"]
    page.wait_for_function("(left) => Math.abs(window.__ezhuthu.state().deadline - Date.now() - left * 1000) < 6000",
                           arg=left, timeout=20_000)
    time.sleep(2)
    assert st(page)["state"] == "answer"
    assert not session_row(base, ex["id"])["finished"]
    assert page.errors == []


def test_time_given_back_is_announced(new_page, base, data_dir):
    ex = new_exam(base, unique("Hari"))
    probe = httpx.get(f"{base}/api/session/{ex['id']}/clock", params={"k": ex["token"]}, headers={"X-Session-Key": ex["token"]})
    if probe.status_code == 200 and "offline_s" not in probe.json():
        pytest.skip("the server does not send offline_s yet")
    page = new_page()
    open_exam(page, base, ex["id"], ex["token"])
    begin(page)
    speak(page, "oxygen")
    before = session_row(base, ex["id"])["seconds_left"]

    setup = data_dir / ex["id"] / "setup.json"
    cfg = json.loads(setup.read_text(encoding="utf-8"))
    now = time.time()
    cfg.setdefault("offline", []).append([now - 900, now - 600])  # 5 minutes
    setup.write_text(json.dumps(cfg), encoding="utf-8")

    mark = heard_now(page)
    wait_heard(page, "given back", since=mark, timeout=20_000)
    after = session_row(base, ex["id"])["seconds_left"]
    assert 280 <= after - before <= 320
    assert page.errors == []
