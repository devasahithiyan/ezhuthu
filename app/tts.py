"""Server-side text-to-speech for the exam languages (Tamil and English).

Chrome on macOS cannot speak Tamil script with the system's Tamil voice (it stays silent or reads
only the punctuation, e.g. "comma"), so the app makes the audio on the server and the browser
plays it as an ordinary sound file. First, every fixed line of the bundled paper (questions, options, prompts) is served from
natural-voice audio made ahead of time (data/tts/, see tools/prebake_tts.py; normal speed only).
Anything else (the student's own words in a read-back, other speeds) is made live; engines, best first:
  - macOS `say` with "Vani" (Tamil) or an Indian-English voice (when the server runs on a Mac),
  - `espeak-ng` (installed in the Docker image; works anywhere, offline). In Docker a read-back can
    therefore switch from the natural voice to espeak for the student's own words.
If neither is available the browser's own speech is used, as before.
"""
import hashlib
import os
import re
import shutil
import subprocess
import tempfile
from functools import lru_cache
from pathlib import Path

MAX_CHARS = 2000


# macOS voices per exam language, best first (Indian voices preferred for English)
MAC_VOICES = {"ta": ["Vani"], "en": ["Rishi", "Veena", "Aman", "Isha", "Samantha", "Daniel"]}
ESPEAK_VOICES = {"ta": "ta", "en": "en-us"}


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


@lru_cache(maxsize=1)
def engine():
    if os.environ.get("TTS_ENGINE") == "browser":
        return None
    if shutil.which("say") and mac_voice("ta"):
        return "macos"
    if shutil.which("espeak-ng"):
        return "espeak"
    return None


PREBAKED = Path(__file__).resolve().parent.parent / "data" / "tts"

# How the voices should say a few words they get wrong (speech only; the screen keeps the written word).
# English voices read "Ezhuthu" as something like "Isvadur". Kept the same as static/say_as.js.
SAY_AS = [(re.compile(r"\bEzhuthu\b", re.I), "Eh-loo-thoo")]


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
    p = PREBAKED / lang / f"{prebaked_key(lang, text)}.m4a"
    return p.read_bytes() if p.exists() else None


def synth(text: str, rate: float, cache_dir: Path, lang: str = "ta") -> bytes:
    """WAV audio for `text`. Cached by engine, voice, rate and text, so repeated prompts cost nothing."""
    eng = engine()
    if eng is None:
        raise RuntimeError("no server text-to-speech engine")
    text = text.strip()[:MAX_CHARS]
    rate = min(1.4, max(0.6, float(rate)))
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
