"""The "Test this computer" page, in a real browser against the real server."""
import json
import struct

import pytest

from .conftest import SPEECH_STUB, api, heard_now, unique, wait_heard  # noqa: F401


def total(base):
    return int(api(base, "GET", "/api/sessions?limit=1").headers["X-Total-Count"])


def row(page, key, level):
    page.wait_for_selector(f"#row-{key}[data-level={level}]")
    return page.inner_text(f"#row-{key}")


def test_tamil_check_on_a_server_without_a_voice(new_page, base):
    total0 = total(base)
    page = new_page()
    page.goto(f"{base}/static/check.html?debug=1")
    page.click("#check-start")
    wait_heard(page, "சோதிக்கிறோம்")  # the stub voice speaks Tamil
    page.click("#heard-yes")
    assert "own browser" in row(page, "voice", "warn")
    wait_heard(page, "வணக்கம்")
    page.fill("#check-box", "வணக்கம்")
    assert "“வணக்கம்”" in row(page, "flow", "ok")
    row(page, "lang", "ok")
    assert "no recordings are kept" in row(page, "mic", "warn")  # headless Chrome refuses the microphone
    assert "exam computer itself" in row(page, "net", "ok")
    page.wait_for_function("document.querySelector('#summary').textContent.includes('Ready for the exam.')")
    assert total(base) == total0
    assert page.errors == []


def test_flow_in_the_wrong_language(new_page, base):
    page = new_page()
    page.goto(f"{base}/static/check.html?debug=1")
    page.click("#check-start")
    page.click("#heard-yes")
    wait_heard(page, "வணக்கம்")
    page.fill("#check-box", "Vanakkam")
    assert "set the language to Tamil" in row(page, "lang", "fix")
    page.wait_for_function("document.querySelector('#summary').textContent.includes('Fix the items')")
    p2 = new_page()
    p2.goto(f"{base}/static/check.html?debug=1")
    p2.check("#clang-en")
    p2.click("#check-start")
    p2.click("#heard-yes")
    wait_heard(p2, "Hello")
    p2.fill("#check-box", "ஹலோ")
    assert "set Wispr Flow's language to English" in row(p2, "lang", "fix")
    assert page.errors == [] and p2.errors == []


def test_nothing_typed_then_try_again(new_page, base):
    page = new_page()
    page.goto(f"{base}/static/check.html?debug=1&wait=2")
    page.click("#check-start")
    page.click("#heard-yes")
    assert "Nothing was typed" in row(page, "flow", "fix")
    assert "Not tested" in page.inner_text("#row-lang")
    page.click("#flow-again")
    page.fill("#check-box", "வணக்கம்")
    row(page, "flow", "ok")
    row(page, "lang", "ok")
    assert page.errors == []


def wav(seconds=0.3, rate=8000) -> bytes:
    n = int(seconds * rate)
    data = struct.pack(f"<{n}h", *[0] * n)
    return (b"RIFF" + struct.pack("<I", 36 + len(data)) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16)
            + b"data" + struct.pack("<I", len(data)) + data)


def test_exam_voice_from_the_server(new_page, base):
    page = new_page()
    served = []

    def config(route):
        r = route.fetch()
        d = r.json()
        d["tts"] = "macos"
        route.fulfill(response=r, body=json.dumps(d), headers={**r.headers, "content-type": "application/json"})

    def tts(route):
        served.append(route.request.post_data)
        route.fulfill(status=200, body=wav(), content_type="audio/wav")
    page.route("**/api/config", config)
    page.route("**/api/tts", tts)
    page.goto(f"{base}/static/check.html?debug=1")
    page.click("#check-start")
    page.click("#heard-yes")
    assert "The speakers work" in row(page, "voice", "ok")
    assert served
    assert page.errors == []


def test_microphone_records(browser, base):
    args = ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream", "--autoplay-policy=no-user-gesture-required"]
    try:
        try:  # the same browser the other tests use: installed Chrome first
            b2 = browser.browser_type.launch(channel="chrome", headless=True, args=args)
        except Exception:
            b2 = browser.browser_type.launch(headless=True, args=args)
    except Exception as e:  # a browser that cannot fake a microphone
        pytest.skip(f"cannot launch Chrome with a fake microphone: {e}")
    try:
        ctx = b2.new_context(permissions=["microphone"])
        ctx.add_init_script(SPEECH_STUB)

        def local_only(route):
            url = route.request.url
            host = url.split("/")[2].split(":")[0] if "://" in url else ""
            return route.continue_() if url.startswith(("data:", "blob:", "about:")) or host == "127.0.0.1" else route.abort()
        ctx.route("**/*", local_only)
        page = ctx.new_page()
        page.set_default_timeout(15_000)
        page.goto(f"{base}/static/check.html?debug=1")
        page.click("#check-start")
        page.click("#heard-yes")
        page.wait_for_timeout(1500)
        wait_heard(page, "வணக்கம்")
        page.fill("#check-box", "வணக்கம்")
        assert "recorded" in row(page, "mic", "ok")
    finally:
        b2.close()


def test_join_links_to_the_check(base):
    assert 'href="/static/check.html"' in api(base, "GET", "/join").text
