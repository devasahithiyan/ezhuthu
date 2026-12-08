"""Ezhuthu: blind students write exams by voice, in Tamil, without a scribe. FastAPI backend.

Integrity model: the browser never supplies answer words to the audit log. Every utterance is
sent to /api/clean, where the SERVER cleans it, records it (with a server timestamp and the
recording behind it) and returns an id. The browser's audit events only reference those ids,
and on every save the server replays the log from its own records and checks that it
reproduces the answers. Exam time is enforced with the server's clock.
"""
import base64
import contextvars
import hashlib
import html
import json
import os
import re
import secrets
import threading
import time
import uuid
import shutil
import tempfile
import zipfile
from io import BytesIO
from urllib.parse import unquote
from pathlib import Path
from typing import Literal

import logging
from contextlib import asynccontextmanager

from fastapi import Cookie, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.background import BackgroundTask
from pydantic import BaseModel, Field, StrictFloat, StrictInt

def _load_local_env():
    """Read KEY=value lines from ezhuthu/.env when running without Docker (Docker Compose passes
    them itself). Never overrides a variable that is already set; never required."""
    p = Path(__file__).resolve().parent.parent / ".env"
    try:
        lines = p.read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    for line in lines:
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            if k.strip() and v.strip() and k.strip() not in os.environ:
                os.environ[k.strip()] = v.strip().strip('"').strip("'")


_load_local_env()

from . import engines, tts  # noqa: E402  (after the .env is loaded)
from .papers import (PaperError, slugify, build_paper, build_paper_from_form, describe, form_questions, import_pasted,
                     save_new_paper)
from .scribe_core import (REJECT_START, ReplayError, _contains, blank_answer, mark_objective, strip_clitic, words, split_trailing_command, has_content_words, is_question_to_app, is_chatter, option_letter, resolve_choice, clean_utterance, confirm_reply, direct_edit, near_command, parse_command, parse_intent, replay,
                          verify_session)

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "static"
BUILTIN_PAPERS = ROOT / "data" / "papers"
# On Vercel the code folder is read-only: data goes to /tmp there (a demo; Docker keeps it in a volume)
SESSIONS = Path(os.environ.get("DATA_DIR") or ("/tmp/ezhuthu" if os.environ.get("VERCEL") else ROOT / "sessions"))
USER_PAPERS = SESSIONS / "_papers"
USER_PAPERS.mkdir(parents=True, exist_ok=True)
SID = re.compile(r"^[a-z0-9]{16}$")
AUDIO_NAME = re.compile(r"^e[0-9a-z-]{1,40}\.wav$")
MAX_AUDIO_B64 = 12_000_000  # ~9 MB of WAV, about 4.5 minutes at 16 kHz
MIN_WAV_BYTES = 44 + 16000  # header + 0.5 s of 16 kHz 16-bit audio
MAX_BODY = 16_000_000
GRACE_S = 120  # network grace after an exam's deadline
LOCK = threading.Lock()  # one writer at a time (single small server)
SETUPS: dict = {}  # client address -> times of its recent session setups (rate limit)

@asynccontextmanager
async def lifespan(_app):
    # say at startup which optional keys are missing, so it shows in `docker compose up` output
    for line in config()["notes"]:
        log.info("Ezhuthu: %s", line)
    if DEMO_OPEN and not pin_configured():
        log.info("Ezhuthu: DEMO_OPEN=1 and no teacher PIN: the teacher page and answer sheets are open to anyone.")
    elif not pin_configured():
        log.info("Ezhuthu: no teacher PIN yet: open /teacher once to create one. Answer papers stay locked until then.")
    yield


app = FastAPI(title="Ezhuthu", version="0.4.0", lifespan=lifespan)


class BodyLimit:
    """Reject request bodies over MAX_BODY, whether or not Content-Length is sent (chunked).
    The body is buffered up to the limit first, then replayed to the app."""

    def __init__(self, app_):
        self.app = app_

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope.get("method") in ("GET", "HEAD", "OPTIONS"):
            return await self.app(scope, receive, send)
        headers = dict(scope.get("headers") or [])
        too_big = JSONResponse({"detail": "request too large"}, status_code=413)
        if int(headers.get(b"content-length", b"0") or 0) > MAX_BODY:
            return await too_big(scope, receive, send)
        chunks, size = [], 0
        while True:
            msg = await receive()
            if msg["type"] != "http.request":
                return await self.app(scope, receive, send)  # client went away
            chunk = msg.get("body", b"")
            size += len(chunk)
            if size > MAX_BODY:
                return await too_big(scope, receive, send)
            chunks.append(chunk)
            if not msg.get("more_body"):
                break
        body, sent = b"".join(chunks), False

        async def replay():
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()

        await self.app(scope, replay, send)


app.add_middleware(BodyLimit)


@app.middleware("http")
async def no_stale_pages(request, call_next):
    """Pages and scripts are always revalidated (cheap 304s via ETag), so after an update the
    browser never mixes a new app.js with an old cached module, which stopped the exam starting."""
    CLIENT.set(request.client.host if request.client else "?")
    response = await call_next(request)
    path = request.url.path
    if path in ("/", "/teacher", "/join") or path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-cache"
    return response
TEACHER_PIN = os.environ.get("TEACHER_PIN", "").strip()
# A public demo may leave the teacher side open on purpose. A school install never does: until a
# teacher PIN exists, answer papers, recordings and backups are locked.
DEMO_OPEN = os.environ.get("DEMO_OPEN", "").strip().lower() in ("1", "true", "yes")
log = logging.getLogger("uvicorn.error")
CLIENT: contextvars.ContextVar = contextvars.ContextVar("client", default="?")
PIN_FAILS: dict = {}  # client address -> times of recent wrong PINs
PIN_ALL_FAILS: list = []  # every recent wrong PIN, from any address
PIN_MAX_FAILS, PIN_MAX_ALL, PIN_LOCK_S = 5, 20, 300
MIN_PIN = 6
PIN_RE = re.compile(r"[0-9]{6,12}")





def read_json(p: Path) -> dict:
    return json.loads(p.read_text(encoding="utf-8"))


def write_json(p: Path, d: dict):
    write_text_atomic(p, json.dumps(d, ensure_ascii=False, indent=1))


def write_text_atomic(p: Path, text: str):
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(p)


# ---------------------------------------------------------------- config + papers
def lan_url(port) -> str | None:
    """This computer's address on the school network, for the /join page on students' laptops
    (none inside Docker, where the container's own address would be wrong)."""
    import socket
    if Path("/.dockerenv").exists() or not port:
        return None
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as so:
            so.connect(("10.255.255.255", 1))  # no packet is sent; this only picks the outgoing address
            ip = so.getsockname()[0]
    except OSError:
        return None
    return f"http://{ip}:{port}" if re.match(r"(10|192\.168|172\.(1[6-9]|2\d|3[01]))\.", ip) else None


@app.get("/api/config")
def config(request: Request = None):
    """What is available. The Wispr Flow app needs no key; every key below is optional."""
    notes = []
    if not engines.wispr_enabled():
        notes.append("WISPR_API_KEY not set: the optional Wispr Voice API is off. "
                     "Voice input uses the Wispr Flow app (no key needed) or Chrome speech.")
    if not engines.groq_enabled():
        notes.append("GROQ_API_KEY not set: unsure phrases are handled by the built-in rules and a "
                     "'did you mean…?' question.")
    if not engines.claude_enabled():
        notes.append("ANTHROPIC_API_KEY not set: edit commands use the built-in rule parser only.")
    if tts.engine() is None:
        notes.append("No server Tamil voice (macOS 'say' with Vani, or espeak-ng): using the browser's voice, "
                     "which in Chrome on macOS may not speak Tamil.")
    return {"lan_url": lan_url(request.url.port) if request else None, "paper_builder": PAPER_BUILDER, "tts": tts.engine() or "browser", "stt": "wispr-api" if engines.wispr_enabled() else "browser",
            "inputs": ["wispr-app", "voice"], "claude": engines.claude_enabled(), "notes": notes,
            "teacher_pin": pin_configured(), "demo_open": DEMO_OPEN and not pin_configured()}


# ---------------------------------------------------------------- teacher PIN
# Set in the environment (TEACHER_PIN), or created by the first teacher on /teacher and stored
# hashed in DATA_DIR. 5 wrong PINs from one address, or 20 from anywhere (a client could pretend to
# be many addresses), lock it for 5 minutes. A 6-12 digit PIN then takes years to guess.
def pin_file() -> Path:
    return SESSIONS / "_teacher_pin.json"


def pin_configured() -> bool:
    return bool(TEACHER_PIN) or pin_file().exists()


def _pin_hash(pin: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", pin.encode(), salt.encode(), 200_000).hex()


def pin_matches(pin: str) -> bool:
    if TEACHER_PIN:
        return secrets.compare_digest(pin, TEACHER_PIN)
    try:
        d = read_json(pin_file())
    except (OSError, ValueError):
        return False
    return secrets.compare_digest(_pin_hash(pin, d["salt"]), d["hash"])


def teacher_ok(pin: str | None) -> bool:
    if not pin_configured():
        return DEMO_OPEN
    pin = unquote(pin or "").strip()  # the teacher page stores it URL-encoded in a cookie
    return bool(pin) and pin_matches(pin)


def require_teacher(pin: str | None):
    who, now = CLIENT.get(), time.time()
    fails = [t for t in PIN_FAILS.get(who, []) if now - t < PIN_LOCK_S]
    PIN_ALL_FAILS[:] = [t for t in PIN_ALL_FAILS if now - t < PIN_LOCK_S]
    # the lock for everyone never stops the teacher sitting at the computer that runs Ezhuthu, so a
    # classmate on the Wi-Fi cannot lock the teacher out (that computer still has its own 5 tries)
    local = who in ("127.0.0.1", "::1", "localhost")
    if len(fails) >= PIN_MAX_FAILS or (len(PIN_ALL_FAILS) >= PIN_MAX_ALL and not local):
        raise HTTPException(429, "too many wrong PINs; try again in 5 minutes, or restart Ezhuthu on the teacher's computer")
    if teacher_ok(pin):
        return
    if pin and pin_configured():
        for k in [k for k, v in PIN_FAILS.items() if not v or now - v[-1] >= PIN_LOCK_S]:
            del PIN_FAILS[k]  # forget old addresses
        PIN_FAILS[who] = fails + [now]
        PIN_ALL_FAILS.append(now)
    raise HTTPException(401, "teacher PIN required" if pin_configured() or DEMO_OPEN else "create a teacher PIN first")


class PinIn(BaseModel):
    pin: str = Field(..., max_length=64)
    current: str = Field("", max_length=64)


@app.post("/api/teacher/pin")
def set_pin(body: PinIn, x_teacher_pin: str | None = Header(None), ezpin: str | None = Cookie(None)):
    """Create the teacher PIN on first use, or change it (needs the current one)."""
    if TEACHER_PIN:
        raise HTTPException(409, "the PIN is set by the server's TEACHER_PIN setting")
    if pin_file().exists():
        require_teacher(body.current or x_teacher_pin or ezpin)
    new = body.pin.strip()
    if not PIN_RE.fullmatch(new):
        raise HTTPException(400, f"use {MIN_PIN} to 12 digits (0-9)")
    salt = secrets.token_hex(16)
    with LOCK:
        if pin_file().exists() and not body.current and not (x_teacher_pin or ezpin):
            raise HTTPException(409, "a teacher PIN was just created; ask for it")  # two first-time creates at once
        write_json(pin_file(), {"salt": salt, "hash": _pin_hash(new, salt), "set": time.time()})
    return {"ok": True}


def paper_path(paper_id: str) -> Path:
    if not re.fullmatch(r"[a-z0-9_-]{1,60}", paper_id or ""):
        raise HTTPException(404, "paper not found")
    for folder in (BUILTIN_PAPERS, USER_PAPERS):
        p = folder / f"{paper_id}.json"
        if p.exists():
            return p
    raise HTTPException(404, "paper not found")


LANGS = ("ta", "en")  # exam languages so far; every Indian language is the goal


def paper_langs(d: dict) -> list:
    """Languages a paper can be taken in: those that every question has text for."""
    return [l for l in LANGS if d["questions"] and all(q.get(f"text_{l}") for q in d["questions"])]


def q_text(q: dict, lang: str) -> str:
    return q.get(f"text_{lang}") or q.get("text_ta") or q.get("text_en", "")


def blank_fill_text(answer: str, question: str) -> str:
    """What to write INTO the blank on the paper: the answer without the words the paper already
    prints after the blank ("100 degrees Celsius" in "boils at ____ degrees Celsius" shows "100")."""
    word = answer.strip().rstrip(".?!।")
    parts = re.split(r"_{3,}", question, maxsplit=1)
    if len(parts) < 2:
        return word
    after = words(parts[1])
    toks = word.split()
    for k in range(min(len(after), len(toks) - 1), 0, -1):
        if [w for t in toks[-k:] for w in words(t)] == after[:k]:
            return " ".join(toks[:-k]).rstrip(",")
    return word


def choices_for(paper_: dict, answers: list, lang: str) -> dict:
    """The option each 'choose' answer picks, worked out from the student's recorded words."""
    out = {}
    for i, q in enumerate(paper_["questions"]):
        if q.get("type") == "choose" and i < len(answers) and answers[i]:
            k = resolve_choice(" ".join(answers[i]), [o.get(lang) or o.get("ta", "") for o in q.get("options", [])])
            if k is not None:
                out[str(i)] = k
    return out


def load_paper(paper_id: str) -> dict:
    d = read_json(paper_path(paper_id))
    d.pop("source", None)  # the teacher's dictated text: only on the teacher's edit route
    d["id"] = paper_id
    return d


ANSWER_KEYS = ("accept", "correct", "model_answer", "key_terms")  # key words are the teacher's marking guide


def public_paper(d: dict) -> dict:
    """The paper as the student's browser gets it: no correct options, accepted blank answers or
    model answers (a sighted classmate could read them). Marking uses the server's own copy."""
    out = {k: v for k, v in d.items() if k != "source"}
    out["questions"] = []
    for q in d["questions"]:
        q = {k: v for k, v in q.items() if k not in ANSWER_KEYS}
        out["questions"].append(q)
    return out


def exam_paper(sid: str) -> dict:
    """The paper exactly as it was when this exam started (a teacher may edit or delete theirs
    later); older sessions without a copy use the paper by id."""
    p = session_dir(sid) / "paper.json"
    if p.exists():
        return read_json(p)
    return load_paper(load_setup(sid)["paper_id"])


# Teachers build their own papers by dictation (on by default in the product; PAPER_BUILDER=0 hides it).
PAPER_BUILDER = os.environ.get("PAPER_BUILDER", "1").strip() != "0"


@app.get("/api/papers")
def papers():
    out = []
    for folder in (BUILTIN_PAPERS, USER_PAPERS) if PAPER_BUILDER else (BUILTIN_PAPERS,):
        for p in sorted(folder.glob("*.json")):
            d = read_json(p)
            out.append({"id": p.stem, "title": d["title"], "title_en": d.get("title_en", ""),
                        "langs": paper_langs(d),
                        "questions": len(d["questions"]), "minutes": d.get("minutes"),
                        "by_teacher": folder == USER_PAPERS})
    return out


@app.get("/api/papers/{paper_id}")
def paper(paper_id: str):
    return public_paper(load_paper(paper_id))


class PaperIn(BaseModel):
    title: str = Field(..., max_length=200)
    lang: Literal["ta", "en"] = "ta"
    minutes: StrictInt | None = None
    text: str = Field("", max_length=30_000)  # dictated text, or…
    questions: list[dict] | None = Field(None, max_length=60)  # …the typed form (see papers.form_question)
    replace: str | None = Field(None, max_length=60)  # id of a paper built here, to save over it


def _builder(pin):
    if not PAPER_BUILDER:
        raise HTTPException(403, "building papers is switched off on this server (PAPER_BUILDER=0)")
    require_teacher(pin)


def _teacher_paper(paper_id: str) -> Path:
    """Only papers built on this server can be edited or deleted, never the bundled ones."""
    if not re.fullmatch(r"[a-z0-9_-]{1,60}", paper_id or "") or not (USER_PAPERS / f"{paper_id}.json").exists():
        raise HTTPException(404, "no paper built here with that id")
    return USER_PAPERS / f"{paper_id}.json"


def _build(body: PaperIn) -> dict:
    try:
        if body.questions is not None:
            return build_paper_from_form(body.title, body.minutes, body.questions, body.lang)
        return build_paper(body.title, body.minutes, body.text, body.lang)
    except PaperError as e:
        raise HTTPException(400, str(e))


class ParseIn(BaseModel):
    text: str = Field(..., max_length=60_000)
    lang: Literal["ta", "en"] = "ta"
    kind: Literal["dictation", "paste"] = "dictation"


@app.post("/api/papers/parse")
def parse_into_form(body: ParseIn, x_teacher_pin: str | None = Header(None), ezpin: str | None = Cookie(None)):
    """Dictated or pasted text, as questions for the form (nothing is saved)."""
    _builder(x_teacher_pin or ezpin)
    try:
        if body.kind == "paste":
            return import_pasted(body.text, body.lang)
        return {"questions": form_questions(build_paper("x", None, body.text, body.lang)), "notes": []}
    except PaperError as e:
        raise HTTPException(400, str(e))


@app.post("/api/papers/preview")
def preview_paper(body: PaperIn, x_teacher_pin: str | None = Header(None), ezpin: str | None = Cookie(None)):
    """What the dictated text becomes, question by question, without saving it."""
    _builder(x_teacher_pin or ezpin)
    p = _build(body)
    return {"lines": describe(p), "questions": len(p["questions"]), "marks": sum(q["marks"] for q in p["questions"])}


@app.post("/api/papers")
def create_paper(body: PaperIn, x_teacher_pin: str | None = Header(None), ezpin: str | None = Cookie(None)):
    """Teacher builds a paper from dictated text (one question per line; see app/papers.py)."""
    _builder(x_teacher_pin or ezpin)
    if body.replace:
        _teacher_paper(body.replace)
    p = _build(body)
    with LOCK:
        pid = save_new_paper(USER_PAPERS, p, replace=body.replace)
    return {"id": pid, "questions": len(p["questions"]), "lines": describe(p)}


@app.get("/api/papers/{paper_id}/source")
def paper_source(paper_id: str, x_teacher_pin: str | None = Header(None), ezpin: str | None = Cookie(None)):
    """The dictated text of a paper built here, so the teacher can correct it."""
    _builder(x_teacher_pin or ezpin)
    d = read_json(_teacher_paper(paper_id))
    return {"id": paper_id, "title": d["title"], "lang": d.get("lang", "ta"), "minutes": d.get("minutes"),
            "text": d.get("source", ""), "questions": form_questions(d)}


@app.delete("/api/papers/{paper_id}")
def delete_paper(paper_id: str, x_teacher_pin: str | None = Header(None), ezpin: str | None = Cookie(None)):
    """Remove a paper built here. Exams already taken on it keep their own copy of the questions."""
    _builder(x_teacher_pin or ezpin)
    path = _teacher_paper(paper_id)
    with LOCK:
        path.unlink()
    return {"ok": True}


# ---------------------------------------------------------------- sessions: setup + access
def session_dir(sid: str) -> Path:
    if not SID.fullmatch(sid or ""):
        raise HTTPException(400, "bad session id")
    return SESSIONS / sid


def load_setup(sid: str) -> dict:
    p = session_dir(sid) / "setup.json"
    if not p.exists():
        raise HTTPException(404, "session not found")
    return read_json(p)


def hash_token(t: str) -> str:
    return hashlib.sha256(t.encode()).hexdigest()


def authorised(sid: str, x_session_token: str | None) -> dict:
    """Writes need the session token handed out at setup (kept in the student's tab)."""
    cfg = load_setup(sid)
    if not x_session_token or not secrets.compare_digest(hash_token(x_session_token), cfg["token_hash"]):
        raise HTTPException(403, "missing or wrong session token")
    return cfg


def deadline(cfg: dict):
    if cfg.get("minutes") and cfg.get("started_server"):
        return cfg["started_server"] + cfg["minutes"] * 60
    return None


def finalize_if_over(cfg: dict):
    """An exam whose time (plus grace) is over is submitted as it stands, even if the student's
    tab was closed and never saved again."""
    dl = deadline(cfg)
    p = session_dir(cfg["id"]) / "session.json"
    if dl and time.time() > dl + GRACE_S and p.exists():
        s = read_json(p)
        if not s.get("finished"):
            s.update(finished=dl, auto_submitted=True)
            write_json(p, s)
            write_text_atomic(p.parent / "answer_sheet.txt",
                              render_text(exam_paper(cfg["id"]), s, load_utterances(cfg["id"])))


def start_clock(cfg: dict):
    """The exam clock starts on the server at the first thing the student's tab writes, so a
    session can never avoid its time limit by not announcing a start."""
    if cfg.get("mode") == "exam" and not cfg.get("started_server"):
        cfg["started_server"] = time.time()
        write_json(session_dir(cfg["id"]) / "setup.json", cfg)


def ensure_writable(cfg: dict, start: bool = True):
    if start:
        start_clock(cfg)
    finalize_if_over(cfg)
    d = session_dir(cfg["id"])
    if (d / "session.json").exists() and read_json(d / "session.json").get("finished"):
        raise HTTPException(409, "exam already submitted")
    dl = deadline(cfg)
    if dl and time.time() > dl + GRACE_S:
        raise HTTPException(409, "time is over")


class SetupIn(BaseModel):
    paper_id: str
    mode: Literal["exam", "practice"] = "practice"
    input: Literal["wispr-app", "voice"] = "wispr-app"
    readback: Literal["full", "brief"] = "full"
    lang: Literal["ta", "en"] = "ta"
    extra_minutes: int = Field(0, ge=0, le=240)
    student: str = Field("", max_length=80)


def _create_session(body: "SetupIn") -> tuple:
    paper_ = load_paper(body.paper_id)
    if body.lang not in paper_langs(paper_):
        raise HTTPException(400, f"this paper has no {'English' if body.lang == 'en' else 'Tamil'} text")
    sid = uuid.uuid4().hex[:16]
    token = secrets.token_urlsafe(18)
    d = session_dir(sid)
    (d / "audio").mkdir(parents=True)
    minutes = None
    if body.mode == "exam" and paper_.get("minutes"):
        minutes = paper_["minutes"] + body.extra_minutes
    cfg = {"id": sid, "paper_id": body.paper_id, "mode": body.mode, "input": body.input, "readback": body.readback,
           "lang": body.lang, "minutes": minutes, "extra_minutes": body.extra_minutes, "student": body.student.strip(),
           "created": time.time(), "token_hash": hash_token(token)}
    write_json(d / "paper.json", paper_)
    write_json(d / "setup.json", cfg)
    return cfg, token


@app.post("/api/setup")
def setup(body: SetupIn, request: Request, x_teacher_pin: str | None = Header(None),
          ezpin: str | None = Cookie(None)):
    """Invigilator (or parent) prepares a session. The student then only speaks.
    Practice sessions are open to anyone; exam sessions need the teacher PIN if one is set."""
    if body.mode == "exam":
        require_teacher(x_teacher_pin or ezpin)
    # per-address limit, so reloads elsewhere cannot block a teacher; a teacher with the PIN is exempt
    if not (pin_configured() and teacher_ok(x_teacher_pin or ezpin)):
        now, who = time.time(), request.client.host if request.client else "?"
        recent = [t for t in SETUPS.get(who, []) if now - t < 60]
        if len(recent) >= 120:  # generous: a whole lab behind one NAT address must still get in
            raise HTTPException(429, "too many new sessions; try again in a minute")
        SETUPS[who] = recent + [now]
    cfg, token = _create_session(body)
    return {**public(cfg), "token": token}


# ---------------------------------------------------------------- a whole class at once
# The teacher starts one exam for every student in a class list; each student's laptop joins with
# a short one-time code typed by the invigilator at /join (no long links to copy, works offline).
CLASSES = SESSIONS / "_classes"
JOINS = SESSIONS / "_join"  # code -> session; never in the backup
CODE_ABC = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no 0/O, 1/I/L: easy to read out and type
JOIN_TRIES: dict = {}  # client address -> times of recent join attempts
JOIN_TTL = 24 * 3600


class ClassIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    students: list[str] = Field(..., min_length=1, max_length=80)
    replace: bool = False


def _students(names: list) -> list:
    out = []
    for n in names:
        n = re.sub(r"\s+", " ", str(n)).strip()[:74]
        if not n:
            continue
        base, k = n, 2
        while n.casefold() in {x.casefold() for x in out}:  # two students called Kumar: "Kumar (2)"
            n, k = f"{base} ({k})", k + 1
        out.append(n)
    if not out:
        raise HTTPException(400, "add at least one student, one per line")
    return out


@app.get("/api/classes")
def list_classes(x_teacher_pin: str | None = Header(None), ezpin: str | None = Cookie(None)):
    require_teacher(x_teacher_pin or ezpin)
    if not CLASSES.exists():
        return []
    return [{"id": f.stem, **read_json(f)} for f in sorted(CLASSES.glob("*.json"))]


@app.post("/api/classes")
def save_class(body: ClassIn, x_teacher_pin: str | None = Header(None), ezpin: str | None = Cookie(None)):
    require_teacher(x_teacher_pin or ezpin)
    cid = slugify(body.name)
    CLASSES.mkdir(exist_ok=True)
    old = CLASSES / f"{cid}.json"
    if old.exists() and read_json(old).get("name", "").casefold() != body.name.strip().casefold() and not body.replace:
        raise HTTPException(409, f"the list “{read_json(old).get('name')}” has almost the same name; choose another name")
    with LOCK:
        write_json(CLASSES / f"{cid}.json", {"name": body.name.strip(), "students": _students(body.students)})
    return {"id": cid}


@app.delete("/api/classes/{cid}")
def delete_class(cid: str, x_teacher_pin: str | None = Header(None), ezpin: str | None = Cookie(None)):
    require_teacher(x_teacher_pin or ezpin)
    p = CLASSES / f"{cid}.json"
    if not re.fullmatch(r"[a-z0-9_-]{1,60}", cid) or not p.exists():
        raise HTTPException(404, "no such class list")
    with LOCK:
        p.unlink()
    return {"ok": True}


class ClassStartIn(BaseModel):
    paper_id: str
    mode: Literal["exam", "practice"] = "exam"
    input: Literal["wispr-app", "voice"] = "wispr-app"
    readback: Literal["full", "brief"] = "full"
    lang: Literal["ta", "en"] = "ta"
    extra_minutes: int = Field(0, ge=0, le=240)
    students: list[str] = Field(..., min_length=1, max_length=80)


def _new_code() -> str:
    while True:
        c = "".join(secrets.choice(CODE_ABC) for _ in range(8))
        if not (JOINS / f"{c}.json").exists():
            return c


@app.post("/api/class-start")
def class_start(body: ClassStartIn, x_teacher_pin: str | None = Header(None), ezpin: str | None = Cookie(None)):
    """One session per student, each with a one-time join code for the student's laptop."""
    require_teacher(x_teacher_pin or ezpin)
    names = _students(body.students)
    JOINS.mkdir(exist_ok=True)
    out = []
    with LOCK:
        for f in JOINS.glob("*.json"):  # forget codes nobody used within a day
            try:
                if time.time() - read_json(f)["created"] > JOIN_TTL:
                    f.unlink()
            except (OSError, ValueError, KeyError):
                pass
    for name in names:
        cfg, _token = _create_session(SetupIn(paper_id=body.paper_id, mode=body.mode, input=body.input,
                                              readback=body.readback, lang=body.lang,
                                              extra_minutes=body.extra_minutes, student=name))
        with LOCK:
            code = _new_code()
            write_json(JOINS / f"{code}.json", {"sid": cfg["id"], "created": time.time()})
        out.append({"student": name, "id": cfg["id"], "code": f"{code[:4]}-{code[4:]}"})
    return {"sessions": out}


class JoinIn(BaseModel):
    code: str = Field(..., max_length=40)


@app.post("/api/join")
def join(body: JoinIn, request: Request):
    """The invigilator types the student's code on the student's laptop. Each code works once: it
    gives this laptop a fresh session key."""
    now, who = time.time(), request.client.host if request.client else "?"
    for k in [k for k, v in JOIN_TRIES.items() if not v or now - v[-1] > 60]:
        JOIN_TRIES.pop(k, None)
    recent = [t for t in JOIN_TRIES.get(who, []) if now - t < 60]
    if len(recent) >= 60:  # only wrong codes count: a whole class joining through one address is fine
        raise HTTPException(429, "too many wrong codes; wait a minute")

    def wrong(msg):
        JOIN_TRIES[who] = recent + [now]
        raise HTTPException(404, msg)
    code = re.sub(r"[\s\-–]", "", body.code).upper()
    if not re.fullmatch(f"[{CODE_ABC}]{{8}}", code):
        wrong("that is not an exam code (8 letters and numbers, e.g. K7PQ-2MXD)")
    p = JOINS / f"{code}.json"
    with LOCK:
        if not p.exists():
            wrong("no exam with that code, or it was used already: ask the teacher for a new one")
        d = read_json(p)
        p.unlink()  # once only
        if now - d.get("created", 0) > JOIN_TTL:
            wrong("that code is more than a day old: ask the teacher for a new one")
        cfg = load_setup(d["sid"])
        token = secrets.token_urlsafe(18)
        cfg["token_hash"] = hash_token(token)
        write_json(session_dir(d["sid"]) / "setup.json", cfg)
    return {"id": d["sid"], "token": token, "student": cfg.get("student", "")}


@app.post("/api/session/{sid}/new-code")
def new_code(sid: str, x_teacher_pin: str | None = Header(None), ezpin: str | None = Cookie(None)):
    """A laptop broke or the tab was lost: a new one-time code for the same answer paper."""
    require_teacher(x_teacher_pin or ezpin)
    load_setup(sid)
    if (session_dir(sid) / "session.json").exists() and read_json(session_dir(sid) / "session.json").get("finished"):
        raise HTTPException(409, "this exam was already submitted")
    JOINS.mkdir(exist_ok=True)
    with LOCK:
        for f in JOINS.glob("*.json"):
            try:
                if read_json(f).get("sid") == sid:
                    f.unlink()
            except (OSError, ValueError):
                pass
        code = _new_code()
        write_json(JOINS / f"{code}.json", {"sid": sid, "created": time.time()})
    return {"code": f"{code[:4]}-{code[4:]}"}


@app.get("/join", response_class=HTMLResponse)
def join_page():
    return _versioned("join.html")


def public(cfg: dict) -> dict:
    return {k: v for k, v in cfg.items() if k != "token_hash"}


@app.get("/api/session/{sid}")
def get_session(sid: str, x_session_token: str | None = Header(None)):
    """Setup plus saved progress, so a reloaded tab resumes where it was (needs the session key)."""
    cfg = authorised(sid, x_session_token)
    out = public(cfg)
    out["paper"] = public_paper(exam_paper(sid))
    dl = deadline(cfg)
    out["seconds_left"] = max(0, round(dl - time.time())) if dl else None
    p = session_dir(sid) / "session.json"
    if p.exists():
        s = read_json(p)
        out.update({k: s[k] for k in ("answers", "events", "finished", "q") if k in s})
        if "answers" in s:
            out["choices"] = choices_for(exam_paper(sid), s["answers"], cfg.get("lang", "ta"))
    return out


@app.get("/api/sessions")
def sessions(response: Response, q: str = Query("", max_length=80), limit: int = Query(200, ge=1, le=1000),
             x_teacher_pin: str | None = Header(None), ezpin: str | None = Cookie(None)):
    """Answer papers, newest first. q finds a student by name or roll number among ALL papers
    (not only the newest page); X-Total-Count says how many match."""
    require_teacher(x_teacher_pin or ezpin)
    rows = []
    needle = q.strip().lower()
    total = 0
    for d in sorted(SESSIONS.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
        if not (d / "setup.json").exists():
            continue
        cfg = read_json(d / "setup.json")
        if needle and needle not in (cfg.get("student") or "").lower():
            continue
        if cfg["mode"] == "practice" and not (d / "session.json").exists():
            continue
        total += 1
        if len(rows) >= limit:
            continue  # counted, not built
        with LOCK:
            finalize_if_over(cfg)
        if cfg["mode"] == "practice" and not (d / "session.json").exists():
            continue  # a practice tab that was opened but never used
        row = {k: cfg.get(k) for k in ("id", "paper_id", "mode", "input", "minutes", "student", "created")}
        if (d / "session.json").exists():
            s = read_json(d / "session.json")
            row.update({"finished": s.get("finished"), "integrity": s["integrity"]["ok"],
                        "answered": sum(1 for a in s["answers"] if a), "total": len(s["answers"]),
                        "lang": cfg.get("lang", "ta")})
            try:
                mk = mark_objective(exam_paper(cfg["id"]), s["answers"], cfg.get("lang", "ta"))
                if mk["possible"]:
                    row["objective"] = f'{mk["got"]}/{mk["possible"]}' + (f' +{mk["unsure"]}?' if mk["unsure"] else '')
                if s.get("finished"):
                    fm = final_marks(cfg["id"], exam_paper(cfg["id"]), s["answers"], cfg.get("lang", "ta"))
                    row["marks"] = f'{num(fm["total"])}/{fm["out_of"]}'
                    row["to_mark"] = fm["to_mark"]
            except HTTPException:
                pass
        rows.append(row)
    response.headers["X-Total-Count"] = str(total)
    return rows


def _csv_cell(v) -> str:
    v = "" if v is None else str(v)
    if v[:1] in ("=", "+", "-", "@", "\t", "\r"):
        v = "'" + v  # a spreadsheet must never run a student's name as a formula
    return v


@app.get("/api/marks.csv")
def marks_csv(paper_id: str = Query("", max_length=60), x_teacher_pin: str | None = Header(None),
              ezpin: str | None = Cookie(None)):
    """The class mark list for a spreadsheet: one row per submitted paper. For one paper, one
    column per question too. Opens in Excel / LibreOffice / Google Sheets (UTF-8, Tamil names kept)."""
    import csv
    import io
    require_teacher(x_teacher_pin or ezpin)
    rows, nq, missing = [], 0, []
    for d in sorted(SESSIONS.iterdir(), key=lambda p: p.stat().st_mtime):
        if not (d / "setup.json").exists():
            continue
        cfg = read_json(d / "setup.json")
        if paper_id and cfg.get("paper_id") != paper_id:
            continue
        with LOCK:
            finalize_if_over(cfg)
        s = read_json(d / "session.json") if (d / "session.json").exists() else None
        if not s or not s.get("finished"):
            if cfg.get("mode") == "exam":  # a student of the class with no submitted paper is still listed
                said = utterances_path(cfg["id"]).exists()
                missing.append((cfg, "not submitted yet" if s else
                                "spoke, but nothing was saved (see the server's record)" if said else "not started"))
            continue
        try:
            paper_ = exam_paper(cfg["id"])
        except HTTPException:
            continue
        fm = final_marks(cfg["id"], paper_, s["answers"], cfg.get("lang", "ta"))
        nq = max(nq, len(paper_["questions"]))
        rows.append((cfg, s, paper_, fm))
    out = io.StringIO()
    w = csv.writer(out)
    head = ["Student", "Started", "Paper", "Mode", "Audit check"]
    if paper_id:
        head += [f"Q{i + 1}" for i in range(nq)]
    w.writerow(head + ["Total", "Out of", "Answers still to mark"])
    for cfg, s, paper_, fm in rows:
        title = (paper_.get("title_en") if cfg.get("lang") == "en" else None) or paper_.get("title", cfg.get("paper_id"))
        line = [cfg.get("student") or "", fmt_time(s.get("started_server")), title,
                cfg.get("mode"), "passed" if s["integrity"]["ok"] else "FAILED"]
        if paper_id:
            line += [num(fm["per"][i][0]) if i in fm["per"] else "" for i in range(nq)]
        w.writerow([_csv_cell(x) for x in line + [num(fm["total"]), fm["out_of"], fm["to_mark"]]])
    for cfg, status in missing:
        try:
            p_ = exam_paper(cfg["id"])
            title = (p_.get("title_en") if cfg.get("lang") == "en" else None) or p_.get("title", cfg.get("paper_id"))
        except HTTPException:
            title = cfg.get("paper_id")
        w.writerow([_csv_cell(x) for x in [cfg.get("student") or "", "", title, cfg.get("mode"), status]
                    + ([""] * nq if paper_id else []) + ["", "", ""]])
    name = f"marks_{paper_id or 'all'}.csv"
    return Response("\ufeff" + out.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@app.get("/api/export.zip")
def export_all(days: int = Query(0, ge=0, le=3650), x_teacher_pin: str | None = Header(None),
               ezpin: str | None = Cookie(None)):
    """A school's backup: every exam session (setup, answers, audit log, the server's record of
    every word, the text answer sheet and the student's recordings) in one ZIP; days=N keeps only
    the last N days. Written to a temporary file and streamed, so hundreds of recordings never sit
    in memory. Session keys are never included."""
    require_teacher(x_teacher_pin or ezpin)
    tmp_dir = SESSIONS / "_tmp"
    tmp_dir.mkdir(exist_ok=True)
    for old in tmp_dir.glob("*.zip"):  # left by a backup that failed or was cut off
        if time.time() - old.stat().st_mtime > 3600:
            old.unlink(missing_ok=True)
    fd, path = tempfile.mkstemp(suffix=".zip", dir=tmp_dir)
    os.close(fd)
    try:
        _write_backup(path, days)
    except Exception:
        os.unlink(path)
        raise
    name = f"ezhuthu_answer_papers_{time.strftime('%Y-%m-%d')}.zip"
    return FileResponse(path, media_type="application/zip", filename=name, headers={"Cache-Control": "no-store"},
                        background=BackgroundTask(os.unlink, path))


def _write_backup(path: str, days: int):
    since = time.time() - days * 86400 if days else 0
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        if USER_PAPERS.exists():  # the papers teachers made here (each exam also has its own copy)
            for f in sorted(USER_PAPERS.glob("*.json")):
                z.write(f, f"_question_papers_made_here/{f.name}")
        for d in sorted(SESSIONS.iterdir()):
            if not (d / "setup.json").exists():
                continue
            cfg = read_json(d / "setup.json")
            if cfg.get("created", 0) < since or (cfg.get("mode") == "practice" and not (d / "session.json").exists()):
                continue
            who = re.sub(r"[^\w-]+", "_", cfg.get("student") or "")[:40].strip("_")
            base = time.strftime("%Y-%m-%d_%H%M", time.localtime(cfg.get("created", 0))) + "_" + (who or "student") + "_" + d.name
            z.writestr(f"{base}/setup.json", json.dumps(public(cfg), ensure_ascii=False, indent=1))
            for f in sorted(d.rglob("*")):
                if f.is_file() and f.name != "setup.json":
                    # recordings are already compact; storing them is much faster than deflating
                    z.write(f, f"{base}/{f.relative_to(d).as_posix()}",
                            compress_type=zipfile.ZIP_STORED if f.suffix == ".wav" else zipfile.ZIP_DEFLATED)


@app.delete("/api/session/{sid}")
def delete_session(sid: str, x_teacher_pin: str | None = Header(None), ezpin: str | None = Cookie(None)):
    """Permanently delete one paper: answers, the audit record and the student's recordings.
    Schools keep children's voice recordings only as long as they need them."""
    require_teacher(x_teacher_pin or ezpin)
    if not SID.match(sid or ""):
        raise HTTPException(404, "no such session")
    d = session_dir(sid)
    if not (d / "setup.json").exists():
        raise HTTPException(404, "no such session")
    with LOCK:
        shutil.rmtree(d)
        for f in (JOINS.glob("*.json") if JOINS.exists() else []):  # its unused exam codes go too
            try:
                if read_json(f).get("sid") == sid:
                    f.unlink()
            except (OSError, ValueError):
                pass
    log.info("Ezhuthu: session %s deleted by a teacher", sid)
    return {"ok": True}


# ---------------------------------------------------------------- utterances (server's own record)
def utterances_path(sid: str) -> Path:
    return session_dir(sid) / "utterances.jsonl"


def load_utterances(sid: str) -> dict:
    p = utterances_path(sid)
    if not p.exists():
        return {}
    out = {}
    for line in p.read_text(encoding="utf-8").splitlines():
        if line.strip():
            try:
                u = json.loads(line)
                out[u["uid"]] = u
            except (ValueError, KeyError, TypeError):
                log.warning("skipped a damaged line in %s", p)  # a crash mid-write must not lock the student out
    return out


class TextIn(BaseModel):
    text: str = Field(..., max_length=5000)
    n_sentences: int = 0
    state: str = "answer"
    question: str = Field("", max_length=4000)  # the exam question, as context for the model (cut to 400 below)
    pending: str = Field("", max_length=300)  # the yes/no question being answered, if any
    action: str = Field("", max_length=20)  # what a pending yes/no question is about
    lang: Literal["ta", "en"] = "ta"  # exam language
    qtype: Literal["blank", "choose", "short", "long"] = "short"  # the current question's type
    options: list[str] = Field(default_factory=list, max_length=6)  # its options, for "choose"
    terms: list[str] = Field(default_factory=list, max_length=40)  # a blank's expected words and key terms
    session_id: str | None = Field(None, max_length=40)  # with qi: the server looks the blank's words up itself
    qi: int | None = Field(None, ge=0, le=100)


class CleanIn(BaseModel):
    text: str = Field(..., max_length=5000)
    session_id: str | None = None
    audio: str | None = Field(None, max_length=60)
    kind: Literal["text", "blank"] = "text"  # a blank keeps only the corrected word(s)


@app.post("/api/clean")
def clean(body: CleanIn, x_session_token: str | None = Header(None)):
    """Cleanup + trace guard. With a session, the SERVER records the utterance (words, time,
    recording) and returns its id; audit events can only reference such ids."""
    c = clean_utterance(blank_answer(body.text) if body.kind == "blank" else body.text)
    if body.session_id is None:
        return c
    with LOCK:
        cfg = authorised(body.session_id, x_session_token)
        ensure_writable(cfg)
        if not c["sentences"]:
            return {**c, "uid": None}
        audio = None
        if body.audio:
            # the recording must really exist and must not already back another utterance
            used = {u.get("audio") for u in load_utterances(body.session_id).values()}
            if (AUDIO_NAME.fullmatch(body.audio) and body.audio not in used
                    and (session_dir(body.session_id) / "audio" / body.audio).exists()):
                audio = body.audio
        rec = {"uid": uuid.uuid4().hex[:12], "t": time.time(), "raw": body.text,
               "sentences": c["sentences"], "audio": audio}
        up = utterances_path(body.session_id)
        with open(up, "a+b") as f:  # after a damaged last line, start on a fresh line
            f.seek(0, 2)
            gap = b""
            if f.tell():
                f.seek(-1, 2)
                gap = b"" if f.read(1) == b"\n" else b"\n"
            f.write(gap + (json.dumps(rec, ensure_ascii=False) + "\n").encode("utf-8"))
    return {**c, "uid": rec["uid"]}


class TtsIn(BaseModel):
    text: str = Field(..., max_length=tts.MAX_CHARS)
    rate: float = 1.0
    lang: Literal["ta", "en"] = "ta"


@app.post("/api/tts")
def speak(body: TtsIn):
    """Speech made on the server (see app/tts.py). 204 means: use the browser's voice.
    Fixed lines of the bundled paper come from natural-voice audio made ahead of time."""
    if not body.text.strip():
        return Response(status_code=204)
    ready = tts.prebaked(body.text, body.rate, body.lang)
    if ready:
        return Response(ready, media_type="audio/mp4", headers={"Cache-Control": "private, max-age=86400"})
    if tts.engine() is None:
        return Response(status_code=204)
    try:
        audio = tts.synth(body.text, body.rate, SESSIONS / "_tts", body.lang)
    except Exception as e:  # any engine failure: the browser falls back to its own voice
        log.warning("Ezhuthu: server TTS failed: %s", e)
        return Response(status_code=204)
    return Response(audio, media_type="audio/wav", headers={"Cache-Control": "private, max-age=86400"})


class LogIn(BaseModel):
    session_id: str = Field("none", max_length=40)
    page: str = Field("", max_length=60)
    events: list[dict] = Field(..., max_length=200)


@app.post("/api/log")
def client_log(body: LogIn, request: Request):
    """Diagnostic events from the browser (no answer text), appended to
    DATA_DIR/_logs/<date>.jsonl so a real session can be analysed afterwards."""
    sid = body.session_id if SID.fullmatch(body.session_id or "") else "none"
    d = SESSIONS / "_logs"
    d.mkdir(exist_ok=True)
    now = time.time()
    who = request.client.host if request.client else "?"
    lines = []
    for e in body.events:
        line = json.dumps({"ts": round(now, 3), "sid": sid, "ip": who, "page": body.page[:60], **e},
                          ensure_ascii=False)
        if len(line) <= 4000:
            lines.append(line)
    with LOCK, open(d / f"{time.strftime('%Y-%m-%d')}.jsonl", "a", encoding="utf-8") as f:
        f.write("\n".join(lines) + ("\n" if lines else ""))
    return {"ok": True, "logged": len(lines)}


# Commands the model may run straight away when confident: they only read, move or pace.
# Commands that change or submit answers (edit, undo, finish) are always confirmed first.
AUTO_INTENTS = {"time", "status", "help", "repeat", "readback", "wait", "slower", "faster", "next", "prev", "goto",
                "brief", "full", "flag", "unflag", "review", "stop"}
GROQ_MAX_WORDS = 8  # short phrases are always checked; longer ones only if they address the app
GROQ_MAX_ADDRESSED = 20
APP_CUES = {"you", "your", "answer", "question", "please", "summarize", "summarise", "repeat", "read", "can", "could"}


def addresses_app(text: str) -> bool:
    """'Can you summarize my entire answer so far?' is a request to the app, not answer text."""
    ws = [w.strip(".,?!") for w in text.lower().split()]
    return bool(set(ws) & APP_CUES) or any(w.startswith(("பதில", "கேள்வி")) for w in ws)


@app.post("/api/intent")
def intent(body: TextIn):
    """Rules first (instant, tested). Only when they are unsure does a Groq-hosted model help:
    it can turn a "did you mean…?" into plain answer text, run a harmless command, or name the
    right command for the "did you mean" question. It never writes or changes answer text, and
    it can never submit the exam."""
    # the expected answer is never consulted here: no reply may depend on whether a guess is right
    it = parse_intent(body.text, body.state)
    if (it and it["intent"] == "flag" and it["n"] is None and body.state == "answer" and body.qtype == "blank"
            and not re.search(r"\b(this|it|question)\b|இந்த|இதை|இதைக்|கேள்வி", body.text.lower())):
        it = None  # "flag" / "the flag" on a blank is the answer; "flag this" / "flag question 2" still flag
    if body.state == "answer":
        # checked first: "Four. Next question." must write "Four." (not go to question 4)
        split = split_trailing_command(body.text, body.options if body.qtype == "choose" else ())
        if split:  # "Ohm. Next question.": write "Ohm." first, then go on ("" = nothing to write)
            return {"intent": split[1], "edit": None, "reply": None, "near_command": None, "source": "rules",
                    "choice": None, "lead": split[0]}
    if it is None and body.state == "answer" and body.qtype == "blank":
        toks = body.text.split()
        for k in range(len(toks) - 1, 0, -1):  # "ஓம் அடுத்தது", "hundred finish exam": answer, then the command
            head, tail = " ".join(toks[:k]), " ".join(toks[k:])
            ti = parse_intent(tail, "answer")
            if words(tail)[:1] and words(tail)[0] in REJECT_START:
                continue  # "volt no ohm next": the correction belongs to the answer
            if ti and ti["intent"] != "goto" and ti.get("n") is not None:
                continue  # a number belongs to the answer, not to "next"
            # any short head (not only the expected word): the reply must never reveal whether a
            # guess is right
            if ti and ti["intent"] not in ("yes", "no", "clear", "undo") and 0 < len(head.split()) <= 4:
                return {"intent": ti, "edit": None, "reply": None, "near_command": None, "source": "rules",
                        "choice": None, "lead": head.rstrip(",")}
    if it is None and body.state == "answer" and body.qtype == "choose" and body.options:
        parts = re.split(r"(?<=[.,!?;।])\s+", body.text.strip())
        cuts = range(len(parts) - 1, 0, -1)
        if len(parts) < 2:  # no punctuation (Tamil Wispr often has none): "நிலைமம் அடுத்த கேள்வி"
            parts = body.text.strip().split()
            cuts = range(1, len(parts))  # the longest command at the end wins ("அடுத்த கேள்வி", not "கேள்வி")
        for cut in cuts:  # "நிலைமம். அடுத்த கேள்வி.": the option, then the command
            head, tail = " ".join(parts[:cut]), " ".join(parts[cut:])
            ti = parse_intent(tail, "answer")
            if words(tail)[:1] and words(tail)[0] in REJECT_START:
                continue  # "ஐந்து இல்லை நான்கு அடுத்த கேள்வி": the correction belongs to the answer
            if ti and ti["intent"] != "goto" and ti.get("n") is not None:
                continue  # a number belongs to the answer, not to "next"
            if ti and ti["intent"] not in ("yes", "no", "clear", "undo") and \
                    resolve_choice(head, [o[:120] for o in body.options]) is not None:
                return {"intent": ti, "edit": None, "reply": None, "near_command": None, "source": "rules",
                        "choice": None, "lead": head.rstrip(",")}
    choice = None
    if body.state == "answer" and body.qtype == "choose":
        choice = resolve_choice(body.text, [o[:120] for o in body.options])
        if it is None and choice is not None:  # "B", "option B", "ஆ", "acid": the answer, at once
            return {"intent": None, "edit": None, "reply": None, "near_command": None, "source": "rules",
                    "choice": choice}
    edit = direct_edit(body.text) if it is None and body.state == "answer" else None
    near = near_command(body.text) if it is None and edit is None else None
    if near is None and it is None and edit is None and body.state == "answer" and is_chatter(body.text):
        near = "chatter"  # "hello", "okay", "let me think": asked before writing, even with no AI key
    reply = confirm_reply(body.text, body.action) if body.state == "confirm" else None
    source = "rules"
    n_words = len(body.text.split())
    short = 0 < n_words <= GROQ_MAX_WORDS or (n_words <= GROQ_MAX_ADDRESSED and addresses_app(body.text))
    if body.state == "answer" and it is None and edit is None and short and engines.groq_enabled():
        # Any short phrase: let the model understand it, however it is worded
        # ("இன்னொரு கேள்விக்கு போகலாமா" = next question).
        g = engines.groq_understand(body.text, "answer", body.question[:400], lang=body.lang, qtype=body.qtype,
                                    options=body.options)
        if g:
            source = "groq"
            if g["kind"] == "answer":
                near = None  # it is answer text: write it, no interruption
            elif g["kind"] == "chatter" and n_words >= 5 and has_content_words(body.text):
                near = None  # a real answer sentence ("Read the meter to find the current.") is written
            elif g["kind"] == "chatter" and body.qtype == "blank" and near is None and n_words <= 4:
                near = None  # a short word on a blank is the answer ("ஓம்தான்"), right or wrong alike:
                # the reply must never depend on whether the guess is the expected word
            elif g["kind"] == "chatter" or (g["kind"] == "command" and g["intent"] == "start"):
                near = "chatter"  # "வணக்கம்", "ஆமாம் சரி": ask before writing it into the answer
            elif g["kind"] == "command" and g["intent"] in AUTO_INTENTS and g.get("confidence", 0) >= 0.9 \
                    and (g["intent"] != "goto" or isinstance(g.get("n"), int)) \
                    and (not has_content_words(body.text)
                         or (g["intent"] == "goto" and isinstance(g.get("n"), int) and n_words <= 6)):
                # "Go to the next stage." has answer content: asked about below, never obeyed
                it, near = {"intent": g["intent"], "n": g.get("n")}, None
            elif g["kind"] == "command" and g["intent"] == "goto" and not isinstance(g.get("n"), int):
                if re.search(r"\b(last|final)\b|கடைசி", body.text.lower()):
                    it, near = {"intent": "goto", "n": -1}, None  # "go to the last question"
                else:
                    near = "goto"  # asked; the app then asks which number
            elif g["kind"] == "command":
                near = g["intent"]  # still asked: "did you mean <this>?"
            elif g["kind"] == "edit" and body.qtype in ("blank", "choose"):
                near = None  # "no wait, I mean chloroplasts": on a blank a new answer replaces the old
            elif g["kind"] == "edit":
                # "I want to change the second sentence": go straight to that edit (it is still read
                # out and confirmed) instead of asking "did you mean edit?" first
                tgt = g.get("target")
                if g.get("op") == "undo":
                    it, near = {"intent": "undo", "n": None}, None
                elif g.get("op") in ("delete", "replace", "append") and (
                        (isinstance(tgt, int) and not isinstance(tgt, bool) and 1 <= tgt <= 100)
                        or tgt in ("last", "current", "end")):
                    if g["op"] != "append" and tgt == "end":
                        tgt = "last"
                    edit, near = {"op": g["op"], "target": tgt}, None
                else:
                    near = "edit"
    if reply and reply["reply"] == "unclear" and body.action not in ("finish", "") and engines.groq_enabled():
        g = engines.groq_understand(body.text, "confirm", body.question[:400], body.pending, lang=body.lang)
        if g and g["kind"] == "reply" and g["reply"] in ("yes", "no"):
            reply, source = {"reply": g["reply"], "rest": ""}, "groq"
    if body.state == "answer" and it is None and edit is None and near is None and body.qtype != "choose" \
            and is_question_to_app(body.text):
        near = "chatter"  # "What time is it?" with no key: asked about, never written silently
    return {"intent": it, "edit": edit, "reply": reply, "near_command": near, "source": source, "choice": choice}


@app.post("/api/command")
def command(body: TextIn):
    cmd = parse_command(body.text)
    source = "rules"
    if cmd is None and engines.groq_enabled():
        g = engines.groq_understand(body.text, "edit", body.question[:400], lang=body.lang)
        if g and g["kind"] == "edit":
            target = g.get("target")
            if g["op"] == "undo":
                cmd = {"op": "undo", "target": None}
            elif isinstance(target, int) or target in ("last", "current", "end"):
                cmd = {"op": g["op"], "target": target if g["op"] == "append" or target != "end" else "last"}
            source = "groq" if cmd else "none"
    if cmd is None:
        cmd = engines.claude_parse_command(body.text, body.n_sentences)
        source = "claude" if cmd else source if source != "rules" else "none"
    return {"command": cmd, "source": source}


# ---------------------------------------------------------------- recordings
def keep_recording(cfg: dict, event_id: str, audio_b64: str):
    """Store one utterance's audio as evidence behind the audit log."""
    name = f"{event_id}.wav"
    d = session_dir(cfg["id"]) / "audio"
    if not AUDIO_NAME.fullmatch(name):
        raise HTTPException(400, "bad recording name")
    if (d / name).exists():
        raise HTTPException(409, "a recording with this name already exists")
    try:
        raw = base64.b64decode(audio_b64, validate=True)
    except ValueError:
        raise HTTPException(400, "recording is not base64")
    if len(raw) < MIN_WAV_BYTES or raw[:4] != b"RIFF" or raw[8:12] != b"WAVE":
        raise HTTPException(400, "recording is not a WAV of at least half a second")
    (d / name).write_bytes(raw)


class AudioIn(BaseModel):
    session_id: str
    event_id: str
    audio: str = Field(..., max_length=MAX_AUDIO_B64)


@app.post("/api/audio")
def audio_upload(body: AudioIn, x_session_token: str | None = Header(None)):
    """Wispr Flow app mode: the words arrive typed by Wispr Flow; the browser uploads the
    matching stretch of microphone audio separately so the teacher can replay it."""
    with LOCK:
        cfg = authorised(body.session_id, x_session_token)
        ensure_writable(cfg, start=False)  # audio during the welcome must not start the exam clock
        keep_recording(cfg, body.event_id, body.audio)
    return {"ok": True}


class SttIn(BaseModel):
    audio: str = Field(..., max_length=MAX_AUDIO_B64, description="base64 16 kHz mono WAV")
    dictionary: list[str] = Field([], max_length=300)
    before_text: str = Field("", max_length=20_000)
    session_id: str | None = None
    event_id: str | None = None


@app.post("/api/stt")
def stt(body: SttIn, x_session_token: str | None = Header(None)):
    """Optional: transcribe through the Wispr Voice Interface API (needs WISPR_API_KEY)."""
    if body.session_id and body.event_id:
        with LOCK:
            cfg = authorised(body.session_id, x_session_token)
            ensure_writable(cfg)
            keep_recording(cfg, body.event_id, body.audio)
    try:
        return engines.stt_wispr(body.audio, body.dictionary[:200], body.before_text[-2000:])
    except engines.EngineError as e:
        raise HTTPException(503, str(e))


# ---------------------------------------------------------------- saving
Sentence = str


class SessionIn(BaseModel):
    id: str
    paper_id: str
    answers: list[list[Sentence]] = Field(..., max_length=100)
    events: list[dict] = Field(..., max_length=5000)
    q: int = 0
    finished: bool = False


@app.post("/api/session")
def save_session(s: SessionIn, x_session_token: str | None = Header(None)):
    """Saved after every change, so nothing is lost if the browser closes. The server re-checks
    integrity from its own utterance records; it never trusts the browser's claim."""
    with LOCK:
        cfg = authorised(s.id, x_session_token)
        ensure_writable(cfg)
        if cfg["paper_id"] != s.paper_id:
            raise HTTPException(400, "paper does not match setup")
        paper_ = exam_paper(s.id)
        if len(s.answers) != len(paper_["questions"]):
            raise HTTPException(400, "answer count does not match paper")
        if any(len(a) > 300 or any(len(t) > 3000 for t in a) for a in s.answers):
            raise HTTPException(400, "answer too long")
        if any(len(json.dumps(e, ensure_ascii=False)) > 4000 for e in s.events):
            raise HTTPException(400, "audit event too large")
        d = session_dir(s.id)
        if not cfg.get("started_server") and any(isinstance(e, dict) and e.get("type") == "start" for e in s.events):
            cfg["started_server"] = time.time()  # the exam clock starts on the server
            write_json(d / "setup.json", cfg)
        dl = deadline(cfg)
        late = bool(dl and time.time() > dl)
        utts = load_utterances(s.id)
        data = {**public(cfg), "answers": s.answers, "events": s.events, "q": s.q,
                "finished": time.time() if (s.finished or late) else None,
                "auto_submitted": late and not s.finished, "saved": time.time()}
        data["integrity"] = verify_session(data, utts)
        write_json(d / "session.json", data)
        write_text_atomic(d / "audit.jsonl", "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in s.events))
        write_text_atomic(d / "answer_sheet.txt", render_text(paper_, data, utts))
    return {"ok": True, "integrity": data["integrity"], "finished": bool(data["finished"]),
            "sheet": f"/sheet/{s.id}"}


# ---------------------------------------------------------------- answer sheet
def load_saved(sid: str) -> dict:
    p = session_dir(sid) / "session.json"
    if not p.exists():
        raise HTTPException(404, "session not found")
    return read_json(p)


def fmt_time(t):
    return time.strftime("%d %b %Y, %H:%M", time.localtime(t)) if t else "not started"


def render_text(paper_: dict, s: dict, utts: dict) -> str:
    lang = load_setup(s["id"]).get("lang", "ta")
    mk = mark_objective(paper_, s["answers"], lang)
    lines = [paper_["title"] if lang == "ta" else (paper_.get("title_en") or paper_["title"]),
             f"Session {s['id']} · {s.get('mode', 'practice')} mode · started {fmt_time(s.get('started_server'))}"
             + (f" · student {s['student']}" if s.get("student") else ""),
             f"Audit check: {'PASSED' if s['integrity']['ok'] else 'FAILED'} "
             f"({s['integrity']['events']} logged events, {len(utts)} utterances received by the server)"]
    if mk["possible"]:
        lines.append(f"Objective questions, provisional (teacher to confirm): {mk['got']}/{mk['possible']}"
                     + (f", {mk['unsure']} to check" if mk["unsure"] else ""))
    lines.append("")
    for i, q in enumerate(paper_["questions"]):
        mark_note = ({True: "  [provisional: correct]", False: "  [provisional: not correct]",
                      None: "  [provisional: teacher to check]"}[mk["per"][i]]) if i in mk["per"] else ""
        lines.append(f"{i + 1}. {q_text(q, lang)} ({q['marks']}){mark_note}")
        ans = s["answers"][i]
        if q.get("type") == "choose":
            opts = [o.get(lang) or o.get("ta", "") for o in q.get("options", [])]
            lines.append("   " + "   ".join(f"({option_letter(j, lang)}) {o}" for j, o in enumerate(opts)))
            k = resolve_choice(" ".join(ans), opts) if ans else None
            lines.append(f"   Answer: ({option_letter(k, lang)}) {opts[k]}   [said: {' '.join(ans)}]" if k is not None
                         else f"   Answer: {' '.join(ans)}" if ans else "   (no answer)")
        elif q.get("type") == "blank":
            lines.append(f"   Answer: {' '.join(ans).rstrip('.?!।')}" if ans else "   (no answer)")
        else:
            lines += [f"   {j + 1}) {t}" for j, t in enumerate(ans)] or ["   (no answer)"]
        lines.append("")
    if not s["integrity"]["ok"]:
        lines += ["Audit problems:"] + [f" - {p}" for p in s["integrity"]["problems"]]
    return "\n".join(lines) + "\n"


def reader_ok(sid: str, k: str | None, pin: str | None):
    """Answer sheets, recordings and logs are readable with the session key (the student's own
    tab) or the teacher PIN (open only in a DEMO_OPEN install with no PIN)."""
    cfg = load_setup(sid)
    if k and secrets.compare_digest(hash_token(k), cfg["token_hash"]):
        return
    require_teacher(pin)


def marks_visible(sid: str, pin: str | None) -> bool:
    """Provisional marks (✓ / ✗) are for the teacher, and for the student only after submitting:
    during the exam they would tell a student which guess is right."""
    if teacher_ok(pin):  # (a DEMO_OPEN install with no PIN shows them to everyone)
        return True
    p = session_dir(sid) / "session.json"
    s = read_json(p) if p.exists() else {}
    if not (s.get("finished") and s.get("integrity", {}).get("ok")):
        return False  # a forged sheet (audit failed) never gets marks
    cfg = load_setup(sid)
    # practice sessions need no PIN, so on a teacher's own paper marks would let anyone try
    # answers one session at a time before the exam; the bundled papers are public anyway
    return cfg.get("mode") == "exam" or (BUILTIN_PAPERS / f"{cfg.get('paper_id')}.json").exists() and \
        not (USER_PAPERS / f"{cfg.get('paper_id')}.json").exists()


# ---------------------------------------------------------------- the teacher's marks
# Kept apart from the student's session file, so marking never touches what the audit checks.
def load_grades(sid: str) -> dict:
    p = session_dir(sid) / "grades.json"
    if not p.exists():
        return {}
    return {int(k): v for k, v in read_json(p).get("marks", {}).items()}


def final_marks(sid: str, paper_: dict, answers: list, lang: str) -> dict:
    """Per question: the teacher's mark if given, else the provisional one for blanks and choices
    (None while the teacher still has to mark it). Totals count only what has a mark."""
    given = load_grades(sid)
    prov = mark_objective(paper_, answers, lang)["per"]
    per, total, out_of, to_mark = {}, 0.0, 0, 0
    for i, q in enumerate(paper_["questions"]):
        out_of += q.get("marks", 0)
        if i in given and given[i] is not None:
            per[i] = (given[i], "teacher")
        elif prov.get(i) is not None:
            per[i] = (q.get("marks", 0) if prov[i] else 0, "provisional")
        elif i < len(answers) and not answers[i]:
            per[i] = (0, "no answer")  # nothing written: nothing to mark
        else:
            per[i] = (None, "to mark")
            to_mark += 1
            continue
        total += per[i][0]
    return {"per": per, "total": total, "out_of": out_of, "to_mark": to_mark,
            "teacher_marked": bool(given)}


def num(x) -> str:
    return f"{x:g}" if isinstance(x, (int, float)) else ""


class GradesIn(BaseModel):
    marks: dict[str, StrictFloat | StrictInt | None] = Field(..., max_length=60)


@app.post("/api/session/{sid}/grades")
def save_grades(sid: str, body: GradesIn, x_teacher_pin: str | None = Header(None), ezpin: str | None = Cookie(None)):
    """The teacher's marks for each question (written answers, and any provisional mark to change)."""
    require_teacher(x_teacher_pin or ezpin)
    load_setup(sid)
    if not (session_dir(sid) / "session.json").exists():
        raise HTTPException(409, "this exam has not been started; there is nothing to mark")
    s = load_saved(sid)
    if not s.get("finished"):
        raise HTTPException(409, "the exam is still being written; mark it after it is submitted")
    paper_ = exam_paper(sid)
    n = len(paper_["questions"])
    marks = {}
    for k, v in body.marks.items():
        if not re.fullmatch(r"0|[1-9]\d?", k) or int(k) >= n:
            raise HTTPException(400, f"no question {k}")
        i, top = int(k), paper_["questions"][int(k)].get("marks", 0)
        if v is not None and not (0 <= v <= top and (v * 2) == int(v * 2)):
            raise HTTPException(400, f"question {i + 1}: marks must be from 0 to {top}, in halves")
        marks[str(i)] = v
    with LOCK:
        old = {str(k): v for k, v in load_grades(sid).items()}
        old.update(marks)
        old = {k: v for k, v in old.items() if v is not None}
        write_json(session_dir(sid) / "grades.json", {"marks": old, "updated": time.time()})
    fm = final_marks(sid, paper_, s["answers"], load_setup(sid).get("lang", "ta"))
    return {"total": fm["total"], "out_of": fm["out_of"], "to_mark": fm["to_mark"]}


def access_qs(k: str | None, pin: str | None) -> str:
    from urllib.parse import urlencode
    q = {x: y for x, y in (("k", k), ("pin", pin)) if y}
    return ("?" + urlencode(q)) if q else ""


@app.get("/api/session/{sid}/audio/{name}")
def audio(sid: str, name: str, k: str | None = Query(None), ezpin: str | None = Cookie(None)):
    reader_ok(sid, k, ezpin)
    if not AUDIO_NAME.fullmatch(name):
        raise HTTPException(404, "not found")
    p = session_dir(sid) / "audio" / name
    if not p.exists():
        raise HTTPException(404, "not found")
    return FileResponse(p, media_type="audio/wav")


@app.get("/api/session/{sid}/file/{name}")
def download(sid: str, name: str, k: str | None = Query(None), ezpin: str | None = Cookie(None)):
    reader_ok(sid, k, ezpin)
    if name not in ("answer_sheet.txt", "audit.jsonl", "utterances.jsonl"):
        raise HTTPException(404, "not found")
    if name == "answer_sheet.txt" and not marks_visible(sid, ezpin):
        raise HTTPException(403, "the answer sheet with provisional marks is available once the exam is submitted")
    p = session_dir(sid) / name
    if not p.exists():
        raise HTTPException(404, "not found")
    return FileResponse(p, filename=f"ezhuthu_{sid}_{name}")


@app.get("/sheet/{sid}", response_class=HTMLResponse)
def sheet(sid: str, k: str | None = Query(None), ezpin: str | None = Cookie(None)):
    """Read-only answer sheet for a teacher or invigilator, with the microphone audio recorded
    behind each sentence."""
    reader_ok(sid, k, ezpin)
    with LOCK:
        finalize_if_over(load_setup(sid))
    qs = access_qs(k, None)  # only the student's own key is carried in links, never the PIN
    s = load_saved(sid)
    paper_ = exam_paper(sid)
    utts = load_utterances(sid)
    lang = load_setup(sid).get("lang", "ta")
    e = html.escape
    ok = s["integrity"]["ok"]
    try:
        _, sources = replay(s["events"], len(paper_["questions"]), utts)
    except ReplayError:
        sources = {}
    adir = session_dir(sid) / "audio"
    total, recorded = 0, 0
    letters = (lambda k: option_letter(k, lang))
    secs = paper_.get("sections") or [{"id": None, "title_ta": "", "title_en": ""}]

    def audio_for(i, j):
        nonlocal total, recorded
        srcs = sources.get(i, [])
        src = srcs[j] if j < len(srcs) else None
        total += 1
        if src and AUDIO_NAME.fullmatch(src) and (adir / src).exists():
            recorded += 1
            return f'<audio controls preload="none" src="/api/session/{e(sid)}/audio/{e(src)}{e(qs)}"></audio>'
        return '<span class="norec">no recording</span>'

    marks_ = mark_objective(paper_, s["answers"], lang)
    show = marks_visible(sid, ezpin)
    if not show:
        marks_ = {"per": {}, "got": 0, "possible": 0, "unsure": 0}  # no ✓ / ✗ while the exam is open
    marking = bool(s.get("finished")) and teacher_ok(ezpin) and (pin_configured() or DEMO_OPEN)
    given = load_grades(sid) if show else {}
    fm = final_marks(sid, paper_, s["answers"], lang) if show else None
    rows = []
    for sec in secs:
        qlist = [(i, q) for i, q in enumerate(paper_["questions"]) if q.get("section") == sec["id"]]
        if not qlist:
            continue
        if sec.get("title_ta") or sec.get("title_en"):
            rows.append(f'<h3 class="qp-sec">{e(sec.get("title_en" if lang == "en" else "title_ta", ""))}</h3>')
        for i, q in qlist:
            ans = s["answers"][i]
            kind = q.get("type", "short")
            other = q.get("text_en", "") if lang == "ta" else q.get("text_ta", "")
            qtext = e(q_text(q, lang))
            plays = "".join(audio_for(i, j) for j in range(len(ans)))
            if kind == "blank":
                word = blank_fill_text(" ".join(ans), q_text(q, lang))
                fill = f'<span class="hw fill">{e(word)}</span>' if word else '<span class="gap"></span>'
                body = f'<p class="qp-q">{re.sub(r"_{3,}", lambda _m: fill, qtext, count=1)}</p>'
            elif kind == "choose":
                opts = [o.get(lang) or o.get("ta", "") for o in q.get("options", [])]
                k = resolve_choice(" ".join(ans), opts) if ans else None
                lis = "".join(f'<li class="{"chosen" if k == j else ""}"><span class="let">({letters(j)})</span> {e(o)}</li>'
                              for j, o in enumerate(opts))
                said = f' <span class="said">(said: “{e(" ".join(ans))}”)</span>' if ans else ""
                body = (f'<p class="qp-q">{qtext}</p><ol class="qp-opts">{lis}</ol>' +
                        (f'<p class="hw ans-line">{"Answer" if lang == "en" else "விடை"}: ({letters(k)}) {e(opts[k])}{said}</p>'
                         if k is not None else (f'<p class="hw ans-line">{e(" ".join(ans))}</p>' if ans else
                                                '<p class="noans">No answer</p>')))
            else:
                n_lines = max(6 if kind == "long" else 3, len(ans))
                lines = "".join(f'<p class="hw">{e(ans[j]) if j < len(ans) else "&nbsp;"}</p>' for j in range(n_lines))
                body = f'<p class="qp-q">{qtext}</p><div class="ruled">{lines}</div>'
            tick = ""
            if i in marks_["per"]:
                ok_ = marks_["per"][i]
                if ok_ is None:
                    tick = '<span class="tick maybe" title="the teacher should check this one">? check</span>'
                else:
                    tick = (f'<span class="tick {"ok" if ok_ else "no"}" title="provisional mark">'
                            f'{"✓" if ok_ else "✗"} {q["marks"] if ok_ else 0}/{q["marks"]}</span>')
            give = ""
            if marking:
                prov = fm["per"][i]
                ph = num(prov[0]) if prov[1] in ("provisional", "no answer") else ""
                give = (f'<label class="give">Marks given <input type="number" class="give-in" data-q="{i}" min="0" '
                        f'max="{q["marks"]}" step="0.5" inputmode="decimal" value="{num(given.get(i))}" placeholder="{ph}" '
                        f'aria-label="Marks for question {i + 1}, out of {q["marks"]}'
                        f'{f", provisional {ph}" if ph else ""}"> / {q["marks"]}</label>')
            elif show and i in given:
                give = f'<span class="tick ok">{"Marks" if lang == "en" else "மதிப்பெண்"}: {num(given[i])}/{q["marks"]}</span>'
            rows.append(f'<article class="qp-item"><span class="qp-n">{i + 1}.</span><div class="qp-body">{body}'
                        f'<p class="en">{e(other)}</p>{give}</div><span class="qp-m">({q["marks"]}){tick}</span>'
                        f'<div class="qp-audio">{plays}</div></article>')
    if recorded == 0:  # no recordings at all: the summary says so once; no chip on every answer
        rows = [r.replace('<span class="norec">no recording</span>', "") for r in rows]
    probs = "".join(f"<li>{e(p)}</li>" for p in s["integrity"]["problems"])
    has_audio = recorded > 0
    status = (f"Audit check passed: every word on this sheet was received by the server through the "
              f"exam's input box during the session ({len(utts)} utterances, each time-stamped), and "
              f"replaying the audit log ({s['integrity']['events']} events) reproduces the sheet exactly. "
              f"{recorded} of {total} sentences have a microphone recording behind them." if ok else
              "Audit check FAILED: this sheet does not match what the server received. "
              "Do not accept it without checking.")
    when = fmt_time(s.get("started_server"))
    extra = []
    if s.get("minutes"):
        extra.append(f"{s['minutes']} min allowed")
    if s.get("auto_submitted"):
        extra.append("auto-submitted when time ran out")
    title = (paper_.get("title_en") or paper_["title"]) if lang == "en" else paper_["title"]
    marks = sum(q.get("marks", 0) for q in paper_["questions"])
    answered = sum(1 for a in s["answers"] if a)
    return f"""<!doctype html><html lang="{e(lang)}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Answer paper · {e(s.get('student') or sid)}</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<!-- handwriting fonts: optional; never blocks the page when the school has no internet -->
  <link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Kalam:wght@400;700&family=Kavivanar&display=swap" media="print" onload="this.media='all'">
<link rel="stylesheet" href="/static/style.css"></head><body class="sheet">
<header class="no-print-head"><p class="tools"><button onclick="window.print()">Print / Save as PDF</button>
<a href="/teacher">Teacher page</a></p></header>
<main class="qpaper sheet-paper">
<header class="qp-head"><p class="qp-title">{e(title)}</p>
<p class="qp-meta">{'Student' if lang == 'en' else 'மாணவர்'}: <span class="hw">{e(s.get('student') or '—')}</span> ·
{'Language' if lang == 'en' else 'மொழி'}: {'English' if lang == 'en' else 'தமிழ்'} · {answered}/{len(s['answers'])} answered · {marks} marks</p>
{f'<p class="qp-meta objective">Objective questions (provisional, for the teacher to confirm): <b>{marks_["got"]} / {marks_["possible"]}</b>{f' · {marks_["unsure"]} to check (?)' if marks_["unsure"] else ''} · written answers: to be marked by the teacher</p>' if marks_["possible"] else ''}
{f'<p class="qp-meta total-line">Marks: <b id="give-total">{num(fm["total"])} / {fm["out_of"]}</b> <span id="give-left">{f"({fm['to_mark']} answers still to mark)" if fm["to_mark"] else ("(marked by the teacher)" if fm["teacher_marked"] else "")}</span></p>' if fm else ''}
<p class="qp-meta">Written by voice, without a scribe · {e(s.get('mode', 'practice').title())} mode · started {when}{''.join(' · ' + x for x in extra)}</p></header>
<section class="sheet-audit"><p class="badge {'ok' if ok else 'bad'}">{status}</p>{f'<ul>{probs}</ul>' if probs else ''}
<p>{'Press ▶ next to a sentence to hear the microphone audio recorded when it was spoken. A sentence marked "no recording" was received without audio: check it with the student.' if has_audio else
    'No recordings were kept for this session (Chrome speech mode, or microphone access was refused). The words were received through the input box, so the invigilator must confirm they were spoken by the student.'}</p>
<p><a href="/api/session/{e(sid)}/file/answer_sheet.txt{e(qs)}">Download answer sheet</a> ·
<a href="/api/session/{e(sid)}/file/audit.jsonl{e(qs)}">Audit log</a> ·
<a href="/api/session/{e(sid)}/file/utterances.jsonl{e(qs)}">Server's utterance record</a></p></section>
{''.join(rows)}</main>
{MARKING_JS.replace("__SID__", e(sid)) if marking else ""}</body></html>"""


MARKING_JS = """<div class="give-bar no-print"><span id="give-msg" role="status">Type the marks for each answer; each one is saved when you leave the box.
Empty = keep the provisional mark.</span></div>
<script>
(() => {
  const msg = document.getElementById("give-msg");
  async function save(inp) {
    const v = inp.value.trim();
    const top = Number(inp.max);
    if (v !== "" && !(Number(v) >= 0 && Number(v) <= top && Number(v) * 2 === Math.round(Number(v) * 2))) {
      msg.textContent = `Question ${Number(inp.dataset.q) + 1}: marks must be from 0 to ${top} (halves allowed).`;
      inp.focus();
      return;
    }
    let r, d;
    try {
      r = await fetch("/api/session/__SID__/grades", {method: "POST", credentials: "same-origin",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({marks: {[inp.dataset.q]: v === "" ? null : Number(v)}})});
      d = await r.json().catch(() => ({}));
    } catch (_) {
      msg.textContent = `Question ${Number(inp.dataset.q) + 1} NOT saved: no connection to the teacher computer. The mark is still in the box; change it again to retry.`;
      return;
    }
    if (!r.ok) {
      msg.textContent = `Question ${Number(inp.dataset.q) + 1} NOT saved: ` + (r.status === 401
        ? "the teacher PIN is needed. Open the teacher page, type the PIN, then open this sheet again."
        : (typeof d.detail === "string" ? d.detail : `error ${r.status}`));
      return;
    }
    document.getElementById("give-total").textContent = `${d.total} / ${d.out_of}`;
    document.getElementById("give-left").textContent = d.to_mark ? `(${d.to_mark} answers still to mark)` : "(all marked)";
    msg.textContent = `Saved question ${Number(inp.dataset.q) + 1}. Total ${d.total} / ${d.out_of}` +
      (d.to_mark ? `, ${d.to_mark} still to mark.` : ", all marked.");
  }
  document.querySelectorAll(".give-in").forEach((inp) => inp.addEventListener("change", () => save(inp)));
})();
</script>"""


@app.get("/healthz", response_class=PlainTextResponse)
def healthz():
    return "ok"


app.mount("/static", StaticFiles(directory=STATIC), name="static")


def _versioned(page: str) -> str:
    """Serve a page whose scripts and styles carry a content version (?v=<hash>), plus an import
    map that does the same for every module they import. After an update every browser fetches
    the changed files, even one holding old copies in its cache (a stale prompts_ta.js next to a
    new app.js stopped the exam starting)."""
    html = (STATIC / page).read_text(encoding="utf-8")
    ver = {f.name: hashlib.sha1(f.read_bytes()).hexdigest()[:10]
           for f in STATIC.iterdir() if f.suffix in (".js", ".css")}
    imports = {f"/static/{n}": f"/static/{n}?v={v}" for n, v in ver.items() if n.endswith(".js")}
    importmap = f'<script type="importmap">{json.dumps({"imports": imports})}</script>'
    for n, v in ver.items():
        html = html.replace(f'"/static/{n}"', f'"/static/{n}?v={v}"')
    return html.replace("</head>", f"  {importmap}\n</head>", 1)


@app.get("/teacher", response_class=HTMLResponse)
def teacher():
    return _versioned("teacher.html")


@app.get("/", response_class=HTMLResponse)
def index():
    return _versioned("index.html")
