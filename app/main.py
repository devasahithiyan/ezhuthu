"""Ezhuthu: blind students write exams by voice, in Tamil, without a scribe. FastAPI backend.

Integrity model: the browser never supplies answer words to the audit log. Every utterance is
sent to /api/clean, where the SERVER cleans it, records it (with a server timestamp and the
recording behind it) and returns an id. The browser's audit events only reference those ids,
and on every save the server replays the log from its own records and checks that it
reproduces the answers. Exam time is enforced with the server's clock.
"""
import base64
import contextvars
from concurrent.futures import ThreadPoolExecutor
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
from pathlib import Path
from typing import Literal

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, Field, StrictFloat, StrictInt, model_validator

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

from . import engines, lobby, talk, tts  # noqa: E402  (after the .env is loaded)
from . import results as spoken  # noqa: E402
from .extract import UPLOAD_MAX, TOO_BIG, read_upload
from .papers import (PaperError, slugify, build_paper, build_paper_from_form, describe, form_questions, import_pasted,
                     save_new_paper)
from .scribe_core import (REJECT_START, ReplayError, _contains, blank_answer, mark_objective, strip_clitic, words, split_trailing_command, has_content_words, is_question_to_app, is_chatter, option_letter, resolve_choice, resolve_choice_any, option_texts, clean_utterance, confirm_reply, looks_like_talk, repeats_question, sounds_like, direct_edit, near_command, parse_command, parse_intent, replay,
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
TEXT_MAX = 5000  # one utterance, as /api/clean and /api/intent accept it
SENTENCE_MAX = TEXT_MAX + 1000  # a saved sentence can be a whole utterance: Tamil from Flow often has no full stops
EVENT_MAX = 4 * TEXT_MAX + 4000  # a "replace" carries the new and the old sentence, both JSON-escaped
GRACE_S = 120  # network grace after an exam's deadline
LOCK = threading.Lock()  # one writer at a time (single small server)
ALIVE = SESSIONS / "_alive.json"  # when the server last knew it was running (to find the time it was off)
BEAT_S = 15
OFFLINE_MIN_S = 60  # a shorter gap is a hiccup, not an outage
OFFLINE_MAX_S = 3 * 3600  # a longer gap gives no time back; the teacher decides
HEARTBEAT_ON = False
LAST_BEAT = 0.0
BEAT_LOCK = threading.Lock()
_BEAT_STOP = threading.Event()
_BEAT_WROTE = 0.0
SETUPS: dict = {}  # client address -> times of its recent session setups (rate limit)

@asynccontextmanager
async def lifespan(_app):
    # say at startup which optional keys are missing, so it shows in `docker compose up` output
    for line in config()["notes"]:
        log.info("Ezhuthu: %s", line)
    for line in startup_lines():
        log.info(line)
    global HEARTBEAT_ON, LAST_BEAT
    beat = None
    if heartbeat_enabled():
        # the gap since the last heartbeat is recorded BEFORE the first request is served, so a
        # paper is never auto-submitted for time the exam computer was off
        now = time.time()
        try:
            t = float((read_json_safe(ALIVE) or {}).get("t") or 0)
        except (TypeError, ValueError, OSError):
            t = 0.0
        try:
            if t and now - t > OFFLINE_MIN_S:
                note_offline(t, now)
        except Exception as e:  # never stop the server from starting
            log.warning("Ezhuthu: could not record the offline gap: %s", e)
        LAST_BEAT = now
        _BEAT_STOP.clear()
        HEARTBEAT_ON = True
        _beat(now)

        def loop():
            while not _BEAT_STOP.wait(BEAT_S):
                try:
                    _beat(time.time())
                except Exception as e:
                    log.warning("Ezhuthu: heartbeat failed: %s", e)
        beat = threading.Thread(target=loop, daemon=True, name="ezhuthu-heartbeat")
        beat.start()
    try:
        yield
    finally:
        _BEAT_STOP.set()
        HEARTBEAT_ON = False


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
    if HEARTBEAT_ON:
        try:
            _beat(time.time())  # a request right after the laptop woke must not beat the heartbeat thread
        except Exception as e:
            log.warning("Ezhuthu: heartbeat failed: %s", e)
    response = await call_next(request)
    path = request.url.path
    if path in ("/", "/teacher", "/join") or path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-cache"
    return response
log = logging.getLogger("uvicorn.error")
CLIENT: contextvars.ContextVar = contextvars.ContextVar("client", default="?")





def read_json(p: Path) -> dict:
    return json.loads(p.read_text(encoding="utf-8"))


def write_json(p: Path, d: dict):
    write_text_atomic(p, json.dumps(d, ensure_ascii=False, indent=1))


def read_json_safe(p: Path):
    """The file's JSON object, or None when it cannot be read, is damaged or is not an object (one bad file must not stop the lists)."""
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(d, dict):
            log.warning("Ezhuthu: %s is not a JSON object", p)
            return None
        return d
    except (OSError, ValueError) as e:
        log.warning("Ezhuthu: could not read %s: %s", p, e)
        return None


class NoLoneSurrogate(BaseModel):
    """A request body with a lone surrogate (a JSON \\ud800 escape) in any text is a 422, never a 500 later when it is written."""
    @model_validator(mode="after")
    def _encodable(self):
        try:
            json.dumps(self.model_dump(), ensure_ascii=False).encode("utf-8")
        except UnicodeEncodeError:
            raise ValueError("the text has a character that cannot be saved")
        return self


@app.exception_handler(RequestValidationError)
async def _validation_422(_request, exc: RequestValidationError):
    """FastAPI's usual 422 shape, but without `input`: an echoed lone surrogate cannot be encoded (that was a 500)."""
    errs = [{k: (v if k != "ctx" else {a: str(b) for a, b in v.items()}) for k, v in e.items() if k != "input"}
            for e in exc.errors()]
    return JSONResponse({"detail": errs}, status_code=422)


def _mtime(p: Path) -> float:
    try:
        return p.stat().st_mtime
    except OSError:
        return 0


SEEN: dict = {}  # session id -> when its laptop last contacted the server


def write_text_atomic(p: Path, text: str):
    """Write to a unique temporary file, force it to the disk, then swap it in: a power cut leaves the
    old file or the new one, never half of one."""
    tmp = p.with_name(f"{p.name}.{uuid.uuid4().hex[:8]}.tmp")
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, p)
    finally:
        tmp.unlink(missing_ok=True)


# ---------------------------------------------------------------- config + papers
def _address_from_env(raw: str | None, port) -> str | None:
    """EZHUTHU_ADDRESS: `192.168.1.20`, `192.168.1.20:3000` or `http://host:3000/`, as `http://host:port`.
    Anything else is logged and ignored, so a typo never breaks the start."""
    raw = (raw or "").strip()
    if not raw:
        return None
    m = re.fullmatch(r"(?:https?://)?([A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?)(?::(\d{2,5}))?/?(?:join/?)?", raw)
    if not m or (m.group(2) and not 1 <= int(m.group(2)) <= 65535):
        log.warning("Ezhuthu: EZHUTHU_ADDRESS=%r is not an address like 192.168.1.20 or 192.168.1.20:3000; ignored.", raw)
        return None
    host, p = m.group(1), m.group(2) or (str(port) if port else "3000")
    return f"http://{host}:{p}"


def in_docker() -> bool:
    return Path("/.dockerenv").exists()


def lan_url(port) -> str | None:
    """This computer's address on the school network, for the /join page on students' laptops.
    EZHUTHU_ADDRESS wins (needed in Docker, where the container cannot know the host's address)."""
    import socket
    given = _address_from_env(os.environ.get("EZHUTHU_ADDRESS"), port)
    if given:
        return given
    if in_docker() or not port:
        return None
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as so:
            so.connect(("10.255.255.255", 1))  # no packet is sent; this only picks the outgoing address
            ip = so.getsockname()[0]
    except OSError:
        return None
    return f"http://{ip}:{port}" if re.match(r"(10|192\.168|172\.(1[6-9]|2\d|3[01]))\.", ip) else None


def startup_lines(port=None) -> list:
    """Two plain lines for the console when the server starts: where the teacher opens it, and what to
    type on the students' laptops."""
    if not port:  # the port the server was started with, if it was given on the command line
        import sys
        av = sys.argv
        port = next((int(av[i + 1]) for i, x in enumerate(av[:-1]) if x == "--port" and av[i + 1].isdigit()), 3000)
    lan = lan_url(port)
    return [f"Ezhuthu is ready. Teacher page on this computer: http://localhost:{port}/teacher",
            f"Student laptops: {lan}/join" if lan else
            f"Student laptops: http://<this computer's Wi-Fi address>:{port}/join (set EZHUTHU_ADDRESS to print it)"]


DISK_LOW_MB = 2048
DISK_VERY_LOW_MB = 500


@app.get("/api/storage")
def storage():
    """Free space where the answer papers and recordings are kept. Read-only."""
    if os.environ.get("VERCEL"):
        return {"free_mb": None, "level": "unknown"}  # a small temporary disk per request worker: not the school's laptop
    try:
        free_mb = int(shutil.disk_usage(SESSIONS).free // (1024 * 1024))
    except OSError:
        return {"free_mb": None, "level": "unknown"}
    level = "very_low" if free_mb < DISK_VERY_LOW_MB else ("low" if free_mb < DISK_LOW_MB else "ok")
    return {"free_mb": free_mb, "level": level}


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
    if tts.engine() == "sarvam":
        notes.append(f"Natural voice: Sarvam ({tts.sarvam_voice('ta')}, {tts.sarvam_voice('en')}); "
                     "the local or browser voice if it fails.")
    if tts.engine() is None:
        notes.append("No server Tamil voice (macOS 'say' with Vani, or espeak-ng): using the browser's voice, "
                     "which in Chrome on macOS may not speak Tamil.")
    return {"lan_url": lan_url(request.url.port) if request else None, "in_docker": in_docker(), "paper_builder": PAPER_BUILDER, "tts": tts.mode() or "browser", "stt": "wispr-api" if engines.wispr_enabled() else "browser",
            "inputs": ["wispr-app", "voice"], "claude": engines.claude_enabled(), "notes": notes,
            **({"talk": True} if talk.enabled() else {}), **({"results": True} if results_enabled() else {})}


# ---------------------------------------------------------------- the teacher side
# The teacher page has no password: anyone who can reach this computer (the school Wi-Fi) can open
# it. The answer keys still never go to the student's exam screen.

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
            k = resolve_choice_any(" ".join(answers[i]), *option_texts(q, lang))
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
        d = read_json_safe(p)
        if not isinstance(d, dict) or not isinstance(d.get("questions"), list) or not all(isinstance(q, dict) for q in d["questions"]):
            raise HTTPException(409, "this answer paper's question file is damaged; ask the teacher")
        return d
    return load_paper(load_setup(sid)["paper_id"])


# Teachers build their own papers by dictation (on by default in the product; PAPER_BUILDER=0 hides it).
PAPER_BUILDER = os.environ.get("PAPER_BUILDER", "1").strip() != "0"


@app.get("/api/papers")
def papers():
    out = []
    for folder in (BUILTIN_PAPERS, USER_PAPERS) if PAPER_BUILDER else (BUILTIN_PAPERS,):
        for p in sorted(folder.glob("*.json")):
            d = read_json_safe(p)
            if not (isinstance(d, dict) and isinstance(d.get("title"), str) and isinstance(d.get("questions"), list)
                    and all(isinstance(q, dict) for q in d["questions"])):
                out.append({"id": p.stem, "title": p.stem, "title_en": "", "langs": [], "questions": 0, "minutes": None,
                            "items": 0, "by_teacher": folder == USER_PAPERS, "damaged": True})  # shown as "File damaged"
                continue
            out.append({"id": p.stem, "title": d["title"], "title_en": d.get("title_en", ""),
                        "langs": paper_langs(d),
                        "questions": len(d["questions"]), "minutes": d.get("minutes"),
                        # as the teacher sees them: a match-the-following counts once, not once per pair
                        "items": len({(q.get("match") or {}).get("group", ("q", i)) if q.get("match") else ("q", i)
                                      for i, q in enumerate(d["questions"])}),
                        "by_teacher": folder == USER_PAPERS})
    return out


@app.get("/api/papers/{paper_id}")
def paper(paper_id: str):
    return public_paper(load_paper(paper_id))


class PaperIn(NoLoneSurrogate):
    title: str = Field(..., max_length=200)
    lang: Literal["ta", "en"] = "ta"
    minutes: StrictInt | None = None
    text: str = Field("", max_length=30_000)  # dictated text, or…
    questions: list[dict] | None = Field(None, max_length=60)  # …the typed form (see papers.form_question)
    replace: str | None = Field(None, max_length=60)  # id of a paper built here, to save over it


def _builder():
    if not PAPER_BUILDER:
        raise HTTPException(403, "building papers is switched off on this server (PAPER_BUILDER=0)")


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


class ParseIn(NoLoneSurrogate):
    text: str = Field(..., max_length=60_000)
    lang: Literal["ta", "en"] = "ta"
    kind: Literal["dictation", "paste"] = "dictation"


@app.post("/api/papers/parse")
def parse_into_form(body: ParseIn):
    """Dictated or pasted text, as questions for the form (nothing is saved)."""
    _builder()
    try:
        if body.kind == "paste":
            return import_pasted(body.text, body.lang)
        return {"questions": form_questions(build_paper("x", None, body.text, body.lang)), "notes": []}
    except PaperError as e:
        raise HTTPException(400, str(e))


@app.post("/api/papers/upload")
async def upload_paper(request: Request, lang: Literal["ta", "en"] = "ta", name: str = Query("", max_length=200)):
    """A question paper the teacher already has (.docx, text-based .pdf, .txt), as questions for the
    form (nothing is saved; the file is never written to disk)."""
    _builder()
    data = await request.body()
    if len(data) > UPLOAD_MAX:
        raise HTTPException(413, TOO_BIG)
    try:
        return await run_in_threadpool(read_upload, data, name, lang)  # calls import_pasted
    except PaperError as e:
        raise HTTPException(400, str(e))


@app.post("/api/papers/preview")
def preview_paper(body: PaperIn):
    """What the dictated text becomes, question by question, without saving it."""
    _builder()
    p = _build(body)
    return {"lines": describe(p), "questions": len(p["questions"]), "marks": sum(q["marks"] for q in p["questions"])}


@app.post("/api/papers")
def create_paper(body: PaperIn):
    """Teacher builds a paper from dictated text (one question per line; see app/papers.py)."""
    _builder()
    if body.replace:
        _teacher_paper(body.replace)
    p = _build(body)
    with LOCK:
        pid = save_new_paper(USER_PAPERS, p, replace=body.replace)
    return {"id": pid, "questions": len(p["questions"]), "lines": describe(p)}


@app.get("/api/papers/{paper_id}/source")
def paper_source(paper_id: str, lang: Literal["ta", "en"] | None = None):
    """The dictated text of a paper built here, so the teacher can correct it."""
    _builder()
    mine = re.fullmatch(r"[a-z0-9_-]{1,60}", paper_id or "") and (USER_PAPERS / f"{paper_id}.json").exists()
    # a sample paper can be opened too, but only to make a copy: editing and deleting stay refused
    d = read_json(_teacher_paper(paper_id) if mine else paper_path(paper_id))
    if not mine and lang in paper_langs(d):  # a sample in both languages is copied in the one asked for
        d["lang"] = lang
        d["title"] = (d.get("title_en") or d["title"]) if lang == "en" else d["title"]
    return {"id": paper_id, "title": d["title"], "lang": d.get("lang", "ta"), "minutes": d.get("minutes"),
            "text": d.get("source", ""), "questions": form_questions(d), "sample": not mine}


@app.delete("/api/papers/{paper_id}")
def delete_paper(paper_id: str):
    """Remove a paper built here. Exams already taken on it keep their own copy of the questions."""
    _builder()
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
    cfg = read_json_safe(p)
    if not isinstance(cfg, dict) or not isinstance(cfg.get("token_hash"), str) or "id" not in cfg:
        raise HTTPException(404, "this answer paper's setup file is damaged; ask the teacher")
    return cfg


def hash_token(t: str) -> str:
    return hashlib.sha256(t.encode()).hexdigest()


def authorised(sid: str, x_session_token: str | None) -> dict:
    """Writes need the session token handed out at setup (kept in the student's tab)."""
    cfg = load_setup(sid)
    if not x_session_token or not secrets.compare_digest(hash_token(x_session_token), cfg["token_hash"]):
        raise HTTPException(403, "missing or wrong session token")
    return cfg


def paused_seconds(cfg: dict, now: float | None = None) -> float:
    """Time the teacher stopped the clock for: finished pauses, plus the one still running."""
    total = sum(max(0.0, b - a) for a, b in cfg.get("pauses", []))
    if cfg.get("paused_at"):
        total += max(0.0, (now or time.time()) - cfg["paused_at"])
    return total


def offline_seconds(cfg: dict) -> float:
    """Time the exam computer was off while this exam ran, as the union of the recorded gaps
    (a gap noted twice counts once). Separate from paused_seconds: the teacher did not pause."""
    spans = sorted((float(a), float(b)) for a, b in cfg.get("offline", []) if b > a)
    total, end = 0.0, None
    for a, b in spans:
        if end is None or a > end:
            total += b - a
            end = b
        elif b > end:
            total += b - end
            end = b
    return total


def deadline(cfg: dict):
    if cfg.get("minutes") and cfg.get("started_server"):
        return cfg["started_server"] + cfg["minutes"] * 60 + paused_seconds(cfg) + offline_seconds(cfg)
    return None


def heartbeat_enabled() -> bool:
    return not os.environ.get("VERCEL") and os.environ.get("EZHUTHU_HEARTBEAT") != "0"


def note_offline(since: float, now: float) -> list:
    """The exam computer was off (or asleep) from since to now. Give that time back to every timed
    exam that was running: not paused, not submitted, and not already out of time at since.
    A gap over OFFLINE_MAX_S gives nothing back and is only noted. Returns the ids changed."""
    changed = []
    if now - since <= OFFLINE_MIN_S:
        return changed
    long_gap = now - since > OFFLINE_MAX_S
    with LOCK:
        for d, cfg in list(_setups()):
            if cfg.get("mode") != "exam" or not cfg.get("minutes") or not cfg.get("started_server"):
                continue
            if cfg["started_server"] >= since or cfg.get("paused_at"):
                continue
            sp = d / "session.json"
            if sp.exists() and (read_json_safe(sp) or {}).get("finished"):
                continue
            dl_then = (cfg["started_server"] + cfg["minutes"] * 60 + paused_seconds(cfg, since)
                       + offline_seconds(cfg))
            if dl_then + GRACE_S <= since:
                continue
            if long_gap:
                cfg["offline_long"] = [since, now]
            else:
                cfg.setdefault("offline", []).append([since, now])
            write_json(d / "setup.json", cfg)
            changed.append(cfg["id"])
    return changed


def _beat(now: float):
    """Heartbeat: a gap of over a minute since the last one means the computer was off or asleep."""
    global LAST_BEAT, _BEAT_WROTE
    if not HEARTBEAT_ON:
        return
    with BEAT_LOCK:
        if LAST_BEAT and now - LAST_BEAT > OFFLINE_MIN_S:
            note_offline(LAST_BEAT, now)
        LAST_BEAT = now
        if now - _BEAT_WROTE >= BEAT_S:
            _BEAT_WROTE = now
            try:
                write_json(ALIVE, {"t": now})
            except OSError as e:
                log.warning("Ezhuthu: could not write the heartbeat: %s", e)


def finalize_if_over(cfg: dict):
    """An exam whose time (plus grace) is over is submitted as it stands, even if the student's
    tab was closed and never saved again."""
    dl = deadline(cfg)
    p = session_dir(cfg["id"]) / "session.json"
    if dl and not cfg.get("paused_at") and time.time() > dl + GRACE_S and p.exists():
        s = read_json_safe(p)
        if not isinstance(s, dict) or "answers" not in s:
            return  # a damaged file is never overwritten by a guess
        if not s.get("finished"):
            try:
                paper_ = exam_paper(cfg["id"])
            except HTTPException:
                return  # a damaged paper file: nothing is guessed, the list shows it
            s.update(finished=dl, auto_submitted=True)
            write_json(p, s)
            write_text_atomic(p.parent / "answer_sheet.txt", render_text(paper_, s, load_utterances(cfg["id"])))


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
    if (d / "session.json").exists():
        s_ = read_json_safe(d / "session.json")
        # a damaged file (None) is not read as submitted: the student's next save heals it (lead decision, R53-C3 deferred)
        if isinstance(s_, dict) and s_.get("finished"):
            raise HTTPException(409, "exam already submitted")
    if cfg.get("paused_at"):
        raise HTTPException(423, "the exam is paused by the teacher")
    dl = deadline(cfg)
    if dl and time.time() > dl + GRACE_S:
        raise HTTPException(409, "time is over")


class SetupIn(NoLoneSurrogate):
    paper_id: str
    mode: Literal["exam", "practice"] = "practice"
    input: Literal["wispr-app", "voice"] = "wispr-app"
    readback: Literal["full", "brief"] = "full"
    lang: Literal["ta", "en"] = "ta"
    extra_minutes: int = Field(0, ge=0, le=240)
    student: str = Field("", max_length=80)
    roll: str = Field("", max_length=24)  # roll number, when the teacher types it apart from the name
    talk: bool | None = None  # talk mode for this exam (only with EZHUTHU_TALK=1; on unless the teacher unticks it)


def _who(student: str, roll: str = "", roster=()) -> dict:
    """The name and roll number kept apart for the answer paper (round 57). Nothing is added when there
    is no roll number, so a setup without one stays as before."""
    student, roll = (student or "").strip(), re.sub(r"\s+", " ", roll or "").strip()
    name = student
    if not roll:
        name, roll = lobby.split_roll(student, roster)
    return {"student_name": name, "roll": roll} if roll else {}


def identity(cfg: dict) -> tuple:
    """(name, roll number) of the student of a session; roll is "" when there is none."""
    student = (cfg.get("student") or "").strip()
    if cfg.get("roll"):
        return (cfg["student_name"] if "student_name" in cfg else student), cfg["roll"]  # "" when roll number only
    if cfg.get("sitting"):  # a class list's own "Kumar (2)" is not a roll number
        return lobby.split_roll(student, paren=False)
    return lobby.split_roll(student)


def _create_session(body: "SetupIn", extra: dict | None = None, roster=()) -> tuple:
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
           "created": time.time(), "token_hash": hash_token(token), **_who(body.student, body.roll, roster),
           **(extra or {})}
    if talk.enabled():  # nothing is added with the switch off: the setup file stays as before
        cfg["talk"] = body.talk is not False
    write_json(d / "paper.json", paper_)
    write_json(d / "setup.json", cfg)
    return cfg, token


@app.post("/api/setup")
def setup(body: SetupIn, request: Request):
    """Invigilator (or parent) prepares a session. The student then only speaks.
    Open to anyone on the school network."""
    # per-address limit, so a runaway reload loop cannot fill the disk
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


class ClassIn(NoLoneSurrogate):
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
def list_classes():
    if not CLASSES.exists():
        return []
    out = []
    for f in sorted(CLASSES.glob("*.json")):
        d = read_json_safe(f)
        out.append({"id": f.stem, **d} if isinstance(d, dict) else {"id": f.stem, "name": f.stem, "students": [], "damaged": True})
    return out


@app.post("/api/classes")
def save_class(body: ClassIn):
    cid = slugify(body.name)
    CLASSES.mkdir(exist_ok=True)
    old = CLASSES / f"{cid}.json"
    if old.exists() and read_json(old).get("name", "").casefold() != body.name.strip().casefold() and not body.replace:
        raise HTTPException(409, f"the list “{read_json(old).get('name')}” has almost the same name; choose another name")
    with LOCK:
        write_json(CLASSES / f"{cid}.json", {"name": body.name.strip(), "students": _students(body.students)})
    return {"id": cid}


@app.delete("/api/classes/{cid}")
def delete_class(cid: str):
    p = CLASSES / f"{cid}.json"
    if not re.fullmatch(r"[a-z0-9_-]{1,60}", cid) or not p.exists():
        raise HTTPException(404, "no such class list")
    with LOCK:
        p.unlink()
    return {"ok": True}


class ClassStartIn(NoLoneSurrogate):
    paper_id: str
    mode: Literal["exam", "practice"] = "exam"
    input: Literal["wispr-app", "voice"] = "wispr-app"
    readback: Literal["full", "brief"] = "full"
    lang: Literal["ta", "en"] = "ta"
    extra_minutes: int = Field(0, ge=0, le=240)
    students: list[str] = Field(..., min_length=1, max_length=80)
    class_name: str = Field("", max_length=80)
    talk: bool | None = None


def _new_code() -> str:
    while True:
        c = "".join(secrets.choice(CODE_ABC) for _ in range(8))
        if not (JOINS / f"{c}.json").exists():
            return c


@app.post("/api/class-start")
def class_start(body: ClassStartIn):
    """One session per student, each with a one-time join code for the student's laptop."""
    names = _students(body.students)
    JOINS.mkdir(exist_ok=True)
    sitting = uuid.uuid4().hex[:12]  # every student of this class exam carries it, so the exam stays together
    class_name = re.sub(r"\s+", " ", body.class_name).strip()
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
                                              extra_minutes=body.extra_minutes, student=name, talk=body.talk),
                                     extra={"sitting": sitting, "class_name": class_name}, roster=names)
        with LOCK:
            code = _new_code()
            write_json(JOINS / f"{code}.json", {"sid": cfg["id"], "created": time.time()})
        out.append({"student": name, "id": cfg["id"], "code": f"{code[:4]}-{code[4:]}"})
    return {"sitting": sitting, "sessions": out}


class JoinIn(NoLoneSurrogate):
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
        d = read_json_safe(p)
        p.unlink()  # once only
        if not isinstance(d, dict) or not isinstance(d.get("sid"), str) or not SID.fullmatch(d["sid"]):
            wrong("that exam code file is damaged: ask the teacher for a new code")
        if now - d.get("created", 0) > JOIN_TTL:
            wrong("that code is more than a day old: ask the teacher for a new one")
        cfg = load_setup(d["sid"])
        token = secrets.token_urlsafe(18)
        cfg["token_hash"] = hash_token(token)
        cfg["joined"] = now  # a laptop has taken this paper (so "code not typed yet" differs from "on the laptop")
        write_json(session_dir(d["sid"]) / "setup.json", cfg)
    return {"id": d["sid"], "token": token, "student": cfg.get("student", "")}


@app.post("/api/session/{sid}/new-code")
def new_code(sid: str):
    """A laptop broke or the tab was lost: a new one-time code for the same answer paper."""
    load_setup(sid)
    if (session_dir(sid) / "session.json").exists() and (read_json_safe(session_dir(sid) / "session.json") or {}).get("finished"):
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


SITTING_ID = re.compile(r"^[a-f0-9]{12}$")


def _open_codes() -> dict:
    """{session id: "ABCD-EFGH"} for every exam code not used yet (and not a day old). Read once per request."""
    out = {}
    if not JOINS.exists():
        return out
    now = time.time()
    for f in JOINS.glob("*.json"):
        try:
            d = read_json(f)
            if now - d["created"] > JOIN_TTL or not SID.fullmatch(d["sid"]):
                continue
            c = f.stem
            if re.fullmatch(f"[{CODE_ABC}]{{8}}", c):
                out[d["sid"]] = f"{c[:4]}-{c[4:]}"
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return out


def _setups():
    """(folder, setup) of every readable exam setup, oldest first. A damaged one is skipped."""
    for d in sorted(SESSIONS.iterdir(), key=_mtime):
        if not (d / "setup.json").exists():
            continue
        cfg = read_json_safe(d / "setup.json")
        if isinstance(cfg, dict) and "id" in cfg:
            yield d, cfg


def _sitting_cfgs(sitting: str) -> list:
    """The setups of one class exam in class order; 400 for a malformed id, 404 for one we do not have."""
    if not SITTING_ID.fullmatch(sitting or ""):
        raise HTTPException(400, "that is not a class exam id")
    got = sorted((c for _d, c in _setups() if c.get("sitting") == sitting), key=lambda c: c.get("created", 0))
    if not got:
        raise HTTPException(404, "no such class exam")
    return got


def _paper_title(cfg: dict) -> str:
    try:
        p_ = exam_paper(cfg["id"])
        return (p_.get("title_en") if cfg.get("lang") == "en" else None) or p_.get("title", cfg.get("paper_id"))
    except HTTPException:
        return cfg.get("paper_id") or ""


@app.get("/api/sittings")
def list_sittings():
    """Class exams, newest first (at most 50), each with how far the class has got."""
    groups: dict = {}
    for _d, cfg in _setups():
        if cfg.get("sitting") and SITTING_ID.fullmatch(str(cfg["sitting"])):
            groups.setdefault(cfg["sitting"], []).append(cfg)
    order = sorted(groups.items(), key=lambda kv: min(c.get("created", 0) for c in kv[1]), reverse=True)[:50]
    out = []
    for sid_, cfgs in order:
        first = min(cfgs, key=lambda c: c.get("created", 0))
        writing = submitted = to_mark = 0
        for cfg in cfgs:
            d = session_dir(cfg["id"])
            with LOCK:
                finalize_if_over(cfg)
            s = read_json_safe(d / "session.json") if (d / "session.json").exists() else None
            if not isinstance(s, dict) or "answers" not in s:
                continue
            if not s.get("finished"):
                writing += 1
                continue
            submitted += 1
            try:
                if final_marks(cfg["id"], exam_paper(cfg["id"]), s["answers"], cfg.get("lang", "ta"))["to_mark"]:
                    to_mark += 1
            except HTTPException:
                pass
        out.append({"id": sid_, "class_name": first.get("class_name", ""), "paper_id": first.get("paper_id"),
                    "title": _paper_title(first), "lang": first.get("lang", "ta"), "mode": first.get("mode"),
                    "created": first.get("created", 0), "students": len(cfgs),
                    "joined": sum(1 for c in cfgs if c.get("joined")),
                    "writing": writing, "submitted": submitted, "to_mark": to_mark})
    return out


@app.get("/api/sittings/{sitting}/codes")
def sitting_codes(sitting: str):
    """The exam codes of this class exam that nobody has typed yet, in class order."""
    cfgs = _sitting_cfgs(sitting)
    codes = _open_codes()
    return [{"student": c.get("student", ""), "code": codes[c["id"]]} for c in cfgs if c["id"] in codes]


def _set_pause(sid: str, pause: bool) -> dict:
    """The invigilator stops the exam clock (a student is unwell, a power cut, a fire drill) and
    starts it again. While paused nothing can be written, and no time is lost."""
    with LOCK:
        cfg = load_setup(sid)
        if cfg.get("mode") != "exam" or not cfg.get("minutes"):
            raise HTTPException(409, "only a timed exam can be paused")
        sp = session_dir(sid) / "session.json"
        finalize_if_over(cfg)
        if sp.exists() and (read_json_safe(sp) or {}).get("finished"):
            raise HTTPException(409, "this exam was already submitted")
        if not cfg.get("started_server"):
            raise HTTPException(409, "this exam has not started yet, so its clock is not running")
        now = time.time()
        if pause and not cfg.get("paused_at"):
            dl = deadline(cfg)
            if dl and now > dl:
                raise HTTPException(409, "this exam's time is already over")
            cfg["paused_at"] = now
        elif not pause and cfg.get("paused_at"):
            cfg["pauses"] = cfg.get("pauses", []) + [[cfg["paused_at"], now]]
            cfg.pop("paused_at")
        write_json(session_dir(sid) / "setup.json", cfg)
        dl = deadline(cfg)
    return {"paused": bool(cfg.get("paused_at")), "seconds_left": max(0, round(dl - now)) if dl else None}


@app.post("/api/session/{sid}/pause")
def pause_exam(sid: str):
    return _set_pause(sid, True)


@app.post("/api/session/{sid}/resume")
def resume_exam(sid: str):
    return _set_pause(sid, False)


# ---------------------------------------------------------------- the exam list (round 56)
# The teacher publishes an exam; the student's laptop lists every open exam at /exams, in the exam's
# own language. The student picks one by voice or by its number, checks in with their name or roll
# number (matched against the teacher's list when there is one), hears a sound check and the
# instructions, says "start", and the exam page opens. Each check-in makes an ordinary session
# that carries the exam's id as its class-exam id, so the teacher follows it like a class exam.
EXAMS = SESSIONS / "_exams"
EXAM_ID = re.compile(r"^[a-f0-9]{12}$")
LOBBY_STAGES = ("joined", "ready", "started")  # where a checked-in student is, before the exam page writes
EXAM_LIST_MAX = 9  # one number key each


class ExamIn(NoLoneSurrogate):
    paper_id: str
    mode: Literal["exam", "practice"] = "exam"
    input: Literal["wispr-app", "voice"] = "wispr-app"
    readback: Literal["full", "brief"] = "full"
    lang: Literal["ta", "en"] = "ta"
    extra_minutes: int = Field(0, ge=0, le=240)
    talk: bool | None = None
    students: list[str] = Field(default_factory=list, max_length=200)  # empty: anyone can check in by name
    class_name: str = Field("", max_length=80)


def _exam_file(eid: str) -> Path:
    if not EXAM_ID.fullmatch(eid or ""):
        raise HTTPException(404, "no such exam")
    return EXAMS / f"{eid}.json"


def _load_exam(eid: str) -> dict:
    p = _exam_file(eid)
    d = read_json_safe(p) if p.exists() else None
    if not isinstance(d, dict) or d.get("id") != eid:
        raise HTTPException(404, "no such exam")
    return d


def _all_exams() -> list:
    if not EXAMS.exists():
        return []
    out = []
    for f in EXAMS.glob("*.json"):
        d = read_json_safe(f)
        if isinstance(d, dict) and EXAM_ID.fullmatch(str(d.get("id", ""))) and f.stem == d["id"]:
            out.append(d)
    return sorted(out, key=lambda d: (d.get("created", 0), d["id"]))


def _exam_facts(ex: dict) -> dict | None:
    """What a student hears about the exam before picking it, from the paper as it is now. None if
    the paper was deleted or no longer has the exam's language."""
    try:
        p_ = load_paper(ex["paper_id"])
    except HTTPException:
        return None
    if ex.get("lang") not in paper_langs(p_):
        return None
    lang = ex.get("lang", "ta")
    marks = 0
    for q in p_["questions"]:
        m = q.get("marks", 1)
        marks += m if isinstance(m, (int, float)) and not isinstance(m, bool) else 0
    minutes = (p_["minutes"] + ex.get("extra_minutes", 0)) if ex.get("mode") == "exam" and p_.get("minutes") else None
    return {"title": (p_.get("title_en") if lang == "en" else None) or p_.get("title", ex["paper_id"]),
            "questions": len(p_["questions"]), "marks": int(marks) if float(marks).is_integer() else marks, "minutes": minutes}


def _exam_sessions(eid: str) -> list:
    return [(d, cfg) for d, cfg in _setups() if cfg.get("exam") == eid and cfg.get("sitting") == eid]


def _exam_stage(d: Path, cfg: dict) -> str:
    """joined / ready / started (checked in, not yet writing), writing, or submitted."""
    s = read_json_safe(d / "session.json") if (d / "session.json").exists() else None
    if isinstance(s, dict) and "answers" in s:
        return "submitted" if s.get("finished") else "writing"
    st = cfg.get("lobby")
    return st if st in LOBBY_STAGES else "joined"


def _taken(eid: str, name: str):
    """The session of this student in this exam that has already started, if any; and the ones that
    only checked in (a reload of the exam list before saying "start"), which a new check-in replaces."""
    started, waiting = None, []
    for d, cfg in _exam_sessions(eid):
        if not lobby.same_student(cfg.get("student", ""), name):
            continue
        if (d / "session.json").exists() or cfg.get("started_server") or cfg.get("lobby") == "started":
            started = cfg
        else:
            waiting.append(d)
    return started, waiting


@app.post("/api/exams")
def publish_exam(body: ExamIn):
    """The teacher puts an exam on the students' list. Open like the rest of the teacher page."""
    p_ = load_paper(body.paper_id)
    if body.lang not in paper_langs(p_):
        raise HTTPException(400, f"this paper has no {'English' if body.lang == 'en' else 'Tamil'} text")
    roster = _students(body.students) if any(str(n).strip() for n in body.students) else []
    with LOCK:
        if sum(1 for e in _all_exams() if e.get("open")) >= EXAM_LIST_MAX:
            raise HTTPException(409, f"the list already has {EXAM_LIST_MAX} open exams; close one first")
        EXAMS.mkdir(parents=True, exist_ok=True)
        eid = uuid.uuid4().hex[:12]
        ex = {"id": eid, "paper_id": body.paper_id, "mode": body.mode, "input": body.input, "readback": body.readback,
              "lang": body.lang, "extra_minutes": body.extra_minutes, "talk": body.talk, "students": roster,
              "class_name": re.sub(r"\s+", " ", body.class_name).strip(), "created": time.time(), "open": True}
        write_json(_exam_file(eid), ex)
    return {**ex, **(_exam_facts(ex) or {})}


@app.get("/api/exams")
def list_exams(all: bool = False):
    """Without all: the open exams a student can pick, oldest first, numbered in that order (no class
    list names: a sighted classmate could read them). With all: every exam, with how far each
    student has got, for the teacher."""
    out = []
    for ex in _all_exams():
        facts = _exam_facts(ex)
        if not all:
            if not ex.get("open") or not facts:
                continue
            out.append({"id": ex["id"], "lang": ex.get("lang", "ta"), "mode": ex.get("mode"), "input": ex.get("input"),
                        "on_list": bool(ex.get("students")), **facts})
            if len(out) >= EXAM_LIST_MAX:
                break
            continue
        count = {"joined": 0, "ready": 0, "started": 0, "writing": 0, "submitted": 0}
        for d, cfg in _exam_sessions(ex["id"]):
            count[_exam_stage(d, cfg)] += 1
        out.append({**ex, **(facts or {"title": ex["paper_id"], "missing": True}), "count": count})
    return out


class ExamOpenIn(NoLoneSurrogate):
    open: bool


@app.post("/api/exams/{eid}/open")
def open_exam(eid: str, body: ExamOpenIn):
    """Close an exam (no new check-ins; students already writing carry on) or open it again."""
    with LOCK:
        ex = _load_exam(eid)
        if body.open and not ex.get("open") and sum(1 for e in _all_exams() if e.get("open")) >= EXAM_LIST_MAX:
            raise HTTPException(409, f"the list already has {EXAM_LIST_MAX} open exams; close one first")
        ex["open"] = body.open
        write_json(_exam_file(eid), ex)
    return {"id": eid, "open": ex["open"]}


@app.delete("/api/exams/{eid}")
def remove_exam(eid: str):
    """Takes the exam off the list for good. Its answer papers stay."""
    with LOCK:
        _load_exam(eid)
        _exam_file(eid).unlink()
    return {"ok": True}


class CheckIn(NoLoneSurrogate):
    said: str = Field(..., max_length=200)


def _checkin(ex: dict, said: str) -> dict:
    """Roll number only (owner's decision, 13 Dec): the student says their roll number, never a name.
    With a class list, the entry carrying that number; without one, the number itself."""
    heard = lobby.clean_said(said)
    roll = lobby.roll_in(said)
    on_list = bool(ex.get("students"))
    if not roll:
        return {"name": None, "roll": None, "heard": heard, "on_list": on_list, "taken": False}
    name = lobby.roster_by_roll(roll, ex["students"]) if on_list else roll
    if not name:
        return {"name": None, "roll": roll, "heard": roll, "on_list": True, "taken": False}
    started, _ = _taken(ex["id"], name)
    return {"name": name, "roll": roll, "heard": heard, "on_list": on_list, "taken": bool(started)}


@app.post("/api/exams/{eid}/checkin")
def exam_checkin(eid: str, body: CheckIn):
    """Who the student is, from the roll number they said: the entry on the teacher's list with that
    number, or the number itself when the exam has no list. Nothing is written."""
    ex = _load_exam(eid)
    if not ex.get("open"):
        raise HTTPException(409, "this exam is closed; ask your teacher")
    return _checkin(ex, body.said)


class JoinExamIn(NoLoneSurrogate):
    student: str = Field(..., min_length=1, max_length=80)


@app.post("/api/exams/{eid}/join")
def exam_join(eid: str, body: JoinExamIn, request: Request):
    """The student said yes to their name: a session for them, not started (the clock starts when the
    exam page writes, after the sound check and "start")."""
    now, who = time.time(), request.client.host if request.client else "?"
    recent = [t for t in SETUPS.get(who, []) if now - t < 60]
    if len(recent) >= 120:
        raise HTTPException(429, "too many new sessions; try again in a minute")
    SETUPS[who] = recent + [now]
    ex = _load_exam(eid)
    if not ex.get("open"):
        raise HTTPException(409, "this exam is closed; ask your teacher")
    name = re.sub(r"\s+", " ", body.student).strip()[:74]
    if ex.get("students"):
        if not any(lobby.same_student(n, name) for n in ex["students"]):
            raise HTTPException(403, "that name is not on this exam's class list")
        name = next(n for n in ex["students"] if lobby.same_student(n, name))
    if not re.search(r"\w", name):
        raise HTTPException(400, "say your roll number")
    with LOCK:
        started, waiting = _taken(eid, name)
        if started:
            raise HTTPException(409, "you have already started this exam; ask your teacher")
        for d in waiting:  # an earlier check-in that never started: this one replaces it
            if SID.fullmatch(d.name) and not (d / "session.json").exists():
                shutil.rmtree(d, ignore_errors=True)
        cfg, token = _create_session(SetupIn(paper_id=ex["paper_id"], mode=ex["mode"], input=ex["input"],
                                             readback=ex["readback"], lang=ex["lang"],
                                             extra_minutes=ex.get("extra_minutes", 0), student=name,
                                             talk=ex.get("talk")),
                                     extra={"sitting": eid, "exam": eid, "class_name": ex.get("class_name") or "Exam list",
                                            "lobby": "joined", "lobby_at": {"joined": time.time()}},
                                     roster=ex.get("students") or ())
    return {**public(cfg), "token": token}


class LobbyIn(NoLoneSurrogate):
    stage: Literal["ready", "started"]


@app.post("/api/session/{sid}/lobby")
def lobby_stage(sid: str, body: LobbyIn, x_session_token: str | None = Header(None)):
    """The exam list tells the teacher where a checked-in student is: ready (heard the sound check and
    the instructions) or started (said start; the exam page is opening). Never starts the clock."""
    with LOCK:
        cfg = authorised(sid, x_session_token)
        cur = cfg.get("lobby")
        if cur not in LOBBY_STAGES:
            raise HTTPException(409, "this exam did not start from the exam list")
        if LOBBY_STAGES.index(body.stage) > LOBBY_STAGES.index(cur):
            cfg["lobby"] = body.stage
            cfg["lobby_at"] = {**(cfg.get("lobby_at") or {}), body.stage: time.time()}
            write_json(session_dir(sid) / "setup.json", cfg)
    return {"stage": cfg["lobby"]}


def exams_open() -> bool:
    return any(e.get("open") and _exam_facts(e) for e in _all_exams())


@app.get("/exams", response_class=HTMLResponse)
def exams_page():
    return _versioned("exams.html")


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
    out["paused"] = bool(cfg.get("paused_at"))
    out["offline_s"] = round(offline_seconds(cfg))
    out["offline_long"] = bool(cfg.get("offline_long"))
    fp = session_dir(sid) / "focus.json"
    if fp.exists():
        out["away"] = read_json_safe(fp) or {"left": 0, "seconds": 0}
    p = session_dir(sid) / "session.json"
    s = read_json_safe(p) if p.exists() else None  # a damaged file counts as missing: the student starts that paper again
    if s:
        out.update({k: s[k] for k in ("answers", "events", "finished", "q") if k in s})
        if "answers" in s:
            out["choices"] = choices_for(exam_paper(sid), s["answers"], cfg.get("lang", "ta"))
    return out


@app.get("/api/session/{sid}/clock")
def session_clock(sid: str, x_session_token: str | None = Header(None)):
    """A light check the student's tab makes every few seconds during a timed exam: is the
    exam paused by the teacher, and how much time is left on the server's clock."""
    cfg = authorised(sid, x_session_token)
    SEEN[sid] = time.time()
    with LOCK:
        finalize_if_over(cfg)
    dl = deadline(cfg)
    sp = session_dir(sid) / "session.json"
    return {"paused": bool(cfg.get("paused_at")), "seconds_left": max(0, round(dl - time.time())) if dl else None,
            "offline_s": round(offline_seconds(cfg)), "offline_long": bool(cfg.get("offline_long")),
            "finished": bool(sp.exists() and (read_json_safe(sp) or {}).get("finished"))}


@app.post("/api/session/{sid}/screen")
def screen_answers(sid: str, x_session_token: str | None = Header(None)):
    """Before the student submits: the written sentences (long answers and blanks) that look like
    talk to the app, as [{q, n, text}] with q and n counted from 1. Rules first; with a Groq key
    the same sentences are also checked by the model. Nothing is changed here."""
    cfg = authorised(sid, x_session_token)
    sp = session_dir(sid) / "session.json"
    s = read_json_safe(sp) if sp.exists() else None
    if not isinstance(s, dict) or s.get("finished") or not isinstance(s.get("answers"), list):
        return []
    lang = cfg.get("lang", "ta")
    try:
        qs = exam_paper(sid)["questions"]
    except HTTPException:
        return []
    cand = []  # (q, n, text, question text)
    for qi, q in enumerate(qs):
        a = s["answers"][qi] if qi < len(s["answers"]) and isinstance(s["answers"][qi], list) else []
        if q.get("type") != "choose":  # every written answer: blanks, short and long (short was missed: owner's exam, 12 Dec)
            qt = q_text(q, lang) + " " + q_text(q, "en" if lang != "en" else "ta")
            cand += [(qi + 1, n + 1, t, qt) for n, t in enumerate(a) if isinstance(t, str) and t.strip()]
    flagged = {i for i, c in enumerate(cand) if looks_like_talk(c[2], lang, c[3])}
    fixes = {}  # index into cand -> (heard word, probable word): a word the speech engine heard wrongly
    if engines.groq_enabled() and cand:
        mis = [i for i, c in enumerate(cand) if lang == "en" and i not in flagged and len(c[2].split()) <= 14
               and qs[c[0] - 1].get("type") in ("blank", "short")]
        with ThreadPoolExecutor(max_workers=2) as ex:  # both checks at once: the student is waiting
            f1 = ex.submit(engines.groq_screen, [c[2] for c in cand], lang)
            f2 = ex.submit(engines.groq_mishear, [{"question": q_text(qs[cand[i][0] - 1], "en"), "answer": cand[i][2]}
                                                  for i in mis]) if mis else None
            extra = f1.result()
            guess = f2.result() if f2 else None
        if extra:
            flagged |= {i for i in extra if i < len(cand) and not repeats_question(cand[i][2], cand[i][3])}
        for k, heard, alt in guess or []:
            i = mis[k]
            # the model only proposes; the word must really sound like what was heard and be in the answer
            if (i not in flagged and sounds_like(heard, alt)
                    and re.search(rf"(?<![A-Za-z]){re.escape(heard)}(?![A-Za-z])", cand[i][2], re.I)):
                fixes[i] = (heard, alt)
    out = [{"q": cand[i][0], "n": cand[i][1], "text": cand[i][2]} for i in sorted(flagged)]
    out += [{"q": cand[i][0], "n": cand[i][1], "text": cand[i][2], "kind": "mishear", "heard": h, "alt": a}
            for i, (h, a) in sorted(fixes.items())]
    return out


class FocusIn(NoLoneSurrogate):
    left: int = Field(..., ge=0, le=100_000)
    seconds: float = Field(..., ge=0, le=1_000_000)


@app.post("/api/session/{sid}/focus")
def exam_window(sid: str, body: FocusIn, x_session_token: str | None = Header(None)):
    """How often the student's tab left the exam screen (another window or tab came to the
    front), and for how long in all. An invigilator would see this; the teacher reads it on the
    answer paper. Counts only ever go up, so a tab cannot wipe what it reported before."""
    with LOCK:
        authorised(sid, x_session_token)
        sp = session_dir(sid) / "session.json"
        done = (read_json_safe(sp) or {}).get("finished") if sp.exists() else None
        if done and time.time() > done + 300:  # a switch still open at the end is reported just after it
            raise HTTPException(409, "exam already submitted")
        fp = session_dir(sid) / "focus.json"
        old = (read_json_safe(fp) if fp.exists() else None) or {"left": 0, "seconds": 0}
        if not isinstance(old.get("left"), int) or not isinstance(old.get("seconds"), (int, float)):
            old = {"left": 0, "seconds": 0}
        new = {"left": max(old["left"], body.left), "seconds": round(max(old["seconds"], body.seconds), 1)}
        write_json(fp, new)
    return new


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _span(secs: float) -> str:
    secs = round(secs)
    return _plural(secs, "second", "seconds") if secs < 90 else _plural(round(secs / 60), "minute", "minutes")


def _merged_spans(spans) -> list:
    """The recorded gaps as sorted, non-overlapping (start, end) pairs."""
    out = []
    for a, b in sorted((float(a), float(b)) for a, b in spans if b > a):
        if out and a <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def exam_record(sid: str) -> list:
    """Plain lines for the answer paper: pauses by the teacher, and whether the student stayed on
    the exam screen. Information for the teacher, not an accusation."""
    cfg = load_setup(sid)
    out = []
    pauses = list(cfg.get("pauses", [])) + ([[cfg["paused_at"], time.time()]] if cfg.get("paused_at") else [])
    if pauses:
        n = len(pauses)
        out.append(f"The teacher paused this exam {'once' if n == 1 else ('twice' if n == 2 else f'{n} times')} "
                   f"({_span(paused_seconds(cfg))} in all). The clock was stopped, so no time was lost."
                   + (" It is paused now." if cfg.get("paused_at") else ""))
    off = offline_seconds(cfg)
    if off:
        spans = _merged_spans(cfg.get("offline", []))
        hm = lambda t: time.strftime("%H:%M", time.localtime(t))
        if len(spans) <= 1:
            a0, b0 = (spans[0] if spans else (0, 0))
            out.append(f"The exam computer was off from {hm(a0)} to {hm(b0)} "
                       f"({_span(off)}). That time was added to the exam, so no time was lost.")
        else:
            n = len(spans)
            ranges = ", ".join(f"{hm(a)} to {hm(b)}" for a, b in spans)
            out.append(f"The exam computer was off {'twice' if n == 2 else f'{n} times'} "
                       f"({ranges}; {_span(off)} in all). That time was added to the exam, so no time was lost.")
    if cfg.get("offline_long"):
        a, b = cfg["offline_long"]
        out.append(f"The exam computer was off from {time.strftime('%H:%M', time.localtime(a))} to "
                   f"{time.strftime('%H:%M', time.localtime(b))} (more than 3 hours). No time was added.")
    fp = session_dir(sid) / "focus.json"
    if cfg.get("mode") == "exam" and fp.exists():  # older papers and tabs that never reported: nothing said
        f = read_json_safe(fp) or {"left": 0, "seconds": 0}
        if f["left"]:
            out.append(f"Exam screen: the student's laptop showed another window or tab "
                       f"{'once' if f['left'] == 1 else _plural(f['left'], 'time', 'times')} "
                       f"(about {_span(f['seconds'])} in all). This can be innocent, such as a screen reader "
                       f"or a pop-up, so ask the invigilator if it matters.")
        else:
            out.append("Exam screen: the student's laptop reported no switch away from the exam.")
    return out


@app.get("/api/sessions")
def sessions(response: Response, q: str = Query("", max_length=80), limit: int = Query(200, ge=1, le=1000),
             sitting: str = Query("", max_length=12)):
    """Answer papers, newest first. q finds a student by name or roll number among ALL papers
    (not only the newest page); sitting shows one class exam; X-Total-Count says how many match."""
    rows = []
    needle = q.strip().lower()
    if sitting and not SITTING_ID.fullmatch(sitting):
        raise HTTPException(400, "that is not a class exam id")
    codes = _open_codes()
    total = 0
    for d in sorted(SESSIONS.iterdir(), key=_mtime, reverse=True):
        if not (d / "setup.json").exists():
            continue
        cfg = read_json_safe(d / "setup.json")
        if not isinstance(cfg, dict) or "mode" not in cfg:
            if not needle and not sitting and SID.fullmatch(d.name):  # a damaged setup: shown so the teacher can save a backup or delete it
                total += 1
                if len(rows) < limit:
                    rows.append({"id": d.name, "damaged": True, "created": _mtime(d / "setup.json")})
            continue
        if needle and needle not in (cfg.get("student") or "").lower():
            continue
        if sitting and cfg.get("sitting") != sitting:
            continue
        if cfg["mode"] == "practice" and not (d / "session.json").exists() and not cfg.get("lobby"):
            continue  # a practice tab never used (one checked in from the exam list is shown)
        total += 1
        if len(rows) >= limit:
            continue  # counted, not built
        with LOCK:
            finalize_if_over(cfg)
        if cfg["mode"] == "practice" and not (d / "session.json").exists() and not cfg.get("lobby"):
            continue  # a practice tab that was opened but never used
        row = {k: cfg.get(k) for k in ("id", "paper_id", "mode", "input", "minutes", "student", "created")}
        nm_, roll_ = identity(cfg)
        if roll_:
            row.update(name=nm_, roll=roll_)
        row["paused"] = bool(cfg.get("paused_at"))
        pid_ = cfg.get("paper_id") or ""
        if not any((f / f"{pid_}.json").exists() for f in (BUILTIN_PAPERS, USER_PAPERS)):
            row["title"] = _paper_title(cfg)  # the paper was deleted: its title is still in this answer paper's own copy
        row.update(sitting=cfg.get("sitting"), class_name=cfg.get("class_name", ""), joined=bool(cfg.get("joined")),
                   code=codes.get(cfg["id"]), lang=cfg.get("lang", "ta"))  # lang too before the paper is started
        if (d / "focus.json").exists():
            row["left_screen"] = (read_json_safe(d / "focus.json") or {}).get("left", 0)
        row["started"] = bool(cfg.get("started_server"))
        if cfg.get("lobby") in LOBBY_STAGES:  # checked in from the exam list: joined, ready or started
            row["lobby"] = cfg["lobby"]
        if cfg.get("talk"):  # how the student used talk mode: counts only, never what was said
            said = load_talk(cfg["id"])
            row["talk"] = {"asked": len(said), "refused": sum(1 for e in said if e.get("kind") == "refused")}
        if results_enabled() and (d / "feedback.json").exists():
            fb = load_feedback(cfg["id"])
            if fb["released"]:
                row["results_code"] = _fmt_code(fb["code"])
        seen = SEEN.get(cfg["id"])
        row["seen_ago"] = round(time.time() - seen) if seen else None
        spoke = _mtime(d / "utterances.jsonl")  # a stat only: the file is never read here, so no answer text leaves
        row["spoke_ago"] = max(0, round(time.time() - spoke)) if spoke else None
        row["q"] = None
        row["seconds_left"] = None
        s = read_json_safe(d / "session.json") if (d / "session.json").exists() else None
        if (d / "session.json").exists() and (not isinstance(s, dict) or "answers" not in s or "integrity" not in s):
            row["damaged"] = True
        elif s:
            row.update({"finished": s.get("finished"), "integrity": s["integrity"]["ok"],
                        "answered": sum(1 for a in s["answers"] if a), "total": len(s["answers"]),
                        "lang": cfg.get("lang", "ta")})
            q_ = s.get("q")
            row["q"] = q_ if isinstance(q_, int) and not isinstance(q_, bool) and q_ >= 0 else None
            try:
                mk = mark_objective(exam_paper(cfg["id"]), s["answers"], cfg.get("lang", "ta"))
                if mk["possible"]:
                    row["objective"] = f'{mk["got"]}/{mk["possible"]}' + (f' +{mk["unsure"]}?' if mk["unsure"] else '')
                if s.get("finished"):
                    fm = final_marks(cfg["id"], exam_paper(cfg["id"]), s["answers"], cfg.get("lang", "ta"))
                    row["marks"] = f'{num(fm["total"])}/{fm["out_of"]}'
                    row["to_mark"] = fm["to_mark"]
            except HTTPException:
                row["damaged"] = True  # its question or marks file is damaged
        dl = deadline(cfg)
        if dl and not row.get("finished"):  # deadline() already pushes out by the pause still running, so this holds still while paused
            row["seconds_left"] = max(0, round(dl - time.time()))
        rows.append(row)
    response.headers["X-Total-Count"] = str(total)
    return rows


def _csv_cell(v) -> str:
    v = "" if v is None else str(v)
    if v[:1] in ("=", "+", "-", "@", "\t", "\r"):
        v = "'" + v  # a spreadsheet must never run a student's name as a formula
    return v


def _mark_rows(paper_id: str = "", sitting: str = ""):
    """The class mark list as data: (rows, missing, nq). rows are the submitted papers as
    (setup, saved session, paper, marks); missing are (setup, why) for students of a timed exam with
    nothing submitted; nq is the most questions on any paper. Oldest first."""
    rows, nq, missing = [], 0, []
    for d, cfg in _setups():  # a damaged setup is left out: the teacher sees it in the list
        if paper_id and cfg.get("paper_id") != paper_id:
            continue
        if sitting and cfg.get("sitting") != sitting:
            continue
        with LOCK:
            finalize_if_over(cfg)
        has_file = (d / "session.json").exists()
        s = read_json_safe(d / "session.json") if has_file else None
        if has_file and (not isinstance(s, dict) or "answers" not in s or "integrity" not in s):
            missing.append((cfg, "the saved file is damaged: check the backup"))
            continue
        if not s or not s.get("finished"):
            if cfg.get("mode") == "exam":  # a student of the class with no submitted paper is still listed
                said = utterances_path(cfg["id"]).exists()
                missing.append((cfg, "not submitted yet" if s else
                                "spoke, but nothing was saved (see the server's record)" if said else "not started"))
            continue
        try:
            paper_ = exam_paper(cfg["id"])
        except HTTPException:
            missing.append((cfg, "the question file is damaged: check the backup"))
            continue
        if grades_damaged(cfg["id"]):
            missing.append((cfg, "the marks file is damaged: check the backup"))
            continue
        fm = final_marks(cfg["id"], paper_, s["answers"], cfg.get("lang", "ta"))
        nq = max(nq, len(paper_["questions"]))
        rows.append((cfg, s, paper_, fm))
    return rows, missing, nq


@app.get("/api/marks.csv")
def marks_csv(paper_id: str = Query("", max_length=60), sitting: str = Query("", max_length=12)):
    """The class mark list for a spreadsheet: one row per submitted paper. For one paper or one class
    exam, one column per question too. Opens in Excel / LibreOffice / Google Sheets (UTF-8, Tamil names kept)."""
    import csv
    import io
    first = _sitting_cfgs(sitting)[0] if sitting else None
    rows, missing, nq = _mark_rows(paper_id, sitting)
    per_q = bool(paper_id or sitting)
    out = io.StringIO()
    w = csv.writer(out)
    head = ["Student", "Started", "Paper", "Kind", "Answers verified"]
    if per_q:
        head += [f"Q{i + 1}" for i in range(nq)]
    w.writerow(head + ["Total", "Out of", "Answers still to mark"])
    for cfg, s, paper_, fm in rows:
        title = (paper_.get("title_en") if cfg.get("lang") == "en" else None) or paper_.get("title", cfg.get("paper_id"))
        line = [cfg.get("student") or "", fmt_time(s.get("started_server")), title,
                "Timed exam" if cfg.get("mode") == "exam" else "Practice", "yes" if s["integrity"]["ok"] else "NO: check this paper"]
        if per_q:
            line += [num(fm["per"][i][0]) if i in fm["per"] else "" for i in range(nq)]
        w.writerow([_csv_cell(x) for x in line + [num(fm["total"]), fm["out_of"], fm["to_mark"]]])
    for cfg, status in missing:
        w.writerow([_csv_cell(x) for x in [cfg.get("student") or "", "", _paper_title(cfg), cfg.get("mode"), status]
                    + ([""] * nq if per_q else []) + ["", "", ""]])
    if first:
        cls = slugify(first["class_name"]) if first.get("class_name") else "class"
        name = f"marks_{cls}_{time.strftime('%Y-%m-%d', time.localtime(first.get('created', time.time())))}.csv"
    else:
        name = f"marks_{paper_id or 'all'}.csv"
    from urllib.parse import quote
    ascii_name = re.sub(r"[^A-Za-z0-9._-]+", "_", name) or "marks.csv"
    disp = f'attachment; filename="{ascii_name}"' + (f"; filename*=UTF-8''{quote(name, safe='')}" if ascii_name != name else "")
    return Response("\ufeff" + out.getvalue(), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": disp})


@app.get("/api/export.zip")
def export_all(days: int = Query(0, ge=0, le=3650)):
    """A school's backup: every exam session (setup, answers, audit log, the server's record of
    every word, the text answer sheet and the student's recordings) in one ZIP; days=N keeps only
    the last N days. Written to a temporary file and streamed, so hundreds of recordings never sit
    in memory. Session keys are never included."""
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
            cfg = read_json_safe(d / "setup.json")
            if not isinstance(cfg, dict):  # damaged: copy every other file, never the raw setup (it holds the key hash)
                if SID.fullmatch(d.name):
                    for f in sorted(d.rglob("*")):
                        if f.is_file() and f.name != "setup.json" and not f.name.endswith(".tmp"):
                            z.write(f, f"damaged_{d.name}/{f.relative_to(d).as_posix()}",
                                    compress_type=zipfile.ZIP_STORED if f.suffix == ".wav" else zipfile.ZIP_DEFLATED)
                continue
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
def delete_session(sid: str):
    """Permanently delete one paper: answers, the audit record and the student's recordings.
    Schools keep children's voice recordings only as long as they need them."""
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
    # bytes split on "\n" only (U+2028 / U+0085 may sit inside a record); a record torn inside a letter decodes with U+FFFD
    for raw_line in p.read_bytes().split(b"\n"):
        line = raw_line.decode("utf-8", errors="replace")
        if line.strip():
            try:
                u = json.loads(line)
                out[u["uid"]] = u
            except (ValueError, KeyError, TypeError):
                log.warning("skipped a damaged line in %s", p)  # a crash mid-write must not lock the student out
    return out


class TextIn(NoLoneSurrogate):
    text: str = Field(..., max_length=TEXT_MAX)
    n_sentences: int = 0
    state: str = "answer"
    question: str = Field("", max_length=4000)  # the exam question, as context for the model (cut to 400 below)
    pending: str = Field("", max_length=300)  # the yes/no question being answered, if any
    action: str = Field("", max_length=20)  # what a pending yes/no question is about
    lang: Literal["ta", "en"] = "ta"  # exam language
    qtype: Literal["blank", "choose", "short", "long"] = "short"  # the current question's type
    options: list[str] = Field(default_factory=list, max_length=6)  # its options, for "choose"
    alt_options: list[str] = Field(default_factory=list, max_length=6)  # the same options in the other language, if any
    terms: list[str] = Field(default_factory=list, max_length=40)  # a blank's expected words and key terms
    session_id: str | None = Field(None, max_length=40)  # with qi: the server looks the blank's words up itself
    qi: int | None = Field(None, ge=0, le=100)


class CleanIn(NoLoneSurrogate):
    text: str = Field(..., max_length=TEXT_MAX)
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
        SEEN[body.session_id] = time.time()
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
            f.flush()
            os.fsync(f.fileno())
        SEEN[body.session_id] = time.time()
    return {**c, "uid": rec["uid"]}


class TtsIn(NoLoneSurrogate):
    text: str = Field(..., max_length=tts.MAX_CHARS)
    rate: float = 1.0
    lang: Literal["ta", "en"] = "ta"


@app.post("/api/tts")
def speak(body: TtsIn):
    """Speech made on the server (see app/tts.py). 204 means: use the browser's voice.
    Fixed lines of the bundled paper come from natural-voice audio made ahead of time."""
    if not body.text.strip():
        return Response(status_code=204)
    # no audio for this line: 204 tells a page without server speech to use the browser's voice from now on;
    # with pre-made audio only (Vercel), a 404 sends just this line to the browser's voice (static/voice.js)
    # with Sarvam, a failed line is one line too: the next line tries Sarvam again (after its rest)
    one_line = tts.mode() in ("prebaked", "sarvam")
    missing = Response(status_code=404 if one_line else 204)
    said = tts.say_as(body.text)
    if said != body.text:  # a respelled name: the audio made ahead of time has the old sound, so make it now
        if tts.engine() is None:
            return missing  # the browser's voice says it, with the same respelling (say_as.js)
        try:
            audio = tts.synth(said, body.rate, SESSIONS / "_tts", body.lang)
        except Exception as e:
            log.warning("Ezhuthu: server TTS failed: %s", e)
            return Response(status_code=404 if one_line else 204)
        return Response(audio, media_type=tts.media_type(audio), headers={"Cache-Control": "private, max-age=86400"})
    ready = tts.prebaked(body.text, body.rate, body.lang)
    if ready:
        return Response(ready, media_type=tts.media_type(ready), headers={"Cache-Control": "private, max-age=86400"})
    if tts.engine() is None:
        return missing
    try:
        audio = tts.synth(body.text, body.rate, SESSIONS / "_tts", body.lang)
    except Exception as e:  # any engine failure: the browser falls back to its own voice
        log.warning("Ezhuthu: server TTS failed: %s", e)
        return Response(status_code=404 if one_line else 204)
    return Response(audio, media_type=tts.media_type(audio), headers={"Cache-Control": "private, max-age=86400"})


class LogIn(NoLoneSurrogate):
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
AUTO_INTENTS = {"time", "status", "help", "repeat", "readback", "wait", "slower", "faster", "next", "prev", "goto", "section",
                "brief", "full", "flag", "unflag", "review", "stop"}
GROQ_MAX_WORDS = 8  # short phrases are always checked; longer ones only if they address the app
GROQ_MAX_ADDRESSED = 20
APP_CUES = {"you", "your", "answer", "question", "please", "summarize", "summarise", "repeat", "read", "can", "could"}


def addresses_app(text: str) -> bool:
    """'Can you summarize my entire answer so far?' is a request to the app, not answer text."""
    ws = [w.strip(".,?!") for w in text.lower().split()]
    return bool(set(ws) & APP_CUES) or any(w.startswith(("பதில", "கேள்வி")) for w in ws)


# a word said before "next question" that is only acknowledgement, never an answer on a blank
_COMMAND_ONLY_HEAD = {"sari", "சரி", "ok", "okay", "yes", "yeah", "yep", "no", "nope", "hmm", "um", "uh", "hello", "hi", "hey",
                      "ஆம்", "ஆமாம்", "ஆமா", "வணக்கம்", "ம்", "ம்ம்"}


from .scribe_core import LINK_WORDS, DETERMINERS  # noqa: E402


# ---------------------------------------------------------------- talk mode (EZHUTHU_TALK=1; see app/talk.py)
TALK_PER_MINUTE = 20  # model replies per exam per minute; the rules always answer


def talk_path(sid: str) -> Path:
    return session_dir(sid) / "talk.jsonl"


def load_talk(sid: str) -> list:
    """What the student asked the app and what it said, oldest first (never part of the audit check)."""
    p = talk_path(sid)
    out = []
    if not p.exists():
        return out
    for ln in p.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            e = json.loads(ln)
        except ValueError:
            continue
        if isinstance(e, dict) and isinstance(e.get("asked"), str):
            out.append(e)
    return out


def _talk_reply(body: "TextIn", token: str | None, use_model: bool):
    """The /api/intent answer when talk mode answers this, else None (the app then behaves as before)."""
    if not talk.enabled() or body.state != "answer" or not body.session_id or body.qi is None or not SID.fullmatch(body.session_id):
        return None
    try:
        cfg = authorised(body.session_id, token)
    except HTTPException:
        return None
    if not cfg.get("talk") or not cfg.get("started_server") or cfg.get("paused_at"):
        return None  # not before the exam starts (the practice round), and not while paused
    sid = body.session_id
    try:
        paper_ = exam_paper(sid)
    except HTTPException:
        return None
    s = read_json_safe(session_dir(sid) / "session.json") if (session_dir(sid) / "session.json").exists() else None
    if isinstance(s, dict) and s.get("finished"):
        return None
    answers = s["answers"] if isinstance(s, dict) and isinstance(s.get("answers"), list) else []
    answers = [a if isinstance(a, list) else [] for a in answers] + [[]] * max(0, len(paper_["questions"]) - len(answers))
    dl = deadline(cfg)
    left = max(0, dl - time.time()) if dl else None
    if use_model:
        now = time.time()
        recent = [t for t in TALK_TIMES.get(sid, []) if now - t < 60]
        use_model = len(recent) < TALK_PER_MINUTE
        TALK_TIMES[sid] = recent + [now]
    r = talk.reply(body.text, paper_, answers, min(body.qi, len(paper_["questions"]) - 1), cfg.get("lang", "ta"), left, use_model)
    if not r:
        return None
    with LOCK, open(talk_path(sid), "a", encoding="utf-8") as f:
        f.write(json.dumps(talk.log_line(body.text, body.qi + 1, r), ensure_ascii=False) + "\n")
    line = {"en": r["en"], "ta": r["ta"], "kind": r["kind"], "why": r.get("why")}
    if r.get("noEcho"):
        line["noEcho"] = True
    # "wait" makes the page say one line and do nothing else; static/talk.js puts this reply in that line
    return {"intent": {"intent": "wait", "n": None}, "edit": None, "reply": None, "near_command": None,
            "source": "talk", "choice": None, "talk": line}


TALK_TIMES: dict = {}


@app.post("/api/intent")
def intent(body: TextIn, x_session_token: str | None = Header(None)):
    """Rules first (instant, tested). Only when they are unsure does a Groq-hosted model help:
    it can turn a "did you mean…?" into plain answer text, run a harmless command, or name the
    right command for the "did you mean" question. It never writes or changes answer text, and
    it can never submit the exam."""
    # the expected answer is never consulted here: no reply may depend on whether a guess is right
    it = parse_intent(body.text, body.state)
    if (it and it["intent"] == "flag" and it["n"] is None and body.state == "answer" and body.qtype == "blank"
            and not re.search(r"\b(this|it|question)\b|இந்த|இதை|இதைக்|கேள்வி", body.text.lower())):
        it = None  # "flag" / "the flag" on a blank is the answer; "flag this" / "flag question 2" still flag
    if talk.enabled() and (it is None or it["intent"] in ("repeat", "goto")):
        # "is it correct?", "what did I write for 2?"; "எத்தனை கேள்வி மீதி?" reads as "repeat" to the rules,
        # so the count of questions left wins over that repeat; "What did I choose for question 2" and
        # "2-வது கேள்விக்கு நான் என்ன பதில் சொன்னேன்?" read as "go to 2", so a read-back of the student's own
        # answer wins over that goto (never over any other command)
        said = _talk_reply(body, x_session_token, use_model=False)
        if said and (it is None or (it["intent"], said["talk"]["why"]) in (("repeat", "left"), ("goto", "own_answer"))):
            return said
    if body.state == "answer":
        # checked first: "Four. Next question." must write "Four." (not go to question 4)
        split = split_trailing_command(body.text, body.options if body.qtype == "choose" else ())
        if split:  # "Ohm. Next question.": write "Ohm." first, then go on ("" = nothing to write)
            lead = split[0]
            return {"intent": split[1], "edit": None, "reply": None, "near_command": None, "source": "rules",
                    "choice": None, "lead": lead}
    if it is None and body.state == "answer" and body.qtype == "blank":
        toks = body.text.split()
        for k in range(len(toks) - 1, 0, -1):  # "ஓம் அடுத்தது", "hundred finish exam": answer, then the command
            head, tail = " ".join(toks[:k]), " ".join(toks[k:])
            ti = parse_intent(tail, "answer")
            if words(tail)[:1] and words(tail)[0] in REJECT_START:
                continue  # "volt no ohm next": the correction belongs to the answer
            if ti and ti["intent"] != "goto" and ti.get("n") is not None:
                continue  # a number belongs to the answer, not to "next"
            if ti and len(words(head)) > 1 and words(head)[-1] in (LINK_WORDS | DETERMINERS) \
                    and any(w.startswith(("question", "கேள்வி")) for w in words(tail)):
                continue  # "Same as the previous question", "...in the next question": part of the answer
            if ti and ti["intent"] == "repeat" and len(words(tail)) == 1 and words(tail)[0].startswith(("question", "கேள்வி")) \
                    and (lambda t2: bool(t2) and t2["intent"] != "repeat")(parse_intent(" ".join(toks[k - 1:]), "answer")):
                continue  # "காலை அடுத்த கேள்வி": a bare "question" is the end of "next question", not a repeat
            # any short head (not only the expected word): the reply must never reveal whether a
            # guess is right
            if ti and ti["intent"] not in ("yes", "no", "clear", "undo") and 0 < len(head.split()) <= 4:
                lead = head.rstrip(",")
                if ti["intent"] == "goto":  # "காலை கேள்வி 3-க்கு போங்க", "Right go to question 3": the lead is only "காலை" / "Right"
                    hw = lead.split()
                    while hw and (words(hw[-1]) or [""])[0] in ("go", "to", "question", "number", "no", "கேள்வி", "கேள்வியை", "கேள்விக்கு"):
                        hw.pop()
                    lead = " ".join(hw)
                return {"intent": ti, "edit": None, "reply": None, "near_command": None, "source": "rules",
                        "choice": None, "lead": lead}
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
                    resolve_choice_any(head, [o[:120] for o in body.options], [o[:120] for o in body.alt_options]) is not None:
                return {"intent": ti, "edit": None, "reply": None, "near_command": None, "source": "rules",
                        "choice": None, "lead": head.rstrip(",")}
    choice = None
    if body.state == "answer" and body.qtype == "choose":
        choice = resolve_choice_any(body.text, [o[:120] for o in body.options], [o[:120] for o in body.alt_options])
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
    if (talk.enabled() and it is None and edit is None and not is_chatter(body.text)
            and (near == "chatter" or (near is None and body.qtype in ("short", "long") and talk.asks_app(body.text)))):
        said = _talk_reply(body, x_session_token, use_model=True)  # any other question about the exam
        if said:
            return said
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


class AudioIn(NoLoneSurrogate):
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


class SttIn(NoLoneSurrogate):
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


class SessionIn(NoLoneSurrogate):
    id: str
    paper_id: str
    answers: list[list[Sentence]] = Field(..., max_length=100)
    events: list[dict] = Field(..., max_length=5000)
    q: int = 0
    finished: bool = False

    @model_validator(mode="after")
    def _uids_are_text(self):
        for e in self.events:
            if "u" in e and e["u"] is not None and not isinstance(e["u"], (str, int, float, bool)):
                raise ValueError("an audit event's id must be a plain value")
        return self


@app.post("/api/session")
def save_session(s: SessionIn, x_session_token: str | None = Header(None)):
    """Saved after every change, so nothing is lost if the browser closes. The server re-checks
    integrity from its own utterance records; it never trusts the browser's claim."""
    with LOCK:
        cfg = authorised(s.id, x_session_token)
        SEEN[s.id] = time.time()
        ensure_writable(cfg)
        if cfg["paper_id"] != s.paper_id:
            raise HTTPException(400, "paper does not match setup")
        paper_ = exam_paper(s.id)
        if len(s.answers) != len(paper_["questions"]):
            raise HTTPException(400, "answer count does not match paper")
        if any(len(a) > 300 or any(len(t) > SENTENCE_MAX for t in a) for a in s.answers):
            raise HTTPException(400, "answer too long")
        if any(len(json.dumps(e, ensure_ascii=False)) > EVENT_MAX for e in s.events):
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
    s = read_json_safe(p)
    if (not isinstance(s, dict) or not isinstance(s.get("answers"), list) or not isinstance(s.get("events"), list)
            or not isinstance(s.get("integrity"), dict) or "ok" not in s["integrity"]):
        raise HTTPException(404, "the saved file is damaged")
    return s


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
            opts, alt = option_texts(q, lang)
            lines.append("   " + "   ".join(f"({option_letter(j, lang)}) {o}" for j, o in enumerate(opts)))
            k = resolve_choice_any(" ".join(ans), opts, alt) if ans else None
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


def reader_ok(sid: str, k: str | None = None):
    """Answer sheets, recordings and logs are open to anyone who can reach this computer (the
    teacher page has no password); this only checks that the session exists."""
    load_setup(sid)


def marks_visible(sid: str) -> bool:
    """Provisional marks (✓ / ✗) appear once the paper is submitted: during the exam they would tell
    a student which guess is right. A forged sheet (audit failed) never gets marks."""
    p = session_dir(sid) / "session.json"
    s = (read_json_safe(p) if p.exists() else None) or {}
    return bool(s.get("finished") and s.get("integrity", {}).get("ok"))


# ---------------------------------------------------------------- the teacher's marks
# Kept apart from the student's session file, so marking never touches what the audit checks.
def load_grades(sid: str) -> dict:
    p = session_dir(sid) / "grades.json"
    if not p.exists():
        return {}
    g = read_json_safe(p)
    out = {}
    for k, v in ((g or {}).get("marks") if isinstance(g, dict) and isinstance(g.get("marks"), dict) else {}).items():
        try:
            out[int(k)] = v if v is None or (isinstance(v, (int, float)) and not isinstance(v, bool)) else None
        except (TypeError, ValueError):
            continue
    return out


def load_comments(sid: str) -> dict:
    """The teacher's short comment for each question (same file as the marks; absent in older files)."""
    p = session_dir(sid) / "grades.json"
    g = read_json_safe(p) if p.exists() else None
    raw = g.get("comments") if isinstance(g, dict) and isinstance(g.get("comments"), dict) else {}
    out = {}
    for k, v in raw.items():
        try:
            if isinstance(v, str) and v.strip():
                out[int(k)] = v.strip()[:300]
        except (TypeError, ValueError):
            continue
    return out


def grades_damaged(sid: str) -> bool:
    p = session_dir(sid) / "grades.json"
    if not p.exists():
        return False
    g = read_json_safe(p)
    return not (isinstance(g, dict) and isinstance(g.get("marks"), dict))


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


class GradesIn(NoLoneSurrogate):
    marks: dict[str, StrictFloat | StrictInt | None] = Field(default_factory=dict, max_length=60)
    comments: dict[str, str] = Field(default_factory=dict, max_length=60)


@app.post("/api/session/{sid}/grades")
def save_grades(sid: str, body: GradesIn):
    """The teacher's marks for each question (written answers, and any provisional mark to change)."""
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
    comments = {}
    for k, v in body.comments.items():
        if not re.fullmatch(r"0|[1-9]\d?", k) or int(k) >= n:
            raise HTTPException(400, f"no question {k}")
        if len(v) > 300:
            raise HTTPException(400, f"question {int(k) + 1}: the comment is too long (300 letters at most)")
        comments[str(int(k))] = " ".join(v.split())
    if grades_damaged(sid):
        raise HTTPException(409, "this answer paper's marks file is damaged; ask the teacher")  # never written over
    with LOCK:
        old = {str(k): v for k, v in load_grades(sid).items()}
        old.update(marks)
        old = {k: v for k, v in old.items() if v is not None}
        oldc = {str(k): v for k, v in load_comments(sid).items()}
        oldc.update(comments)
        oldc = {k: v for k, v in oldc.items() if v}
        out = {"marks": old, "updated": time.time()}
        if oldc:
            out["comments"] = oldc
        write_json(session_dir(sid) / "grades.json", out)
    fm = final_marks(sid, paper_, s["answers"], load_setup(sid).get("lang", "ta"))
    return {"total": fm["total"], "out_of": fm["out_of"], "to_mark": fm["to_mark"],
            "marked": len(fm["per"]) - fm["to_mark"], "count": len(fm["per"]),
            "per": {str(i): v[0] for i, v in fm["per"].items()}}


class SuggestIn(NoLoneSurrogate):
    q: StrictInt = Field(..., ge=0, le=59)


_SUGGEST_CACHE: dict = {}
_SUGGEST_TIMES: list = []
SUGGEST_PER_MINUTE = 30  # a public demo must not spend the key without limit


@app.post("/api/session/{sid}/suggest-mark")
def suggest_mark(sid: str, body: SuggestIn):
    """For the teacher, on a submitted paper: which of the question's key points the written answer gives
    (no AI, always), and with a Claude or Groq key a suggested mark and the reason. Nothing is saved: the
    teacher types or accepts the mark, and the student's words are never changed."""
    load_setup(sid)
    if not (session_dir(sid) / "session.json").exists():
        raise HTTPException(409, "this exam has not been started; there is nothing to mark")
    s = load_saved(sid)
    if not s.get("finished"):
        raise HTTPException(409, "the exam is still being written; mark it after it is submitted")
    if not marks_visible(sid):
        raise HTTPException(409, "check this paper with the student first: it does not match what Ezhuthu recorded")
    paper_ = exam_paper(sid)
    if body.q >= len(paper_["questions"]):
        raise HTTPException(400, f"no question {body.q}")
    q = paper_["questions"][body.q]
    if q.get("type") not in ("short", "long"):
        raise HTTPException(400, "blanks and choices are marked by the app")
    lang = load_setup(sid).get("lang", "ta")
    answer = " ".join(s["answers"][body.q] if body.q < len(s["answers"]) else []).strip()
    top = q.get("marks", 0)
    out = {"q": body.q, "marks_out_of": top, "answered": bool(answer), "suggestion": None, "ai": engines.claude_enabled() or engines.groq_enabled()}
    if not answer:
        return out
    out.update(engines.key_points_check(answer, q.get("key_terms")))
    out["key_points"] = bool(q.get("key_terms"))
    if not out["ai"]:
        return out
    ck = hashlib.sha1(json.dumps([sid, body.q, answer, q_text(q, lang), top, q.get("key_terms"), q.get("model_answer")],
                                 ensure_ascii=False).encode()).hexdigest()
    if ck in _SUGGEST_CACHE:
        out["suggestion"] = _SUGGEST_CACHE[ck]
        return out
    now = time.time()
    with LOCK:
        _SUGGEST_TIMES[:] = [t for t in _SUGGEST_TIMES if now - t < 60]
        if len(_SUGGEST_TIMES) >= SUGGEST_PER_MINUTE:
            out["busy"] = True
            return out
        _SUGGEST_TIMES.append(now)
    sug = engines.suggest_mark(q_text(q, lang), answer, top, q.get("key_terms"), q.get("model_answer", ""), lang)
    if sug:
        if len(_SUGGEST_CACHE) > 500:
            _SUGGEST_CACHE.pop(next(iter(_SUGGEST_CACHE)))
        _SUGGEST_CACHE[ck] = sug
    out["suggestion"] = sug
    return out


def access_qs(k: str | None, pin: str | None) -> str:
    from urllib.parse import urlencode
    q = {x: y for x, y in (("k", k), ("pin", pin)) if y}
    return ("?" + urlencode(q)) if q else ""


# ---------------------------------------------------------------- spoken results (EZHUTHU_RESULTS=1; see app/results.py)
# After marking, the teacher adds a note and releases the paper. The student types the results code at
# /results and hears the total, the note, and each answer with its mark, read aloud.
RESULTS = SESSIONS / "_results"  # results code -> session; never in the backup
RESULT_TRIES: dict = {}


def results_enabled() -> bool:
    return spoken.enabled()


def load_feedback(sid: str) -> dict:
    p = session_dir(sid) / "feedback.json"
    f = read_json_safe(p) if p.exists() else None
    if not isinstance(f, dict):
        return {"note": "", "released": None, "code": None}
    return {"note": str(f.get("note") or "")[:spoken.NOTE_MAX], "released": f.get("released"),
            "code": f.get("code") if isinstance(f.get("code"), str) else None}


def _fmt_code(c: str | None) -> str | None:
    return f"{c[:4]}-{c[4:]}" if c else None


def _results_state(sid: str) -> dict:
    s = load_saved(sid)
    cfg = load_setup(sid)
    fm = final_marks(sid, exam_paper(sid), s["answers"], cfg.get("lang", "ta"))
    fb = load_feedback(sid)
    return {"note": fb["note"], "released": fb["released"], "code": _fmt_code(fb["code"]) if fb["released"] else None,
            "to_mark": fm["to_mark"], "total": fm["total"], "out_of": fm["out_of"],
            "ready": bool(s.get("finished") and s["integrity"]["ok"])}


@app.get("/api/session/{sid}/results")
def results_state(sid: str):
    if not results_enabled():
        raise HTTPException(404, "spoken results are off on this computer")
    return _results_state(sid)


class ResultsIn(NoLoneSurrogate):
    note: str = Field("", max_length=spoken.NOTE_MAX)
    release: bool = False
    withdraw: bool = False


@app.post("/api/session/{sid}/results")
def save_results(sid: str, body: ResultsIn):
    """The teacher's note for the student, and releasing (or taking back) the spoken results."""
    if not results_enabled():
        raise HTTPException(404, "spoken results are off on this computer")
    st = _results_state(sid)
    if not st["ready"]:
        raise HTTPException(409, "the paper must be submitted, with the audit check passed, before results go to the student")
    if body.release and st["to_mark"]:
        raise HTTPException(409, f"{_plural(st['to_mark'], 'answer is', 'answers are')} still to mark")
    with LOCK:
        fb = load_feedback(sid)
        fb["note"] = " ".join(body.note.split())[:spoken.NOTE_MAX]
        RESULTS.mkdir(exist_ok=True)
        if body.withdraw and fb["code"]:
            (RESULTS / f"{fb['code']}.json").unlink(missing_ok=True)
            fb["released"], fb["code"] = None, None
        elif body.release:
            if not fb["code"]:
                while True:
                    c = "".join(secrets.choice(CODE_ABC) for _ in range(8))
                    if not (RESULTS / f"{c}.json").exists() and not (JOINS / f"{c}.json").exists():
                        break
                fb["code"] = c
            write_json(RESULTS / f"{fb['code']}.json", {"sid": sid, "created": time.time()})
            fb["released"] = fb["released"] or time.time()
        write_json(session_dir(sid) / "feedback.json", fb)
    return _results_state(sid)


@app.get("/api/results/{code}")
def results_for_student(code: str, request: Request):
    """The released results as spoken lines. Only the results code opens them."""
    if not results_enabled():
        raise HTTPException(404, "spoken results are off on this computer")
    now, who = time.time(), request.client.host if request.client else "?"
    for k in [k for k, v in RESULT_TRIES.items() if not v or now - v[-1] > 60]:
        RESULT_TRIES.pop(k, None)
    recent = [t for t in RESULT_TRIES.get(who, []) if now - t < 60]
    if len(recent) >= 30:
        raise HTTPException(429, "too many wrong codes; wait a minute")

    def wrong(msg):
        RESULT_TRIES[who] = recent + [now]
        raise HTTPException(404, msg)
    c = re.sub(r"[\s\-–]", "", code).upper()
    if not re.fullmatch(f"[{CODE_ABC}]{{8}}", c):
        wrong("that is not a results code (8 letters and numbers, e.g. K7PQ-2MXD)")
    p = RESULTS / f"{c}.json"
    d = read_json_safe(p) if p.exists() else None
    if not isinstance(d, dict) or not isinstance(d.get("sid"), str) or not SID.fullmatch(d["sid"]):
        wrong("no results with that code: ask your teacher")
    sid = d["sid"]
    fb = load_feedback(sid)
    if not fb["released"] or fb["code"] != c:
        wrong("these results are not released: ask your teacher")
    s = load_saved(sid)
    cfg = load_setup(sid)
    paper_ = exam_paper(sid)
    lang = cfg.get("lang", "ta")
    fm = final_marks(sid, paper_, s["answers"], lang)
    return {"lang": lang, "student": cfg.get("student", ""),
            "lines": spoken.lines(paper_, s["answers"], fm["per"], fm["total"], fm["out_of"], lang,
                                  cfg.get("student", ""), fb["note"])}


@app.get("/api/session/{sid}/audio/{name}")
def audio(sid: str, name: str, k: str | None = Query(None)):
    reader_ok(sid, k)
    if not AUDIO_NAME.fullmatch(name):
        raise HTTPException(404, "not found")
    p = session_dir(sid) / "audio" / name
    if not p.exists():
        raise HTTPException(404, "not found")
    return FileResponse(p, media_type="audio/wav")


@app.get("/api/session/{sid}/file/{name}")
def download(sid: str, name: str, k: str | None = Query(None)):
    reader_ok(sid, k)
    if name not in ("answer_sheet.txt", "audit.jsonl", "utterances.jsonl"):
        raise HTTPException(404, "not found")
    if name == "answer_sheet.txt" and not marks_visible(sid):
        raise HTTPException(403, "the answer sheet with provisional marks is available once the exam is submitted")
    p = session_dir(sid) / name
    if not p.exists():
        raise HTTPException(404, "not found")
    return FileResponse(p, filename=f"ezhuthu_{sid}_{name}")


def _plain(text: str) -> str:
    """Words only: no case, punctuation, symbols or spaces. Two texts that differ only in those are the same words."""
    import unicodedata
    return "".join(c for c in str(text).casefold() if unicodedata.category(c)[0] not in "PZSC")


def _as_heard(uids_q: list, utts: dict, lang: str, kind: str) -> str:
    """The words exactly as the voice app typed them, for each answer where Ezhuthu changed more than
    case, punctuation or spaces (a filler or a corrected word removed). Nothing is shown for a clean answer."""
    e = html.escape
    seen, out = {}, []
    for pos, uid in enumerate(uids_q, 1):
        seen.setdefault(uid, []).append(pos)
    for uid, where in seen.items():
        u = utts.get(uid) or {}
        raw = " ".join(str(u.get("raw") or "").split())
        if not raw or _plain(raw) == _plain(" ".join(u.get("sentences") or [])):
            continue
        out.append((where, e(raw)))
    if not out:
        return ""
    if kind == "blank":
        label = "Heard:" if lang == "en" else "கேட்டது:"
        return "".join(f'<p class="as-heard"><span>{label}</span> “{raw}”</p>' for _, raw in out)
    items = []
    for where, raw in out:
        if len(where) == 1:
            label = f"Sentence {where[0]} as heard:" if lang == "en" else f"வாக்கியம் {where[0]}, கேட்டபடி:"
        else:
            rng = f"{where[0]}–{where[-1]}" if where[-1] - where[0] + 1 == len(where) else ", ".join(map(str, where))
            label = f"Sentences {rng} as heard:" if lang == "en" else f"வாக்கியங்கள் {rng}, கேட்டபடி:"
        items.append(f'<li><span>{label}</span> “{raw}”</li>')
    return f'<ul class="as-heard">{"".join(items)}</ul>'


def _sheet_parts(sid: str, printing: bool = False, qs: str = "") -> dict:
    """The pieces of one answer paper: heading, audit note and question rows. printing=True gives the
    paper as it prints: no sound, no records, no boxes to type marks in; the marks given are shown."""
    reader_ok(sid, None)
    with LOCK:
        finalize_if_over(load_setup(sid))
    s = load_saved(sid)
    paper_ = exam_paper(sid)
    utts = load_utterances(sid)
    lang = load_setup(sid).get("lang", "ta")
    e = html.escape
    ok = s["integrity"]["ok"]
    try:
        _, sources, uids = replay(s["events"], len(paper_["questions"]), utts, with_uids=True)
    except ReplayError:
        sources, uids = {}, {}
    adir = session_dir(sid) / "audio"
    total, recorded = 0, 0
    letters = (lambda k: option_letter(k, lang))
    secs = paper_.get("sections") or [{"id": None, "title_ta": "", "title_en": ""}]

    def audio_for(i, j, kind="short"):
        nonlocal total, recorded
        if printing:
            return ""  # a paper has no sound
        srcs = sources.get(i, [])
        src = srcs[j] if j < len(srcs) else None
        total += 1
        if src and AUDIO_NAME.fullmatch(src) and (adir / src).exists():
            recorded += 1
            label = f"Recording: question {i + 1}" if kind in ("blank", "choose") else f"Recording: question {i + 1}, sentence {j + 1}"
            return f'<audio controls preload="none" aria-label="{label}" src="/api/session/{e(sid)}/audio/{e(src)}{e(qs)}"></audio>'
        return '<span class="norec">no recording</span>'

    marks_ = mark_objective(paper_, s["answers"], lang)
    show = marks_visible(sid)
    if not show:
        marks_ = {"per": {}, "got": 0, "possible": 0, "unsure": 0}  # no ✓ / ✗ while the exam is open
    marking = bool(s.get("finished"))
    given = load_grades(sid) if marking else {}
    fm = final_marks(sid, paper_, s["answers"], lang) if marking else None
    rows = []
    any_heard = False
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
            plays = "".join(audio_for(i, j, kind) for j in range(len(ans)))
            if kind == "blank":
                word = blank_fill_text(" ".join(ans), q_text(q, lang))
                fill = f'<span class="hw fill">{e(word)}</span>' if word else '<span class="gap"></span>'
                body = f'<p class="qp-q">{re.sub(r"_{3,}", lambda _m: fill, qtext, count=1)}</p>'
            elif kind == "choose":
                opts, alt = option_texts(q, lang)
                k = resolve_choice_any(" ".join(ans), opts, alt) if ans else None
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
            heard_ = _as_heard(uids.get(i, []), utts, lang, kind) if kind != "choose" else ""
            if heard_:
                body += heard_
                any_heard = True
            tick = ""
            if i in marks_["per"] and not printing:
                ok_ = marks_["per"][i]
                if ok_ is None:
                    tick = '<span class="tick maybe" title="the teacher should check this one">? check</span>'
                else:
                    tick = (f'<span class="tick {"ok" if ok_ else "no"}" title="provisional mark">'
                            f'{"✓" if ok_ else "✗"} {q["marks"] if ok_ else 0}/{q["marks"]}</span>')
            give = ""
            if printing:  # on paper: the mark given (or the app's provisional one), not a box to type in
                if marking and show:
                    v = fm["per"][i][0]
                    give = (f'<span class="tick ok">{"Marks" if lang == "en" else "மதிப்பெண்"}: {num(v)}/{q["marks"]}</span>'
                            if v is not None else '<span class="tick maybe">to mark</span>')
            elif marking:
                prov = fm["per"][i]
                ph = num(prov[0]) if show and prov[1] in ("provisional", "no answer") else ""
                give = (f'<label class="give" lang="en">Marks given <input type="number" class="give-in" data-q="{i}" min="0" '
                        f'max="{q["marks"]}" step="0.5" inputmode="decimal" value="{num(given.get(i))}" placeholder="{ph}" '
                        f'aria-label="Marks for question {i + 1}, out of {q["marks"]}'
                        f'{f", provisional {ph}" if ph else ""}"> / {q["marks"]}</label>')
                if show and kind in ("short", "long") and ans:  # a suggested mark, for the teacher to check
                    give += (f'<span class="suggest no-print" lang="en"><button type="button" class="suggest-btn" data-q="{i}" '
                             f'aria-label="Suggest a mark for question {i + 1}">Suggest a mark</button>'
                             f'<span class="suggest-out" id="suggest-{i}" role="status"></span></span>')
            elif show and i in given:
                give = f'<span class="tick ok">{"Marks" if lang == "en" else "மதிப்பெண்"}: {num(given[i])}/{q["marks"]}</span>'
            rows.append(f'<article class="qp-item"><span class="qp-n" role="heading" aria-level="2" aria-label="{"Question" if lang == "en" else "கேள்வி"} {i + 1}">{i + 1}.</span><div class="qp-body">{body}'
                        f'<p class="en" lang="{"en" if lang == "ta" else "ta"}">{e(other)}</p>{give}</div><span class="qp-m">({q["marks"]}){tick}</span>'
                        + ("" if printing else f'<div class="qp-audio">{plays}</div>') + '</article>')
    if recorded == 0:  # no recordings at all: the summary says so once; no chip on every answer
        rows = [r.replace('<span class="norec">no recording</span>', "") for r in rows]
    probs = "".join(f"<li>{e(p)}</li>" for p in s["integrity"]["problems"])
    has_audio = recorded > 0
    status = ("✓ Answers verified: everything on this paper reached Ezhuthu during the exam, through the "
              f"student's voice input, and has not been changed since. {recorded} of {total} sentences have a voice "
              "recording." if ok else
              "⚠ Please check this paper: it does not match what Ezhuthu recorded during the exam. "
              "Go through it with the student before accepting it.")
    if printing and ok:  # no recordings are mentioned on paper
        status = ("✓ Answers verified: everything on this paper reached Ezhuthu during the exam, through the "
                  "student's voice input, and has not been changed since.")
    detail = (f"Ezhuthu kept its own record of every answer as it arrived ({len(utts)} time-stamped answers) "
              f"and replayed the exam's log ({s['integrity']['events']} steps); "
              + ("it rebuilds this paper exactly." if ok else "it does not match this paper."))
    when = fmt_time(s.get("started_server"))
    extra = []
    if s.get("minutes"):
        extra.append(f"{s['minutes']} min allowed")
    if s.get("auto_submitted"):
        extra.append("auto-submitted when time ran out")
    title = (paper_.get("title_en") or paper_["title"]) if lang == "en" else paper_["title"]
    marks = sum(q.get("marks", 0) for q in paper_["questions"])
    answered = sum(1 for a in s["answers"] if a)
    total_line = f'<p class="qp-meta total-line">Marks: <b id="give-total">{num(fm["total"])} / {fm["out_of"]}</b> <span id="give-left">{f"({fm['to_mark']} answer{'' if fm['to_mark'] == 1 else 's'} still to mark)" if fm["to_mark"] else ("(marked by the teacher)" if fm["teacher_marked"] else "")}</span></p>' if fm else ''
    if fm and printing:  # no ids: a printed batch has many papers on one page
        total_line = (f'<p class="qp-meta total-line">Marks: <b>{num(fm["total"])} / {fm["out_of"]}</b>'
                      + (f' <span>({fm["to_mark"]} answer{"" if fm["to_mark"] == 1 else "s"} still to mark)</span>' if fm["to_mark"] else "")
                      + '</p>')
    head = f"""<header class="qp-head"><p class="qp-title">{e(title)}</p>
{_id_box(load_setup(sid), s, lang)}
<p class="qp-meta">{'Language' if lang == 'en' else 'மொழி'}: {'English' if lang == 'en' else 'தமிழ்'} · {answered}/{len(s['answers'])} answered · {marks} marks</p>
{f'<p class="qp-meta objective">Marked by the app (blanks and choices; you can change these): <b>{marks_["got"]} / {marks_["possible"]}</b>{f' · {marks_["unsure"]} for you to check (?)' if marks_["unsure"] else ''} · written answers are marked by you</p>' if marks_["possible"] else ''}
{total_line}
<p class="qp-meta">Written by voice, without a scribe · {e(s.get('mode', 'practice').title())} mode · started {when}{''.join(' · ' + x for x in extra)}</p></header>"""
    key = ""
    if any_heard:
        key = ('<p class="as-heard-key">' + (
            "Where Ezhuthu removed fillers or a corrected word, the words exactly as Wispr Flow typed them are shown "
            "under the answer. Nothing was added." if lang == "en" else
            "நிரப்புச் சொற்கள் அல்லது திருத்தப்பட்ட சொல் நீக்கப்பட்ட இடங்களில், Wispr Flow தட்டச்சு செய்தபடியே உள்ள "
            "சொற்கள் விடையின் கீழ் காட்டப்படுகின்றன. எதுவும் சேர்க்கப்படவில்லை.") + '</p>')
    audit = f"""<section class="sheet-audit"><p class="badge {'ok' if ok else 'bad'}" lang="en">{status}</p>{key}{f'<ul>{probs}</ul>' if probs else ''}
{''.join(f'<p class="exam-record" lang="en">{e(x)}</p>' for x in exam_record(sid))}
"""
    if not printing:
        audit += f"""<p lang="en">{'Press ▶ next to a sentence to hear the microphone audio recorded when it was spoken. A sentence marked "no recording" was received without audio: check it with the student.' if has_audio else
    'No voice recordings were kept for this exam (the microphone was off or not allowed), so please confirm with the student that these are their words.'}</p>
<details class="no-print"><summary>Records (only if an exam official asks for them)</summary><p>{e(detail)}</p>
<p><a href="/api/session/{e(sid)}/file/answer_sheet.txt{e(qs)}">Answer paper as text</a> ·
<a href="/api/session/{e(sid)}/file/audit.jsonl{e(qs)}">Exam log</a> ·
<a href="/api/session/{e(sid)}/file/utterances.jsonl{e(qs)}">Every answer as received</a></p></details></section>"""
    else:
        audit += "</section>"
    return {"s": s, "title": title, "marking": marking, "head": head, "audit": audit, "rows": rows}


def _id_box(cfg: dict, s: dict, lang: str, total: str | None = None) -> str:
    """The box at the top of an answer paper, as on a school answer booklet: roll number only (no name,
    13 Dec: a line to write on when there is none), the class and the date (round 57)."""
    e = html.escape
    name, roll = identity({**cfg, "student": s.get("student") or cfg.get("student")})
    en = lang == "en"
    cls = cfg.get("class_name") if cfg.get("class_name") and cfg.get("class_name") != "Exam list" else ""
    when = time.strftime("%d %b %Y", time.localtime(s.get("started_server") or cfg.get("created") or 0))
    cell = lambda label, val, cls_="": (f'<div class="id-cell{cls_}"><span class="id-l">{label}</span> '
                                         f'<span class="id-v hw">{e(val) if val else "&nbsp;"}</span></div>')
    return ('<div class="id-box">'
            + cell("Roll number" if en else "பதிவு எண்", roll, " id-roll")
            + (cell("Class" if en else "வகுப்பு", cls) if cls else "")
            + cell("Date" if en else "தேதி", when)
            + (cell("Total" if en else "மொத்தம்", total, " id-total") if total is not None else "")
            + "</div>")


def _read_data(sid: str, qs: str) -> dict:
    """What "Read this paper aloud" says, in the exam's language, and the recordings behind each answer.
    Item 0 is the start of the paper, then one item per question in paper order, then the end line.
    Built apart from _sheet_parts on purpose: the paper's own rendering is not touched."""
    s = load_saved(sid)
    paper_ = exam_paper(sid)
    utts = load_utterances(sid)
    lang = load_setup(sid).get("lang", "ta")
    en = lang == "en"
    qn = len(paper_["questions"])
    try:
        _, sources, uids = replay(s["events"], qn, utts, with_uids=True)
    except ReplayError:
        sources, uids = {}, {}
    adir = session_dir(sid) / "audio"
    title = (paper_.get("title_en") or paper_["title"]) if en else paper_["title"]
    answered = sum(1 for a in s["answers"] if a)
    name = " ".join(str(s.get("student") or "").split())
    intro = ["Answer paper." if en else "விடைத்தாள்."]
    if name:
        intro.append(f"Student: {name}." if en else f"மாணவர்: {name}.")
    intro.append(f"{title.rstrip('.')}.")
    intro.append(f"{answered} of {qn} questions answered." if en else f"{qn} கேள்விகளில் {answered} கேள்விகளுக்கு விடை உள்ளது.")
    if s["integrity"]["ok"]:
        intro.append("Answers verified: everything on this paper came through the student's voice input during the exam." if en else
                     "விடைகள் சரிபார்க்கப்பட்டன: இந்தத் தாளில் உள்ள அனைத்தும் தேர்வின்போது மாணவரின் குரல் வழியாக வந்தவை.")
    else:
        intro.append("Please check this paper: it does not match what Ezhuthu recorded during the exam." if en else
                     "இந்தத் தாளைச் சரிபாருங்கள்: தேர்வின்போது பதிவானதுடன் இது பொருந்தவில்லை.")
    items = [{"say": intro, "audio": []}]
    for i, q in enumerate(paper_["questions"]):
        ans = s["answers"][i]
        kind = q.get("type", "short")
        qtext = q_text(q, lang)
        say = [(f"Question {i + 1}." if en else f"கேள்வி {i + 1}."),
               " ".join(re.sub(r"_{3,}", " blank " if en else " கோடிட்ட இடம் ", qtext).split())]
        lead = "Answer:" if en else "விடை:"
        if not ans:
            say.append("No answer." if en else "விடை இல்லை.")
        elif kind == "blank":
            say.append(f"{lead} {blank_fill_text(' '.join(ans), qtext)}.")
        elif kind == "choose":
            opts, alt = option_texts(q, lang)
            k = resolve_choice_any(" ".join(ans), opts, alt)
            if k is not None:
                say.append(f"Answer: option {option_letter(k, 'en')}, {opts[k]}." if en else f"விடை: {option_letter(k, 'ta')}, {opts[k]}.")
            else:
                say.append(f"{lead} {' '.join(ans)}")
        else:
            for j, sent in enumerate(ans, 1):
                say.append(f"Sentence {j}: {sent}" if en else f"வாக்கியம் {j}: {sent}")
        if kind != "choose":
            seen = []
            for uid in uids.get(i, []):
                if uid in seen:
                    continue
                seen.append(uid)
                u = utts.get(uid) or {}
                raw = " ".join(str(u.get("raw") or "").split())
                if raw and _plain(raw) != _plain(" ".join(u.get("sentences") or [])):
                    say.append(f"Heard: {raw}" if en else f"கேட்டது: {raw}")
        urls = []
        for src in sources.get(i, []):
            if src and AUDIO_NAME.fullmatch(src) and (adir / src).exists():
                url = f"/api/session/{sid}/audio/{src}{qs}"
                if url not in urls:
                    urls.append(url)
        items.append({"say": say, "audio": urls})
    items.append({"say": ["End of the answer paper." if en else "விடைத்தாள் முடிந்தது."], "audio": []})
    return {"lang": lang, "tts": tts.mode() or "browser", "items": items}


SHEET_HEAD = """<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{title}</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<!-- handwriting fonts: optional; never blocks the page when the school has no internet -->
  <link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Kalam:wght@400;700&family=Kavivanar&display=swap" media="print" onload="this.media='all'">
<link rel="stylesheet" href="/static/style.css">
<link rel="stylesheet" href="/static/sheet.css">"""


def _day(cfg: dict) -> str:
    return time.strftime("%Y-%m-%d", time.localtime(cfg.get("created", 0)))


def _exam_peers(cfg: dict) -> tuple:
    """The papers marked together with this one: the same class exam, or else the same paper on the same
    day. Returns (to mark, other papers, papers not submitted yet). to_mark are finished papers with answers
    still to mark, by student name, starting after this one (and coming round to the ones before it)."""
    todo, peers, waiting = [], 0, 0
    for d, c in _setups():
        if c["id"] == cfg["id"]:
            continue
        if cfg.get("sitting"):
            if c.get("sitting") != cfg["sitting"]:
                continue
        elif c.get("sitting") or c.get("paper_id") != cfg.get("paper_id") or c.get("mode") != cfg.get("mode") or _day(c) != _day(cfg):
            continue
        peers += 1
        s = read_json_safe(d / "session.json") if (d / "session.json").exists() else None
        if not isinstance(s, dict) or "answers" not in s or not s.get("finished"):
            waiting += 1
            continue
        try:
            if final_marks(c["id"], exam_paper(c["id"]), s["answers"], c.get("lang", "ta"))["to_mark"] > 0:
                todo.append(c)
        except HTTPException:
            continue
    key = (lambda c: ((c.get("student") or "").casefold(), c.get("created", 0)))
    todo.sort(key=key)
    mine = key(cfg)
    todo = [c for c in todo if key(c) > mine] + [c for c in todo if key(c) < mine]
    return todo, peers, waiting


def _queue_to_mark(cfg: dict) -> list:
    return _exam_peers(cfg)[0]


def _plain_answer(q: dict, ans: list, lang: str) -> str:
    """What the student answered, as plain text: a word for a blank, "(B) base" for a choice, the sentences."""
    qtext = q_text(q, lang)
    kind = q.get("type", "short")
    if not ans:
        return ""
    if kind == "blank":
        return blank_fill_text(" ".join(ans), qtext) or " ".join(ans)
    if kind == "choose":
        opts, alt = option_texts(q, lang)
        k = resolve_choice_any(" ".join(ans), opts, alt)
        return f"({option_letter(k, lang)}) {opts[k]}" if k is not None else " ".join(ans)
    return " ".join(ans)


def _peer_cfgs(cfg: dict) -> list:
    """Every submitted paper of the same exam (same class exam, or the same paper on the same day), by
    student name: the order of the Previous / Next student links."""
    out = []
    for d, c in _setups():
        if c["id"] != cfg["id"]:
            if cfg.get("sitting"):
                if c.get("sitting") != cfg["sitting"]:
                    continue
            elif c.get("sitting") or c.get("paper_id") != cfg.get("paper_id") or c.get("mode") != cfg.get("mode") or _day(c) != _day(cfg):
                continue
        s = read_json_safe(d / "session.json") if (d / "session.json").exists() else None
        if c["id"] == cfg["id"] or (isinstance(s, dict) and s.get("finished")):
            out.append(c)
    out.sort(key=lambda c: ((c.get("student") or "").casefold(), c.get("created", 0)))
    return out


def _marking_rows(sid: str, parts: dict, qs: str) -> tuple:
    """The question cards of the answer paper on screen: the question, the answer as written, and (once the
    paper is submitted) the marks box with Full / Zero, a comment and a suggested mark. One source of truth
    for every mark shown: final_marks(). Returns (rows, final_marks or None, any_heard)."""
    s = parts["s"]
    paper_ = exam_paper(sid)
    cfg = load_setup(sid)
    lang = cfg.get("lang", "ta")
    e = html.escape
    utts = load_utterances(sid)
    try:
        _, sources, uids = replay(s["events"], len(paper_["questions"]), utts, with_uids=True)
    except ReplayError:
        sources, uids = {}, {}
    adir = session_dir(sid) / "audio"
    marking = parts["marking"]
    show = marks_visible(sid)
    fm = final_marks(sid, paper_, s["answers"], lang) if marking else None
    given = load_grades(sid) if marking else {}
    comments = load_comments(sid) if marking else {}
    rows, any_heard = [], False
    secs = paper_.get("sections") or [{"id": None, "title_ta": "", "title_en": ""}]
    for sec in secs:
        qlist = [(i, q) for i, q in enumerate(paper_["questions"]) if q.get("section") == sec["id"]]
        if not qlist:
            continue
        if sec.get("title_ta") or sec.get("title_en"):
            rows.append(f'<h2 class="qp-sec">{e(sec.get("title_en" if lang == "en" else "title_ta", ""))}</h2>')
        for i, q in qlist:
            ans = s["answers"][i]
            kind = q.get("type", "short")
            top = q.get("marks", 0)
            qtext = re.sub(r"_{3,}", "______", q_text(q, lang))
            plain = _plain_answer(q, ans, lang)
            opts_html = ""
            if kind == "choose":
                opts, alt = option_texts(q, lang)
                k = resolve_choice_any(" ".join(ans), opts, alt) if ans else None
                opts_html = '<ul class="mk-opts">' + "".join(
                    f'<li class="{"chosen" if k == j else ""}">({option_letter(j, lang)}) {e(o)}</li>' for j, o in enumerate(opts)) + "</ul>"
            if plain:
                a_html = f'<p class="mk-ans hw">{e(plain)}</p>' if kind != "long" and kind != "short" else (
                    "".join(f'<p class="mk-ans hw">{e(t)}</p>' for t in ans))
            else:
                a_html = '<p class="noans">No answer</p>'
            heard_ = _as_heard(uids.get(i, []), utts, lang, kind) if kind != "choose" else ""
            if heard_:
                a_html += heard_
                any_heard = True
            plays = ""
            for j in range(len(ans)):
                srcs = sources.get(i, [])
                src = srcs[j] if j < len(srcs) else None
                if src and AUDIO_NAME.fullmatch(src) and (adir / src).exists():
                    label = f"Recording: question {i + 1}" if kind in ("blank", "choose") else f"Recording: question {i + 1}, sentence {j + 1}"
                    plays += f'<audio controls preload="none" aria-label="{label}" src="/api/session/{e(sid)}/audio/{e(src)}{e(qs)}"></audio>'
            give = ""
            if marking:
                prov = fm["per"][i]
                v = given.get(i) if given.get(i) is not None else (prov[0] if prov[0] is not None and prov[1] != "to mark" else None)
                src_note = ('<span class="mk-src" title="Filled in by the app: change it if you disagree">app mark</span>'
                            if i not in given and prov[1] == "provisional" and show else "")
                c = comments.get(i, "")
                give = (f'<div class="mk-give"><label class="give" lang="en">Marks <input type="number" class="give-in" data-q="{i}" min="0" '
                        f'max="{top}" step="0.5" inputmode="decimal" value="{num(v)}" '
                        f'aria-label="Marks for question {i + 1}, out of {top}"> <span class="give-of">/ {top}</span></label>'
                        f'<button type="button" class="q-set" data-q="{i}" data-v="{top}" aria-label="Full marks for question {i + 1}">Full marks</button>'
                        f'<button type="button" class="q-set" data-q="{i}" data-v="0" aria-label="Zero for question {i + 1}">Zero</button>{src_note}')
                if show and kind in ("short", "long") and ans:
                    give += (f'<span class="suggest no-print" lang="en"><button type="button" class="suggest-btn" data-q="{i}" '
                             f'aria-label="Suggest a mark for question {i + 1}">Suggest a mark</button>'
                             f'<span class="suggest-out" id="suggest-{i}" role="status"></span></span>')
                give += (f'</div><details class="cmt" lang="en"{" open" if c else ""}><summary>{"Comment" if c else "Add a comment"}</summary>'
                         f'<input type="text" class="cmt-in" data-q="{i}" maxlength="300" value="{e(c)}" '
                         f'aria-label="Comment for question {i + 1} (optional)" placeholder="A short note for the student (optional)"></details>')
            rows.append(f'<article class="qp-item" id="q{i}"><div class="mk-q"><span class="qp-n" role="heading" aria-level="2" '
                        f'aria-label="{"Question" if lang == "en" else "கேள்வி"} {i + 1}">{i + 1}.</span>'
                        f'<p class="mk-text">{e(qtext)}</p><span class="qp-m">({top})</span></div>'
                        f'<div class="mk-a">{opts_html}{a_html}<div class="qp-audio">{plays}</div></div>{give}</article>')
    return rows, fm, any_heard


@app.get("/sheet/{sid}", response_class=HTMLResponse)
def sheet(sid: str, k: str | None = Query(None)):
    """The answer paper for the teacher: each answer with a marks box, the running total, and the
    technical records tucked away under "Details"."""
    reader_ok(sid, k)
    qs = access_qs(k, None)
    parts = _sheet_parts(sid, False, qs)
    s, marking = parts["s"], parts["marking"]
    cfg = load_setup(sid)
    lang = cfg.get("lang", "ta")
    e = html.escape
    rows, fm, _heard = _marking_rows(sid, parts, qs)
    peers = _peer_cfgs(cfg)
    ids = [c["id"] for c in peers]
    at = ids.index(sid) if sid in ids else -1
    nav = ""
    if at >= 0 and len(peers) > 1:
        pv, nx = peers[at - 1] if at > 0 else None, peers[at + 1] if at + 1 < len(peers) else None
        nav = ('<span class="gb-nav">'
               + (f'<a class="leave nav-prev" href="/sheet/{e(pv["id"])}{e(qs)}" aria-label="Previous student: {e(pv.get("student") or "No name")}">← Previous</a>' if pv else "")
               + f'<span class="gb-pos">Student {at + 1} of {len(peers)}</span>'
               + (f'<a class="leave nav-next" href="/sheet/{e(nx["id"])}{e(qs)}" aria-label="Next student: {e(nx.get("student") or "No name")}">Next →</a>' if nx else "")
               + "</span>")
    foot = ""
    if marking:  # the teacher goes from paper to paper without going back to the list
        todo, npeers, waiting = _exam_peers(cfg)
        sit = cfg.get("sitting")
        if todo:
            nm = todo[0]
            foot = (f'<p class="next-line"><a class="next-mark" href="/sheet/{e(nm["id"])}{e(qs)}">'
                    f'Next paper to mark: {e(nm.get("student") or "No name")} →</a>'
                    + (f' <span>({len(todo) - 1} more in this exam)</span>' if len(todo) > 1 else "") + "</p>")
        elif npeers:
            foot = ('<p class="next-line"><span>Every other paper in this exam is marked.</span>' if not waiting else
                    f'<p class="next-line"><span>Every submitted paper in this exam is marked. '
                    f'{_plural(waiting, "paper is", "papers are")} not submitted yet.</span>')
            if sit:
                foot += f' <a class="leave" href="/print/marks?sitting={e(sit)}">Print the mark list</a>'
            foot += "</p>"
    bar = ""
    if marking:
        left = f"({fm['to_mark']} answer{'' if fm['to_mark'] == 1 else 's'} still to mark)" if fm["to_mark"] else "(all marked)"
        done = len(fm["per"]) - fm["to_mark"]
        bar = (f'<div class="give-bar no-print" lang="en"><p class="gb-total">Total <b id="give-total">{num(fm["total"])} / {fm["out_of"]}</b> '
               f'<span id="give-left">{left}</span></p>'
               f'<p class="gb-prog"><span id="give-done">{done}</span> of {len(fm["per"])} questions marked</p>'
               f'<span id="give-msg" role="status">All changes saved</span>{nav}</div>')
    else:
        bar = '<div class="give-bar no-print" lang="en"><p class="gb-prog">Still being written: marks can be given once it is submitted.</p>' + nav + '</div>'
    data = _read_data(sid, qs)
    blob = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    has_rec = any(it["audio"] for it in data["items"])
    voice_l = ('<label id="read-voice-l"><input type="checkbox" id="read-voice"> Play the student\'s recordings too</label>'
               if has_rec else "")
    rv = hashlib.sha1((STATIC / "sheet_read.js").read_bytes()).hexdigest()[:10]
    talk_html = _talk_section(sid, cfg) if cfg.get("talk") else ""
    results_html = RESULTS_PANEL.replace("__SID__", e(sid)) if marking and results_enabled() else ""
    extra = []
    if s.get("minutes"):
        extra.append(f"{s['minutes']} min allowed")
    if s.get("auto_submitted"):
        extra.append("auto-submitted when time ran out")
    answered = sum(1 for a in s["answers"] if a)
    meta = (f'<p class="mk-meta" lang="en">{answered}/{len(s["answers"])} answered · {e(s.get("mode", "practice").title())} mode · '
            f'started {fmt_time(s.get("started_server"))}{"".join(" · " + x for x in extra)} · written by voice, without a scribe</p>')
    details = (f'<details class="sheet-details" lang="en"><summary>Details</summary>{meta}{parts["audit"]}{talk_html}</details>')
    return f"""<!doctype html><html lang="{e(lang)}"><head>{SHEET_HEAD.format(title="Answer paper · " + e(s.get('student') or sid))}</head><body class="sheet">
<header class="no-print-head" lang="en"><p class="tools"><a class="back" href="/teacher#results">← Back to answer papers</a>
<span class="tools-r"><button type="button" id="read-aloud">Read aloud</button>
<a class="dl-sheet" href="/print/answer-paper/{e(sid)}?download=1">Download PDF</a></span></p>
<div id="read-bar" class="read-bar" hidden>
<button type="button" id="read-next">Next question</button>
{voice_l}
<span id="read-at"></span>
</div></header>
{bar}
<main class="qpaper sheet-paper" id="mk-paper">
<header class="qp-head"><h1 class="qp-title">{e(parts["title"])}</h1>
{_id_box(cfg, s, lang)}</header>
{''.join(rows)}
{foot}
{details}</main>
{MARKING_JS.replace("__SID__", e(sid)) if marking else ""}{results_html}
<script type="application/json" id="read-data">{blob}</script>
<script type="module" src="/static/sheet_read.js?v={rv}"></script>
<script type="module" src="/static/sheet_photos.js"></script></body></html>"""


def _talk_section(sid: str, cfg: dict) -> str:
    """Talk mode on the answer paper: every question the student asked the app, and what it said."""
    e = html.escape
    said = load_talk(sid)
    lang = cfg.get("lang", "ta")
    if not said:
        return ('<section class="talk-log"><h2>Questions to the app (talk mode)</h2>'
                '<p class="talk-none">Talk mode was on. The student did not ask the app anything.</p></section>')
    refused = sum(1 for x in said if x.get("kind") == "refused")
    items = []
    for x in said:
        when = time.strftime("%H:%M", time.localtime(x.get("t", 0)))
        reply = x.get("ta") if lang == "ta" else x.get("en")
        tag = ('<span class="talk-tag refused">Refused: no help with the answer</span>' if x.get("kind") == "refused"
               else '<span class="talk-tag">Answered from the paper and the student\'s own words</span>')
        gloss = f'<div class="talk-en" lang="en">{e(x.get("en", ""))}</div>' if lang == "ta" else ""
        items.append(f'<li><div class="talk-meta">{e(when)} · on question {e(str(x.get("q", "?")))} {tag}</div>'
                     f'<div class="talk-q">Asked: “{e(x.get("asked", ""))}”</div>'
                     f'<div class="talk-a">App: “{e(reply or "")}”</div>{gloss}</li>')
    return (f'<section class="talk-log"><h2>Questions to the app (talk mode)</h2>'
            f'<p class="talk-sum">{_plural(len(said), "question", "questions")} asked; '
            f'{_plural(refused, "was", "were")} refused because {"it" if refused == 1 else "they"} asked for help with an answer. '
            f'Replies use only the question paper, the student\'s own answers, the marks and the time: never the answer key.</p>'
            f'<ol class="talk-list">{"".join(items)}</ol></section>')


RESULTS_PANEL = """<details class="results-bar no-print" id="res-panel">
<summary id="res-h">Tell the student the result (spoken)</summary>
<p class="help">Once every answer is marked, release the result. The student types the results code at <b>/results</b> and hears it.</p>
<label for="res-note">Your note to the student (read aloud after the total)</label>
<textarea id="res-note" maxlength="1000" rows="3"></textarea>
<p class="res-actions"><button type="button" id="res-save">Save the note</button>
<button type="button" id="res-release" class="primary">Release the results</button>
<button type="button" id="res-withdraw" hidden>Take the results back</button></p>
<p id="res-msg" role="status"></p>
</details>
<script>
(() => {
  const $ = (id) => document.getElementById(id);
  const url = "/api/session/__SID__/results";
  function show(st) {
    if (document.activeElement !== $("res-note")) $("res-note").value = st.note || "";
    $("res-withdraw").hidden = !st.released;
    if (st.released) $("res-panel").open = true;
    $("res-release").textContent = st.released ? "Release again with this note" : "Release the results";
    $("res-msg").textContent = !st.ready ? "The audit check did not pass, so results cannot go to the student."
      : st.released ? `Released. Results code: ${st.code}. The student opens /results on any laptop and types it.`
      : st.to_mark ? `${st.to_mark} answer${st.to_mark === 1 ? " is" : "s are"} still to mark before you can release.`
      : "Not released yet.";
  }
  async function send(extra) {
    $("res-msg").textContent = "Saving…";
    try {
      const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ note: $("res-note").value, ...extra }) });
      const j = await r.json();
      if (!r.ok) { $("res-msg").textContent = j.detail || "Not saved."; return; }
      show(j);
    } catch (_) { $("res-msg").textContent = "Not saved: the exam computer did not answer."; }
  }
  $("res-save").addEventListener("click", () => send({}));
  $("res-release").addEventListener("click", () => send({ release: true }));
  $("res-withdraw").addEventListener("click", () => send({ withdraw: true }));
  fetch(url).then((r) => r.json()).then(show).catch(() => {});
})();
</script>"""


def _print_page(title: str, body: str, back: str = "/teacher#results", back_text: str = "← Back to answer papers") -> str:
    e = html.escape
    return f"""<!doctype html><html lang="en"><head>{CLEAN_HEAD.format(title=e(title))}</head><body class="sheet clean">
<header class="no-print-head"><p class="tools"><button onclick="window.print()">Print / Save as PDF</button>
<a href="{e(back)}">{e(back_text)}</a></p></header>
{body}</body></html>"""


def _print_scope(paper_id: str, sitting: str):
    """What a print page is about: (class exam's first setup or None, rows, missing, nq). 400 with no filter."""
    if not paper_id and not sitting:
        raise HTTPException(400, "choose a class exam or a paper to print")
    first = _sitting_cfgs(sitting)[0] if sitting else None
    rows, missing, nq = _mark_rows(paper_id, sitting)
    return first, rows, missing, nq


def _scope_lines(first: dict | None, any_cfg: dict | None, paper_id: str) -> list:
    """Class, paper and date of a print page, as plain pieces."""
    e = html.escape
    bits = []
    if first and first.get("class_name"):
        bits.append(f"Class: <b>{e(first['class_name'])}</b>")
    if any_cfg:
        bits.append(f"Paper: <b>{e(_paper_title(any_cfg))}</b>")
    bits.append(f"Date: {e(time.strftime('%d %b %Y', time.localtime(first.get('created', 0))))}" if first
                else "Every class exam and day for this paper")
    return bits


def _short_why(why: str) -> str:
    """The reason a student has no submitted paper, short enough for a table cell."""
    return "check this paper" if "damaged" in why else why if why == "not started" else "not submitted yet"


def _sort_name(cfg: dict) -> tuple:
    return ((cfg.get("student") or "").casefold(), cfg.get("created", 0))


def _sheet_file_name(cfg: dict, title: str) -> str:
    """What the browser offers as the PDF's file name: the page title. "Answer sheet - Kavin - 12 - Science"."""
    name, roll = identity(cfg)
    bits = ["Answer sheet", name or ("" if roll else "No name"), roll, title]  # roll number only: no "No name"
    out = " - ".join(re.sub(r'[\\/:*?"<>|\s]+', " ", b).strip() for b in bits if b and b.strip())
    return out[:150]


def _clean_paper(sid: str) -> dict:
    """An answer sheet as it is handed in: the heading, then each question with its marks in brackets, the
    student's answer as plain text and the marks given. Nothing about how the exam was kept or checked."""
    reader_ok(sid, None)
    with LOCK:
        finalize_if_over(load_setup(sid))
    s = load_saved(sid)
    paper_ = exam_paper(sid)
    cfg = load_setup(sid)
    lang = cfg.get("lang", "ta")
    en = lang == "en"
    e = html.escape
    marking = bool(s.get("finished")) and marks_visible(sid)
    fm = final_marks(sid, paper_, s["answers"], lang) if marking else None
    secs = paper_.get("sections") or [{"id": None, "title_ta": "", "title_en": ""}]
    rows = []
    for sec in secs:
        qlist = [(i, q) for i, q in enumerate(paper_["questions"]) if q.get("section") == sec["id"]]
        if not qlist:
            continue
        if sec.get("title_ta") or sec.get("title_en"):
            rows.append(f'<h2 class="cp-sec">{e(sec.get("title_en" if en else "title_ta", ""))}</h2>')
        for i, q in qlist:
            top = q.get("marks", 0)
            plain = _plain_answer(q, s["answers"][i], lang)
            opts_line = ""
            if q.get("type") == "choose":
                opts, _alt = option_texts(q, lang)
                opts_line = '<p class="cp-opts">' + "&emsp;".join(f"({option_letter(j, lang)}) {e(o)}" for j, o in enumerate(opts)) + "</p>"
            if plain and q.get("type", "short") in ("short", "long"):
                body = "".join(f'<p class="cp-ans">{e(t)}</p>' for t in s["answers"][i])
            else:
                body = opts_line + (f'<p class="cp-ans">{"Answer" if en else "விடை"}: {e(plain)}</p>' if plain and q.get("type") == "choose" else
                       f'<p class="cp-ans">{e(plain)}</p>' if plain else f'<p class="cp-ans cp-none">{"No answer" if en else "விடை இல்லை"}</p>')
            got = ""
            if fm and fm["per"][i][0] is not None:
                got = f'<p class="cp-got">{"Marks" if en else "மதிப்பெண்"}: {num(fm["per"][i][0])} / {top}</p>'
            qtext = re.sub(r"_{3,}", "______", q_text(q, lang))
            rows.append(f'<article class="cp-q"><p class="cp-qt"><span class="cp-n">{i + 1}.</span> <span class="cp-t">{e(qtext)}</span> '
                        f'<span class="cp-m">[{top}]</span></p>{body}{got}</article>')
    title = (paper_.get("title_en") or paper_["title"]) if en else paper_["title"]
    out_of = sum(q.get("marks", 0) for q in paper_["questions"])
    given_any = bool(fm) and any(v[0] is not None for v in fm["per"].values())
    total = f'{num(fm["total"])} / {fm["out_of"]}' if given_any else f"___ / {out_of}"
    head = (f'<header class="cp-head"><p class="cp-school">{"Answer sheet" if en else "விடைத்தாள்"}</p>'
            f'<h1 class="cp-title">{e(title)}</h1>{_id_box(cfg, s, lang, total)}</header>')
    return {"title": title, "html": f'<main class="qpaper sheet-paper">{head}\n{"".join(rows)}</main>'}


CLEAN_HEAD = """<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{title}</title>
<link rel="stylesheet" href="/static/style.css">
<link rel="stylesheet" href="/static/sheet.css">"""


@app.get("/print/answer-paper/{sid}", response_class=HTMLResponse)
def print_answer_paper(sid: str, download: int = Query(0, ge=0, le=1)):
    """One student's answer sheet on its own, for printing or saving as a PDF (round 57). The page's
    title is the file name; with download=1 the print window opens by itself."""
    if not SID.fullmatch(sid) or not (session_dir(sid) / "setup.json").exists():
        raise HTTPException(404, "no such answer paper")
    if not (session_dir(sid) / "session.json").exists():
        raise HTTPException(404, "this student has not started the exam yet, so there is no answer sheet")
    part = _clean_paper(sid)
    cfg = load_setup(sid)
    lang = cfg.get("lang", "ta")
    e = html.escape
    fname = _sheet_file_name(cfg, part["title"])
    note = ('<p class="dl-note">Choose <b>Save as PDF</b> as the destination in the print window, then Save.</p>')
    auto = ('<script>addEventListener("load", () => setTimeout(() => print(), 400));</script>' if download else "")
    return f"""<!doctype html><html lang="{e(lang)}"><head>{CLEAN_HEAD.format(title=e(fname))}</head><body class="sheet clean">
<header class="no-print-head" lang="en"><p class="tools"><button onclick="window.print()">Print / Save as PDF</button>
<a href="/sheet/{e(sid)}">Back to the answer paper</a></p>{note}</header>
{part["html"]}{auto}</body></html>"""


@app.get("/print/answer-papers", response_class=HTMLResponse)
def print_answer_papers(sitting: str = Query("", max_length=12), paper_id: str = Query("", max_length=60)):
    """Every submitted answer paper of a class exam (or of one paper), one after the other for printing."""
    first, rows, missing, _nq = _print_scope(paper_id, sitting)
    e = html.escape
    rows = sorted(rows, key=lambda r: _sort_name(r[0]))
    anyc = (rows[0][0] if rows else (missing[0][0] if missing else first))
    cover = "".join([
        '<section class="print-cover"><p class="qp-title">Answer papers</p>',
        '<p class="qp-meta">' + " · ".join(_scope_lines(first, anyc, paper_id)) + "</p>",
        f'<p class="qp-meta">{_plural(len(rows), "answer paper", "answer papers")}</p>',
        ('<p class="qp-meta not-submitted">Not submitted: ' + ", ".join(
            f'{e(c.get("student") or "No name")} ({e(_short_why(why))})'
            for c, why in sorted(missing, key=lambda m: _sort_name(m[0]))) + "</p>") if missing else "",
        "</section>"])
    papers_ = []
    for cfg, _s, _p, _fm in rows:
        try:
            part = _clean_paper(cfg["id"])
        except HTTPException:
            continue
        papers_.append(part["html"])
    if not papers_:
        papers_ = ['<main class="qpaper sheet-paper"><p>No answer paper has been submitted yet.</p></main>']
    body = cover + '\n<div class="page-break"></div>\n'.join(papers_)
    if not rows:
        body = cover + papers_[0]
    return _print_page("Answer papers" + (f" · {first['class_name']}" if first and first.get("class_name") else ""), body)


@app.get("/print/marks", response_class=HTMLResponse)
def print_marks(sitting: str = Query("", max_length=12), paper_id: str = Query("", max_length=60)):
    """The class mark list on one page: a row for each student, a column for each question."""
    first, rows, missing, nq = _print_scope(paper_id, sitting)
    e = html.escape
    lines = [(_sort_name(c), c, (s, p_, fm), None) for c, s, p_, fm in rows] + [(_sort_name(c), c, None, why) for c, why in missing]
    lines.sort(key=lambda x: x[0])
    anyc = lines[0][1] if lines else first
    head = "<tr><th>No.</th><th>Student</th>" + "".join(f"<th>Q{i + 1}</th>" for i in range(nq)) + "<th>Total</th><th>Out of</th><th>Note</th></tr>"
    trs = []
    for n, (_k, c, got, why) in enumerate(lines, 1):
        who = e(c.get("student") or "No name")
        if got:
            s, p_, fm = got
            cells = "".join(f'<td class="n">{e(num(fm["per"][i][0]) if i in fm["per"] and fm["per"][i][0] is not None else "—")}</td>'
                            if i < len(p_["questions"]) else "<td></td>" for i in range(nq))
            notes = []
            if not s["integrity"]["ok"]:
                notes.append("check this paper")
            if fm["to_mark"]:
                notes.append(f'{fm["to_mark"]} to mark')
            trs.append(f'<tr><td class="n">{n}</td><td>{who}</td>{cells}<td class="n"><b>{e(num(fm["total"]))}</b></td>'
                       f'<td class="n">{fm["out_of"]}</td><td>{e("; ".join(notes))}</td></tr>')
        else:
            try:
                out_of = sum(q.get("marks", 0) for q in exam_paper(c["id"])["questions"])
            except HTTPException:
                out_of = ""
            note = _short_why(why)
            trs.append(f'<tr><td class="n">{n}</td><td>{who}</td>{"<td></td>" * nq}<td class="n"></td>'
                       f'<td class="n">{out_of}</td><td>{e(note)}</td></tr>')
    body = (f'<main class="qpaper sheet-paper marks-page"><header class="qp-head"><p class="qp-title">Mark list</p>'
            f'<p class="qp-meta">{" · ".join(_scope_lines(first, anyc, paper_id))} · {_plural(len(lines), "student", "students")}</p></header>'
            + (f'<table class="marklist"><thead>{head}</thead><tbody>{"".join(trs)}</tbody></table>' if lines
               else "<p>Nobody has taken this exam yet.</p>") + "</main>")
    return _print_page("Marks" + (f" · {first['class_name']}" if first and first.get("class_name") else ""), body)


MARKING_JS = """<script>
(() => {
  const msg = document.getElementById("give-msg");
  const boxes = [...document.querySelectorAll(".give-in")];
  const notes = [...document.querySelectorAll(".cmt-in")];
  const all = [...boxes, ...notes];
  const saved = new Map(all.map((b) => [b, b.value.trim()]));  // what the server has for each box
  const flight = new Map();                                       // a save under way (Enter and "change" both fire)
  const isNote = (b) => b.classList.contains("cmt-in");
  const bad = (inp, v) => v !== "" && !(Number(v) >= 0 && Number(v) <= Number(inp.max) && Number(v) * 2 === Math.round(Number(v) * 2));
  async function send(inp, v, quiet) {
    const q = Number(inp.dataset.q), n = q + 1;
    if (!isNote(inp) && bad(inp, v)) {
      msg.textContent = `Question ${n}: marks must be from 0 to ${inp.max} (halves allowed). Not saved yet.`;
      if (!quiet) inp.focus();
      return false;
    }
    msg.textContent = "Saving…";
    let r, d;
    try {
      r = await fetch("/api/session/__SID__/grades", {method: "POST", credentials: "same-origin", keepalive: true,
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify(isNote(inp) ? {comments: {[q]: v}} : {marks: {[q]: v === "" ? null : Number(v)}})});
      d = await r.json().catch(() => ({}));
    } catch (_) {
      msg.textContent = `Question ${n} NOT saved: no connection to the teacher computer. It is still in the box; change it again to retry.`;
      return false;
    }
    if (!r.ok) {
      msg.textContent = `Question ${n} NOT saved: ` + (typeof d.detail === "string" ? d.detail : `error ${r.status}`);
      return false;
    }
    saved.set(inp, v);
    document.getElementById("give-total").textContent = `${d.total} / ${d.out_of}`;
    document.getElementById("give-left").textContent = d.to_mark ? `(${d.to_mark} answer${d.to_mark === 1 ? "" : "s"} still to mark)` : "(all marked)";
    document.getElementById("give-done").textContent = d.marked;
    if (!isNote(inp) && v === "" && d.per && d.per[q] != null) {  // an emptied box shows the app's mark again
      inp.value = String(d.per[q]);
      saved.set(inp, inp.value);
    }
    msg.textContent = isNote(inp) ? `Saved the comment for question ${n}.` :
      `Saved question ${n}. Total ${d.total} / ${d.out_of}` + (d.to_mark ? `, ${d.to_mark} still to mark.` : ", all marked.");
    return true;
  }
  function save(inp, quiet) {
    const v = inp.value.trim();
    const f = flight.get(inp);
    if (f && f.v === v) return f.p;
    if (saved.get(inp) === v) return Promise.resolve(true);
    const p = send(inp, v, quiet).finally(() => flight.delete(inp));
    flight.set(inp, {v, p});
    return p;
  }
  const timers = new Map();
  all.forEach((inp) => {
    inp.addEventListener("change", () => { clearTimeout(timers.get(inp)); save(inp); });
    inp.addEventListener("input", () => {  // autosave a moment after the typing stops
      clearTimeout(timers.get(inp));
      if (inp.value.trim() !== saved.get(inp)) msg.textContent = "Not saved yet…";
      timers.set(inp, setTimeout(() => save(inp, true), 900));
    });
  });
  for (const b of document.querySelectorAll(".q-set")) b.addEventListener("click", async () => {
    const inp = boxes.find((x) => x.dataset.q === b.dataset.q);
    inp.value = b.dataset.v;
    await save(inp);
  });
  boxes.forEach((inp, i) => {
    inp.addEventListener("keydown", async (ev) => {
      if (ev.key !== "Enter") return;
      ev.preventDefault();
      clearTimeout(timers.get(inp));
      if (!(await save(inp))) return;  // a mark that was not saved keeps the cursor where it is
      const next = boxes[i + 1] || document.querySelector(".next-mark");
      if (next) next.focus();
    });
  });
  // leaving at once (Back, Next student) waits for the save; a mark that did not save keeps the teacher here
  for (const a of document.querySelectorAll(".no-print-head a, a.leave, a.next-mark")) a.addEventListener("click", async (ev) => {
    if (ev.button !== 0 || ev.metaKey || ev.ctrlKey || ev.shiftKey || ev.altKey) return;
    const todo = all.filter((b) => b.value.trim() !== saved.get(b) || flight.has(b));
    if (!todo.length) return;
    ev.preventDefault();
    const oks = await Promise.all(todo.map((b) => save(b)));
    if (oks.every(Boolean)) location.href = a.href;
  });
  // "Suggest a mark": key points found (no AI), and with a key a model's mark and reason; never saved by itself
  for (const btn of document.querySelectorAll(".suggest-btn")) btn.addEventListener("click", async () => {
    const q = btn.dataset.q, out = document.getElementById("suggest-" + q);
    const inp = boxes.find((b) => b.dataset.q === q);
    btn.disabled = true;
    out.textContent = "Reading the answer…";
    let d;
    try {
      const r = await fetch("/api/session/__SID__/suggest-mark", {method: "POST", credentials: "same-origin",
        headers: {"Content-Type": "application/json"}, body: JSON.stringify({q: Number(q)})});
      d = await r.json().catch(() => ({}));
      if (!r.ok) { out.textContent = typeof d.detail === "string" ? d.detail : `No suggestion (error ${r.status}).`; btn.disabled = false; return; }
    } catch (_) {
      out.textContent = "No suggestion: no connection to the teacher computer.";
      btn.disabled = false;
      return;
    }
    out.textContent = "";
    const line = (t) => { const p = document.createElement("span"); p.className = "suggest-line"; p.textContent = t; out.append(p); };
    const s = d.suggestion;
    if (s) {
      line(`Suggested: ${s.marks} / ${d.marks_out_of}. ${s.reason}`);
      if (s.missing && s.missing.length) line(`Not in the answer: ${s.missing.join(", ")}.`);
      if (inp) {
        const use = document.createElement("button");
        use.type = "button";
        use.className = "suggest-use";
        use.textContent = `Give ${s.marks}`;
        use.setAttribute("aria-label", `Give ${s.marks} marks for question ${Number(q) + 1}`);
        use.addEventListener("click", async () => { inp.value = String(s.marks); await save(inp); inp.focus(); });
        out.append(use);
      }
      line(`A suggestion from AI (${s.engine === "claude" ? "Claude" : "Groq"}): read the answer and decide; nothing is saved until you give the mark.`);
    } else {
      if (d.key_points) line(`Key points found: ${d.found.length ? d.found.join(", ") : "none"}.` + (d.missing.length ? ` Not found: ${d.missing.join(", ")}.` : ""));
      line(d.busy ? "Too many suggestions this minute: try again shortly." :
           d.ai ? "The AI could not suggest a mark just now; please mark it yourself." :
           (d.key_points ? "" : "This question has no key points. ") + "No AI key is set on this computer, so no mark is suggested.");
    }
    btn.disabled = false;
  });
  window.addEventListener("beforeunload", (ev) => {
    if (all.some((b) => b.value.trim() !== saved.get(b) && !flight.has(b))) { ev.preventDefault(); ev.returnValue = ""; }
  });
})();
</script>"""


@app.get("/paper/{paper_id}/print", response_class=HTMLResponse)
def print_paper(paper_id: str, lang: Literal["ta", "en"] = "ta", answers: int = Query(0, ge=0, le=1)):
    """The question paper laid out for printing: for the invigilator to follow along, or for the
    school's file. The answers are left out unless the teacher asks for them."""
    paper_ = read_json(paper_path(paper_id))
    langs = paper_langs(paper_) or [paper_.get("lang", "ta")]
    if lang not in langs:
        lang = langs[0]
    e = html.escape
    en = lang == "en"
    letters = "abcdef" if en else "அஆஇஈஉஊ"
    pick = lambda d, k="text": (d.get(f"{k}_{lang}") or d.get(f"{k}_ta") or d.get(f"{k}_en") or "")
    opt = lambda o: o.get(lang) or o.get("ta") or o.get("en") or ""
    secs = {x["id"]: x for x in paper_.get("sections", [])}
    qs = paper_["questions"]
    out, last_sec, i, n = [], None, 0, 0
    while i < len(qs):
        q = qs[i]
        sec = q.get("section")
        if sec and sec != last_sec and sec in secs:
            out.append(f'<h2 class="qp-sec">{e(pick(secs[sec], "title"))}</h2>')
        last_sec = sec
        n += 1
        key = []
        m = q.get("match")
        if isinstance(m, dict):  # one "match the following" block: its pairs are stored one per question
            group = [q]
            while i + 1 < len(qs) and isinstance(qs[i + 1].get("match"), dict) and qs[i + 1]["match"].get("group") == m.get("group"):
                i += 1
                group.append(qs[i])
            right = q.get("options", [])
            rows = "".join(f'<tr><td>{k + 1}. {e(g["match"].get("left", ""))}</td>'
                           f'<td>{e(letters[k]) if k < len(letters) else ""}) {e(opt(right[k])) if k < len(right) else ""}</td></tr>'
                           for k, g in enumerate(group))
            body = f'<p class="qp-q">{e(m.get("text") or ("Match the following" if en else "பொருத்துக"))}</p><table class="match">{rows}</table>'
            marks = sum(g.get("marks", 0) for g in group)
            key = [f'{k + 1} → {letters[g["correct"]] if isinstance(g.get("correct"), int) and g["correct"] < len(letters) else "?"}'
                   for k, g in enumerate(group)]
        else:
            body = f'<p class="qp-q">{e(pick(q))}</p>'
            if q.get("options"):
                body += '<ul class="qp-opts">' + "".join(
                    f'<li><span class="let">{e(letters[k]) if k < len(letters) else ""})</span> {e(opt(o))}</li>'
                    for k, o in enumerate(q["options"])) + "</ul>"
            marks = q.get("marks", 0)
            if isinstance(q.get("correct"), int) and q.get("options"):
                c = q["correct"]
                key.append(f'{letters[c] if c < len(letters) else ""}) {opt(q["options"][c])}')
            if q.get("accept"):
                key.append(" / ".join(q["accept"]))
            if q.get("model_answer"):
                key.append(("Model answer: " if en else "மாதிரி விடை: ") + q["model_answer"])
            if q.get("key_terms") and q.get("type") in ("short", "long"):
                key.append(("Key points: " if en else "முக்கியச் சொற்கள்: ") + ", ".join(q["key_terms"]))
        ans = (f'<p class="qp-key">{"Answer" if en else "விடை"}: {e(" · ".join(key))}</p>' if answers and key else "")
        out.append(f'<article class="qp-item"><span class="qp-n">{n}.</span><div class="qp-body">{body}{ans}</div>'
                   f'<span class="qp-m">({marks})</span></article>')
        i += 1
    title = (paper_.get("title_en") or paper_["title"]) if en else paper_["title"]
    total = sum(q.get("marks", 0) for q in qs)
    mins = paper_.get("minutes")
    meta = (f'{"Time" if en else "நேரம்"}: {f"{mins} min" if mins else ("no limit" if en else "வரம்பு இல்லை")} · '
            f'{"Marks" if en else "மதிப்பெண்கள்"}: {total}')
    warn = ('<p class="qp-meta key-warn">With answers: for teachers only. Keep this copy away from students.</p>'
            if answers else "")
    return f"""<!doctype html><html lang="{lang}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{e(title)}{" · with answers" if answers else ""}</title>
<link rel="stylesheet" href="/static/style.css"></head><body class="sheet print-paper">
<header class="no-print-head"><p class="tools"><button onclick="window.print()">Print / Save as PDF</button>
<a href="/teacher#papers">← Back to question papers</a></p></header>
<main class="qpaper sheet-paper"><header class="qp-head"><p class="qp-title">{e(title)}</p>
<p class="qp-meta">{meta}</p>{warn}</header>
{''.join(out)}</main></body></html>"""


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
    off = ({"talk.js"} if not talk.enabled() else set()) | ({"results.js"} if not results_enabled() else set())
    imports = {f"/static/{n}": f"/static/{n}?v={v}" for n, v in ver.items() if n.endswith(".js") and n not in off}
    importmap = f'<script type="importmap">{json.dumps({"imports": imports})}</script>'
    for n, v in ver.items():
        html = html.replace(f'"/static/{n}"', f'"/static/{n}?v={v}"')
    html = html.replace("</head>", f"  {importmap}\n</head>", 1)
    if page in ("index.html", "results.html", "exams.html"):  # speech-only respellings: after the import map (which must come before
        # any module script), before the page's own scripts, which are in the body
        html = html.replace("</head>", f'  <script type="module" src="/static/say_as.js?v={ver["say_as.js"]}"></script>\n</head>', 1)
    return html


@app.get("/teacher", response_class=HTMLResponse)
def teacher():
    return _versioned("teacher.html")


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    # With exams on the list, the student's screen is the list: the teacher's exams, in their own
    # language, and a proper start. An exam link (?session=) and practice (?practice=1) open as before;
    # with no exam on the list the page is exactly as it was (the language chooser and a practice exam).
    qp = request.query_params
    if "session" not in qp and "practice" not in qp and exams_open():
        return RedirectResponse("/exams" + ("?debug=1" if qp.get("debug") == "1" else ""), status_code=303)
    page = _versioned("index.html")
    if talk.enabled():  # the add-on that speaks talk-mode replies; with the switch off the page is as before
        v = hashlib.sha1((STATIC / "talk.js").read_bytes()).hexdigest()[:10]
        page = page.replace("</body>", f'<script type="module" src="/static/talk.js?v={v}"></script>\n</body>', 1)
    if "session" in qp:  # opened from the exam list after "start": begins the exam by itself (see handoff.js)
        v = hashlib.sha1((STATIC / "handoff.js").read_bytes()).hexdigest()[:10]
        page = page.replace("</body>", f'<script src="/static/handoff.js?v={v}"></script>\n</body>', 1)
    return page


@app.get("/results", response_class=HTMLResponse)
def results_page():
    if not results_enabled():
        raise HTTPException(404, "spoken results are off on this computer")
    return _versioned("results.html")


from . import secure  # noqa: E402  (round 59: photos during a timed exam; after everything above exists)
app.include_router(secure.router)
