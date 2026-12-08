"""Round 41, A3: when the server cannot tell students' laptops where to go, the teacher types the address."""
import json

import pytest

from .conftest import FAST

pytestmark = pytest.mark.e2e


def no_lan(page):
    def fulfil(route):
        r = route.fetch()
        data = r.json()
        data["lan_url"] = None
        route.fulfill(response=r, body=json.dumps(data))
    page.route("**/api/config", fulfil)


def open_class(page, base):
    no_lan(page)
    page.goto(f"{base}/teacher")
    page.wait_for_function("() => document.querySelector('.join-url') && document.querySelector('.join-url').textContent !== '/join'")
    page.locator('label:has(input[name="who"][value="class"])').click()


def test_the_teacher_types_the_address_once_and_it_is_kept(new_page, base):
    page = new_page()
    open_class(page, base)
    box = page.locator("#addr-box")
    box.wait_for(state="visible")
    assert "Student laptops cannot open" in box.inner_text()
    assert "<this computer's Wi-Fi address>" in page.locator("#how-class .join-url").inner_text()

    page.fill("#addr-in", "not an address!")
    page.click("#addr-check")
    assert "Type only the address" in page.inner_text("#addr-msg")

    page.fill("#addr-in", "10.255.255.1")  # nothing answers there: the page's own network rule refuses it
    page.click("#addr-check")
    page.wait_for_function("() => document.getElementById('addr-msg').textContent.includes('Nothing answered')", timeout=FAST)
    assert "http://10.255.255.1:" in page.inner_text("#addr-msg")
    assert page.evaluate("localStorage.getItem('ezhuthu:address')") is None

    here = base.split("//")[1]  # 127.0.0.1:<port>
    page.fill("#addr-in", here)
    page.click("#addr-check")
    page.wait_for_function("() => document.getElementById('addr-msg').textContent.startsWith('Saved.')", timeout=FAST)
    assert f"http://{here}/join" in page.inner_text("#addr-msg")
    assert page.locator("#how-class .join-url").inner_text() == f"http://{here}/join"
    assert page.evaluate("localStorage.getItem('ezhuthu:address')") == here

    page.reload()  # it survives a reload
    page.wait_for_function(f"() => document.querySelector('.join-url').textContent === 'http://{here}/join'", timeout=FAST)
    page.locator('label:has(input[name="who"][value="class"])').click()
    assert page.locator("#addr-box").is_hidden()
    assert page.locator("#addr-saved").is_visible()
    page.click("#addr-forget")  # and can be typed again
    assert page.locator("#addr-box").is_visible() and page.locator("#addr-in").input_value() == ""
    assert page.errors == []


def test_the_join_link_fills_the_code_and_cleans_the_address(new_page, base):
    page = new_page()
    page.goto(f"{base}/join?code=ABCD-EFGH")
    assert page.input_value("#code") == "ABCD-EFGH"
    assert page.evaluate("location.pathname + location.search") == "/join"
    assert page.evaluate("document.activeElement.id") == "join-btn"
    assert page.locator("#join-msg").inner_text() == ""  # nothing was submitted
    assert page.errors == []
