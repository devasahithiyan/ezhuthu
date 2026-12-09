#!/usr/bin/env python3
"""The morning-of-the-exam check, in one command.

    python tools/preflight.py [--url http://localhost:3000]

Read-only, apart from one /api/tts call (which may cache one spoken line). It never opens a voice
file: it only asks the file system whether each one is really on this computer. Exit code 1 when any
line says FAIL.
"""
import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SF_DATALESS = 0x40000000  # macOS: the file lives in iCloud, not on this disk


class Resp:
    def __init__(self, status_code, content=b"", headers=None):
        self.status_code, self.content, self.headers = status_code, content, headers or {}

    @property
    def text(self):
        return self.content.decode("utf-8", "replace")

    def json(self):
        return json.loads(self.content.decode("utf-8"))


def _open(req, timeout):
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return Resp(r.status, r.read(), {k.lower(): v for k, v in r.headers.items()})
    except urllib.error.HTTPError as ex:
        return Resp(ex.code, ex.read(), {k.lower(): v for k, v in ex.headers.items()})


def make_client(url):
    url = url.rstrip("/")

    def get(path, timeout=5):
        return _open(urllib.request.Request(url + path), timeout)

    def post(path, body, timeout=15):
        return _open(urllib.request.Request(url + path, json.dumps(body).encode(),
                                            {"Content-Type": "application/json"}), timeout)
    return get, post


def run_checks(get, post, root, stat=os.stat, home=None, url="http://localhost:3000"):
    """Returns a list of (level, text). Level is PASS, WARN or FAIL."""
    out = []
    add = lambda lvl, text: out.append((lvl, text))
    root = Path(root)
    home = Path(home) if home else Path.home()

    # the server
    try:
        r = get("/healthz")
        alive = r.status_code == 200 and r.text.strip().strip('"') == "ok"
    except Exception:
        alive = False
    if not alive:
        add("FAIL", f"Ezhuthu is not answering at {url}. Start it first.")
        return out
    add("PASS", f"Ezhuthu answers at {url}.")

    # the folder
    parent = next((n for n in ("Desktop", "Documents") if _inside(root, home / n)), None)
    if parent:
        add("WARN", f"This copy is in {parent}, which iCloud may sync. Run the finale from ~/ezhuthu "
                    f"(finale_run_sheet.md, Setup).")
    else:
        add("PASS", f"Running from {root}.")

    # the recorded prompts: only asked about, never read
    files = sorted((root / "data" / "tts").glob("*/*.m4a"))
    away = 0
    for f in files:
        try:
            if getattr(stat(f), "st_flags", 0) & SF_DATALESS:
                away += 1
        except OSError:
            away += 1
    if not files:
        add("FAIL", "No recorded prompts found in data/tts.")
    elif away:
        add("FAIL", f"{away} of {len(files)} recorded prompts are in iCloud, not on this Mac. "
                    f"Copy the folder off iCloud first.")
    else:
        add("PASS", f"All {len(files)} recorded prompts are on this Mac.")

    # free space
    try:
        s = get("/api/storage").json()
        mb = s.get("free_mb")
        if s.get("level") != "ok":
            add("FAIL", f"Free space is low: {mb} MB. The teacher pane will show a low-space banner.")
        elif mb is not None and mb < 5000:
            add("WARN", f"Free space: {mb} MB. The run-sheet asks for over 5,000 MB.")
        else:
            add("PASS", f"Free space: {mb} MB.")
    except Exception:
        add("FAIL", "The server did not report its free space.")

    # voice and keys
    try:
        cfg = get("/api/config").json()
        eng = cfg.get("tts")
        if eng == "macos":
            add("PASS", "Voice: macOS (Vani).")
        elif eng == "espeak":
            add("WARN", "Voice: espeak-ng: Tamil will sound robotic.")
        else:
            add("FAIL", "No server voice: Chrome on a Mac may not speak Tamil.")
        if any("GROQ_API_KEY not set" in n for n in cfg.get("notes", [])):
            add("WARN", "Groq key not set. The built-in rules handle every scripted line, but the run-sheet "
                        "asks for an active key.")
        else:
            add("PASS", "Groq key is set (not checked against Groq).")
    except Exception:
        add("FAIL", "The server did not report its settings.")

    # leftover papers
    try:
        h = {k.lower(): v for k, v in get("/api/sessions?limit=1").headers.items()}
        n = int(h.get("x-total-count", 0))
        if n > 0:
            add("WARN", f"{n} answer papers are already on this server. Start the finale with empty data "
                        f"(finale_run_sheet.md, Clean data).")
        else:
            add("PASS", "No answer papers on this server yet.")
    except Exception:
        add("WARN", "Could not count the answer papers on this server.")

    # one spoken line
    t0 = time.monotonic()
    try:
        r = post("/api/tts", {"text": "வணக்கம்.", "lang": "ta"})
        ms = int((time.monotonic() - t0) * 1000)
        if r.status_code == 200:
            add("WARN" if ms > 3000 else "PASS", f"A spoken line took {ms} ms.")
        else:
            add("FAIL", "The server made no audio.")
    except Exception:
        add("FAIL", "The server made no audio.")
    return out


def _inside(path, parent):
    try:
        Path(path).resolve().relative_to(Path(parent).resolve())
        return True
    except (ValueError, OSError):
        return False


def main(argv=None):
    ap = argparse.ArgumentParser(description="Morning-of-the-exam check for Ezhuthu.")
    ap.add_argument("--url", default="http://localhost:3000")
    args = ap.parse_args(argv)
    get, post = make_client(args.url)
    res = run_checks(get, post, ROOT, url=args.url)
    for lvl, text in res:
        print(f"{lvl:<5} {text}")
    bad = any(lvl == "FAIL" for lvl, _ in res)
    print("\nFix the FAIL lines before the demo." if bad else "\nReady for the demo.")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
