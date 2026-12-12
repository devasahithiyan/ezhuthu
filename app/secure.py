"""Round 59: three photos during a timed exam (the endpoints; one `include_router` line in main.py).

The student's tab sends up to three JPEGs at random moments, or a note that the camera was not
available. They are kept in <session>/photos/ with an index file. They are NOT audit events: the
audit log is the student's own, replayed to prove the answers, and a photo must never touch it."""
import json
import time

from fastapi import APIRouter, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse

from . import main as M

router = APIRouter()

PHOTO_MAX_BYTES = 400 * 1024
PHOTO_MAX_OK = 4  # three are planned; one spare for the photo at "I am done"
PHOTO_MAX_NOTES = 8  # "no camera" notes, so a modified tab cannot fill the disk with them
PHOTOS_EXPECTED = 3


# ---------------------------------------------------------------- three photos during a timed exam
def _photos_dir(sid: str):
    return M.session_dir(sid) / "photos"


def _index(sid: str) -> list:
    p = _photos_dir(sid) / "index.json"
    d = M.read_json_safe(p) if p.exists() else None
    items = d.get("items") if d else None
    return [i for i in items if isinstance(i, dict)] if isinstance(items, list) else []


def _is_jpeg(b: bytes) -> bool:
    return len(b) > 4 and b[:3] == b"\xff\xd8\xff" and b[-2:] == b"\xff\xd9"


@router.post("/api/session/{sid}/photo")
async def add_photo(sid: str, request: Request, x_session_token: str | None = Header(None)):
    """A JPEG (Content-Type image/jpeg), or a note {"ok": false, "reason": "..."} when the camera
    could not be used. Needs the session token; timed exams only; nothing starts the exam clock."""
    ctype = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
    if ctype not in ("image/jpeg", "application/json"):
        raise HTTPException(415, "send image/jpeg, or a JSON note")
    body = await request.body()
    if len(body) > PHOTO_MAX_BYTES:
        raise HTTPException(413, "the photo is too large")
    with M.LOCK:
        cfg = M.authorised(sid, x_session_token)
        if cfg.get("mode") != "exam":
            raise HTTPException(409, "photos are only taken in a timed exam")
        d = M.session_dir(sid)
        sp = d / "session.json"
        if sp.exists() and (M.read_json_safe(sp) or {}).get("finished"):
            raise HTTPException(409, "exam already submitted")
        items = _index(sid)
        now = time.time()
        start = cfg.get("started_server")
        at = max(0.0, now - start - M.paused_seconds(cfg, now)) if start else 0.0
        rec = {"t": now, "at": round(at)}
        if ctype == "image/jpeg":
            if not _is_jpeg(body):
                raise HTTPException(400, "that is not a JPEG picture")
            if sum(1 for i in items if i.get("ok")) >= PHOTO_MAX_OK:
                raise HTTPException(409, "enough photos were taken")
            n = max([i.get("n", 0) for i in items if isinstance(i.get("n"), int)] + [0]) + 1
            _photos_dir(sid).mkdir(exist_ok=True)
            (_photos_dir(sid) / f"{n}.jpg").write_bytes(body)
            rec.update({"n": n, "ok": True})
        else:
            try:
                note = json.loads(body.decode("utf-8"))
            except ValueError:
                note = None
            if not isinstance(note, dict) or note.get("ok") is not False:
                raise HTTPException(400, 'send {"ok": false, "reason": "..."}')
            if len(items) >= PHOTO_MAX_OK + PHOTO_MAX_NOTES:
                raise HTTPException(409, "enough notes were kept")
            reason = str(note.get("reason") or "camera not available")[:80]
            _photos_dir(sid).mkdir(exist_ok=True)
            rec.update({"n": max([i.get("n", 0) for i in items if isinstance(i.get("n"), int)] + [0]) + 1,
                        "ok": False, "reason": reason})
        M.write_json(_photos_dir(sid) / "index.json", {"items": items + [rec]})
    return {"ok": True, "n": rec["n"], "taken": sum(1 for i in items + [rec] if i.get("ok"))}


@router.get("/api/session/{sid}/photo-count")
def photo_count(sid: str, x_session_token: str | None = Header(None)):
    """How many photos the server holds, so a reloaded tab does not take them all again."""
    M.authorised(sid, x_session_token)
    items = _index(sid)
    return {"taken": sum(1 for i in items if i.get("ok")), "failed": sum(1 for i in items if not i.get("ok")),
            "total": len(items)}


@router.get("/api/session/{sid}/photos")
def list_photos(sid: str, k: str | None = Query(None)):
    """For the teacher (the answer paper): when each photo was taken, or why there is none."""
    M.reader_ok(sid, k)
    items = sorted(_index(sid), key=lambda i: i.get("t", 0))
    return {"expected": PHOTOS_EXPECTED, "mode": M.load_setup(sid).get("mode"),
            "items": [{"n": i.get("n"), "at": i.get("at", 0), "t": i.get("t"), "ok": bool(i.get("ok")),
                       "reason": i.get("reason"), **({"url": f"/api/session/{sid}/photos/{i['n']}.jpg"} if i.get("ok") else {})}
                      for i in items]}


@router.get("/api/session/{sid}/photos/{n}.jpg")
def photo_file(sid: str, n: int, k: str | None = Query(None)):
    M.reader_ok(sid, k)
    if not any(i.get("n") == n and i.get("ok") for i in _index(sid)):
        raise HTTPException(404, "no such photo")
    p = _photos_dir(sid) / f"{n}.jpg"
    if not p.exists():
        raise HTTPException(404, "no such photo")
    return FileResponse(p, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})


@router.get("/api/photos/counts")
def photo_counts():
    """{session id: {"ok": n, "failed": m}} for every session that has any, for the live view."""
    out = {}
    for d, cfg in M._setups():
        p = d / "photos" / "index.json"
        if p.exists():
            items = _index(cfg["id"])
            out[cfg["id"]] = {"ok": sum(1 for i in items if i.get("ok")), "failed": sum(1 for i in items if not i.get("ok"))}
    return out
