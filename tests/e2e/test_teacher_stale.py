"""Round 45, item 3: the answer-papers list says when it is out of date, and recovers by itself."""
import pytest

from .conftest import new_exam, unique

pytestmark = pytest.mark.e2e


def test_live_view_goes_stale_and_recovers(new_page, base):
    new_exam(base, unique("Stale"))
    t = new_page()
    t.goto(base + "/teacher#live")
    t.wait_for_function("() => document.getElementById('updated').textContent.startsWith('Updated')")
    t.route("**/api/sessions*", lambda r: r.abort())
    t.wait_for_function("() => document.getElementById('updated').textContent.startsWith('Not updated since')", timeout=15000)
    assert "stale" in (t.get_attribute("#live", "class") or "")
    assert "not up to date" in t.inner_text("#toast")
    t.unroute("**/api/sessions*")
    t.wait_for_function("() => document.getElementById('updated').textContent.startsWith('Updated')", timeout=15000)
    assert "stale" not in (t.get_attribute("#live", "class") or "")
    assert t.errors == []


def test_first_load_failing_says_so(new_page, base):
    t = new_page()
    t.route("**/api/sessions*", lambda r: r.abort())
    t.goto(base + "/teacher#results")
    t.wait_for_function("() => document.getElementById('rows').textContent.includes('Could not load the answer papers')")
    assert t.inner_text("#updated").startswith("Not loaded.")
    assert t.errors == []
