#!/usr/bin/env python3
"""Load test and long-exam test for Ezhuthu.

Starts its own uvicorn server (free port, temporary DATA_DIR, empty API keys, TTS_ENGINE=browser, the
way tests/e2e/conftest.py does) and drives it over HTTP exactly the way the student page
(static/app.js, static/recorder.js, static/diag.js) and the teacher page (static/teacher.js) do.
Only the standard library and httpx are used (httpx is in requirements-dev.txt).

  --class       class load: N students (default 30) in one class sitting, one teacher laptop
  --long        long exam: one student, ~3 hours of content (extra_minutes=160) compressed in time
  neither flag  both scenarios

Run it with the project's Python (the one that has fastapi, uvicorn and httpx), from anywhere:

  python tools/load_test.py                   # both scenarios, about 8 minutes
  python tools/load_test.py --class --students 30 --duration 300
  python tools/load_test.py --long --long-gap 1.5
  python tools/load_test.py --class --students 5 --duration 40      # quick smoke run

Exit status is 1 if any request failed (non-2xx, timeout, connection error), any endpoint's p95 is over
--p95-limit (1.5 s), or any audit / answer / sheet / mark-list check fails; otherwise 0.
"""
from __future__ import annotations

import argparse
import base64
import csv
import html
import io
import json
import math
import os
import random
import re
import socket
import statistics
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
import urllib.request
from array import array
from collections import defaultdict
from pathlib import Path

import httpx

REPO = Path(__file__).resolve().parent.parent
PAPER = "class10_science"
SLOW_S = 4.0  # "timeout over 4 s": the page gives the clock check 4 s, everything else 15 s
PAGE_TIMEOUT = {"clock": 4.0}  # per-endpoint timeouts of the page (app.js api()); others 15 s
B36 = "0123456789abcdefghijklmnopqrstuvwxyz"


def b36(n: int) -> str:
    s = ""
    while n:
        n, r = divmod(n, 36)
        s = B36[r] + s
    return s or "0"


# ============================================================================ metrics
class Metrics:
    """Every request of a scenario: label, start offset, latency, status. Thread-safe."""

    def __init__(self):
        self.lock = threading.Lock()
        self.rows: list = []  # (label, t0, dt, status, err)
        self.t0 = time.perf_counter()
        self.problems: list = []  # server-side findings
        self.notes: list = []  # harness / behaviour notes that are not failures
        self.checks: list = []  # (name, ok, detail)

    def rec(self, label, dt, status, err=""):
        with self.lock:
            self.rows.append((label, time.perf_counter() - self.t0, dt, status, err))

    def problem(self, text):
        with self.lock:
            if text not in self.problems:
                self.problems.append(text)

    def note(self, text):
        with self.lock:
            self.notes.append(text)

    def check(self, name, ok, detail=""):
        with self.lock:
            self.checks.append((name, bool(ok), detail))

    def by_label(self):
        d = defaultdict(list)
        for r in self.rows:
            d[r[0]].append(r)
        return d


def pct(xs, p):
    if not xs:
        return float("nan")
    xs = sorted(xs)
    k = (len(xs) - 1) * p / 100
    f, c = math.floor(k), math.ceil(k)
    return xs[f] if f == c else xs[f] + (xs[c] - xs[f]) * (k - f)


class Client:
    """One browser's connection to the server: times every call, never raises."""

    def __init__(self, base, m: Metrics, token=None):
        self.m = m
        h = {"Content-Type": "application/json"}
        if token:
            h["X-Session-Token"] = token
        self.http = httpx.Client(base_url=base, headers=h, timeout=15.0,
                                 limits=httpx.Limits(max_connections=6, max_keepalive_connections=6))

    def call(self, label, method, path, body=None, timeout=None, raw=False, headers=None):
        """Returns (status, json-or-text-or-None, seconds). status 0 = no answer (timeout / connection)."""
        t = time.perf_counter()
        try:
            r = self.http.request(method, path, json=body, headers=headers,
                                  timeout=timeout or PAGE_TIMEOUT.get(label, 15.0))
            dt = time.perf_counter() - t
            ok = 200 <= r.status_code < 300
            self.m.rec(label, dt, r.status_code, "" if ok else f"{method} {path.split('?')[0]} -> {r.status_code}: {r.text[:200]}")
            if raw:
                return r.status_code, r, dt
            try:
                data = r.json() if "json" in r.headers.get("content-type", "") else r.text
            except ValueError:
                data = r.text
            return r.status_code, data, dt
        except httpx.HTTPError as e:
            dt = time.perf_counter() - t
            self.m.rec(label, dt, 0, f"{method} {path.split('?')[0]}: {type(e).__name__} after {dt:.1f}s")
            return 0, None, dt

    def close(self):
        self.http.close()


# ============================================================================ the server
class Server:
    def __init__(self, keep=False, in_place=False):
        self.keep = keep
        self.in_place = in_place
        self.tmp = tempfile.mkdtemp(prefix="ezhuthu-load-")
        self.data = Path(self.tmp)
        self.proc = None
        self.base = ""
        self.samples: list = []  # (t, rss_kb, cpu%, threads)
        self._stop = threading.Event()

    def __enter__(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        env = {**os.environ, "DATA_DIR": "PLACEHOLDER", "TTS_ENGINE": "browser", "PAPER_BUILDER": "1",
               "GROQ_API_KEY": "", "ANTHROPIC_API_KEY": "", "WISPR_API_KEY": "", "PYTHONUNBUFFERED": "1"}
        code = REPO
        if not self.in_place:
            # Run the server from a private copy of the code. A project folder inside an iCloud/OneDrive-synced
            # Desktop is read through a file provider that stalls for 10-20 s at random, which would show up here
            # as slow GET / and slow paper loads that have nothing to do with the server (--in-place to disable).
            import shutil
            code = Path(self.tmp) / "code"
            code.mkdir()
            for d in ("app", "static"):
                shutil.copytree(REPO / d, code / d, ignore=shutil.ignore_patterns("__pycache__"))
            shutil.copytree(REPO / "data" / "papers", code / "data" / "papers")  # not data/tts: unused here
            self.data = Path(self.tmp) / "data_dir"
            self.data.mkdir()
        env["DATA_DIR"] = str(self.data)
        self.log_path = Path(self.tmp) / "server.log"
        self.log = open(self.log_path, "wb")
        # same command as the Dockerfile, minus host/proxy flags; the access log is off like in production
        self.proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1",
                                      "--port", str(port), "--log-level", "warning", "--no-access-log"],
                                     cwd=code, env=env, stdout=self.log, stderr=subprocess.STDOUT)
        self.base = f"http://127.0.0.1:{port}"
        deadline = time.time() + 60
        while time.time() < deadline:
            if self.proc.poll() is not None:
                raise RuntimeError("the server exited: " + self.log_path.read_text(errors="replace")[-800:])
            try:
                if urllib.request.urlopen(self.base + "/healthz", timeout=1).status == 200:
                    break
            except OSError:
                time.sleep(0.2)
        else:
            raise RuntimeError("the server did not start within 60 s")
        self.t0 = time.time()
        threading.Thread(target=self._sample, daemon=True).start()
        return self

    def _sample(self):
        while not self._stop.is_set():
            try:
                out = subprocess.run(["ps", "-o", "rss=,pcpu=", "-p", str(self.proc.pid)], capture_output=True, text=True).stdout.split()
                th = subprocess.run(["ps", "-M", "-p", str(self.proc.pid)], capture_output=True, text=True).stdout.count("\n") - 1
                if out:
                    self.samples.append((time.time() - self.t0, int(out[0]), float(out[1]), max(th, 0)))
            except (OSError, ValueError):
                pass
            self._stop.wait(2.0)

    def resource_summary(self, since=0.0):
        s = [x for x in self.samples if x[0] >= since]
        if not s:
            return "n/a"
        return (f"RSS {s[0][1] / 1024:.0f} -> max {max(x[1] for x in s) / 1024:.0f} MB, CPU avg "
                f"{statistics.mean(x[2] for x in s):.0f}% max {max(x[2] for x in s):.0f}% of one core, "
                f"threads max {max(x[3] for x in s)}")

    def log_errors(self):
        try:
            text = self.log_path.read_text(errors="replace")
        except OSError:
            return []
        lines = [l for l in text.splitlines() if re.search(r"Traceback|Error|Exception|CRITICAL", l)]
        return lines[:10]

    def __exit__(self, *a):
        self._stop.set()
        self.proc.terminate()
        try:
            self.proc.wait(8)
        except subprocess.TimeoutExpired:
            self.proc.kill()
        self.log.close()
        if not self.keep:
            import shutil
            shutil.rmtree(self.tmp, ignore_errors=True)


# ============================================================================ content
EN_S = ["Chlorophyll", "The green leaf", "Sunlight", "Water from the soil", "Carbon dioxide", "The tiny stomata",
        "The root hairs", "Glucose", "Oxygen gas", "The chloroplast"]
EN_P = ["helps the plant make its own food.", "is needed during photosynthesis.", "plays an important part in the process.",
        "is carried to every part of the plant.", "is taken in by the plant from its surroundings.",
        "is produced in the leaves by day.", "is used by the plant for growth.", "is absorbed by the plant cells.",
        "is found in every green plant.", "moves through the plant slowly.", "changes during the long process.",
        "is shown in the textbook with a diagram."]
TA_S = ["பச்சையம்", "இலை", "சூரிய ஒளி", "மண்ணிலிருந்து கிடைக்கும் நீர்", "கார்பன் டை ஆக்சைடு", "இலைத்துளைகள்",
        "வேர்த்தூவிகள்", "குளுக்கோஸ்", "ஆக்சிஜன் வாயு", "பசுங்கணிகம்"]
TA_P = ["தாவரம் உணவு தயாரிக்க உதவுகிறது.", "ஒளிச்சேர்க்கையின் போது தேவைப்படுகிறது.",
        "இந்த செயல்முறையில் முக்கியப் பங்கு வகிக்கிறது.", "தாவரத்தின் எல்லாப் பகுதிகளுக்கும் செல்கிறது.",
        "சுற்றுப்புறத்திலிருந்து தாவரத்தால் எடுத்துக் கொள்ளப்படுகிறது.", "பகல் நேரத்தில் இலைகளில் உருவாகிறது.",
        "தாவரத்தின் வளர்ச்சிக்குப் பயன்படுகிறது.", "தாவர செல்களால் உறிஞ்சப்படுகிறது.",
        "எல்லா பச்சைத் தாவரங்களிலும் காணப்படுகிறது.", "தாவரத்தினுள் மெதுவாக நகர்கிறது.",
        "நீண்ட செயல்முறையின் போது மாறுகிறது.", "பாடப்புத்தகத்தில் படத்துடன் விளக்கப்பட்டுள்ளது."]


class Sentences:
    """An endless supply of distinct single-sentence answers, in English or Tamil."""

    def __init__(self, rng: random.Random, tamil: bool):
        subj, pred = (TA_S, TA_P) if tamil else (EN_S, EN_P)
        self.pool = [f"{s} {p}" for s in subj for p in pred]
        rng.shuffle(self.pool)
        self.i = 0

    def one(self) -> str:
        self.i += 1
        return self.pool[(self.i - 1) % len(self.pool)]


def norm(s: str) -> str:
    """Letters and digits only, lower case: what must survive the server's tidy-up of the words."""
    return "".join(ch for ch in unicodedata.normalize("NFC", s).lower() if ch.isalnum() or unicodedata.category(ch).startswith("M"))


# ============================================================================ recordings
def make_wav(seconds: float, rng: random.Random) -> str:
    """A 16 kHz 16-bit mono WAV as the page's recorder makes it, as base64. Speech-like bursts of noise
    (about 4 per second) over a quiet floor, so it is neither silent nor a constant tone."""
    n = int(16000 * seconds)
    pcm = array("h")
    gauss = rng.gauss
    for i in range(n):
        env = 0.15 + 0.85 * max(0.0, math.sin(i / 16000 * 2 * math.pi * 2.0)) ** 2
        pcm.append(int(max(-32768, min(32767, gauss(0, 2500 * env)))))
    if sys.byteorder == "big":
        pcm.byteswap()
    data = pcm.tobytes()
    head = b"RIFF" + struct.pack("<I", 36 + len(data)) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, 16000, 32000, 2, 16) + \
        b"data" + struct.pack("<I", len(data))
    return base64.b64encode(head + data).decode()


def wav_pool(rng, k=8):
    return [make_wav(3 + 5 * i / (k - 1), rng) for i in range(k)]  # 3 s ... 8 s


# ============================================================================ the student page
def blank_q(q):
    return q.get("type") == "blank"


class Page:
    """What the student page does, request for request. Holds the same state as app.js (answers, events,
    undo history, which question, which spoken-confirmation is pending) and records what the student
    INTENDED in `model` (independent of what the server sends back) so the end state can be checked."""

    def __init__(self, base, m, name, sid, token, paper, lang, rng, pool, audio_p, tamil, trace=None):
        self.m, self.name, self.sid, self.paper, self.lang, self.rng = m, name, sid, paper, lang, rng
        self.pool, self.audio_p, self.tamil = pool, audio_p, tamil
        self.token = token
        self.http = Client(base, m, token)
        self.poll_http = Client(base, m, token)  # the 5 s clock check runs beside the page's own requests
        self.nq = len(paper["questions"])
        self.answers = [[] for _ in range(self.nq)]
        self.events: list = []
        self.history = [[] for _ in range(self.nq)]
        self.q = 0
        self.state = "welcome"
        self.pending = None
        self.pending_line = ""
        self.choices: dict = {}
        self.last_audio = None
        self.audio_files: list = []  # names uploaded OK
        self.utt_audio: dict = {}  # uid -> audio name or None, for utterances this page recorded
        self.save_n = 0
        self.turns = 0
        self.cur: dict = {}
        self.trace = trace  # list of per-turn dicts (long scenario)
        self.last_save = None
        self.finished_resp = None
        self.sent_chars = 0
        self.recorded_n = 0
        # the intended answers, independent of the server (list of normalised sentences) + undo stack
        self.model = [[] for _ in range(self.nq)]
        self.model_hist = [[] for _ in range(self.nq)]
        self.model_choice: dict = {}
        self.stop_poll = threading.Event()
        self.poller = None

    # ---- helpers
    def qtext(self, q):
        return (q.get("text_en") or q.get("text_ta") or "") if self.lang == "en" else (q.get("text_ta") or q.get("text_en") or "")

    def opts(self, q):
        return [(o.get(self.lang) or "") for o in q.get("options", [])]

    def alt_opts(self, q):
        alt = [(o.get("ta" if self.lang == "en" else "en") or "") for o in q.get("options", [])]
        return alt if alt and all(alt) else []

    def log(self, type_, **extra):
        self.events.append({"type": type_, "q": self.q, "t": time.time(), **extra})

    def tick(self, key, dt):
        self.cur[key] = self.cur.get(key, 0.0) + dt * 1000

    # ---- boot: /join already gave the key; this is the page load
    def boot(self):
        for p in ("/", "/static/style.css", "/static/app.js", "/static/prompts_ta.js", "/static/voice.js",
                  "/static/recorder.js", "/static/diag.js"):
            self.http.call("boot:static", "GET", p)
        self.http.call("boot:config", "GET", "/api/config")
        st, ses, _ = self.http.call("boot:session", "GET", f"/api/session/{self.sid}")
        return ses if st == 200 else None

    def start(self):
        """The student presses a key: startExam()."""
        self.state = "answer"
        self.log("start", paper=self.paper["id"], input="wispr-app", mode="exam")
        self.save()
        self.http.call("boot:session", "GET", f"/api/session/{self.sid}")  # aligns with the server clock
        self.http.call("focus", "POST", f"/api/session/{self.sid}/focus", {"left": 0, "seconds": 0}, timeout=8)
        self.poller = threading.Thread(target=self._clock_loop, daemon=True)
        self.poller.start()

    def _clock_loop(self):
        self.stop_poll.wait(self.rng.uniform(0, 5))  # tabs were opened at different moments
        while not self.stop_poll.is_set():
            st, c, _ = self.poll_http.call("clock", "GET", f"/api/session/{self.sid}/clock")
            if st == 200 and isinstance(c, dict) and c.get("finished") and self.state != "finished":
                self.m.problem(f"{self.name}: /clock said finished=true while the student was still writing")
            if st == 200 and isinstance(c, dict) and c.get("paused"):
                self.m.problem(f"{self.name}: /clock said paused though nobody paused")
            self.stop_poll.wait(5.0)

    # ---- one request each, as the page makes them
    def intent(self, text, state=None, action="", pending=""):
        q = self.paper["questions"][self.q]
        body = {"text": text, "state": state or self.state, "action": action, "question": self.qtext(q), "lang": self.lang,
                "qtype": q.get("type", "short"), "options": self.opts(q), "alt_options": self.alt_opts(q),
                "session_id": self.sid, "qi": self.q, "pending": pending[:300]}
        st, r, dt = self.http.call("intent", "POST", "/api/intent", body)
        self.tick("intent_ms", dt)
        return r if st == 200 and isinstance(r, dict) else None

    def clean(self, text, kind):
        body = {"text": text, "session_id": self.sid, "audio": self.last_audio, "kind": kind}
        st, r, dt = self.http.call("clean", "POST", "/api/clean", body)
        self.tick("clean_ms", dt)
        if st != 200 or not isinstance(r, dict):
            return None
        if not r.get("guard_ok", True):
            self.m.note(f"{self.name}: /api/clean guard_ok=false for {text[:50]!r} (server fell back to the raw words)")
        if r.get("uid"):
            self.utt_audio[r["uid"]] = self.last_audio
        if self.last_audio and not r.get("uid"):
            pass
        return r

    def save(self, finished=False):
        self.save_n += 1
        body = {"id": self.sid, "paper_id": self.paper["id"], "answers": self.answers, "events": self.events, "q": self.q,
                "finished": finished}
        st, r, dt = self.http.call("save", "POST", "/api/session", body)
        self.tick("save_ms", dt)
        if st == 200 and isinstance(r, dict):
            self.last_save = r
            if not r.get("integrity", {}).get("ok"):
                self.m.problem(f"{self.name}: /api/session save #{self.save_n} returned integrity.ok=false: "
                               f"{r.get('integrity', {}).get('problems')}")
            if r.get("finished") and not finished:
                self.m.problem(f"{self.name}: /api/session save #{self.save_n} returned finished=true before the student finished")
            return r
        return None

    def log_diag(self):
        """diag.js sends the page's diagnostic events in one /api/log beacon 1.5 s after the last one."""
        ev = [{"t": 1000 * i, "e": e, "d": {}} for i, e in enumerate(("turn", "classified", "saved", "say", "say", "turn_end"))]
        self.http.call("log", "POST", "/api/log", {"session_id": self.sid, "page": "/", "events": ev}, timeout=8)

    def upload_cut(self):
        """uploadCut(): the microphone audio since the last turn. Returns the file name or None."""
        self.last_audio = None
        if self.rng.random() >= self.audio_p:
            return None
        secs = self.rng.choice(self.pool)
        event_id = f"e{len(self.events)}-{b36(int(time.time() * 1000))}"
        st, _, dt = self.http.call("audio", "POST", "/api/audio",
                                   {"session_id": self.sid, "event_id": event_id, "audio": secs[1]})
        self.tick("audio_ms", dt)
        if st == 200:
            self.last_audio = f"{event_id}.wav"
            self.audio_files.append((self.last_audio, secs[0]))
            self.recorded_n += 1
        return self.last_audio

    # ---- one spoken turn
    def turn(self, text, expect=None):
        """The student says `text` (Wispr types it into the box). expect: a tuple naming what the server's
        /api/intent should answer, checked after the turn."""
        self.turns += 1
        self.cur = {"turn": self.turns, "state": self.state, "q": self.q, "text": text[:40]}
        self.sent_chars += len(text)
        t = time.perf_counter()
        self.expect = expect
        self.upload_cut_pair()
        self.handle(text)
        self.log_diag()
        self.cur["total_ms"] = (time.perf_counter() - t) * 1000
        self.cur["answer_len"] = len(self.answers[self.q]) if self.q < self.nq else 0
        self.cur["events"] = len(self.events)
        if self.trace is not None:
            self.trace.append(self.cur)

    def upload_cut_pair(self):
        # a recording is only uploaded when the page is not in the finished state
        self.upload_cut()

    def check_expect(self, r, what):
        """Compare the server's classification with the one this scripted line should get."""
        e = self.expect
        if not e or r is None:
            return
        got = None
        if e[0] == "reply" and r.get("reply"):
            got = ("reply", r["reply"]["reply"])
        elif r.get("edit"):
            got = ("edit", r["edit"]["op"], r["edit"]["target"])
        elif r.get("intent"):
            i = r["intent"]
            got = ("intent", i["intent"], i.get("n")) if i["intent"] in ("goto",) else ("intent", i["intent"])
        elif r.get("reply"):
            got = ("reply", r["reply"]["reply"])
        else:
            got = ("text",)
        if got != tuple(e):
            self.m.problem(f"{self.name}: /api/intent on {self.cur['text']!r} ({what}) gave {got}, expected {tuple(e)}")

    def handle(self, text):
        {"answer": self.on_answer, "payload": self.on_payload, "confirm": self.on_confirm}.get(self.state, lambda t: None)(text)

    # ---- answer state
    def on_answer(self, text, force=False):
        q = self.paper["questions"][self.q]
        r = self.intent(text)
        if r is None:
            return
        self.check_expect(r, "answer")
        if r.get("lead"):
            self.m.note(f"{self.name}: intent returned a 'lead' for {text[:40]!r}; harness does not mimic that branch")
        it = r.get("intent")
        if it:
            return self.command(it)
        kind = q.get("type", "short")
        if kind == "choose":
            if r.get("choice") is None:
                self.m.problem(f"{self.name}: /api/intent did not resolve {text!r} to an option on the choose question")
                return
            c = self.clean(text, "text")
            if not c or not c.get("sentences") or not c.get("uid"):
                return
            self.write_one(c, text)
            self.choices[self.q] = r["choice"]
            self.save()
            return
        if r.get("edit") and not force:
            return self.run_edit(r["edit"])
        if r.get("near_command") and not force:
            # the page would ask "did you mean ...?" / "write this?" and wait for a yes; the script never says so
            self.m.problem(f"{self.name}: dictated text {text[:60]!r} was held back by the app (near_command="
                           f"{r['near_command']!r}); a student would have to confirm it")
            return
        c = self.clean(text, "blank" if kind == "blank" else "text")
        if not c or not c.get("sentences") or not c.get("uid"):
            self.m.problem(f"{self.name}: /api/clean returned no sentences for {text[:60]!r}")
            return
        if kind in ("blank",):
            self.write_one(c, text)
            self.save()
            return
        self.snapshot()
        self.answers[self.q].extend(c["sentences"])
        self.log("dictate", u=c["uid"], text=" ".join(c["sentences"]))
        self.model_hist[self.q].append(list(self.model[self.q]))
        self.model[self.q].extend(self._split_intended(text))
        self.save()

    @staticmethod
    def _split_intended(text):
        """Sentences as the student intended them: the scripted lines end each sentence with a full stop."""
        return [norm(s) for s in re.split(r"(?<=[.।])\s+", text.strip()) if norm(s)]

    def snapshot(self):
        self.history[self.q].append(list(self.answers[self.q]))

    def write_one(self, c, text):
        had = len(self.answers[self.q])
        self.history[self.q].append(list(self.answers[self.q]))
        self.model_hist[self.q].append(list(self.model[self.q]))
        if had:
            self.log("clear", n=had)
            self.answers[self.q] = []
        self.answers[self.q].extend(c["sentences"])
        self.log("dictate", u=c["uid"], text=" ".join(c["sentences"]))
        self.model[self.q] = [norm(text)]

    # ---- commands
    def command(self, it):
        name = it["intent"]
        if name in ("next", "prev", "goto"):
            if name == "next" and self.q < self.nq - 1:
                self.q += 1
            elif name == "prev" and self.q > 0:
                self.q -= 1
            elif name == "goto" and it.get("n") and 1 <= it["n"] <= self.nq:
                self.q = it["n"] - 1
            self.save()
        elif name == "undo":
            if self.history[self.q]:
                self.ask_confirm({"kind": "undo"}, "Undo the last change?")
        elif name == "finish":
            self.ask_confirm({"kind": "finish"}, "Do you want to submit the exam? Say yes to submit.")
        # repeat / readback / status / time / help: the page only speaks; no request

    def ask_confirm(self, pending, line):
        pending["q"] = self.q
        self.pending, self.pending_line = pending, line
        self.state = "confirm"

    def run_edit(self, cmd):
        sents = self.answers[self.q]
        tgt = cmd["target"]
        k = len(sents) if tgt in ("last", "end") else (min(max(len(sents), 0), len(sents)) if tgt == "current" else tgt)
        if not sents or not isinstance(k, int) or k < 1 or k > len(sents):
            self.m.problem(f"{self.name}: edit target {tgt} is outside the {len(sents)} sentences of question {self.q + 1}")
            return
        if cmd["op"] == "delete":
            return self.ask_confirm({"kind": "delete", "n": k}, f"Delete sentence {k}: {sents[k - 1]} ? Say yes or no.")
        if cmd["op"] == "replace":
            self.pending = {"kind": "replace", "n": k, "q": self.q}
            self.state = "payload"
            return
        self.m.problem(f"{self.name}: unexpected edit op {cmd['op']}")

    def on_payload(self, text):
        r = self.intent(text)
        c = self.clean(text, "text")
        if not c or not c.get("sentences") or not c.get("uid"):
            self.m.problem(f"{self.name}: the replacement words were not recorded: {text[:50]!r}")
            self.state, self.pending = "answer", None
            return
        p = {**self.pending, "u": c["uid"], "sentences": c["sentences"], "intended": norm(text)}
        self.ask_confirm(p, f"Replace sentence {p['n']} with: {' '.join(c['sentences'])} ? Say yes or no.")

    def on_confirm(self, text):
        p = self.pending
        r = self.intent(text, state="confirm", action=p["kind"], pending=self.pending_line)
        if r is None:
            return
        self.check_expect(r, "confirm")
        reply = (r.get("reply") or {}).get("reply")
        if reply == "no":
            self.state, self.pending = "answer", None
            return
        if reply != "yes":
            self.m.problem(f"{self.name}: confirm reply to {text!r} was {reply!r}, not yes/no")
            return
        self.pending = None
        if p["q"] is not None:
            self.q = p["q"]
        if p["kind"] == "finish":
            self.state = "answer"
            return self.finish()
        self.apply(p)
        self.state = "answer"
        self.save()

    def apply(self, p):
        sents = self.answers[self.q]
        if p["kind"] == "undo":
            last = self.history[self.q].pop()
            self.answers[self.q] = last
            self.log("undo")
            self.model[self.q] = self.model_hist[self.q].pop()
            return
        self.snapshot()
        self.model_hist[self.q].append(list(self.model[self.q]))
        if p["kind"] == "delete":
            self.log("delete", n=p["n"], text=sents[p["n"] - 1])
            del sents[p["n"] - 1]
            del self.model[self.q][p["n"] - 1]
        elif p["kind"] == "replace":
            self.log("replace", n=p["n"], u=p["u"], text=" ".join(p["sentences"]), before=sents[p["n"] - 1])
            sents[p["n"] - 1] = " ".join(p["sentences"])
            self.model[self.q][p["n"] - 1] = p["intended"]

    def finish(self):
        self.log("finish", time_up=False)
        self.state = "finished"
        self.finished_resp = self.save(True)
        if not self.finished_resp or not self.finished_resp.get("finished"):
            self.m.problem(f"{self.name}: the final save did not come back finished=true")
        self.stop_poll.set()

    def close(self):
        self.stop_poll.set()
        if self.poller:
            self.poller.join(2)
        self.http.close()
        self.poll_http.close()


# ============================================================================ teacher
class Teacher(threading.Thread):
    """teacher.js: /api/sessions of the class exam every 4 s (live view), the whole list + sittings every
    15 s, the storage check about once a minute."""

    def __init__(self, base, m, sitting):
        super().__init__(daemon=True)
        self.c = Client(base, m)
        self.sitting = sitting
        self.stop = threading.Event()

    def run(self):
        t0 = time.time()
        n4 = n15 = n60 = 0.0
        while not self.stop.is_set():
            now = time.time() - t0
            if now >= n4:
                self.c.call("teacher:sessions?sitting", "GET", f"/api/sessions?q=&sitting={self.sitting}")
                n4 = now + 4
            if now >= n15:
                self.c.call("teacher:sittings", "GET", "/api/sittings")
                self.c.call("teacher:sessions(all)", "GET", "/api/sessions?q=")
                n15 = now + 15
            if now >= n60:
                self.c.call("teacher:storage", "GET", "/api/storage")
                n60 = now + 60
            self.stop.wait(0.25)
        self.c.close()


# ============================================================================ disk
def du(path: Path):
    """(apparent bytes, disk bytes, files) under path."""
    app = disk = n = 0
    for root, _d, files in os.walk(path):
        for f in files:
            try:
                st = os.stat(os.path.join(root, f))
            except OSError:
                continue
            app += st.st_size
            disk += st.st_blocks * 512
            n += 1
    return app, disk, n


def human(b):
    for u in ("B", "KB", "MB", "GB"):
        if b < 1024 or u == "GB":
            return f"{b:.0f} {u}" if u == "B" else f"{b:.1f} {u}"
        b /= 1024


def file_breakdown(sdir: Path):
    out = defaultdict(lambda: [0, 0])
    for f in sdir.rglob("*"):
        if f.is_file():
            key = "audio/*.wav" if f.suffix == ".wav" else f.name
            out[key][0] += 1
            out[key][1] += f.stat().st_size
    return out


# ============================================================================ reporting
def table(headers, rows, aligns=None):
    cols = list(zip(*([headers] + rows))) if rows else [[h] for h in headers]
    w = [max(len(str(x)) for x in c) for c in cols]
    aligns = aligns or ["l"] + ["r"] * (len(headers) - 1)
    def fmt(r):
        return "  ".join(str(x).ljust(w[i]) if aligns[i] == "l" else str(x).rjust(w[i]) for i, x in enumerate(r))
    lines = [fmt(headers), "  ".join("-" * x for x in w)] + [fmt(r) for r in rows]
    return "\n".join(lines)


def latency_table(m: Metrics, p95_limit, informational=()):
    rows, bad = [], []
    for label, rs in sorted(m.by_label().items()):
        ok = [r for r in rs if 200 <= r[3] < 300]
        fail = [r for r in rs if not (200 <= r[3] < 300)]
        alllat = [r[2] for r in rs]
        p95 = pct(alllat, 95)
        slow = sum(1 for x in alllat if x > SLOW_S)
        flag = ""
        if fail:
            flag += " FAIL"
        if p95 > p95_limit and label not in informational:
            flag += " P95"
            bad.append((label, p95))
        rows.append([label, len(rs), len(ok), len(fail), f"{pct(alllat, 50) * 1000:.0f}", f"{p95 * 1000:.0f}",
                     f"{pct(alllat, 99) * 1000:.0f}", f"{max(alllat) * 1000:.0f}", slow, flag.strip()])
    txt = table(["endpoint", "n", "2xx", "fail", "p50 ms", "p95 ms", "p99 ms", "max ms", ">4s", ""], rows,
                ["l", "r", "r", "r", "r", "r", "r", "r", "r", "l"])
    return txt, bad


def print_scenario(title, m: Metrics, server, since, p95_limit, informational=()):
    print(f"\n{'=' * 100}\n{title}\n{'=' * 100}")
    tbl, bad = latency_table(m, p95_limit, informational)
    print(tbl)
    nreq = len(m.rows)
    fails = [r for r in m.rows if not (200 <= r[3] < 300)]
    print(f"\nrequests: {nreq}   failed: {len(fails)}   slower than {SLOW_S:.0f}s: {sum(1 for r in m.rows if r[2] > SLOW_S)}")
    for r in fails[:15]:
        print(f"   FAILED t={r[1]:.1f}s {r[0]}: {r[4]}")
    print(f"server process: {server.resource_summary(since)}")
    errs = server.log_errors()
    if errs:
        print("server log has error lines:")
        for l in errs:
            print("   " + l[:200])
    return bad, fails, errs


def print_checks(m: Metrics):
    if m.checks:
        print("\nchecks:")
        for name, ok, detail in m.checks:
            print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f"  {detail}" if detail else ""))
    if m.problems:
        print("\nfindings (server behaviour that is wrong or surprising):")
        for p in m.problems:
            print("  - " + p)
    if m.notes:
        c = defaultdict(int)
        for n in m.notes:
            c[re.sub(r"^[^:]+: ", "", n)[:90]] += 1
        print("\nnotes:")
        for k, v in list(c.items())[:8]:
            print(f"  - {v}x {k}")


# ============================================================================ common steps
def class_start(c: Client, names, lang, extra_minutes=0, class_name="Load test class"):
    st, r, dt = c.call("class-start", "POST", "/api/class-start",
                       {"paper_id": PAPER, "mode": "exam", "input": "wispr-app", "readback": "full", "lang": lang,
                        "extra_minutes": extra_minutes, "students": names, "class_name": class_name})
    if st != 200:
        raise RuntimeError(f"class-start failed: {st} {r}")
    return r


def join(base, m, code):
    c = Client(base, m)
    st, r, _ = c.call("join", "POST", "/api/join", {"code": code})
    c.close()
    return r if st == 200 else None


def fetch_paper_for(ses):
    return ses["paper"]


# ============================================================================ scenario 1
def scenario_class(srv: Server, args):
    m = Metrics()
    since = time.time() - srv.t0
    N = args.students
    rng0 = random.Random(args.seed)
    first = ["Anitha", "Kumar", "Devi", "Priya", "Arun", "Bala", "Chitra", "Dinesh", "Easwari", "Farook", "Gopal", "Hema",
             "Indra", "Jegan", "Karthik", "Latha", "Mani", "Nila", "Omar", "Padma", "Qadir", "Revathi", "Selvam", "Tamil",
             "Uma", "Vijay", "Wasim", "Xavier", "Yamuna", "Zaheer"]
    tamil_first = ["அன்பு", "இளவரசி", "கவிதா", "முருகன்", "செல்வி"]
    # every second student has a Tamil-script name and dictates Tamil
    names = [f"Student {i + 1:02d} {first[i % len(first)]}" if i % 2 == 0 else f"மாணவர் {i + 1:02d} {tamil_first[i % 5]}"
             for i in range(N)]
    print(f"\n[class] making a class exam of {N} students (paper {PAPER}, English, 20 min) ...")
    admin = Client(srv.base, m)
    sittings = []
    left = list(names)
    sess_rows = []
    while left:  # class-start takes at most 80 names
        chunk, left = left[:80], left[80:]
        r = class_start(admin, chunk, "en")
        sittings.append(r["sitting"])
        sess_rows += r["sessions"]
    print(f"[class] {len(sess_rows)} join codes; students join their laptops ...")

    # joins: a whole class typing codes at once (worst case); then each opens the page
    pool_rng = random.Random(args.seed + 1)
    pool = [(len(base64.b64decode(w)) / 32000, w) for w in wav_pool(pool_rng)]
    pool = [(round(sz, 1), w) for sz, w in pool]
    pages: list = [None] * N
    errs: list = []

    def prepare(i):
        try:
            row = sess_rows[i]
            j = join(srv.base, m, row["code"])
            if not j:
                errs.append(f"student {i + 1}: join failed")
                return
            tamil = i % 2 == 1
            pg = Page(srv.base, m, row["student"], j["id"], j["token"], {"id": PAPER, "questions": []}, "en",
                      random.Random(args.seed * 1000 + i), pool, 0.5, tamil)
            ses = pg.boot()
            if not ses:
                errs.append(f"student {i + 1}: page load failed")
                return
            pg.paper = ses["paper"]
            pg.nq = len(pg.paper["questions"])
            pg.answers = [[] for _ in range(pg.nq)]
            pg.history = [[] for _ in range(pg.nq)]
            pg.model = [[] for _ in range(pg.nq)]
            pg.model_hist = [[] for _ in range(pg.nq)]
            pages[i] = pg
        except Exception as e:  # noqa: BLE001
            errs.append(f"student {i + 1}: {type(e).__name__}: {e}")
    ths = [threading.Thread(target=prepare, args=(i,)) for i in range(N)]
    for t in ths:
        t.start()
    for t in ths:
        t.join()
    for e in errs:
        m.problem(e)
    live = [p for p in pages if p]
    if not live:
        raise RuntimeError("no student could join")

    teacher = Teacher(srv.base, m, sittings[0])
    teacher.start()
    exam_t0 = time.time()
    end = exam_t0 + args.duration
    barrier = threading.Barrier(len(live))
    print(f"[class] {len(live)} students writing for {args.duration:.0f} s, teacher watching ...")

    def student(i, pg: Page):
        rng = pg.rng
        sent = Sentences(rng, pg.tamil)
        try:
            time.sleep(rng.uniform(0, 8))  # laptops are not started in the same second
            pg.start()
            # Q1 blank, Q2 choose, Q3 short, Q4 long, then the rest of the time is the long answer
            blank = "ஆக்சிஜன்" if pg.tamil else "oxygen"
            choice = "அமிலம்" if pg.tamil else "acid"
            script = [(blank, None), ("next question", None), (choice, None), ("next question", None)]
            script += [(sent.one(), None), (sent.one() + " " + sent.one(), None), (sent.one(), None), (sent.one(), None),
                       ("next question", None)]
            k = 0
            while time.time() < end:
                k += 1
                if script:
                    text, _ = script.pop(0)
                else:
                    text = "read my answer" if k % 9 == 0 else (sent.one() + (" " + sent.one() if k % 4 == 0 else ""))
                t = time.perf_counter()
                pg.turn(text)
                wait = rng.uniform(10, 20) - (time.perf_counter() - t)
                if time.time() + max(wait, 0) >= end:
                    break
                time.sleep(max(wait, 0))
        except Exception as e:  # noqa: BLE001
            m.problem(f"{pg.name}: harness error {type(e).__name__}: {e}")
        # everyone finishes together
        try:
            barrier.wait(60)
        except threading.BrokenBarrierError:
            pass
        try:
            pg.turn("I am done", expect=("intent", "finish"))
            time.sleep(rng.uniform(0.5, 3))
            pg.turn("yes", expect=("reply", "yes"))
        except Exception as e:  # noqa: BLE001
            m.problem(f"{pg.name}: harness error while finishing {type(e).__name__}: {e}")

    ths = [threading.Thread(target=student, args=(i, p)) for i, p in enumerate(live)]
    for t in ths:
        t.start()
    for t in ths:
        t.join()
    exam_dur = time.time() - exam_t0
    teacher.stop.set()
    teacher.join(10)
    for p in live:
        p.close()
    print(f"[class] exam over after {exam_dur:.0f} s; running the after-exam checks ...")

    # ------------------------------------------------------------------ checks
    chk = Client(srv.base, m)
    rows_by_id = {}
    for s_id in sittings:
        st, rows, _ = chk.call("check:sessions?sitting", "GET", f"/api/sessions?sitting={s_id}&limit=1000")
        for r in rows if st == 200 else []:
            rows_by_id[r["id"]] = r
    nbad_fin = nbad_aud = nbad_ans = nbad_mir = nbad_sheet = nbad_aud_cnt = nbad_rec = 0
    total_sent = total_rec = 0
    for pg in live:
        row = rows_by_id.get(pg.sid, {})
        # finished + audit, from the teacher's row
        if not (row.get("finished") and not row.get("damaged")):
            nbad_fin += 1
            m.problem(f"{pg.name}: not finished in /api/sessions row: {row}")
        if row.get("integrity") is not True:
            nbad_aud += 1
            m.problem(f"{pg.name}: audit failed in /api/sessions row: integrity={row.get('integrity')}")
        want_answered = sum(1 for a in pg.model if a)
        if row.get("answered") != want_answered:
            m.problem(f"{pg.name}: /api/sessions says answered={row.get('answered')}, expected {want_answered}")
        # saved state vs what the page holds vs what was intended
        pc = Client(srv.base, m, pg.token)
        st, ses, _ = pc.call("check:session", "GET", f"/api/session/{pg.sid}")
        if st != 200:
            nbad_mir += 1
            continue
        if ses.get("answers") != pg.answers:
            nbad_mir += 1
            m.problem(f"{pg.name}: GET /api/session answers differ from the answers the page last saved")
        if ses.get("events") != pg.events:
            nbad_mir += 1
            m.problem(f"{pg.name}: GET /api/session events differ ({len(ses.get('events', []))} saved, {len(pg.events)} sent)")
        got = [[norm(s) for s in a] for a in ses["answers"]]
        want = [[w for w in a] for a in pg.model]
        # a choice answer is "acid" / "அமிலம்": norm of the cleaned word must match
        if got != want:
            nbad_ans += 1
            for qi, (g, w) in enumerate(zip(got, want)):
                if g != w:
                    m.problem(f"{pg.name}: question {qi + 1} answer does not match what was said: got {g[:3]}... want {w[:3]}...")
        # the sheet
        st, page, dt = pc.call("sheet", "GET", f"/sheet/{pg.sid}")
        pc.close()
        if st != 200 or "Answers verified" not in page or "Please check this paper" in page:
            nbad_sheet += 1
            m.problem(f"{pg.name}: /sheet did not render as verified (status {st})")
        else:
            miss = [s for a in ses["answers"][2:] for s in a if html.escape(s) not in page]
            if miss:
                nbad_sheet += 1
                m.problem(f"{pg.name}: /sheet is missing {len(miss)} answer sentence(s), e.g. {miss[0][:50]!r}")
            mt = re.search(r"(\d+) of (\d+) sentences have a voice", page)
            linked = _linked_recordings(pg, ses)
            if mt and int(mt.group(1)) != linked:
                nbad_rec += 1
                m.problem(f"{pg.name}: /sheet shows {mt.group(1)} recordings behind the answers, the harness expects {linked}")
        total_sent += pg.sent_chars
        total_rec += pg.recorded_n
    m.check("every student finished", nbad_fin == 0, f"{len(live) - nbad_fin}/{len(live)} finished")
    m.check("every audit passes (session row integrity=true)", nbad_aud == 0, f"{len(live) - nbad_aud}/{len(live)}")
    m.check("saved answers/events equal what the page sent", nbad_mir == 0, f"{len(live) - nbad_mir}/{len(live)}")
    m.check("final answers equal what the student said", nbad_ans == 0, f"{len(live) - nbad_ans}/{len(live)}")
    m.check("/sheet/{id} renders, verified, has every sentence + the right recordings", nbad_sheet + nbad_rec == 0,
            f"{len(live) - nbad_sheet - nbad_rec}/{len(live)}")
    m.check("join: every student got in", len(live) == N, f"{len(live)}/{N}")

    # the marks list
    sheet_names = {p.name for p in live}
    csv_names = set()
    csv_ok = True
    for s_id in sittings:
        st, r, dt = chk.call("marks.csv", "GET", f"/api/marks.csv?sitting={s_id}", raw=True)
        if st != 200:
            csv_ok = False
            continue
        text = r.content.decode("utf-8").lstrip("﻿")
        rows = list(csv.DictReader(io.StringIO(text)))
        for row in rows:
            csv_names.add(row["Student"])
            if row.get("Answers verified") != "yes":
                csv_ok = False
                m.problem(f"marks.csv: {row['Student']}: Answers verified = {row.get('Answers verified')!r}")
            if row["Student"] in sheet_names and not row.get("Total", "").strip():
                csv_ok = False
        st, ph, _ = chk.call("print/marks", "GET", f"/print/marks?sitting={s_id}")
        pm_ok = st == 200 and all(html.escape(n) in ph for n in sheet_names if n in {p.name for p in live})
        if not pm_ok:
            csv_ok = False
            m.problem("/print/marks does not list every student")
    missing = sheet_names - csv_names
    m.check("marks.csv lists all students, all 'Answers verified'", csv_ok and not missing,
            f"{len(csv_names & sheet_names)}/{len(sheet_names)} listed" + (f"; missing {sorted(missing)[:3]}" if missing else ""))
    # the totals of the English students must all be alike (same objective answers)
    en_tot = set()
    for s_id in sittings:
        st, r, _ = chk.call("marks.csv", "GET", f"/api/marks.csv?sitting={s_id}", raw=True)
        if st == 200:
            for row in csv.DictReader(io.StringIO(r.content.decode("utf-8").lstrip("﻿"))):
                (en_tot if not row["Student"].startswith("மாணவர்") else set()).add(row["Total"])
    m.check("same objective marks for every English student", len(en_tot) <= 1, f"totals seen: {sorted(en_tot)}")
    t = time.perf_counter()
    st, r, dt = chk.call("export.zip (informational)", "GET", "/api/export.zip", raw=True)
    zip_info = f"{len(r.content) / 1e6:.1f} MB in {dt:.1f}s" if st == 200 else f"status {st}"
    chk.close()

    # recordings accounting
    sd = srv.data
    wavs = list(sd.glob("*/audio/*.wav"))
    uploaded = sum(p.recorded_n for p in live)
    m.check("every uploaded recording is on disk", len(wavs) == uploaded, f"{len(wavs)} files, {uploaded} accepted uploads")

    # disk
    app_b, disk_b, nfiles = du(sd)
    sess_app = sess_disk = 0
    per = []
    for p in live:
        a, d_, n = du(sd / p.sid)
        per.append((a, d_, n))
        sess_app += a
        sess_disk += d_
    meta_app = app_b - sess_app
    bd = defaultdict(lambda: [0, 0])
    for p in live:
        for k, (n, b) in file_breakdown(sd / p.sid).items():
            bd[k][0] += n
            bd[k][1] += b

    bad, fails, errs_log = print_scenario(f"SCENARIO 1: CLASS LOAD  ({len(live)} students, {exam_dur:.0f} s of exam, paper {PAPER} = 20 min, 1 teacher)",
                                           m, srv, since, args.p95_limit, informational=("export.zip (informational)",))
    tot_utt = sum(1 for r in m.rows if r[0] == "clean")
    print(f"\nwork done: {sum(p.turns for p in live)} spoken turns, {tot_utt} /api/clean calls, {sum(p.save_n for p in live)} saves, "
          f"{uploaded} recordings uploaded")
    up_bytes = 0
    for p in live:
        up_bytes += sum(int(sz * 32000) + 44 for _a, sz in p.audio_files)
    print(f"recordings: {uploaded} uploaded, about {human(up_bytes)} of audio; export.zip of everything: {zip_info}")
    print("\ndisk (apparent size; on-disk blocks in brackets):")
    print(f"  whole DATA_DIR: {human(app_b)} ({human(disk_b)}) in {nfiles} files")
    print(f"  {len(live)} student folders: {human(sess_app)} ({human(sess_disk)}) -> per student avg {human(sess_app / len(live))} "
          f"({human(sess_disk / len(live))}), min {human(min(x[0] for x in per))}, max {human(max(x[0] for x in per))}")
    print(f"  everything else (join codes, class lists, logs, papers): {human(meta_app)}")
    print(table(["file (all students)", "files", "bytes"], [[k, v[0], human(v[1])] for k, v in sorted(bd.items(), key=lambda kv: -kv[1][1])], ["l", "r", "r"]))
    print_checks(m)
    return m, bad, fails, errs_log


def _linked_recordings(pg: Page, ses) -> int:
    """How many sentences of the final answers sit behind a recording, by the harness's own bookkeeping:
    replay the page's events with the utterance->audio map it collected."""
    ans = {i: [] for i in range(pg.nq)}
    src = {i: [] for i in range(pg.nq)}
    hist = {i: [] for i in range(pg.nq)}
    # sentences per utterance as the server cleaned them: take them from the dictate events' text
    for e in ses["events"]:
        k, q = e["type"], e.get("q")
        if k not in ("dictate", "replace", "delete", "insert", "undo", "clear"):
            continue
        if k != "undo":
            hist[q].append((list(ans[q]), list(src[q])))
        if k == "dictate":
            n = len(re.split(r"(?<=[.।!?])\s+", e["text"].strip()))
            ans[q] += [None] * n
            src[q] += [pg.utt_audio.get(e["u"])] * n
        elif k == "replace":
            src[q][e["n"] - 1] = pg.utt_audio.get(e["u"])
        elif k == "delete":
            del ans[q][e["n"] - 1]
            del src[q][e["n"] - 1]
        elif k == "clear":
            ans[q], src[q] = [], []
        elif k == "undo":
            ans[q], src[q] = hist[q].pop()
    return sum(1 for q in src for a in src[q] if a)


# ============================================================================ scenario 2
def regress(xs, ys):
    n = len(xs)
    if n < 3:
        return 0.0
    mx, my = sum(xs) / n, sum(ys) / n
    den = sum((x - mx) ** 2 for x in xs)
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den if den else 0.0


def scenario_long(srv: Server, args):
    m = Metrics()
    since = time.time() - srv.t0
    print("\n[long] one student, a timed exam of 20 + 160 = 180 minutes, long written answers ...")
    admin = Client(srv.base, m)
    r = class_start(admin, ["Long Exam Student"], "en", extra_minutes=160, class_name="Long exam")
    j = join(srv.base, m, r["sessions"][0]["code"])
    rng = random.Random(args.seed + 7)
    pool = [(round(len(base64.b64decode(w)) / 32000, 1), w) for w in wav_pool(rng)]
    trace: list = []
    pg = Page(srv.base, m, "Long Exam Student", j["id"], j["token"], {"id": PAPER, "questions": []}, "en", rng, pool, 1.0,
              False, trace=trace)  # a recording behind every turn, as a student with the microphone on
    ses = pg.boot()
    pg.paper = ses["paper"]
    pg.nq = len(pg.paper["questions"])
    pg.answers = [[] for _ in range(pg.nq)]
    pg.history = [[] for _ in range(pg.nq)]
    pg.model = [[] for _ in range(pg.nq)]
    pg.model_hist = [[] for _ in range(pg.nq)]
    if ses.get("minutes") != 180:
        m.problem(f"the exam is {ses.get('minutes')} minutes, expected 180 (20 + extra_minutes 160)")
    teacher = Teacher(srv.base, m, r["sitting"])
    teacher.start()
    sent = Sentences(rng, False)
    gap = args.long_gap
    t_start = time.time()

    def say(text, expect=None):
        pg.turn(text, expect)
        time.sleep(gap)

    def dictate_many(n, double_every=0):
        for i in range(n):
            if double_every and i % double_every == double_every - 1:
                say(sent.one() + " " + sent.one())
            else:
                say(sent.one())

    CMD_EDIT = lambda op, n: ("edit", op, n)  # noqa: E731
    pg.start()
    say("oxygen")                                                  # Q1 blank
    say("next question", ("intent", "next"))
    say("acid")                                                    # Q2 choose
    say("next question", ("intent", "next"))
    # Q3 (short): 18 utterances, 22 sentences (every 4th utterance is two sentences)
    dictate_many(18, double_every=4)
    say("read my answer", ("intent", "readback"))
    say("next question", ("intent", "next"))
    # Q4 (long): 50 utterances, 50 sentences, with edits on the way
    dictate_many(20)
    say("delete sentence 7", CMD_EDIT("delete", 7))
    say("yes", ("reply", "yes"))
    dictate_many(8)
    say("change sentence 12", CMD_EDIT("replace", 12))
    say("Chlorophyll is the green pigment that captures light energy for the plant.")
    say("yes", ("reply", "yes"))
    say("undo", ("intent", "undo"))                                # takes the change of sentence 12 back
    say("yes", ("reply", "yes"))
    dictate_many(10)
    say("read my answer", ("intent", "readback"))
    say("change sentence 3", CMD_EDIT("replace", 3))
    say("Sunlight is absorbed by the pigment inside the chloroplast.")
    say("yes", ("reply", "yes"))
    dictate_many(12)
    say("delete sentence 40", CMD_EDIT("delete", 40))
    say("no", ("reply", "no"))                                     # a refused delete changes nothing
    say("delete sentence 30", CMD_EDIT("delete", 30))
    say("yes", ("reply", "yes"))
    say("undo", ("intent", "undo"))                                # the delete of 30 comes back
    say("yes", ("reply", "yes"))
    # back to Q3 by number, add and edit there
    say("go to question 3", ("intent", "goto", 3))
    dictate_many(3)
    say("delete sentence 5", CMD_EDIT("delete", 5))
    say("yes", ("reply", "yes"))
    say("change sentence 10", CMD_EDIT("replace", 10))
    say("The leaf takes in carbon dioxide through the stomata.")
    say("yes", ("reply", "yes"))
    say("previous question", ("intent", "prev"))                   # to Q2
    say("next question", ("intent", "next"))
    say("next question", ("intent", "next"))                       # Q4
    # long answers get a second, third pass: the student re-reads and fixes
    for k in range(3):
        say("read my answer", ("intent", "readback"))
        dictate_many(4)
    say("delete sentence 45", CMD_EDIT("delete", 45))
    say("yes", ("reply", "yes"))
    say("change sentence 20", CMD_EDIT("replace", 20))
    say("Glucose is stored in the plant as starch for later use.")
    say("yes", ("reply", "yes"))
    # more recordings: a long exam has long thinking turns; pad to at least 100 recordings
    while pg.recorded_n < args.long_recordings - 2:
        say("read my answer", ("intent", "readback"))
    say("I am done", ("intent", "finish"))
    say("yes", ("reply", "yes"))
    dur = time.time() - t_start
    teacher.stop.set()
    teacher.join(10)
    pg.close()

    # ------------------------------------------------------------------ checks
    chk = Client(srv.base, m, j["token"])
    st, rows, _ = chk.call("check:sessions?sitting", "GET", f"/api/sessions?sitting={r['sitting']}")
    row = rows[0] if st == 200 and rows else {}
    m.check("finished", bool(row.get("finished")))
    m.check("audit passes (session row integrity)", row.get("integrity") is True, f"integrity={row.get('integrity')}")
    st, ses2, _ = chk.call("check:session", "GET", f"/api/session/{pg.sid}")
    final = ses2.get("answers") if st == 200 else None
    m.check("saved answers equal the page's answers", final == pg.answers)
    m.check("saved events equal the page's events", ses2.get("events") == pg.events, f"{len(ses2.get('events', []))} saved / {len(pg.events)} sent")
    got = [[norm(s) for s in a] for a in (final or [])]
    for qi in range(pg.nq):
        ok = got[qi] == pg.model[qi]
        m.check(f"Q{qi + 1} final answer exactly what the edits should leave ({len(pg.model[qi])} sentences)", ok,
                "" if ok else f"got {len(got[qi])} want {len(pg.model[qi])}; first difference at "
                f"{next((k for k, (a, b) in enumerate(zip(got[qi], pg.model[qi])) if a != b), min(len(got[qi]), len(pg.model[qi])))}")
    # sheet render time, three times
    sheet_t = []
    page = ""
    for _ in range(3):
        st, page, dt = chk.call("sheet", "GET", f"/sheet/{pg.sid}")
        sheet_t.append(dt)
    sheet_ok = st == 200 and "Answers verified" in page
    miss = [s for a in (final or [])[2:] for s in a if html.escape(s) not in page]
    m.check("/sheet renders, verified, every sentence present", sheet_ok and not miss,
            f"render {', '.join(f'{x * 1000:.0f} ms' for x in sheet_t)}; {len(miss)} sentences missing")
    mt = re.search(r"(\d+) of (\d+) sentences have a voice", page)
    linked = _linked_recordings(pg, ses2) if final else -1
    m.check("recordings behind the sheet = recordings the harness linked", bool(mt) and int(mt.group(1)) == linked,
            f"sheet says {mt.group(1) if mt else '?'} of {mt.group(2) if mt else '?'}, harness {linked}")
    t0 = time.perf_counter()
    st, p2, dt = chk.call("print/answer-papers", "GET", f"/print/answer-papers?sitting={r['sitting']}")
    st, csvr, dt = chk.call("marks.csv", "GET", f"/api/marks.csv?sitting={r['sitting']}", raw=True)
    chk.close()
    m.check("recordings: >= 100 accepted", pg.recorded_n >= args.long_recordings, f"{pg.recorded_n}")

    # files
    sdir = srv.data / pg.sid
    bd = file_breakdown(sdir)
    setup = json.loads((sdir / "setup.json").read_text())
    sess_json = json.loads((sdir / "session.json").read_text())
    audit_lines = (sdir / "audit.jsonl").read_text().splitlines()
    utt_lines = [l for l in (sdir / "utterances.jsonl").read_text().splitlines() if l.strip()]
    m.check("audit.jsonl has one line per event", len(audit_lines) == len(pg.events), f"{len(audit_lines)} lines / {len(pg.events)} events")
    n_dictates = sum(1 for e in pg.events if e["type"] in ("dictate", "replace", "insert"))
    m.check("utterances.jsonl has one record per recorded utterance", len(utt_lines) == len(pg.utt_audio),
            f"{len(utt_lines)} records / {len(pg.utt_audio)} utterances the page got a uid for")
    wavs = list((sdir / "audio").glob("*.wav"))
    m.check("every accepted recording is a file", len(wavs) == pg.recorded_n, f"{len(wavs)} files / {pg.recorded_n} uploads")
    ev_types = defaultdict(int)
    for e in pg.events:
        ev_types[e["type"]] += 1

    bad, fails, errs_log = print_scenario(f"SCENARIO 2: LONG EXAM  (1 student, 180-minute paper, {dur:.0f} s wall, gap {gap}s between turns)",
                                          m, srv, since, args.p95_limit, informational=())
    print(f"\nturns: {pg.turns}   saves: {pg.save_n}   recordings: {pg.recorded_n}   events: {len(pg.events)} ({dict(ev_types)})")
    print(f"answers at the end (sentences): " + ", ".join(f"Q{i + 1}={len(a)}" for i, a in enumerate(pg.answers)))

    # latency against answer length / utterance number
    print("\nlatency against the number of the turn (ms; clean = /api/clean, save = /api/session, answer_len = sentences in the question being edited):")
    cl = [(t["turn"], t["clean_ms"], t["answer_len"], t["events"]) for t in trace if "clean_ms" in t]
    sv = [(t["turn"], t["save_ms"], t["answer_len"], t["events"]) for t in trace if "save_ms" in t]
    au = [(t["turn"], t["audio_ms"]) for t in trace if "audio_ms" in t]
    it = [(t["turn"], t["intent_ms"]) for t in trace if "intent_ms" in t]
    rows = []
    maxturn = max(t["turn"] for t in trace)
    step = max(10, maxturn // 12)
    for a in range(1, maxturn + 1, step):
        b = a + step - 1
        def med(xs, col):
            v = [x[col] for x in xs if a <= x[0] <= b]
            return f"{statistics.median(v):.0f}" if v else "-"
        ev = [t for t in trace if a <= t["turn"] <= b]
        rows.append([f"{a}-{min(b, maxturn)}", med(it, 1), med(cl, 1), med(sv, 1), med(au, 1),
                     f"{max((t['answer_len'] for t in ev), default=0)}", f"{max((t['events'] for t in ev), default=0)}"])
    print(table(["turns", "intent", "clean", "save", "audio", "max answer_len", "events"], rows))
    verdict = []
    for name, series in (("/api/clean", cl), ("/api/session save", sv), ("/api/audio", [(t, v, 0, 0) for t, v in au]),
                         ("/api/intent", [(t, v, 0, 0) for t, v in it])):
        if len(series) < 8:
            continue
        xs, ys = [s[0] for s in series], [s[1] for s in series]
        q = max(2, len(series) // 4)
        first, last = statistics.median(ys[:q]), statistics.median(ys[-q:])
        slope = regress(xs, ys)
        grows = last > 2 * first and last - first >= 100
        verdict.append(f"  {name}: first-quarter median {first:.0f} ms, last-quarter median {last:.0f} ms, slope {slope:+.2f} ms per turn "
                       f"({slope * 100:+.0f} ms per 100 turns), max {max(ys):.0f} ms -> {'GROWS' if grows else 'flat'}")
        if grows:
            m.problem(f"{name} latency grows with the exam: first quarter {first:.0f} ms -> last quarter {last:.0f} ms")
    print("\n".join(verdict))
    ev_x = [t["events"] for t in trace if "save_ms" in t]
    if ev_x:
        print(f"  save latency vs events in the log: {regress(ev_x, [t['save_ms'] for t in trace if 'save_ms' in t]):+.3f} ms per event "
              f"({min(ev_x)} to {max(ev_x)} events)")
    print(f"\nsheet render: {', '.join(f'{x * 1000:.0f} ms' for x in sheet_t)}  ({len(page) / 1024:.0f} KB of HTML)")
    print("\nfiles of the student's folder:")
    print(table(["file", "count", "size"], [[k, v[0], human(v[1])] for k, v in sorted(bd.items(), key=lambda kv: -kv[1][1])], ["l", "r", "r"]))
    a_, d_, n_ = du(sdir)
    print(f"  total {human(a_)} ({human(d_)} on disk) in {n_} files; recordings sent: {pg.recorded_n}")
    print(f"setup.json: {(sdir / 'setup.json').stat().st_size} bytes, keys {sorted(setup.keys())}")
    print(f"session.json: {(sdir / 'session.json').stat().st_size} bytes, {len(sess_json['events'])} events, integrity {sess_json['integrity']['ok']}")
    print_checks(m)
    return m, bad, fails, errs_log


# ============================================================================ main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--class", dest="cls", action="store_true", help="run the class-load scenario")
    ap.add_argument("--long", action="store_true", help="run the long-exam scenario")
    ap.add_argument("--students", type=int, default=30, help="students in the class scenario (default 30)")
    ap.add_argument("--duration", type=float, default=300, help="seconds the class writes before everyone finishes (default 300)")
    ap.add_argument("--long-gap", type=float, default=1.5, help="seconds between turns in the long exam (default 1.5)")
    ap.add_argument("--long-recordings", type=int, default=100, help="recordings the long exam must reach (default 100)")
    ap.add_argument("--p95-limit", type=float, default=1.5, help="fail when an endpoint's p95 is over this many seconds")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--in-place", action="store_true", help="run the server from the repo folder instead of a temporary copy of the code")
    ap.add_argument("--keep", action="store_true", help="keep the temporary DATA_DIR (its path is printed)")
    a = ap.parse_args()
    if not a.cls and not a.long:
        a.cls = a.long = True
    if a.students < 1:
        ap.error("--students must be at least 1")

    failed = []
    t0 = time.time()
    with Server(keep=a.keep, in_place=a.in_place) as srv:
        print(f"server: {srv.base}   DATA_DIR={srv.data}   python {sys.version.split()[0]}   httpx {httpx.__version__}")
        results = []
        if a.cls:
            results.append(("class", scenario_class(srv, a)))
        if a.long:
            results.append(("long", scenario_long(srv, a)))
        for name, (m, bad, fails, errs) in results:
            if fails:
                failed.append(f"{name}: {len(fails)} request(s) failed")
            for label, p in bad:
                failed.append(f"{name}: p95 of {label} is {p * 1000:.0f} ms (limit {a.p95_limit * 1000:.0f} ms)")
            for cname, ok, detail in m.checks:
                if not ok:
                    failed.append(f"{name}: check failed: {cname} {detail}")
            for p in m.problems:
                failed.append(f"{name}: finding: {p}")
            if errs:
                failed.append(f"{name}: the server log has error lines")
    print(f"\n{'=' * 100}\nSUMMARY  ({time.time() - t0:.0f} s)\n{'=' * 100}")
    if failed:
        for f in failed[:40]:
            print("  FAIL " + f)
        if len(failed) > 40:
            print(f"  ... and {len(failed) - 40} more")
        print("RESULT: FAIL")
        sys.exit(1)
    print("RESULT: PASS")


if __name__ == "__main__":
    main()
