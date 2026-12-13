"""13 Dec, owner's feedback after trying the exam: the server voice was too slow and sometimes the default voice
came in, and the exam said a second welcome after the exam list had already read the instructions."""
import pytest

from .conftest import PAPER, api, begin, heard, new_exam, open_exam
from .test_interrupt_fade import tone_wav

pytestmark = pytest.mark.e2e

SPEAK_JS = """async (rate) => {
  const { Speaker } = await import('/static/voice.js');
  const sp = new Speaker();
  sp.server = true; sp.lang = 'en'; sp.rate = rate;
  const done = sp.speak({ ta: 'x', en: 'Hello there, this is a test line.' });
  for (let i = 0; i < 150 && !sp.audible; i++) await new Promise((r) => setTimeout(r, 20));
  const out = { audible: sp.audible, playbackRate: sp.audio && sp.audio.playbackRate, pitch: sp.audio && sp.audio.preservesPitch };
  sp.cancel(); await done;
  return out;
}"""


@pytest.mark.parametrize("rate,want", [(1.0, 1.35), (1.3, 1.755), (0.8, 1.08)])
def test_server_voice_is_played_faster_and_always_asked_for_at_normal_pace(new_page, base, rate, want):
    """The pre-made natural voice exists only at normal pace; asking for another pace used to give the default
    voice. So the server is always asked for 1.0 and the browser does the speeding up, pitch kept."""
    page = new_page()
    asked = []
    wav = tone_wav(3.0).split(",", 1)[1]
    import base64

    def stub(route):
        import json
        asked.append(json.loads(route.request.post_data))
        route.fulfill(status=200, content_type="audio/wav", body=base64.b64decode(wav))

    page.route("**/api/tts", stub)
    page.goto(f"{base}/check")
    r = page.evaluate(SPEAK_JS, rate)
    assert r["audible"], r
    assert abs(r["playbackRate"] - want) < 0.01 and r["pitch"] is True, r
    assert asked and all(a["rate"] == 1.0 for a in asked), asked


def test_exam_from_the_exam_list_has_no_second_welcome(new_page, base):
    ex = api(base, "POST", "/api/exams", json={"paper_id": PAPER, "mode": "exam", "lang": "en"}).json()
    try:
        j = api(base, "POST", f"/api/exams/{ex['id']}/join", json={"student": "7"}).json()
        page = new_page()
        open_exam(page, base, j["id"], j["token"])
        begin(page)
        said = " ".join(heard(page))
        assert "After each short beep" not in said and "Welcome to" not in said, said
    finally:
        api(base, "DELETE", f"/api/exams/{ex['id']}")


def test_exam_started_directly_still_gets_its_welcome(new_page, base):
    s = new_exam(base)
    page = new_page()
    open_exam(page, base, s["id"], s["token"])
    begin(page)
    assert "beep" in " ".join(heard(page)).lower()
