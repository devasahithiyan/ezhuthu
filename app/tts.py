"""Server-side text-to-speech for the exam languages (Tamil and English).

Chrome on macOS cannot speak Tamil script with the system's Tamil voice (it stays silent or reads
only the punctuation, e.g. "comma"), so the app makes the audio on the server and the browser
plays it as an ordinary sound file. First, every fixed line of the bundled paper (questions, options, prompts) is served from
natural-voice audio made ahead of time (data/tts/, see tools/prebake_tts.py; normal speed only).
Anything else (the student's own words in a read-back, other speeds) is made live; engines, best first:
  - Sarvam's Bulbul voice (cloud, natural Tamil and Indian English), when SARVAM_API_KEY is set. Each line
    is made once and kept on disk. When Sarvam fails (no network, a slow answer, a bad key) the line falls
    back to the local engine below, or to the browser's voice, and Sarvam is not tried again for a minute,
    so a dead network never makes every line wait,
  - macOS `say` with "Vani" (Tamil) or an Indian-English voice (when the server runs on a Mac),
  - `espeak-ng` (installed in the Docker image; works anywhere, offline). In Docker a read-back can
    therefore switch from the natural voice to espeak for the student's own words.
If neither is available the browser's own speech is used, as before.
"""
import base64
import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from functools import lru_cache
from pathlib import Path

MAX_CHARS = 2000


# macOS voices per exam language, best first (Indian voices preferred for English)
MAC_VOICES = {"ta": ["Vani"], "en": ["Rishi", "Veena", "Aman", "Isha", "Samantha", "Daniel"]}
ESPEAK_VOICES = {"ta": "ta", "en": "en-us"}

# Sarvam (https://docs.sarvam.ai): one voice per exam language, changeable without a code change
SARVAM_URL = "https://api.sarvam.ai/text-to-speech"
SARVAM_MODEL = "bulbul:v4-flash"
SARVAM_VOICES = {"ta": "gokul_ta_narration", "en": "shubh_en_narration_gentle"}
SARVAM_LANGS = {"ta": "ta-IN", "en": "en-IN"}
SARVAM_TIMEOUT_S = 8.0  # the page waits up to 12 s for a line it needs now (static/voice.js URGENT_MS)
SARVAM_REST_S = 60.0  # after a failure, Sarvam is skipped for this long
_sarvam_down_until = 0.0
log = logging.getLogger("ezhuthu.tts")


def sarvam_key() -> str:
    return os.environ.get("SARVAM_API_KEY", "").strip()


def sarvam_voice(lang: str) -> str:
    return os.environ.get(f"SARVAM_VOICE_{lang.upper()}", "").strip() or SARVAM_VOICES.get(lang, SARVAM_VOICES["ta"])


def _sarvam(text: str, rate: float, lang: str) -> bytes:
    """MP3 audio of `text` from Sarvam. Raises on any failure."""
    body = {"text": text, "language_code": SARVAM_LANGS.get(lang, "ta-IN"), "model": SARVAM_MODEL,
            "speaker": sarvam_voice(lang), "pace": round(rate, 2), "output_audio_codec": "mp3"}
    req = urllib.request.Request(SARVAM_URL, data=json.dumps(body).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json", "api-subscription-key": sarvam_key()})
    with urllib.request.urlopen(req, timeout=SARVAM_TIMEOUT_S) as r:
        audio = base64.b64decode(json.loads(r.read())["audios"][0])
    if len(audio) < 100:
        raise RuntimeError("Sarvam sent no audio")
    return audio


def media_type(audio: bytes) -> str:
    if audio[:4] == b"RIFF":
        return "audio/wav"
    return "audio/mp4" if audio[4:8] == b"ftyp" else "audio/mpeg"


@lru_cache(maxsize=1)
def _mac_voices() -> str:
    try:
        return subprocess.run(["say", "-v", "?"], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def mac_voice(lang: str):
    """First preferred voice that is installed. `say -v ?` lists e.g. "Vani (Tamil (India)) ta_IN # …"
    or "Aman                en_IN    # …"; the bare name ("Vani") is what `say -v` takes."""
    listed = set()
    for line in _mac_voices().splitlines():
        m = re.match(r"^(.*?)\s+[a-z]{2,3}_[A-Z0-9]{2,3}\s+#", line)
        if m:
            name = m.group(1).strip()
            listed |= {name, name.split(" (")[0]}
    return next((v for v in MAC_VOICES.get(lang, []) if v in listed), None)


def engine():
    """The live voice: "sarvam" when its key is set, else the local engine (or None: the browser's voice)."""
    if os.environ.get("TTS_ENGINE") == "browser":
        return None
    if sarvam_key() and os.environ.get("TTS_ENGINE") != "local":
        return "sarvam"
    return local_engine()


@lru_cache(maxsize=1)
def local_engine():
    if os.environ.get("TTS_ENGINE") == "browser":
        return None
    if shutil.which("say") and mac_voice("ta"):
        return "macos"
    if shutil.which("espeak-ng"):
        return "espeak"
    return None


PREBAKED = Path(__file__).resolve().parent.parent / "data" / "tts"
# the same fixed lines in the Sarvam voice (tools/prebake_sarvam.py): data/tts_sarvam/<voice>/<key>.mp3
PREBAKED_SARVAM = PREBAKED.parent / "tts_sarvam"

# How the voices should say a few words they get wrong (speech only; the screen keeps the written word).
# English voices read "Ezhuthu" as something like "Isvadur". Kept the same as static/say_as.js.
SAY_AS = [(re.compile(r"\bEzhuthu\b", re.I), "Eh-loo-thoo")]


engine.cache_clear = local_engine.cache_clear  # tests reset the cached local engine through engine()


def say_as(text: str) -> str:
    for rx, said in SAY_AS:
        text = rx.sub(said, text)
    return text


def mode():
    """What the page is told about speech: the engine's name; "prebaked" when there is no engine but the natural-voice
    audio made ahead of time is here (a server without macOS `say` or espeak-ng, such as Vercel); else None (the
    browser's voice only). In "prebaked" mode a line without pre-made audio gets a 404 from /api/tts, so the page
    says that one line with the browser's voice and keeps the natural voices for the rest."""
    eng = engine()
    if eng:
        return eng
    if os.environ.get("TTS_ENGINE") == "browser" or os.environ.get("TTS_PREBAKED", "1") == "0":
        return None
    return "prebaked" if next((PREBAKED / "ta").glob("*.m4a"), None) else None


def prebaked_key(lang: str, text: str) -> str:
    return hashlib.sha1(f"{lang}|{text.strip()}".encode("utf-8")).hexdigest()


def prebaked(text: str, rate: float, lang: str):
    """Natural-voice audio made ahead of time for the bundled paper's fixed lines (see
    tools/prebake_tts.py), used at normal speed so even a Docker run (espeak-ng only) sounds natural."""
    if abs(float(rate) - 1.0) > 0.01 or os.environ.get("TTS_PREBAKED", "1") == "0":
        return None
    key = prebaked_key(lang, text)
    p = PREBAKED_SARVAM / sarvam_voice(lang) / f"{key}.mp3"  # the Sarvam voice first: one voice for the whole exam
    if p.exists():
        return p.read_bytes()
    if engine() == "sarvam":
        return None  # a line not pre-made in this voice: made live by Sarvam, never Vani in between
    p = PREBAKED / lang / f"{key}.m4a"
    return p.read_bytes() if p.exists() else None


def synth(text: str, rate: float, cache_dir: Path, lang: str = "ta") -> bytes:
    """Audio for `text` (MP3 from Sarvam, else WAV; see media_type). Cached by engine, voice, rate and text,
    so repeated prompts cost nothing."""
    global _sarvam_down_until
    eng = engine()
    if eng is None:
        raise RuntimeError("no server text-to-speech engine")
    text = text.strip()[:MAX_CHARS]
    rate = min(1.4, max(0.6, float(rate)))
    if eng == "sarvam":
        key = hashlib.sha1(f"sarvam|{SARVAM_MODEL}|{sarvam_voice(lang)}|{rate:.1f}|{lang}|{text}".encode("utf-8")).hexdigest()
        out = cache_dir / f"{key}.mp3"
        if out.exists():
            return out.read_bytes()
        if time.time() >= _sarvam_down_until and re.search(r"\w", text):  # "." alone: nothing to say
            try:
                data = _sarvam(text, rate, lang)
            except urllib.error.HTTPError as e:
                if e.code not in (400, 422):  # Sarvam refused only this text: the network is fine, no rest
                    _sarvam_down_until = time.time() + SARVAM_REST_S
                log.warning("Ezhuthu: Sarvam voice failed (%s), local voice: %s", e.code, e)
            except Exception as e:  # any failure: this line goes to the local engine or the browser's voice
                _sarvam_down_until = time.time() + SARVAM_REST_S
                log.warning("Ezhuthu: Sarvam voice failed, local voice for %.0f s: %s", SARVAM_REST_S, e)
            else:
                cache_dir.mkdir(parents=True, exist_ok=True)
                tmp = out.with_suffix(".part")
                tmp.write_bytes(data)
                tmp.replace(out)  # never a half-written file in the cache
                return data
        eng = local_engine()
        if eng is None:
            raise RuntimeError("Sarvam voice unavailable and no local engine")
    voice = (mac_voice(lang) or mac_voice("ta")) if eng == "macos" else ESPEAK_VOICES.get(lang, "ta")
    key = hashlib.sha1(f"{eng}|{voice}|{rate:.1f}|{text}".encode("utf-8")).hexdigest()
    cache_dir.mkdir(parents=True, exist_ok=True)
    out = cache_dir / f"{key}.wav"
    if out.exists():
        return out.read_bytes()
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "in.txt"
        dst = Path(tmp) / "out.wav"
        src.write_text(text, encoding="utf-8")  # passed as a file, never as a command-line argument
        if eng == "macos":
            cmd = ["say", "-v", voice, "-r", str(int((170 if lang == "ta" else 185) * rate)), "-f", str(src), "-o", str(dst),
                   "--file-format=WAVE", "--data-format=LEI16@22050"]
        else:
            cmd = ["espeak-ng", "-v", voice, "-s", str(int(140 * rate)), "-f", str(src), "-w", str(dst)]
        subprocess.run(cmd, check=True, capture_output=True, timeout=60)
        data = dst.read_bytes()
    out.write_bytes(data)
    return data
