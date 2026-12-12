"""Round 46, item 1: "Read this paper aloud" on the answer paper, and its screen-reader attributes."""
import json
import re

from app.main import MARKING_JS
from tests.test_api import blank, client, save, say, setup, wav  # noqa: F401  (the fixture)


def say_kind(c, sid, h, text, kind="text", audio=None):
    r = c.post("/api/clean", json={"text": text, "session_id": sid, "kind": kind, "audio": audio}, headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def finish(c, sid, h, per_q):
    ans, ev = blank(), [{"type": "start", "q": 0}]
    for q, us in per_q.items():
        for u in us:
            ans[q] = ans[q] + u["sentences"]
            ev.append({"type": "dictate", "q": q, "u": u["uid"]})
    r = save(c, sid, h, ans, ev, finished=True)
    assert r.status_code == 200 and r.json()["integrity"]["ok"], r.text


def setup_in(c, lang, student=None):
    body = {"paper_id": "class10_science", "mode": "practice", "extra_minutes": 0, "lang": lang}
    if student:
        body["student"] = student
    r = c.post("/api/setup", json=body)
    assert r.status_code == 200
    return r.json()["id"], {"X-Session-Token": r.json()["token"]}


def page(c, sid, h):
    return c.get(f"/sheet/{sid}", params={"k": h["X-Session-Token"]}).text


def data(html):
    m = re.search(r'<script type="application/json" id="read-data">(.*?)</script>', html, re.S)
    assert m
    return json.loads(m.group(1))


def lines(d, i):
    return d["items"][i]["say"]


def test_english_paper_reads_in_order(client):
    c, _ = client
    sid, h = setup_in(c, "en")
    finish(c, sid, h, {0: [say_kind(c, sid, h, "Carbon dioxide, no wait, I mean oxygen", "blank")],
                       2: [say_kind(c, sid, h, "Current flows."), say_kind(c, sid, h, "Um, Resistance stays the same.")]})
    html = page(c, sid, h)
    assert 'id="read-aloud"' in html and 'id="read-data"' in html
    d = data(html)
    assert d["lang"] == "en" and d["tts"] in ("browser", "macos", "espeak", "prebaked")
    assert any("Answers verified" in x for x in lines(d, 0))
    assert lines(d, 1)[0] == "Question 1."
    assert "Answer: oxygen." in lines(d, 1)
    assert "Heard: Carbon dioxide, no wait, I mean oxygen" in lines(d, 1)
    q3 = lines(d, 3)
    assert any(x.startswith("Sentence 1:") for x in q3) and any(x.startswith("Sentence 2:") for x in q3)
    assert "Heard: Um, Resistance stays the same." in q3
    assert lines(d, 2)[-1] == "No answer."
    assert lines(d, len(d["items"]) - 1) == ["End of the answer paper."]
    assert len(d["items"]) == 2 + len(re.findall(r'class="qp-item"', html))


def test_tamil_paper_reads_in_tamil(client):
    c, _ = client
    sid, h = setup_in(c, "ta", "Mala")
    finish(c, sid, h, {})
    html = page(c, sid, h)
    d = data(html)
    assert d["lang"] == "ta"
    assert "விடைத்தாள்." in lines(d, 0) and "மாணவர்: Mala." in lines(d, 0)
    assert lines(d, 1)[0] == "கேள்வி 1."
    assert lines(d, 2)[-1] == "விடை இல்லை."
    assert lines(d, len(d["items"]) - 1) == ["விடைத்தாள் முடிந்தது."]
    assert 'class="en"' not in html  # one language on the paper
    assert 'role="heading" aria-level="2" aria-label="கேள்வி 1"' in html


def test_english_paper_headings_and_language_tags(client):
    c, _ = client
    sid, h = setup_in(c, "en")
    finish(c, sid, h, {})
    html = page(c, sid, h)
    assert 'role="heading" aria-level="2" aria-label="Question 1"' in html
    assert 'class="en"' not in html
    assert '<header class="no-print-head" lang="en">' in html


def test_the_data_cannot_close_its_script(client):
    c, _ = client
    sid, h = setup(c)
    nasty = "</script><b>x"
    finish(c, sid, h, {2: [say_kind(c, sid, h, nasty)]})
    html = page(c, sid, h)
    block = html.split('id="read-data">', 1)[1].split("</script>", 1)[0]
    assert "</script><b>" not in block and "<b>" not in block
    assert any("<b>x" in x for x in lines(data(html), 3))


def test_recordings_are_offered_only_when_there_are_some(client):
    c, _ = client
    sid, h = setup(c)
    k = h["X-Session-Token"]
    c.post("/api/audio", headers=h, json={"session_id": sid, "event_id": "e1-a", "audio": wav()})
    u = say_kind(c, sid, h, "இதயம் நான்கு அறைகள் கொண்டது", audio="e1-a.wav")
    finish(c, sid, h, {2: [u]})
    html = page(c, sid, h)
    assert 'id="read-voice"' in html
    audio = data(html)["items"][3]["audio"]
    assert len(audio) == 1 and audio[0].endswith(f"?k={k}") and audio[0].startswith(f"/api/session/{sid}/audio/")
    sid2, h2 = setup(c)
    finish(c, sid2, h2, {2: [say_kind(c, sid2, h2, "Current flows.")]})
    html2 = page(c, sid2, h2)
    assert 'id="read-voice"' not in html2 and 'id="read-aloud"' in html2
    assert all(it["audio"] == [] for it in data(html2)["items"])


def test_print_pages_are_untouched(client):
    c, _ = client
    sid, h = setup(c)
    finish(c, sid, h, {})
    r = c.get("/print/answer-papers", params={"paper_id": "class10_science"})
    assert r.status_code == 200
    assert "read-aloud" not in r.text and "read-data" not in r.text and "sheet_read" not in r.text


def test_marking_script_is_unchanged():
    assert ".no-print-head a" in MARKING_JS
