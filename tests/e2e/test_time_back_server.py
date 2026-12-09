"""Round 42, item 3: time the exam computer was off is given back, and the paper says so."""
import json
import time

import pytest

from .conftest import begin, new_exam, open_exam, session_row, speak, unique

pytestmark = pytest.mark.e2e


def test_offline_gap_is_added_and_shown(new_page, base, data_dir):
    ex = new_exam(base, unique("Off"))
    page = new_page()
    open_exam(page, base, ex["id"], ex["token"])
    begin(page)
    speak(page, "oxygen")
    left = session_row(base, ex["id"])["seconds_left"]
    assert left and left > 0
    p = data_dir / ex["id"] / "setup.json"
    cfg = json.loads(p.read_text(encoding="utf-8"))
    t = time.time()
    cfg["offline"] = [[t - 900, t - 600]]
    p.write_text(json.dumps(cfg), encoding="utf-8")
    after = session_row(base, ex["id"])["seconds_left"]
    assert 295 <= after - left <= 305
    clock = page.evaluate(f"fetch('/api/session/{ex['id']}/clock', {{headers: {{'X-Session-Token': '{ex['token']}'}}}}).then(r => r.json())")
    assert clock["offline_s"] == 300
    page.goto(f"{base}/sheet/{ex['id']}")
    assert "The exam computer was off" in page.content()
    assert page.errors == []
