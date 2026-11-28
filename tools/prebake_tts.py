"""Pre-make natural-voice audio for every fixed line of the bundled paper (questions, options,
prompts) so a Docker run, which only has espeak-ng, still sounds natural. Run on a Mac with the
Tamil voice Vani and an Indian-English voice installed:

    python3 tools/prebake_tts.py

Writes data/tts/<lang>/<sha1>.m4a (AAC, small). The server uses these first, at normal speed;
anything else (the student's own words in read-backs) is made live as before.
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app import tts  # noqa: E402

lines = json.loads(subprocess.run(["node", str(ROOT / "tools" / "prebake_lines.mjs")], capture_output=True,
                                  text=True, check=True).stdout)
made = 0
for lang, texts in lines.items():
    voice = tts.mac_voice(lang)
    if not voice:
        sys.exit(f"no macOS voice for {lang}")
    out_dir = ROOT / "data" / "tts" / lang
    out_dir.mkdir(parents=True, exist_ok=True)
    for text in texts:
        out = out_dir / f"{tts.prebaked_key(lang, text)}.m4a"
        if out.exists():
            continue
        with tempfile.TemporaryDirectory() as tmp:
            src, wav = Path(tmp) / "in.txt", Path(tmp) / "out.wav"
            src.write_text(text, encoding="utf-8")
            rate = str(170 if lang == "ta" else 185)
            subprocess.run(["say", "-v", voice, "-r", rate, "-f", str(src), "-o", str(wav),
                            "--file-format=WAVE", "--data-format=LEI16@22050"], check=True)
            subprocess.run(["afconvert", "-f", "m4af", "-d", "aac", "-b", "32000", str(wav), str(out)], check=True)
        made += 1
print(f"made {made} files; {sum(1 for _ in (ROOT / 'data' / 'tts').rglob('*.m4a'))} in total")
