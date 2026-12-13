"""Stopping the app's voice gracefully (owner's request, 13 Dec): the line playing fades out instead
of cutting mid-syllable, anyone waiting on it is released at once, and a modifier key (the keys a
dictation shortcut is made of: Option, Ctrl, Cmd) stops it with no beep, so no beep is dictated."""
import base64
import io
import math
import struct
import wave

import pytest

from .conftest import FAST

pytestmark = pytest.mark.e2e


def tone_wav(seconds=2.0, rate=8000) -> str:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"".join(struct.pack("<h", int(8000 * math.sin(2 * math.pi * 440 * i / rate)))
                               for i in range(int(seconds * rate))))
    return "data:audio/wav;base64," + base64.b64encode(buf.getvalue()).decode()


FADE_JS = """async (url) => {
  const { Speaker } = await import('/static/voice.js');
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const sp = new Speaker();
  const blob = await (await fetch(url)).blob();
  const done = sp._play(blob, sp._gen);
  for (let i = 0; i < 100 && !sp.audible; i++) await sleep(20);
  const a = sp.audio;
  const playing = !!a && !a.paused;
  sp.stop(150);
  const released = await Promise.race([done.then(() => 'released'), sleep(40).then(() => 'stuck')]);
  await sleep(40);
  const mid = { vol: a.volume, paused: a.paused };
  await sleep(250);
  return { playing, released, mid, end: { vol: a.volume, paused: a.paused }, audible: sp.audible };
}"""


def test_a_playing_line_fades_out_and_releases_at_once(new_page, base):
    page = new_page()
    page.goto(f"{base}/check")
    r = page.evaluate(FADE_JS, tone_wav())
    assert r["playing"], r
    assert r["released"] == "released", r       # the app can move on at once
    assert r["audible"] is False, r              # the mic's barge-in watch stops at once
    assert not r["mid"]["paused"] and 0 < r["mid"]["vol"] < 1, r  # fading, not cut
    assert r["end"]["paused"] and r["end"]["vol"] == 1, r          # stopped, volume put back


def test_stop_without_fade_still_cuts_at_once(new_page, base):
    page = new_page()
    page.goto(f"{base}/check")
    r = page.evaluate(FADE_JS.replace("sp.stop(150)", "sp.stop(0)"), tone_wav())
    assert r["playing"] and r["released"] == "released" and r["mid"]["paused"], r


SLOW_VOICE = """
(() => {
  // each line "takes" 4 s unless it is cancelled, so there is time to interrupt it
  window.__tones = [];
  const start = OscillatorNode.prototype.start;
  OscillatorNode.prototype.start = function (...a) { window.__tones.push(this.frequency.value); return start.apply(this, a); };
  window.__interrupts = [];
  const dbg = console.debug;
  console.debug = function (...a) { if (a[1] === 'barge_in') window.__interrupts.push(a[2].how); return dbg.apply(this, a); };
  const s = window.speechSynthesis;
  let cur = null, timer = null;
  s.speak = (u) => { window.__spoken.push(u.text); cur = u; u.onstart && u.onstart({});
                     timer = setTimeout(() => { cur = null; u.onend && u.onend({}); }, 4000); };
  s.cancel = () => { clearTimeout(timer); if (cur) { const u = cur; cur = null; u.onend && u.onend({}); } };
})();
"""


def start_practice(page, base):
    page.goto(f"{base}/?debug=1")
    page.wait_for_selector("#chooser", state="visible")
    page.evaluate(SLOW_VOICE)
    page.fill("#choose-box", "practice")
    page.wait_for_function("window.__ezhuthu && window.__ezhuthu.state().begun && window.__spoken.length > 0", timeout=FAST)
    page.wait_for_timeout(300)


@pytest.mark.parametrize("key,beeps", [("Alt", False), ("Meta", False), ("Control", False), ("ArrowDown", True)])
def test_a_key_stops_the_voice_and_only_a_non_shortcut_key_beeps(new_page, base, key, beeps):
    page = new_page()
    start_practice(page, base)
    page.evaluate("window.__tones.length = 0")
    page.keyboard.press(key)
    page.wait_for_function("window.__interrupts.length > 0", timeout=2000)
    assert page.evaluate("window.__interrupts")[0] == f"key:{key}"
    tones = page.evaluate("window.__tones")
    assert (900 in tones) is beeps, tones  # 900 Hz opens the "stop" cue
    assert page.errors == []


def test_the_line_cut_by_a_shortcut_key_is_kept_for_repeat(new_page, base):
    page = new_page()
    start_practice(page, base)
    page.keyboard.press("Alt")
    page.wait_for_function("window.__interrupts.length > 0", timeout=2000)
    assert page.evaluate("(window.__ezhuthu.state().cut || []).length") > 0
