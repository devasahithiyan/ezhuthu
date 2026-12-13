"""Pre-make the Sarvam voice for every fixed line of the app (questions of the bundled paper, options,
prompts), so the whole exam speaks in one natural voice, instantly, with no call to Sarvam for these
lines. Needs SARVAM_API_KEY. ffmpeg, when installed, makes the files 3x smaller (40 kbps mono).

    SARVAM_API_KEY=... python3 tools/prebake_sarvam.py

Writes data/tts_sarvam/<voice>/<sha1>.mp3 for the voices in app/tts.py (or SARVAM_VOICE_TA/EN).
Lines already made are skipped, so it can be run again after new lines are added.
"""
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app import tts  # noqa: E402

if not tts.sarvam_key():
    sys.exit("set SARVAM_API_KEY first")
lines = json.loads(subprocess.run(["node", str(ROOT / "tools" / "prebake_lines.mjs")], capture_output=True,
                                  text=True, check=True).stdout)
ffmpeg = shutil.which("ffmpeg")
jobs = []
for lang, texts in lines.items():
    out_dir = tts.PREBAKED_SARVAM / tts.sarvam_voice(lang)
    out_dir.mkdir(parents=True, exist_ok=True)
    for text in dict.fromkeys(t.strip() for t in texts if re.search(r"\w", t)):  # "." alone: nothing to say
        out = out_dir / f"{tts.prebaked_key(lang, text)}.mp3"
        if not out.exists():
            jobs.append((lang, text, out))


def make(job):
    lang, text, out = job
    for attempt in range(5):
        try:
            audio = tts._sarvam(tts.say_as(text), 1.0, lang)
            break
        except Exception as e:  # a 429 (150 a minute) or a network blip: wait and try again
            if attempt == 4:
                return f"FAILED {lang} {text[:40]!r}: {e}"
            time.sleep(2 * (attempt + 1))
    if ffmpeg:
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = Path(tmp) / "in.mp3", Path(tmp) / "out.mp3"
            src.write_bytes(audio)
            subprocess.run([ffmpeg, "-loglevel", "error", "-y", "-i", str(src), "-ac", "1", "-b:a", "40k", str(dst)], check=True)
            audio = dst.read_bytes()
    tmp_out = out.with_suffix(".part")
    tmp_out.write_bytes(audio)
    tmp_out.replace(out)
    return None


print(f"{len(jobs)} lines to make")
with ThreadPoolExecutor(max_workers=2) as pool:  # well under Sarvam's 150 requests a minute
    errors = [e for e in pool.map(make, jobs) if e]
print("\n".join(errors) or f"made {len(jobs)} lines")
sys.exit(1 if errors else 0)
