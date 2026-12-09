"""Round 43, item 3: the teacher page warns about low disk space (the endpoint is faked)."""
import json

import pytest

pytestmark = pytest.mark.e2e


def teacher_with(new_page, base, payload):
    page = new_page()
    page.route("**/api/storage", lambda route: route.fulfill(status=200, content_type="application/json",
                                                              body=json.dumps(payload)))
    page.goto(f"{base}/teacher")
    page.wait_for_function("() => document.querySelector('.join-url') && document.querySelector('.join-url').textContent !== '/join'")
    return page


def test_very_low_is_a_red_notice(new_page, base):
    page = teacher_with(new_page, base, {"free_mb": 120, "level": "very_low"})
    page.wait_for_selector("#disk-warn", state="visible")
    assert "Almost no space" in page.inner_text("#disk-warn")
    assert "120 MB free" in page.inner_text("#disk-warn")
    assert "bad" in page.get_attribute("#disk-warn", "class").split()
    assert page.errors == []


def test_low_shows_gigabytes(new_page, base):
    page = teacher_with(new_page, base, {"free_mb": 1536, "level": "low"})
    page.wait_for_selector("#disk-warn", state="visible")
    assert "1.5 GB free" in page.inner_text("#disk-warn")
    assert "warn" in page.get_attribute("#disk-warn", "class").split()
    assert page.errors == []


@pytest.mark.parametrize("payload", [{"free_mb": 50000, "level": "ok"}, {"free_mb": None, "level": "unknown"}])
def test_ok_and_unknown_stay_hidden(new_page, base, payload):
    page = teacher_with(new_page, base, payload)
    page.wait_for_timeout(800)
    assert page.is_hidden("#disk-warn")
    assert page.errors == []
