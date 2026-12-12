"""The voice-first start on /: any key wakes it, then it says whether an exam is open and how to start."""
import pytest

from .conftest import FAST, PAPER, api, heard, st, wait_heard

pytestmark = pytest.mark.e2e


@pytest.fixture
def exams_closed(base):
    """No exam open for the test; whatever was open is opened again afterwards."""
    was = [e["id"] for e in api(base, "GET", "/api/exams").json()]
    for i in was:
        api(base, "POST", f"/api/exams/{i}/open", json={"open": False})
    yield
    for i in was:
        api(base, "POST", f"/api/exams/{i}/open", json={"open": True})


@pytest.fixture
def one_exam(base):
    ex = api(base, "POST", "/api/exams", json={"paper_id": PAPER, "mode": "exam", "lang": "en"}).json()
    yield ex
    api(base, "DELETE", f"/api/exams/{ex['id']}")


def test_no_exam_announces_and_practice_starts(new_page, base, exams_closed):
    page = new_page()
    page.goto(f"{base}/?debug=1")
    page.wait_for_selector("#chooser", state="visible")
    assert "Press any key to begin" in page.inner_text("#home-wake")
    assert heard(page) == []  # nothing is spoken before a key (browsers would block it)
    page.keyboard.press("Shift")
    page.keyboard.press("x")  # a key that is neither E nor T
    wait_heard(page, "No exam is open right now")
    wait_heard(page, "practice")
    page.fill("#choose-box", "practice")
    page.wait_for_function("window.__ezhuthu !== undefined && window.__ezhuthu.state().paper !== null")
    assert st(page)["mode"] == "practice"


def test_timer_speaks_by_itself_once_the_page_has_user_activation(new_page, base, exams_closed):
    page = new_page()
    page.goto(f"{base}/")
    page.wait_for_selector("#chooser", state="visible")
    woke = page.evaluate("!!(navigator.userActivation && navigator.userActivation.hasBeenActive)")
    if not woke:  # a real student's first key or tap is what gives the page activation
        page.keyboard.press("Shift")
    if woke:
        assert heard(page) == []  # before the 5 seconds: silent
        wait_heard(page, "No exam is open right now", timeout=9000)
    else:
        page.wait_for_timeout(5500)
        wait_heard(page, "No exam is open right now", timeout=9000)


def test_e_still_starts_english_practice(new_page, base, exams_closed):
    page = new_page()
    page.goto(f"{base}/?debug=1")
    page.wait_for_selector("#chooser", state="visible")
    page.keyboard.press("e")
    page.wait_for_function("window.__ezhuthu !== undefined && window.__ezhuthu.state().paper !== null")
    assert page.evaluate("window.__ezhuthu.state().lang") == "en" and st(page)["mode"] == "practice"


def test_exams_open_wake_key_announces_and_voice_picks(new_page, base, one_exam):
    page = new_page()
    page.goto(f"{base}/?debug=1")
    page.wait_for_url("**/exams*")
    assert "Press any key to begin" in page.inner_text("#wake")
    assert heard(page) == []
    page.keyboard.press("x")
    wait_heard(page, "ready for you")
    wait_heard(page, "English exam")
    wait_heard(page, "Press the number of your exam")
    n = len(heard(page))
    page.fill("#said", "one")
    wait_heard(page, "tell me who you are", timeout=FAST * 2, since=n)


def test_practice_link_still_shows_chooser_with_exams_open(new_page, base, one_exam):
    page = new_page()
    page.goto(f"{base}/?practice=1")
    page.wait_for_selector("#chooser", state="visible")
    page.keyboard.press("t")
    page.wait_for_function("document.documentElement.lang === 'ta'")
