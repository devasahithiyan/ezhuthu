"""End-to-end harness: the real server (uvicorn) and the real student page in headless Chrome.

Nothing leaves 127.0.0.1: the server starts with empty API keys and a temporary data folder, and
every browser request to another host is aborted. The browser's speech is replaced by a stub that
records every line the app says, so a test can check what a blind student would have heard."""
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
import uuid
from pathlib import Path

import httpx
import pytest

pytest.importorskip("playwright.sync_api")
from playwright.sync_api import sync_playwright  # noqa: E402

REPO = Path(__file__).resolve().parent.parent.parent
PAPER = "class10_science"
FAST = 15_000  # ms to wait for the app to finish handling one utterance


def pytest_configure(config):
    config.addinivalue_line("markers", "e2e: end-to-end tests that drive a real browser against a real server")


def pytest_collection_modifyitems(items):
    for item in items:
        if "tests/e2e" in str(item.fspath).replace(os.sep, "/") or "tests\\e2e" in str(item.fspath):
            item.add_marker(pytest.mark.e2e)


SPEECH_STUB = """
(() => {
  window.__spoken = [];
  class U { constructor(t) { this.text = t; this.lang = ""; this.rate = 1; this.voice = null; } }
  const voices = [{ name: "Stub Tamil", lang: "ta-IN", default: false, localService: true, voiceURI: "ta" },
                  { name: "Stub English", lang: "en-IN", default: true, localService: true, voiceURI: "en" }];
  const synth = {
    speaking: false, pending: false, paused: false, onvoiceschanged: null,
    getVoices: () => voices,
    speak(u) {
      window.__spoken.push(u.text);
      setTimeout(() => { u.onstart && u.onstart({}); u.onend && u.onend({}); }, 5);
    },
    cancel() {}, pause() {}, resume() {},
    addEventListener() {}, removeEventListener() {},
  };
  Object.defineProperty(window, "SpeechSynthesisUtterance", { value: U, configurable: true, writable: true });
  Object.defineProperty(window, "speechSynthesis", { value: synth, configurable: true });
})();
"""


@pytest.fixture(autouse=True)
def _watchdog():
    """No test may hang the run: after 100 s the test fails with a traceback showing where."""
    import signal
    if not hasattr(signal, "SIGALRM"):
        yield
        return

    def boom(*_):
        raise TimeoutError("end-to-end test took more than 100 s")
    old = signal.signal(signal.SIGALRM, boom)
    signal.alarm(100)
    try:
        yield
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, old)


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="session")
def data_dir():
    with tempfile.TemporaryDirectory(prefix="ezhuthu-e2e-") as d:
        yield Path(d)


@pytest.fixture(scope="session")
def server(data_dir):
    port = _free_port()
    env = {**os.environ, "DATA_DIR": str(data_dir), "TTS_ENGINE": "browser", "PAPER_BUILDER": "1",
           "GROQ_API_KEY": "", "ANTHROPIC_API_KEY": "", "WISPR_API_KEY": "", "PYTHONUNBUFFERED": "1"}
    log = open(data_dir / "server.log", "wb")
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port),
                             "--log-level", "warning"], cwd=REPO, env=env, stdout=log, stderr=subprocess.STDOUT)
    base = f"http://127.0.0.1:{port}"
    try:
        deadline = time.time() + 60  # normally about 1 s; a busy laptop can be far slower
        while time.time() < deadline:
            if proc.poll() is not None:
                raise RuntimeError("the server exited: " + (data_dir / "server.log").read_text(errors="replace")[-800:])
            try:
                if urllib.request.urlopen(base + "/healthz", timeout=1).status == 200:
                    break
            except OSError:
                time.sleep(0.2)
        else:
            raise RuntimeError("the server did not start within 60 s")
        yield base
    finally:
        proc.terminate()
        try:
            proc.wait(5)
        except subprocess.TimeoutExpired:
            proc.kill()
        log.close()


@pytest.fixture(scope="session")
def pw():
    """One Playwright for the whole run (a second one cannot start in the same process)."""
    with sync_playwright() as p:
        yield p


def launch_chrome(p, extra_args=()):
    args = ["--autoplay-policy=no-user-gesture-required", *extra_args]
    try:
        return p.chromium.launch(channel="chrome", headless=True, args=args)
    except Exception:
        try:
            return p.chromium.launch(headless=True, args=args)
        except Exception as e:  # no browser at all: skip, never download one
            pytest.skip(f"no Chrome available for the end-to-end tests: {e}")


@pytest.fixture(scope="session")
def browser(pw):
    b = launch_chrome(pw)
    yield b
    b.close()


@pytest.fixture
def new_page(browser, server):
    """A page for one student: its own context (own storage), speech stubbed, 127.0.0.1 only."""
    contexts = []

    def make():
        ctx = browser.new_context(viewport={"width": 1100, "height": 800})
        contexts.append(ctx)

        def local_only(route):
            host = route.request.url.split("/")[2].split(":")[0] if "://" in route.request.url else ""
            if route.request.url.startswith(("data:", "blob:", "about:")) or host == "127.0.0.1":
                return route.continue_()
            return route.abort()
        ctx.route("**/*", local_only)
        ctx.add_init_script(SPEECH_STUB)
        page = ctx.new_page()
        page.set_default_timeout(FAST)
        page.set_default_navigation_timeout(45_000)  # a page load on a busy laptop can take far longer than a turn
        page.errors = []
        page.on("pageerror", lambda e: page.errors.append(str(e)))
        return page

    yield make
    for c in contexts:
        c.close()


# ------------------------------------------------------------------ helpers
@pytest.fixture
def base(server):
    return server


def unique(prefix="Asha") -> str:
    # always a letter first: an all-digit suffix ("Asha 763467", about 1 in 16) is read as a roll number since round 57
    h = uuid.uuid4().hex
    return f"{prefix} {'abcdef'[int(h[0], 16) % 6]}{h[1:6]}"


def api(base_url: str, method: str, path: str, **kw):
    r = httpx.request(method, base_url + path, timeout=15, **kw)
    r.raise_for_status()
    return r


def new_exam(base_url: str, student: str | None = None, lang="en", paper=PAPER, mode="exam") -> dict:
    return api(base_url, "POST", "/api/setup", json={"paper_id": paper, "mode": mode, "lang": lang,
                                                      "student": student or unique()}).json()


def session_row(base_url: str, sid: str) -> dict:
    rows = api(base_url, "GET", "/api/sessions?limit=1000").json()
    return next((r for r in rows if r["id"] == sid), {})


def open_exam(page, base_url: str, sid: str, token: str, debug=True):
    page.goto(f"{base_url}/?session={sid}&k={token}" + ("&debug=1" if debug else ""), wait_until="domcontentloaded")
    wait_boot(page)


def wait_boot(page):
    page.wait_for_function("window.__ezhuthu !== undefined && window.__ezhuthu.state().paper !== null")


STATE_JS = """() => { const S = window.__ezhuthu.state();
  return { turns: S.turns || 0, busy: !!S.busy, state: S.state, q: S.q, answers: S.answers, choices: S.choices,
           submitPending: !!S.submitPending, paused: !!S.paused, begun: !!S.begun, ready: !!S.ready,
           practice: S.practice ? S.practice.step : null, mode: S.mode }; }"""


def st(page) -> dict:
    return page.evaluate(STATE_JS)


def heard(page) -> list:
    return page.evaluate("window.__spoken || []")


def wait_heard(page, sub: str, timeout=FAST, since=0):
    """Wait until some line spoken after index `since` contains `sub` (case-insensitive)."""
    page.wait_for_function("([sub, since]) => (window.__spoken || []).slice(since).some(t => t.toLowerCase().includes(sub.toLowerCase()))",
                           arg=[sub, since], timeout=timeout)


def heard_now(page) -> int:
    return len(heard(page))


def speak(page, text: str, timeout=FAST):
    """Say something the way Wispr Flow does: type it into the box. Returns once the app has
    finished handling it (and speaking its reply)."""
    before = st(page)["turns"]
    page.fill("#wispr-box", text)
    page.wait_for_function("(n) => { const S = window.__ezhuthu.state(); return (S.turns || 0) > n && !S.busy; }",
                           arg=before, timeout=timeout)
    settle(page)


def settle(page, timeout=FAST):
    """The app is idle: nothing is being said or handled."""
    page.wait_for_function("() => { const S = window.__ezhuthu.state(); return !S.busy && !document.body.classList.contains('speaking'); }",
                           timeout=timeout)


def begin(page, practice="no"):
    """Wake the page with a key, say `practice` to the offer (None: leave the offer waiting)."""
    page.keyboard.press("Enter")
    page.wait_for_function("() => window.__ezhuthu.state().state === 'practice' || window.__ezhuthu.state().state === 'answer'")
    if st(page)["state"] == "practice":
        if practice is None:
            return
        speak(page, practice)
    page.wait_for_function("() => window.__ezhuthu.state().state === 'answer'")
    ta = page.evaluate("window.__ezhuthu.state().lang") == "ta"
    wait_heard(page, "கேள்வி 1" if ta else "Question 1")
    settle(page)


def open_more(page, name):
    """Open the "More" menu on a student's row of the answer papers list (Pause, Open again, New code and
    Delete live there since round 59). Returns the page so the next step can click the item."""
    summary = page.locator(f'summary[aria-label="More actions for {name}"]')
    summary.wait_for(state="visible")
    if not summary.evaluate("s => s.parentElement.open"):
        summary.click()
    return page


def open_sit_menu(page):
    """Open the "Class exam actions" menu of the answer papers page unless it is open already."""
    if not page.locator("#sit-more").evaluate("d => d.open"):
        page.click("#sit-more > summary")
