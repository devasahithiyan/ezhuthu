"""Round 43, item 2 (student half): a removed exam (404) is said once and never retried; a replaced
token (403) found by the clock check is said once. Run in node."""
import json

from tests.test_js import PROMPTS_URL, SAVE_HARNESS, STATIC, extract_fn, run
from tests.test_wake_guard import CLOCK_HARNESS


def save_run(body: str):
    prompts_url = json.dumps((STATIC / "prompts_ta.js").as_uri())
    h = SAVE_HARNESS.replace('if (apiMode === "403")', 'if (apiMode === "404") { const e = new Error("gone"); e.status = 404; throw e; }\n  if (apiMode === "403")')
    js = h % {"prompts": prompts_url, "fns": ""}
    js = js.replace("const setPaused", "let retryTimer = null;\nlet saving = Promise.resolve();\nconst setPaused")
    js += "\n".join(extract_fn(n) for n in ("save", "retryLater", "saveNow", "finish")) + "\n" + body + "\nprocess.exit(0);"
    return run(js)


def clock_run(body: str):
    h = CLOCK_HARNESS.replace("let reply =", "const err = (s) => { const e = new Error('x'); e.status = s; return e; };\nlet reply =")
    return run(h % {"prompts": json.dumps(PROMPTS_URL), "fns": extract_fn("checkClock")} + body + "\nprocess.exit(0);")


REMOVED = "This exam was removed from the exam computer, so this page can no longer save. Please call your teacher."


def test_404_on_save_is_said_once_and_never_retried():
    got = save_run("""
apiMode = "404";
await save(); await save();
console.log(JSON.stringify({ said, timers: timers.length, failed: !!S.saveFailed }));""")
    assert got["said"] == [REMOVED] and got["timers"] == 0 and got["failed"] is False


def test_clock_404_is_said_once_over_two_calls():
    got = clock_run("""
reply = err(404);
await checkClock(); await checkClock();
console.log(JSON.stringify({ said, ok: S.clockOk }));""")
    assert got["said"] == [REMOVED] and got["ok"] is False


def test_clock_403_says_opened_elsewhere_once():
    got = clock_run("""
reply = err(403);
await checkClock(); await checkClock();
console.log(JSON.stringify({ said, locked: S.lockedOut }));""")
    assert len(got["said"]) == 1 and "opened on another computer" in got["said"][0] and got["locked"] is True


def test_a_network_error_says_nothing():
    got = clock_run("""
reply = err(0);
await checkClock();
console.log(JSON.stringify({ said, ok: S.clockOk }));""")
    assert got["said"] == [] and got["ok"] is False


def test_the_prompt_has_both_languages():
    got = clock_run("console.log(JSON.stringify({ ta: P.examRemoved.ta, en: P.examRemoved.en }));")
    assert got["en"] == REMOVED and got["ta"].startswith("இந்தத் தேர்வு தேர்வுக் கணினியிலிருந்து நீக்கப்பட்டது")
