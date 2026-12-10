"""Round 53: the printable teacher guide prints to one or two A4 pages and fits a 1366x768 screen."""
import io

import pytest
from pypdf import PdfReader

pytestmark = pytest.mark.e2e


def watch(page):
    """Console errors and failed requests, kept on the page object."""
    page.console_errors = []
    page.bad_responses = []
    page.on("console", lambda m: page.console_errors.append(m.text) if m.type == "error" else None)
    page.on("response", lambda r: page.bad_responses.append((r.status, r.url)) if r.status >= 400 else None)


def test_guide_prints_on_one_or_two_a4_pages(new_page, base):
    page = new_page()
    watch(page)
    page.goto(f"{base}/static/guide.html")
    page.emulate_media(media="print")
    pdf = page.pdf(format="A4", prefer_css_page_size=True, print_background=True)
    reader = PdfReader(io.BytesIO(pdf))
    pages = len(reader.pages)
    assert 1 <= pages <= 2, f"the guide prints on {pages} pages"
    w, h = (float(x) for x in reader.pages[0].mediabox[2:])
    assert abs(w - 595) < 3 and abs(h - 842) < 3, "the page is not A4"
    text = " ".join(p.extract_text() for p in reader.pages)
    for must in ("Start Ezhuthu", "If something goes wrong", "Please know", "docker compose up --build"):
        assert must in text, must
    assert page.errors == [] and page.console_errors == [] and page.bad_responses == []


def test_guide_fits_a_1366_screen_and_has_no_script(new_page, base):
    page = new_page()
    watch(page)
    page.set_viewport_size({"width": 1366, "height": 768})
    page.goto(f"{base}/static/guide.html")
    wide = page.evaluate("""() => { const w = document.documentElement.clientWidth;
      return [...document.querySelectorAll('body *')].filter((e) => e.getBoundingClientRect().right > w + 1).map((e) => e.tagName + ':' + e.textContent.slice(0, 30)); }""")
    assert wide == [], f"wider than the screen: {wide}"
    assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    assert page.evaluate("document.scripts.length") == 0
    # a phone: nothing sticks out either
    page.set_viewport_size({"width": 375, "height": 700})
    assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    assert page.errors == [] and page.console_errors == [] and page.bad_responses == []


def test_teacher_page_links_to_the_guide(new_page, base):
    page = new_page()
    watch(page)
    page.goto(f"{base}/teacher")
    link = page.locator("#guide-open")
    assert link.get_attribute("href") == "/static/guide.html"
    assert link.inner_text().strip() == "Printable setup guide"
    with page.context.expect_page() as popup:
        link.click()
    guide = popup.value
    guide.wait_for_load_state("domcontentloaded")
    assert guide.url.endswith("/static/guide.html")
    assert guide.locator("h1").count() == 1
    assert page.errors == [] and page.console_errors == []
