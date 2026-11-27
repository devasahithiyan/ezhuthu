"""Ezhuthu: blind students write exams by voice, in Tamil, without a scribe. FastAPI backend."""
import base64
import html
import json
import os
import re
import time
import uuid
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import engines
from .papers import PaperError, build_paper, save_new_paper
from .scribe_core import (clean_utterance, parse_command, parse_intent, replay_sources,
                          verify_session)

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "static"
BUILTIN_PAPERS = ROOT / "data" / "papers"
DATA = Path(os.environ.get("DATA_DIR", ROOT / "sessions"))
SESSIONS = DATA
USER_PAPERS = DATA / "_papers"
USER_PAPERS.mkdir(parents=True, exist_ok=True)
SID = re.compile(r"^[a-z0-9-]{8,64}$")
AUDIO_NAME = re.compile(r"^e[0-9a-z-]{1,40}\.wav$")
MAX_AUDIO_B64 = 12_000_000  # ~9 MB of WAV, about 4.5 minutes at 16 kHz

app = FastAPI(title="Ezhuthu", version="0.2.0")


# ---------------------------------------------------------------- config + papers
@app.get("/api/config")
def config():
    """Which engines are active. The UI reads this to choose Wispr or browser speech."""
    notes = []
    if not engines.claude_enabled():
        notes.append("ANTHROPIC_API_KEY not set: edit commands use the built-in rule parser only.")
    return {"stt": "wispr-api" if engines.wispr_enabled() else "browser",
            "inputs": ["wispr-app", "voice"], "claude": engines.claude_enabled(), "notes": notes}


def paper_path(paper_id: str) -> Path:
    if not re.fullmatch(r"[a-z0-9_-]{1,60}", paper_id or ""):
        raise HTTPException(404, "paper not found")
    for folder in (BUILTIN_PAPERS, USER_PAPERS):
        p = folder / f"{paper_id}.json"
        if p.exists():
            return p
    raise HTTPException(404, "paper not found")


def load_paper(paper_id: str) -> dict:
    d = json.loads(paper_path(paper_id).read_text(encoding="utf-8"))
    d["id"] = paper_id
    return d


@app.get("/api/papers")
def papers():
    out = []
    for folder in (BUILTIN_PAPERS, USER_PAPERS):
        for p in sorted(folder.glob("*.json")):
            d = json.loads(p.read_text(encoding="utf-8"))
            out.append({"id": p.stem, "title": d["title"], "title_en": d.get("title_en", ""),
                        "questions": len(d["questions"]), "minutes": d.get("minutes"),
                        "by_teacher": folder == USER_PAPERS})
    return out


@app.get("/api/papers/{paper_id}")
def paper(paper_id: str):
    return load_paper(paper_id)


class PaperIn(BaseModel):
    title: str = Field(..., max_length=200)
    minutes: int | None = None
    text: str = Field(..., max_length=30_000)


@app.post("/api/papers")
def create_paper(body: PaperIn):
    """Teacher builds a paper from dictated text (one question per line)."""
    try:
        p = build_paper(body.title, body.minutes, body.text)
    except PaperError as e:
        raise HTTPException(400, str(e))
    return {"id": save_new_paper(USER_PAPERS, p), "questions": len(p["questions"])}


# ---------------------------------------------------------------- exam setup (invigilator)
def session_dir(sid: str) -> Path:
    if not SID.fullmatch(sid or ""):
        raise HTTPException(400, "bad session id")
    return SESSIONS / sid


class SetupIn(BaseModel):
    paper_id: str
    mode: Literal["exam", "practice"] = "practice"
    input: Literal["wispr-app", "voice"] = "wispr-app"
    extra_minutes: int = Field(0, ge=0, le=240)
    student: str = Field("", max_length=80)


@app.post("/api/setup")
def setup(body: SetupIn):
    """Invigilator (or parent) prepares a session. The student then only presses space."""
    paper_ = load_paper(body.paper_id)
    sid = uuid.uuid4().hex[:16]
    d = session_dir(sid)
    (d / "audio").mkdir(parents=True)
    minutes = None
    if body.mode == "exam" and paper_.get("minutes"):
        minutes = paper_["minutes"] + body.extra_minutes
    cfg = {"id": sid, "paper_id": body.paper_id, "mode": body.mode, "input": body.input, "minutes": minutes,
           "extra_minutes": body.extra_minutes, "student": body.student.strip(), "created": time.time()}
    (d / "setup.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=1), encoding="utf-8")
    return cfg


@app.get("/api/session/{sid}")
def get_session(sid: str):
    """Setup plus any saved progress, so a reloaded tab resumes where it was."""
    d = session_dir(sid)
    if not (d / "setup.json").exists():
        raise HTTPException(404, "session not found")
    out = json.loads((d / "setup.json").read_text(encoding="utf-8"))
    if (d / "session.json").exists():
        s = json.loads((d / "session.json").read_text(encoding="utf-8"))
        out.update({k: s[k] for k in ("answers", "events", "started", "finished") if k in s})
    return out


@app.get("/api/sessions")
def sessions():
    rows = []
    for d in sorted(SESSIONS.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
        if not (d / "setup.json").exists():
            continue
        cfg = json.loads((d / "setup.json").read_text(encoding="utf-8"))
        if cfg["mode"] == "practice" and not (d / "session.json").exists():
            continue  # a practice tab that was opened but never used
        row = {k: cfg.get(k) for k in ("id", "paper_id", "mode", "minutes", "student", "created")}
        if (d / "session.json").exists():
            s = json.loads((d / "session.json").read_text(encoding="utf-8"))
            row.update({"finished": s.get("finished"), "integrity": s["integrity"]["ok"],
                        "answered": sum(1 for a in s["answers"] if a)})
        rows.append(row)
    return rows[:200]


# ---------------------------------------------------------------- speech + text
class SttIn(BaseModel):
    audio: str = Field(..., description="base64 16 kHz mono WAV")
    dictionary: list[str] = []
    before_text: str = ""
    session_id: str | None = None
    event_id: str | None = None


def keep_recording(session_id: str, event_id: str, audio_b64: str) -> bool:
    """Store one utterance's audio as evidence behind the audit log. Refuses anything that is
    not a WAV file for an existing, unfinished session."""
    name = f"{event_id}.wav"
    d = session_dir(session_id)
    if not AUDIO_NAME.fullmatch(name) or not (d / "audio").exists():
        return False
    if (d / "session.json").exists() and json.loads((d / "session.json").read_text(encoding="utf-8")).get("finished"):
        return False
    try:
        raw = base64.b64decode(audio_b64, validate=True)
    except ValueError:
        return False
    if raw[:4] != b"RIFF" or raw[8:12] != b"WAVE":
        return False
    (d / "audio" / name).write_bytes(raw)
    return True


class AudioIn(BaseModel):
    session_id: str
    event_id: str
    audio: str = Field(..., max_length=MAX_AUDIO_B64)


@app.post("/api/audio")
def audio_upload(body: AudioIn):
    """Wispr Flow app mode: the words arrive typed by Wispr Flow, and the browser uploads the
    matching stretch of microphone audio separately so the teacher can replay it."""
    if not keep_recording(body.session_id, body.event_id, body.audio):
        raise HTTPException(400, "recording not accepted")
    return {"ok": True}


@app.post("/api/stt")
def stt(body: SttIn):
    if len(body.audio) > MAX_AUDIO_B64:
        raise HTTPException(413, "recording too long")
    # Keep every recording first, whatever the transcription result: it is the evidence.
    if body.session_id and body.event_id:
        keep_recording(body.session_id, body.event_id, body.audio)
    try:
        return engines.stt_wispr(body.audio, body.dictionary[:200], body.before_text[-2000:])
    except engines.EngineError as e:
        raise HTTPException(503, str(e))


class TextIn(BaseModel):
    text: str = Field(..., max_length=5000)
    n_sentences: int = 0


@app.post("/api/clean")
def clean(body: TextIn):
    """Cleanup + trace guard. Returned sentences contain only words the student said."""
    return clean_utterance(body.text)


@app.post("/api/intent")
def intent(body: TextIn):
    return {"intent": parse_intent(body.text)}


@app.post("/api/command")
def command(body: TextIn):
    cmd = parse_command(body.text)
    source = "rules"
    if cmd is None:
        cmd = engines.claude_parse_command(body.text, body.n_sentences)
        source = "claude" if cmd else "none"
    return {"command": cmd, "source": source}


# ---------------------------------------------------------------- saving + answer sheet
class SessionIn(BaseModel):
    id: str
    paper_id: str
    answers: list[list[str]]
    events: list[dict]
    started: float
    finished: float | None = None


@app.post("/api/session")
def save_session(s: SessionIn):
    """Saved after every change, so nothing is lost if the browser closes.
    The server re-checks integrity itself; it never trusts the browser's claim."""
    d = session_dir(s.id)
    if not (d / "setup.json").exists():
        raise HTTPException(404, "session not set up")
    cfg = json.loads((d / "setup.json").read_text(encoding="utf-8"))
    if cfg["paper_id"] != s.paper_id:
        raise HTTPException(400, "paper does not match setup")
    if (d / "session.json").exists():
        old = json.loads((d / "session.json").read_text(encoding="utf-8"))
        if old.get("finished"):
            raise HTTPException(409, "exam already submitted")
    paper_ = load_paper(s.paper_id)
    if len(s.answers) != len(paper_["questions"]):
        raise HTTPException(400, "answer count does not match paper")
    data = {**cfg, **s.model_dump()}
    data["integrity"] = verify_session(data)
    data["saved"] = time.time()
    (d / "session.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    with open(d / "audit.jsonl", "w", encoding="utf-8") as f:
        for e in s.events:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
    (d / "answer_sheet.txt").write_text(render_text(paper_, data), encoding="utf-8")
    return {"ok": True, "integrity": data["integrity"], "sheet": f"/sheet/{s.id}"}


def load_saved(sid: str) -> dict:
    p = session_dir(sid) / "session.json"
    if not p.exists():
        raise HTTPException(404, "session not found")
    return json.loads(p.read_text(encoding="utf-8"))


def render_text(paper_: dict, s: dict) -> str:
    when = time.strftime("%Y-%m-%d %H:%M", time.localtime(s["started"]))
    lines = [paper_["title"],
             f"Session {s['id']} · {s.get('mode', 'practice')} mode · started {when}"
             + (f" · student {s['student']}" if s.get("student") else ""),
             f"Integrity: {'VERIFIED' if s['integrity']['ok'] else 'PROBLEMS FOUND'} "
             f"({s['integrity']['events']} logged events)", ""]
    for i, q in enumerate(paper_["questions"]):
        lines.append(f"{i + 1}. {q['text_ta']} ({q['marks']})")
        ans = s["answers"][i]
        lines += [f"   {j + 1}) {t}" for j, t in enumerate(ans)] or ["   (no answer)"]
        lines.append("")
    if not s["integrity"]["ok"]:
        lines += ["Integrity problems:"] + [f" - {p}" for p in s["integrity"]["problems"]]
    return "\n".join(lines) + "\n"


@app.get("/api/session/{sid}/audio/{name}")
def audio(sid: str, name: str):
    if not AUDIO_NAME.fullmatch(name):
        raise HTTPException(404, "not found")
    p = session_dir(sid) / "audio" / name
    if not p.exists():
        raise HTTPException(404, "not found")
    return FileResponse(p, media_type="audio/wav")


@app.get("/api/session/{sid}/file/{name}")
def download(sid: str, name: str):
    if name not in ("answer_sheet.txt", "audit.jsonl", "session.json"):
        raise HTTPException(404, "not found")
    p = session_dir(sid) / name
    if not p.exists():
        raise HTTPException(404, "not found")
    return FileResponse(p, filename=f"ezhuthu_{sid}_{name}")


@app.get("/sheet/{sid}", response_class=HTMLResponse)
def sheet(sid: str):
    """Read-only answer sheet for a teacher or invigilator, with the student's own voice
    available behind every sentence."""
    s = load_saved(sid)
    paper_ = load_paper(s["paper_id"])
    e = html.escape
    ok = s["integrity"]["ok"]
    sources = replay_sources(s["events"], len(paper_["questions"]))
    adir = session_dir(sid) / "audio"
    rows = []
    for i, q in enumerate(paper_["questions"]):
        items = []
        for j, t in enumerate(s["answers"][i]):
            src = sources[i][j] if j < len(sources[i]) else None
            play = (f' <audio controls preload="none" src="/api/session/{e(sid)}/audio/{e(src)}"></audio>'
                    if src and (adir / src).exists() else "")
            items.append(f"<li>{e(t)}{play}</li>")
        ans = "".join(items) or "<li><em>No answer</em></li>"
        rows.append(f"<section><h2>{i + 1}. {e(q['text_ta'])} <small>({q['marks']})</small></h2>"
                    f"<p class='en'>{e(q.get('text_en', ''))}</p><ol>{ans}</ol></section>")
    probs = "".join(f"<li>{e(p)}</li>" for p in s["integrity"]["problems"])
    has_audio = any(adir.glob("*.wav")) if adir.exists() else False
    status = (f"Integrity verified: every word traces to the student's own speech, and the audit log "
              f"({s['integrity']['events']} events) reproduces this sheet." if ok else
              "Integrity problems found. Check the list below before accepting this sheet.")
    when = time.strftime("%d %b %Y, %H:%M", time.localtime(s["started"]))
    return f"""<!doctype html><html lang="ta"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Answer sheet</title>
<link rel="stylesheet" href="/static/style.css"></head><body class="sheet">
<header><h1>{e(paper_['title'])}</h1><p class="en">{e(paper_.get('title_en', ''))}</p>
<p>{e(s.get('mode', 'practice').title())} mode · started {when}{' · ' + e(s['student']) if s.get('student') else ''}
{' · ' + str(s['minutes']) + ' min allowed' if s.get('minutes') else ''}</p>
<p class="badge {'ok' if ok else 'bad'}">{status}</p>{f'<ul>{probs}</ul>' if probs else ''}
<p>{'Press ▶ next to any sentence to hear exactly what the student said.' if has_audio else
    'No recordings were kept for this session (Chrome speech mode, or microphone access was refused).'}</p>
<p><a href="/api/session/{e(sid)}/file/answer_sheet.txt">Download answer sheet</a> ·
<a href="/api/session/{e(sid)}/file/audit.jsonl">Download audit log</a> ·
<a href="/teacher">Teacher page</a></p></header>
<main>{''.join(rows)}</main></body></html>"""


@app.get("/healthz", response_class=PlainTextResponse)
def healthz():
    return "ok"


app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/teacher", response_class=HTMLResponse)
def teacher():
    return (STATIC / "teacher.html").read_text(encoding="utf-8")


@app.get("/", response_class=HTMLResponse)
def index():
    return (STATIC / "index.html").read_text(encoding="utf-8")
