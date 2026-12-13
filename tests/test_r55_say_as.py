"""Round 55: English voices said "Ezhuthu" as something like "Isvadur". The voices now get a spelling of how it
sounds ("Eh-loo-thoo"); the screen still shows "Ezhuthu". No demo-path file changes: the browser side is
static/say_as.js, loaded before the page's own scripts, and the server side is app/tts.py SAY_AS."""
import importlib
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import tts

STATIC = Path(__file__).resolve().parent.parent / "static"


def test_server_respelling():
    assert tts.say_as("Welcome to Ezhuthu. You will write") == "Welcome to Eh-loo-thoo. You will write"
    assert tts.say_as("Ezhuthu. For an English exam, press E.").startswith("Eh-loo-thoo.")
    assert tts.say_as("எழுத்து-க்கு வரவேற்கிறோம்") == "எழுத்து-க்கு வரவேற்கிறோம்"  # the Tamil word is said right already


def test_browser_and_server_lists_match():
    js = (STATIC / "say_as.js").read_text(encoding="utf-8")
    assert "Eh-loo-thoo" in js and all(said in js for _rx, said in tts.SAY_AS)


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("TTS_ENGINE", "browser")
    import app.main as m
    importlib.reload(m)
    return TestClient(m.app, raise_server_exceptions=False), m


def test_pages_load_it_before_their_own_scripts(client):
    c, _m = client
    for path, own in (("/", "src=\"/static/app.js"), ):
        html = c.get(path).text
        assert html.index("src=\"/static/say_as.js") < html.index(own)
    for f in ("check.js", "results.js", "sheet_read.js"):
        src = (STATIC / f).read_text(encoding="utf-8")
        assert src.index('import "./say_as.js"') < src.index("./voice.js")


def test_tts_endpoint_makes_the_respelled_line_fresh(client, monkeypatch):
    c, m = client
    said = []
    monkeypatch.setattr(m.tts, "engine", lambda: "espeak")
    monkeypatch.setattr(m.tts, "synth", lambda text, *a, **k: said.append(text) or b"RIFF")
    r = c.post("/api/tts", json={"text": "Welcome to Ezhuthu.", "lang": "en"})
    assert r.status_code == 200 and said == ["Welcome to Eh-loo-thoo."]
    monkeypatch.setattr(m.tts, "engine", lambda: None)
    assert c.post("/api/tts", json={"text": "Welcome to Ezhuthu.", "lang": "en"}).status_code == 204  # browser says it


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_browser_utterances_are_respelled(tmp_path):
    shutil.copy(STATIC / "say_as.js", tmp_path / "say_as.js")
    (tmp_path / "package.json").write_text('{"type": "module"}')
    (tmp_path / "run.js").write_text("""
globalThis.SpeechSynthesisUtterance = class { constructor(t) { this.text = t; } };
await import("./say_as.js");
await import("./say_as.js?again");
const a = new SpeechSynthesisUtterance("Hello. This is Ezhuthu.");
const b = new SpeechSynthesisUtterance("வணக்கம்");
console.log(JSON.stringify([a.text, b.text, a instanceof SpeechSynthesisUtterance]));
""")
    out = json.loads(subprocess.run(["node", str(tmp_path / "run.js")], capture_output=True, text=True, check=True,
                                    cwd=tmp_path).stdout)
    assert out == ["Hello. This is Eh-loo-thoo.", "வணக்கம்", True]


def test_import_map_comes_before_any_module_script(client):
    c, _m = client
    for path in ("/", "/results"):
        html = c.get(path).text
        assert html.index('type="importmap"') < html.index('type="module"')


@pytest.fixture
def fresh_engine():
    """tts.engine() is cached for the life of the process; an earlier test may have cached "macos" on this Mac."""
    tts.engine.cache_clear()
    yield
    tts.engine.cache_clear()


def test_prebaked_only_server_keeps_the_natural_voices(tmp_path, monkeypatch, fresh_engine):
    """Vercel: no macOS say and no espeak-ng, but the pre-made natural-voice audio ships with the app. The page is told
    to use the server's audio, and a line without pre-made audio gets a 404 (that line only goes to the browser's
    voice) instead of a 204 (which switches the server's audio off for the rest of the exam: Tamil then came out
    in English)."""
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.delenv("TTS_ENGINE", raising=False)
    monkeypatch.delenv("TTS_PREBAKED", raising=False)
    monkeypatch.setattr(tts.shutil, "which", lambda name: None)
    import app.main as m
    importlib.reload(m)
    c = TestClient(m.app)
    assert tts.mode() == "prebaked" and c.get("/api/config").json()["tts"] == "prebaked"
    ta = c.post("/api/tts", json={"text": "எழுத்துக்கு வருக.", "lang": "ta"})
    assert ta.status_code == 200 and ta.headers["content-type"] == "audio/mpeg"  # pre-made in the Sarvam voice (13 Dec)
    assert c.post("/api/tts", json={"text": "Welcome to Ezhuthu.", "lang": "en"}).status_code == 404  # respelled
    assert c.post("/api/tts", json={"text": "Something never made ahead.", "lang": "en"}).status_code == 404
    monkeypatch.setenv("TTS_PREBAKED", "0")
    assert tts.mode() is None and c.post("/api/tts", json={"text": "Hello there.", "lang": "en"}).status_code == 204
