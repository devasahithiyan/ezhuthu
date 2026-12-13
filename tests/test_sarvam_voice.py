"""Sarvam's natural voice (13 Dec) for lines without pre-made audio: questions a teacher typed and the
student's own words read back. Made once and kept; on any failure only that line falls back (to the
local engine or the browser's voice), and Sarvam rests for a minute so a dead network never makes
every line wait. No test here reaches the network: Sarvam is replaced by a fake."""
import base64
import importlib
import io
import json
import re
import subprocess

import pytest
from fastapi.testclient import TestClient

from app import tts

MP3 = b"\xff\xf3\x84\xc4" + b"\x00" * 400  # an MP3 frame header and some bytes


class FakeSarvam:
    def __init__(self):
        self.calls, self.fail = [], False

    def __call__(self, req, timeout=None):
        self.calls.append({"url": req.full_url, "headers": {k.lower(): v for k, v in req.header_items()},
                           "body": json.loads(req.data), "timeout": timeout})
        if self.fail:
            raise OSError("network is down")
        return io.BytesIO(json.dumps({"request_id": "x", "audios": [base64.b64encode(MP3).decode()]}).encode())


@pytest.fixture
def sarvam(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("SARVAM_API_KEY", "test-key")
    for v in ("TTS_ENGINE", "TTS_PREBAKED", "SARVAM_VOICE_TA", "SARVAM_VOICE_EN"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setattr(tts.shutil, "which", lambda name: None)  # no macOS say, no espeak-ng: as on Vercel
    monkeypatch.setattr(tts, "_sarvam_down_until", 0.0)
    fake = FakeSarvam()
    monkeypatch.setattr(tts.urllib.request, "urlopen", fake)
    tts.engine.cache_clear()
    import app.main as m
    importlib.reload(m)
    yield TestClient(m.app), fake
    tts.engine.cache_clear()


def test_no_key_changes_nothing(monkeypatch):
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    monkeypatch.delenv("TTS_ENGINE", raising=False)
    monkeypatch.setattr(tts.shutil, "which", lambda name: None)
    tts.engine.cache_clear()
    try:
        assert tts.engine() is None and tts.mode() in ("prebaked", None)
    finally:
        tts.engine.cache_clear()


def test_a_typed_question_is_spoken_by_sarvam_and_kept(sarvam):
    c, fake = sarvam
    assert c.get("/api/config").json()["tts"] == "sarvam"
    line = {"text": "ஒளிச்சேர்க்கையின் போது தாவரங்கள் வெளியிடும் வாயு எது?", "lang": "ta"}
    r = c.post("/api/tts", json=line)
    assert r.status_code == 200 and r.headers["content-type"] == "audio/mpeg" and r.content == MP3
    call = fake.calls[0]
    assert call["url"] == "https://api.sarvam.ai/text-to-speech" and call["headers"]["api-subscription-key"] == "test-key"
    assert call["body"] == {"text": line["text"], "language_code": "ta-IN", "model": "bulbul:v4-flash",
                            "speaker": "gokul_ta_narration", "pace": 1.0, "output_audio_codec": "mp3"}
    assert call["timeout"] <= 10  # well inside the page's 12 s wait for a line
    assert c.post("/api/tts", json=line).content == MP3 and len(fake.calls) == 1  # made once, then kept


def test_english_speed_and_chosen_voice(sarvam, monkeypatch):
    c, fake = sarvam
    monkeypatch.setenv("SARVAM_VOICE_EN", "simran_en_narration")
    assert c.post("/api/tts", json={"text": "You wrote: oxygen.", "lang": "en", "rate": 0.8}).status_code == 200
    body = fake.calls[-1]["body"]
    assert body["language_code"] == "en-IN" and body["speaker"] == "simran_en_narration" and body["pace"] == 0.8
    c.post("/api/tts", json={"text": "You wrote: oxygen.", "lang": "en", "rate": 1.2})
    assert len(fake.calls) == 2  # another speed is another recording


def test_a_failure_sends_only_that_line_to_the_browser_and_sarvam_rests(sarvam, monkeypatch):
    c, fake = sarvam
    fake.fail = True
    r = c.post("/api/tts", json={"text": "Question one.", "lang": "en"})
    assert r.status_code == 404  # this line only: a 204 would switch the server's voice off for the whole exam
    assert len(fake.calls) == 1
    assert c.post("/api/tts", json={"text": "Question two.", "lang": "en"}).status_code == 404
    assert len(fake.calls) == 1  # resting: no second wait on a dead network
    fake.fail = False
    monkeypatch.setattr(tts, "_sarvam_down_until", 0.0)  # a minute later
    assert c.post("/api/tts", json={"text": "Question two.", "lang": "en"}).status_code == 200
    assert len(fake.calls) == 2


def test_a_failure_uses_the_local_voice_when_there_is_one(sarvam, monkeypatch, tmp_path):
    c, fake = sarvam
    fake.fail = True
    monkeypatch.setattr(tts.shutil, "which", lambda name: "/usr/bin/espeak-ng" if name == "espeak-ng" else None)
    tts.local_engine.cache_clear()

    def espeak(cmd, **kw):
        open(cmd[cmd.index("-w") + 1], "wb").write(b"RIFF" + b"\x00" * 100)
    monkeypatch.setattr(tts.subprocess, "run", espeak)
    r = c.post("/api/tts", json={"text": "Question one.", "lang": "en"})
    assert r.status_code == 200 and r.headers["content-type"] == "audio/wav"


def test_bad_answer_from_sarvam_is_a_failure(sarvam, monkeypatch):
    c, fake = sarvam
    monkeypatch.setattr(tts.urllib.request, "urlopen", lambda req, timeout=None: io.BytesIO(b'{"audios": [""]}'))
    assert c.post("/api/tts", json={"text": "Question one.", "lang": "en"}).status_code == 404
    import app.main as m
    assert not list((m.SESSIONS / "_tts").glob("*.mp3"))  # nothing broken is kept


def test_premade_lines_and_the_browser_switch_still_win(sarvam, monkeypatch):
    c, fake = sarvam
    lines = json.loads(subprocess.run(["node", str(tts.PREBAKED.parent.parent / "tools" / "prebake_lines.mjs")],
                                      capture_output=True, text=True, check=True).stdout)
    text = next(t for t in lines["ta"] if (tts.PREBAKED / "ta" / f"{tts.prebaked_key('ta', t)}.m4a").exists())
    r = c.post("/api/tts", json={"text": text, "lang": "ta"})
    assert r.headers["content-type"] == "audio/mpeg" and fake.calls == []  # pre-made in the Sarvam voice, no call
    assert r.content == (tts.PREBAKED_SARVAM / "gokul_ta_narration" / f"{tts.prebaked_key('ta', text)}.mp3").read_bytes()
    # another voice chosen: that line is made live in it, never Apple's Vani in between
    monkeypatch.setenv("SARVAM_VOICE_TA", "vijay_ta_narration")
    r = c.post("/api/tts", json={"text": text, "lang": "ta"})
    assert r.content == MP3 and fake.calls[-1]["body"]["speaker"] == "vijay_ta_narration"
    monkeypatch.delenv("SARVAM_VOICE_TA")
    made = len(fake.calls)
    monkeypatch.setenv("TTS_ENGINE", "browser")
    assert tts.engine() is None and c.post("/api/tts", json={"text": "Hello.", "lang": "en"}).status_code == 204
    assert len(fake.calls) == made  # the browser switch: no call


def test_every_fixed_line_is_pre_made_in_the_sarvam_voice():
    """tools/prebake_sarvam.py was run for every fixed line, in both languages: one voice, no live call."""
    lines = json.loads(subprocess.run(["node", str(tts.PREBAKED.parent.parent / "tools" / "prebake_lines.mjs")],
                                      capture_output=True, text=True, check=True).stdout)
    for lang, texts in lines.items():
        d = tts.PREBAKED_SARVAM / tts.SARVAM_VOICES[lang]
        missing = [t for t in texts if re.search(r"\w", t) and not (d / f"{tts.prebaked_key(lang, t.strip())}.mp3").exists()]
        assert not missing, f"{len(missing)} {lang} lines not pre-made; run tools/prebake_sarvam.py: {missing[:3]}"


def test_a_refused_line_does_not_rest_sarvam(sarvam, monkeypatch):
    """A 400 is about that text only (Sarvam will not say it); the next line still gets the natural voice."""
    import urllib.error
    c, fake = sarvam

    def refuse(req, timeout=None):
        fake.calls.append(json.loads(req.data))
        raise urllib.error.HTTPError(req.full_url, 400, "Bad Request", {}, None)
    monkeypatch.setattr(tts.urllib.request, "urlopen", refuse)
    assert c.post("/api/tts", json={"text": "Odd line.", "lang": "en"}).status_code == 404
    assert tts._sarvam_down_until == 0.0
    assert c.post("/api/tts", json={"text": ".", "lang": "en"}).status_code == 404 and len(fake.calls) == 1  # never sent
