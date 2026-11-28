"""Server-side Tamil text-to-speech.

Chrome on macOS cannot speak Tamil script with the system's Tamil voice (it stays silent or reads
only the punctuation, e.g. "comma"), so the app makes the audio on the server and the browser
plays it as an ordinary sound file. Engines, best first:
  - macOS `say` with the Tamil voice "Vani" (when the server runs on a Mac),
  - `espeak-ng` with its Tamil voice (installed in the Docker image; works anywhere, offline).
If neither is available the browser's own speech is used, as before.
"""
import hashlib
import os
import shutil
import subprocess
import tempfile
from functools import lru_cache
from pathlib import Path

MAX_CHARS = 2000


@lru_cache(maxsize=1)
def engine():
    if os.environ.get("TTS_ENGINE") == "browser":
        return None
    if shutil.which("say"):
        try:
            voices = subprocess.run(["say", "-v", "?"], capture_output=True, text=True, timeout=10).stdout
            if "Vani" in voices:
                return "macos"
        except (OSError, subprocess.SubprocessError):
            pass
    if shutil.which("espeak-ng"):
        return "espeak"
    return None


def synth(text: str, rate: float, cache_dir: Path) -> bytes:
    """WAV audio for `text`. Cached by engine, rate and text, so repeated prompts cost nothing."""
    eng = engine()
    if eng is None:
        raise RuntimeError("no server text-to-speech engine")
    text = text.strip()[:MAX_CHARS]
    rate = min(1.4, max(0.6, float(rate)))
    key = hashlib.sha1(f"{eng}|{rate:.1f}|{text}".encode("utf-8")).hexdigest()
    cache_dir.mkdir(parents=True, exist_ok=True)
    out = cache_dir / f"{key}.wav"
    if out.exists():
        return out.read_bytes()
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "in.txt"
        dst = Path(tmp) / "out.wav"
        src.write_text(text, encoding="utf-8")  # passed as a file, never as a command-line argument
        if eng == "macos":
            cmd = ["say", "-v", "Vani", "-r", str(int(170 * rate)), "-f", str(src), "-o", str(dst),
                   "--file-format=WAVE", "--data-format=LEI16@22050"]
        else:
            cmd = ["espeak-ng", "-v", "ta", "-s", str(int(140 * rate)), "-f", str(src), "-w", str(dst)]
        subprocess.run(cmd, check=True, capture_output=True, timeout=60)
        data = dst.read_bytes()
    out.write_bytes(data)
    return data
