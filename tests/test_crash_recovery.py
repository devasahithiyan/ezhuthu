"""K8, crash and recovery (slow): kill the server, damage the files, fill the disk.

Run with EZHUTHU_SLOW=1 or -m slow. Seeded (EZHUTHU_SEED, default 53): the kill times and the damage.
Promises checked (round 39 and the round 53 plan):
  * after SIGKILL at any moment the server restarts, the session loads, every ACKNOWLEDGED utterance and
    save is there, and the audit (tools/verify_backup.py) passes;
  * one damaged paper never stops the lists, marks.csv, the sheet pages or export.zip; it is reported as
    damaged (404 "damaged", never a 500) and verify_backup names it;
  * a full disk gives a non-2xx answer (which app.js retries), never a fake "ok", and the old file is intact.
The audit.jsonl lag after a kill between two writes is R53-C4 (tests/test_r53_found.py), not asserted here."""
import errno
import json
import os
import random
import threading
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from tests.srvutil import Server, verify_backup

pytestmark = pytest.mark.slow
SEED = int(os.environ.get("EZHUTHU_SEED", "53"))
PAPER = "class10_science"
N_Q = len(json.loads((__import__("pathlib").Path(__file__).parent.parent / "data/papers/class10_science.json")
                     .read_text(encoding="utf-8"))["questions"])


def blank():
    return [[] for _ in range(N_Q)]


def jsonl(path):
    out = []
    for ln in path.read_bytes().split(b"\n"):  # lines are written with \n only
        if ln.strip():
            out.append(json.loads(ln.decode("utf-8")))
    return out


# ------------------------------------------------------------------ A. SIGKILL at random points
class Driver(threading.Thread):
    """A student who keeps speaking and saving, remembering only what the server ACKNOWLEDGED."""

    def __init__(self, base, sid, headers, acked, rng):
        super().__init__(daemon=True)
        self.base, self.sid, self.h, self.acked, self.rng = base, sid, headers, acked, rng
        self.stop = False
        self.i = len(acked["uids"])

    def run(self):
        with httpx.Client(base_url=self.base, timeout=5) as c:
            while not self.stop:
                self.i += 1
                try:
                    r = c.post("/api/clean", json={"text": f"sentence {self.i} about water", "session_id": self.sid}, headers=self.h)
                    if r.status_code != 200:
                        continue
                    u = r.json()
                    self.acked["uids"].append(u["uid"])
                    self.acked["sent"][u["uid"]] = u["sentences"]
                    q = self.i % 3
                    a = blank()
                    ev = []
                    for uid in self.acked["uids"]:
                        qq = self.acked["q"].setdefault(uid, q)
                        a[qq] = a[qq] + self.acked["sent"][uid]
                        ev.append({"type": "dictate", "q": qq, "u": uid})
                    r = c.post("/api/session", json={"id": self.sid, "paper_id": PAPER, "answers": a, "events": ev,
                                                     "q": q, "finished": False}, headers=self.h)
                    if r.status_code == 200 and r.json()["integrity"]["ok"]:
                        self.acked["saves"] = len(ev)
                except httpx.HTTPError:
                    return  # the server is gone


def test_sigkill_twenty_times(tmp_path):
    rng = random.Random(SEED)
    data = tmp_path / "data"
    data.mkdir()
    acked = {"uids": [], "sent": {}, "q": {}, "saves": 0}
    sid = h = None
    for it in range(20):
        srv = Server(data).start()
        try:
            with httpx.Client(base_url=srv.base, timeout=10) as c:
                assert c.get("/healthz").status_code == 200, f"[seed {SEED}] iteration {it}: no /healthz after restart"
                if sid is None:
                    j = c.post("/api/setup", json={"paper_id": PAPER, "mode": "practice", "lang": "en"}).json()
                    sid, h = j["id"], {"X-Session-Token": j["token"]}
                else:
                    r = c.get(f"/api/session/{sid}", headers=h)
                    assert r.status_code == 200, f"[seed {SEED}] iteration {it}: the session did not load: {r.status_code} {r.text[:150]}"
                    saved = r.json()
                    if acked["saves"]:
                        assert saved.get("events") and len(saved["events"]) >= acked["saves"], \
                            f"[seed {SEED}] iteration {it}: an acknowledged save is missing ({len(saved.get('events') or [])} < {acked['saves']})"
                eps = ["/api/sessions", "/api/marks.csv", "/api/export.zip", "/api/sittings"]
                if sid and (data / sid / "session.json").exists():
                    eps.append(f"/sheet/{sid}")  # a paper never saved has no sheet yet (404 by design)
                for ep in eps:
                    assert c.get(ep).status_code == 200, (it, ep)
            d = Driver(srv.base, sid, h, acked, rng)
            d.start()
            time.sleep(rng.uniform(0.05, 0.7))
            srv.kill()  # at a random moment: possibly between two writes of one request
            d.stop = True
            d.join(10)
        finally:
            srv.stop()
        # offline checks right after the kill
        recs = jsonl(data / sid / "utterances.jsonl") if (data / sid / "utterances.jsonl").exists() else []
        have = {r["uid"] for r in recs}
        missing = [u for u in acked["uids"] if u not in have]
        assert not missing, f"[seed {SEED}] iteration {it}: acknowledged utterances lost: {missing}"
        if (data / sid / "session.json").exists():
            s = json.loads((data / sid / "session.json").read_text(encoding="utf-8"))
            assert s["integrity"]["ok"], f"[seed {SEED}] iteration {it}: {s['integrity']}"
        code, rows = verify_backup(data)
        bad = [r for r in rows if r["status"] not in ("pass", "not started")]
        assert code == 0 and not bad, f"[seed {SEED}] iteration {it}: verify_backup: {bad[:2]}"
    assert len(acked["uids"]) > 20, "the driver barely ran: the test proves nothing"
    # the last restart can take the student on: a fresh save with everything acknowledged still verifies
    with Server(data) as srv, httpx.Client(base_url=srv.base, timeout=10) as c:
        a, ev = blank(), []
        for uid in acked["uids"]:
            a[acked["q"][uid]] += acked["sent"][uid]
            ev.append({"type": "dictate", "q": acked["q"][uid], "u": uid})
        r = c.post("/api/session", json={"id": sid, "paper_id": PAPER, "answers": a, "events": ev, "finished": True}, headers=h)
        assert r.status_code == 200 and r.json()["integrity"]["ok"] and r.json()["finished"], r.text[:200]


# ------------------------------------------------------------------ B. damaged files, offline
@pytest.fixture()
def world(tmp_path, monkeypatch):
    """Two honest papers (one submitted) and a way to build the damage on a third, then a TestClient on the folder."""
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("PAPER_BUILDER", "1")
    monkeypatch.setenv("TTS_ENGINE", "browser")
    for k in ("GROQ_API_KEY", "WISPR_API_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.setenv(k, "")
    import importlib
    import app.main as m
    importlib.reload(m)
    c = TestClient(m.app, raise_server_exceptions=False)

    class W:
        pass
    w = W()
    w.c, w.m, w.root = c, m, tmp_path

    def make(finished=True, mode="exam", n=2):
        j = c.post("/api/setup", json={"paper_id": PAPER, "mode": mode, "lang": "en", "student": f"S{len(list(tmp_path.iterdir()))}"}).json()
        sid, h = j["id"], {"X-Session-Token": j["token"]}
        a, ev = blank(), []
        for i in range(n):
            u = c.post("/api/clean", json={"text": f"water number {i} boils", "session_id": sid}, headers=h).json()
            a[i % 3] += u["sentences"]
            ev.append({"type": "dictate", "q": i % 3, "u": u["uid"]})
        r = c.post("/api/session", json={"id": sid, "paper_id": PAPER, "answers": a, "events": ev, "finished": finished}, headers=h)
        assert r.status_code == 200 and r.json()["integrity"]["ok"], r.text
        return sid, h

    w.make = make
    w.good = [make(True), make(False)]
    return w


# (damage, submitted?) -> the routes that answer 5xx today. Each family is a finding in tests/test_r53_found.py (R53-C8..C12):
#   setup.json damaged -> C8, session.json wrong shape -> C9, utterances.jsonl not UTF-8 -> C10, paper.json/grades.json -> C11.
KNOWN = {}  # R53-C3/C8-C12 are fixed: any 5xx here is a new bug

DAMAGES = {
    "session.json truncated": lambda d: (d / "session.json").write_bytes((d / "session.json").read_bytes()[:60]),
    "session.json empty object": lambda d: (d / "session.json").write_text("{}"),
    "session.json binary": lambda d: (d / "session.json").write_bytes(b"\xff\xfe\x00\x01\x02" * 20),
    "session.json empty file": lambda d: (d / "session.json").write_bytes(b""),
    "session.json a list": lambda d: (d / "session.json").write_text("[1,2,3]"),
    "session.json without integrity": lambda d: (d / "session.json").write_text(json.dumps(
        {**json.loads((d / "session.json").read_text()), "integrity": None}) if False else json.dumps(
        {k: v for k, v in json.loads((d / "session.json").read_text()).items() if k != "integrity"})),
    "utterances.jsonl half last line": lambda d: (d / "utterances.jsonl").write_bytes(
        (d / "utterances.jsonl").read_bytes() + b'{"uid": "abc", "sentences": ["half'),
    "utterances.jsonl cut inside a Tamil letter": lambda d: (d / "utterances.jsonl").write_bytes(
        (d / "utterances.jsonl").read_bytes() + '{"uid": "abc", "raw": "நீ'.encode("utf-8")[:-1]),
    "utterances.jsonl binary": lambda d: (d / "utterances.jsonl").write_bytes(b"\xff\xfe\n\x00\x01\n{}\n[]\nnull\n"),
    "utterances.jsonl deleted": lambda d: (d / "utterances.jsonl").unlink(),
    "setup.json missing": lambda d: (d / "setup.json").unlink(),
    "setup.json truncated": lambda d: (d / "setup.json").write_bytes((d / "setup.json").read_bytes()[:30]),
    "setup.json binary": lambda d: (d / "setup.json").write_bytes(b"\x00\xff" * 30),
    "setup.json a list": lambda d: (d / "setup.json").write_text("[]"),
    "setup.json no token_hash": lambda d: (d / "setup.json").write_text(json.dumps(
        {k: v for k, v in json.loads((d / "setup.json").read_text()).items() if k != "token_hash"})),
    "paper.json deleted": lambda d: (d / "paper.json").unlink(),
    "paper.json truncated": lambda d: (d / "paper.json").write_bytes((d / "paper.json").read_bytes()[:40]),
    "audit.jsonl binary": lambda d: (d / "audit.jsonl").write_bytes(b"\xff\x00garbage"),
    "answer_sheet.txt deleted": lambda d: (d / "answer_sheet.txt").unlink(),
    "stray tmp files": lambda d: [(d / n).write_text("half") for n in ("session.json.1234abcd.tmp", "setup.json.deadbeef.tmp")],
    "focus.json damaged": lambda d: (d / "focus.json").write_text("{not json"),
    "grades.json damaged": lambda d: (d / "grades.json").write_text("{not json"),
    "grades.json a list": lambda d: (d / "grades.json").write_text("[1]"),
}


def _routes(sid, h):
    """Every route a damaged paper can reach: (label, method, path, kwargs). The label hides the session id."""
    return [
        ("GET /api/sessions", "GET", "/api/sessions", {}),
        ("GET /api/sessions?limit=1", "GET", "/api/sessions?limit=1", {}),
        ("GET /api/marks.csv", "GET", "/api/marks.csv", {}),
        ("GET /api/marks.csv?paper_id", "GET", f"/api/marks.csv?paper_id={PAPER}", {}),
        ("GET /api/export.zip", "GET", "/api/export.zip", {}),
        ("GET /api/sittings", "GET", "/api/sittings", {}),
        ("GET /api/storage", "GET", "/api/storage", {}),
        ("GET /print/marks", "GET", f"/print/marks?paper_id={PAPER}", {}),
        ("GET /print/answer-papers", "GET", f"/print/answer-papers?paper_id={PAPER}", {}),
        ("GET /sheet/{sid}", "GET", f"/sheet/{sid}", {}),
        ("GET /file/answer_sheet.txt", "GET", f"/api/session/{sid}/file/answer_sheet.txt", {}),
        ("GET /file/audit.jsonl", "GET", f"/api/session/{sid}/file/audit.jsonl", {}),
        ("GET /file/utterances.jsonl", "GET", f"/api/session/{sid}/file/utterances.jsonl", {}),
        ("GET /api/session/{sid}/clock", "GET", f"/api/session/{sid}/clock", {"headers": h}),
        ("GET /api/session/{sid}", "GET", f"/api/session/{sid}", {"headers": h}),
        ("POST /api/clean", "POST", "/api/clean", {"json": {"text": "more words", "session_id": sid}, "headers": h}),
        ("POST /api/clean+audio", "POST", "/api/clean", {"json": {"text": "more words", "session_id": sid, "audio": "e1.wav"}, "headers": h}),
        ("POST /api/session", "POST", "/api/session", {"json": {"id": sid, "paper_id": PAPER, "answers": blank(), "events": []}, "headers": h}),
        ("POST /grades", "POST", f"/api/session/{sid}/grades", {"json": {"marks": {"0": 1}}}),
        ("POST /focus", "POST", f"/api/session/{sid}/focus", {"json": {"left": 1, "seconds": 1}, "headers": h}),
        ("POST /new-code", "POST", f"/api/session/{sid}/new-code", {}),
        ("POST /pause", "POST", f"/api/session/{sid}/pause", {}),
    ]


def observe(w, sid, h):
    """{label: status} for every route, with the session in whatever state it is in."""
    out = {}
    for label, method, path, kw in _routes(sid, h):
        out[label] = w.c.request(method, path, **kw).status_code
    return out


def five_hundreds(obs):
    return sorted(k for k, v in obs.items() if v >= 500)


@pytest.mark.parametrize("finished", [True, False], ids=["submitted", "in progress"])
@pytest.mark.parametrize("name", list(DAMAGES))
def test_one_damaged_paper_stops_nothing(world, name, finished):
    w = world
    c = w.c
    sid, h = w.make(finished)
    d = w.root / sid
    (d / "focus.json").write_text(json.dumps({"left": 1, "seconds": 2.0}))
    (d / "grades.json").write_text(json.dumps({"marks": {"0": 1}, "updated": 1}))
    DAMAGES[name](d)
    # read-only first: a backup of everything, checked offline (the write routes below may heal the paper)
    zr = c.get("/api/export.zip")
    vrows, by = [], {}
    if zr.status_code == 200:
        z = w.root.parent / f"{w.root.name}-{finished}.zip"
        z.write_bytes(zr.content)
        code, vrows = verify_backup(z)
        by = {r["id"]: r for r in vrows}
        for gsid, _h in w.good:
            assert by[gsid]["status"] == "pass", f"[seed {SEED}] {name}: verify_backup on an undamaged paper: {by.get(gsid)}"
        # verify_backup names the damage (or, for damage that cannot change an answer, the paper still passes)
        row = by.get(sid)
        if name in HARMLESS:
            assert row and row["status"] == "pass", f"{name}: {row}"
        elif name != "setup.json missing":  # without its setup the folder is not a paper any more
            assert row and row["status"] in ("fail", "damaged", "not started"), f"{name}: verify_backup did not notice: {row}"
    if c.get("/api/sessions").status_code == 200:  # the honest papers: still listed
        rows = c.get("/api/sessions").json()
        for gsid, _h in w.good:
            row = next((r for r in rows if r["id"] == gsid), None)
            assert row and not row.get("damaged"), f"[seed {SEED}] {name}: an undamaged paper vanished from the list"
    obs = observe(w, sid, h)
    bad = five_hundreds(obs)
    known = KNOWN.get((name, finished), KNOWN.get((name, None), []))
    assert bad == sorted(known), (f"[seed {SEED}] {name!r} ({'submitted' if finished else 'in progress'}): 5xx on {bad}, "
                                  f"expected exactly the known {sorted(known)} (see R53-C8..C12 in tests/test_r53_found.py); "
                                  f"a new one is a new bug, a missing one means a fix: update KNOWN")
    # and the teacher can always delete the damaged paper
    assert c.delete(f"/api/session/{sid}").status_code in (200, 404), name
    assert not (w.root / sid).exists() or name == "setup.json missing"


HARMLESS = {"audit.jsonl binary", "answer_sheet.txt deleted", "stray tmp files", "focus.json damaged", "grades.json damaged",
            "grades.json a list", "utterances.jsonl half last line", "paper.json deleted", "paper.json truncated",
            "utterances.jsonl cut inside a Tamil letter", "setup.json no token_hash"}

SHARED = {  # damaged files outside any one paper: name -> how to break it
    "a class list file, truncated": lambda r, x: (r / "_classes" / "broken.json").write_text("{nope"),
    "a class list file, empty": lambda r, x: (r / "_classes" / "empty.json").write_bytes(b""),
    "a class list file, binary": lambda r, x: (r / "_classes" / "bin.json").write_bytes(b"\xff\x00" * 9),
    # the file of the code the test then types (x["sessions"][1]), so the outcome never depends on which file glob lists first
    "an exam code file, truncated": lambda r, x: (r / "_join" / (x["sessions"][1]["code"].replace("-", "") + ".json")).write_text("{nope"),
    "an exam code file, empty": lambda r, x: (r / "_join" / (x["sessions"][1]["code"].replace("-", "") + ".json")).write_bytes(b""),
    "a made paper file, truncated": lambda r, x: (r / "_papers" / "broken.json").write_text("{nope"),
    "a made paper file, binary": lambda r, x: (r / "_papers" / "bin.json").write_bytes(b"\xff\x00" * 9),
    "the heartbeat file": lambda r, x: (r / "_alive.json").write_text("{nope"),
}
SHARED_KNOWN = {}  # R53-C3/C8-C12 are fixed: any 5xx here is a new bug


@pytest.mark.parametrize("name", list(SHARED))
def test_damaged_shared_files_stop_nothing_else(world, name):
    w = world
    root, c = w.root, w.c
    c.post("/api/classes", json={"name": "Nine A", "students": ["A", "B"]})
    r = c.post("/api/class-start", json={"paper_id": PAPER, "students": ["A", "B"], "lang": "en"}).json()
    c.post("/api/papers", json={"title": "T", "lang": "en", "text": "Question one. Answer: yes."})
    for d in ("_classes", "_papers", "_join"):
        (root / d).mkdir(exist_ok=True)
    SHARED[name](root, r)
    routes = {"GET /api/classes": "/api/classes", "GET /api/papers": "/api/papers", "GET /api/sessions": "/api/sessions",
              "GET /api/sittings": "/api/sittings", "GET /api/sittings/{id}/codes": f"/api/sittings/{r['sitting']}/codes",
              "GET /api/marks.csv": "/api/marks.csv", "GET /api/export.zip": "/api/export.zip", "GET /api/config": "/api/config",
              "GET /api/storage": "/api/storage", "GET /teacher": "/teacher", "GET /join": "/join", "GET /healthz": "/healthz"}
    obs = {k: c.get(u).status_code for k, u in routes.items()}
    posts = {"POST /api/join": ("/api/join", {"code": r["sessions"][1]["code"]}),
             "POST /api/classes": ("/api/classes", {"name": "Nine A", "students": ["A"], "replace": True}),
             "POST /api/class-start": ("/api/class-start", {"paper_id": PAPER, "students": ["Z"], "lang": "en"}),
             "POST /api/setup": ("/api/setup", {"paper_id": PAPER, "mode": "practice", "lang": "en"})}
    for k, (u, body) in posts.items():
        obs[k] = c.post(u, json=body).status_code
    bad = five_hundreds(obs)
    assert bad == SHARED_KNOWN.get(name, []), (f"[seed {SEED}] {name}: 5xx on {bad}, expected {SHARED_KNOWN.get(name, [])} "
                                               f"(R53-C12); a new one is a new bug, a missing one means a fix")


def test_a_folder_without_a_setup_and_a_file_in_the_sessions_folder(world):
    w = world
    (w.root / "0123456789abcdef").mkdir()
    (w.root / "0123456789abcdef" / "session.json").write_text("{}")
    (w.root / "stray.txt").write_text("x")
    (w.root / "NOTES").mkdir()
    for ep in ("/api/sessions", "/api/marks.csv", "/api/export.zip", "/api/sittings"):
        assert w.c.get(ep).status_code == 200, ep
    code, rows = verify_backup(w.root)
    assert code in (0, 1) and all(r["status"] in ("pass", "fail", "damaged", "not started") for r in rows)


# ------------------------------------------------------------------ C. a full disk
class _Full:
    """Make every write under `root` fail with ENOSPC, in one of three ways."""

    def __init__(self, root, mode):
        self.root, self.mode = str(root), mode
        self.real_open, self.real_fsync = open, os.fsync

    def __enter__(self):
        import builtins
        full = self

        def fsync(fd):
            if full.mode == "fsync":
                raise OSError(errno.ENOSPC, "No space left on device")
            return full.real_fsync(fd)

        def opener(file, mode="r", *a, **kw):
            if full.mode in ("open", "write") and isinstance(file, (str, os.PathLike)) and str(file).startswith(full.root) \
                    and any(ch in mode for ch in "wa+x"):
                if full.mode == "open":
                    raise OSError(errno.ENOSPC, "No space left on device", str(file))
                f = full.real_open(file, mode, *a, **kw)
                real_write = f.write

                class Failing:
                    def __getattr__(self, n):
                        return getattr(f, n)

                    def __enter__(self):
                        f.__enter__()
                        return self

                    def __exit__(self, *e):
                        return f.__exit__(*e)

                    def write(self, data):
                        raise OSError(errno.ENOSPC, "No space left on device")
                return Failing()
            return full.real_open(file, mode, *a, **kw)
        self.mp = pytest.MonkeyPatch()
        self.mp.setattr(os, "fsync", fsync)
        self.mp.setattr(builtins, "open", opener)
        self.mp.setattr("pathlib.Path.write_bytes", self._wb(), raising=True) if self.mode != "fsync" else None
        return self

    def _wb(self):
        import pathlib
        real, root = pathlib.Path.write_bytes, self.root

        def write_bytes(p, data):
            if str(p).startswith(root):
                raise OSError(errno.ENOSPC, "No space left on device")
            return real(p, data)
        return write_bytes

    def __exit__(self, *e):
        self.mp.undo()


@pytest.mark.parametrize("mode", ["fsync", "open", "write"])
def test_full_disk_is_a_retryable_error_and_the_old_file_survives(world, mode):
    w = world
    c, root = w.c, w.root
    sid, h = w.make(False, mode="practice", n=2)
    u = c.post("/api/clean", json={"text": "a third sentence", "session_id": sid}, headers=h).json()
    d = root / sid
    before = {p.name: p.read_bytes() for p in d.iterdir() if p.is_file()}
    a = blank()
    a[0] = u["sentences"]
    new_save = {"id": sid, "paper_id": PAPER, "answers": a, "events": [{"type": "dictate", "q": 0, "u": u["uid"]}]}
    with _Full(root, mode):
        r_save = c.post("/api/session", json=new_save, headers=h)
        r_clean = c.post("/api/clean", json={"text": "while full", "session_id": sid}, headers=h)
        r_setup = c.post("/api/setup", json={"paper_id": PAPER, "mode": "practice", "lang": "en"})
        r_focus = c.post(f"/api/session/{sid}/focus", json={"left": 5, "seconds": 5}, headers=h)
    for name, r in (("save", r_save), ("clean", r_clean), ("setup", r_setup), ("focus", r_focus)):
        assert not (200 <= r.status_code < 300), f"[seed {SEED}] {mode}: a full disk answered {name} with {r.status_code}: a fake ok"
        assert r.status_code >= 500 or r.status_code in (400, 507), f"{mode} {name}: {r.status_code}"
        assert r.status_code not in (403, 404, 409, 423), f"{mode} {name}: {r.status_code} would stop app.js retrying"
    after = {p.name: p.read_bytes() for p in d.iterdir() if p.is_file() and not p.name.endswith(".tmp")}
    for n in ("session.json", "audit.jsonl", "answer_sheet.txt", "setup.json", "paper.json"):
        assert after.get(n) == before.get(n), f"[seed {SEED}] {mode}: {n} changed while the disk was full"
    assert not [p for p in d.iterdir() if p.name.endswith(".tmp")], f"{mode}: a temporary file was left behind"
    # every line of utterances.jsonl still parses, and the lines from before are untouched
    old_lines = before["utterances.jsonl"]
    now = (d / "utterances.jsonl").read_bytes()
    assert now.startswith(old_lines)
    for ln in now.split(b"\n"):
        if ln.strip():
            json.loads(ln.decode("utf-8"))
    # space comes back: the same save succeeds and the paper verifies
    r = c.post("/api/session", json=new_save, headers=h)
    assert r.status_code == 200 and r.json()["integrity"]["ok"], r.text[:200]
