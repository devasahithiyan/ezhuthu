"""K7, races (slow): a real uvicorn process and many threads at once.

Run with EZHUTHU_SLOW=1 or -m slow. Seeded (EZHUTHU_SEED, default 53) where anything is random.
Invariants: no 5xx; every utterances.jsonl line parses; session.json is exactly one complete submitted
payload; a submitted paper stays submitted and unchanged; a code joins exactly once; the export ZIP passes
tools/verify_backup.py. The two-tab overwrite (R53-C2) is recorded in tests/test_r53_found.py, not here."""
import json
import os
import random
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

from tests.srvutil import Server, verify_backup

pytestmark = pytest.mark.slow
SEED = int(os.environ.get("EZHUTHU_SEED", "53"))
PAPER = "class10_science"
N_Q = len(json.loads((__import__("pathlib").Path(__file__).parent.parent / "data/papers/class10_science.json")
                     .read_text(encoding="utf-8"))["questions"])


@pytest.fixture(scope="module")
def srv(tmp_path_factory):
    d = tmp_path_factory.mktemp("races") / "data"
    d.mkdir()
    with Server(d) as s:
        yield s


@pytest.fixture(scope="module")
def http(srv):
    with httpx.Client(base_url=srv.base, timeout=30, limits=httpx.Limits(max_connections=60)) as c:
        yield c


def new_session(http, mode="practice", lang="en"):
    r = http.post("/api/setup", json={"paper_id": PAPER, "mode": mode, "lang": lang, "student": "Race"})
    assert r.status_code == 200, r.text
    j = r.json()
    return j["id"], {"X-Session-Token": j["token"]}


def blank():
    return [[] for _ in range(N_Q)]


def read(srv, sid, name):
    return (srv.data_dir / sid / name).read_text(encoding="utf-8")


def lines_parse(srv, sid, name):
    p = srv.data_dir / sid / name
    if not p.exists():
        return []
    out = []
    for ln in p.read_bytes().split(b"\n"):  # split on \n only: how the files are written
        if ln.strip():
            out.append(json.loads(ln.decode("utf-8")))
    return out


def payload(sid, u, i):
    a = blank()
    a[i % N_Q] = u["sentences"]
    return {"id": sid, "paper_id": PAPER, "answers": a, "events": [{"type": "dictate", "q": i % N_Q, "u": u["uid"]}],
            "q": i % N_Q, "finished": False}


def test_twenty_parallel_cleans_and_saves(srv, http):
    sid, h = new_session(http)
    N = 20

    def work(i):
        u = http.post("/api/clean", json={"text": f"word{i} alpha beta", "session_id": sid}, headers=h)
        assert u.status_code == 200, u.text
        p = payload(sid, u.json(), i)
        r = http.post("/api/session", json=p, headers=h)
        assert r.status_code == 200, f"[seed {SEED}] save {i}: {r.status_code} {r.text[:200]}"
        assert r.json()["integrity"]["ok"], f"[seed {SEED}] save {i}"
        return p

    with ThreadPoolExecutor(N) as ex:
        payloads = list(ex.map(work, range(N)))
    utts = lines_parse(srv, sid, "utterances.jsonl")
    assert len(utts) == N and len({u["uid"] for u in utts}) == N, "an utterance record was lost or doubled"
    saved = json.loads(read(srv, sid, "session.json"))
    assert saved["integrity"]["ok"]
    same = [p for p in payloads if p["answers"] == saved["answers"] and p["events"] == saved["events"]]
    assert len(same) == 1, f"[seed {SEED}] session.json is not exactly one submitted payload"
    audit = lines_parse(srv, sid, "audit.jsonl")
    assert audit == saved["events"], "audit.jsonl and session.json come from different saves"
    assert not list((srv.data_dir / sid).glob("*.tmp")), "a temporary file was left behind"


def test_submit_racing_ordinary_saves(srv, http):
    rng = random.Random(SEED)
    sid, h = new_session(http)
    us = [http.post("/api/clean", json={"text": f"line{i} gamma", "session_id": sid}, headers=h).json() for i in range(12)]
    final = payload(sid, us[0], 0)
    final["finished"] = True
    log, lock = [], threading.Lock()
    submitted_at = []

    def ordinary(i):
        time.sleep(rng.random() * 0.05)
        p = payload(sid, us[1 + i % 11], 1 + i)
        t0 = time.time()
        r = http.post("/api/session", json=p, headers=h)
        with lock:
            log.append((t0, time.time(), r.status_code, p))
        assert r.status_code in (200, 409), f"[seed {SEED}] {r.status_code} {r.text[:150]}"

    def submit():
        time.sleep(0.03)
        r = http.post("/api/session", json=final, headers=h)
        assert r.status_code == 200 and r.json()["finished"], r.text
        submitted_at.append(time.time())

    with ThreadPoolExecutor(25) as ex:
        futs = [ex.submit(ordinary, i) for i in range(24)] + [ex.submit(submit)]
        for f in futs:
            f.result()
    t_sub = submitted_at[0]
    for t0, t1, status, p in log:
        if t0 > t_sub:
            assert status == 409, f"[seed {SEED}] a save that began after the submit was accepted ({status})"
    saved = json.loads(read(srv, sid, "session.json"))
    assert saved["finished"] and saved["answers"] == final["answers"] and saved["events"] == final["events"]
    snap = {n: read(srv, sid, n) for n in ("session.json", "audit.jsonl", "answer_sheet.txt")}
    for i in range(10):  # and nothing gets in afterwards
        assert http.post("/api/session", json=payload(sid, us[2], 2), headers=h).status_code == 409
        assert http.post("/api/clean", json={"text": "more", "session_id": sid}, headers=h).status_code == 409
    assert snap == {n: read(srv, sid, n) for n in snap}


def test_two_tabs_alternating_saves(srv, http):
    """Two tabs on one token save alternately. Records what happens (R53-C2 is the stale-overwrite finding):
    whatever the order, no 5xx, every record parses, and the file is one complete payload."""
    sid, h = new_session(http)
    us = [http.post("/api/clean", json={"text": f"tab{i} delta", "session_id": sid}, headers=h).json() for i in range(10)]
    payloads = []
    for k in range(10):
        a = blank()
        a[0] = [s for u in us[:k + 1] for s in u["sentences"]]
        ev = [{"type": "dictate", "q": 0, "u": u["uid"]} for u in us[:k + 1]]
        payloads.append({"id": sid, "paper_id": PAPER, "answers": a, "events": ev, "q": 0, "finished": False})
    results = []

    def tab(order):
        for k in order:
            r = http.post("/api/session", json=payloads[k], headers=h)
            assert r.status_code == 200 and r.json()["integrity"]["ok"], (r.status_code, r.text[:150])
            results.append(k)

    odd, even = [1, 3, 5, 7, 9], [0, 2, 4, 6, 8]
    t = [threading.Thread(target=tab, args=(o,)) for o in (even, odd)]
    [x.start() for x in t]
    [x.join() for x in t]
    saved = json.loads(read(srv, sid, "session.json"))
    assert saved["integrity"]["ok"]
    assert any(p["answers"] == saved["answers"] and p["events"] == saved["events"] for p in payloads)
    assert len(lines_parse(srv, sid, "utterances.jsonl")) == 10


def test_join_with_the_same_code_in_parallel(srv, http):
    r = http.post("/api/class-start", json={"paper_id": PAPER, "students": ["A", "B", "C"], "lang": "en"}).json()
    for row in r["sessions"]:
        def join(_):
            return http.post("/api/join", json={"code": row["code"]})
        with ThreadPoolExecutor(12) as ex:
            res = list(ex.map(join, range(12)))
        codes = sorted(x.status_code for x in res)
        assert codes == [200] + [404] * 11, f"[seed {SEED}] {row['code']}: {codes}"
        winner = next(x for x in res if x.status_code == 200).json()
        assert winner["id"] == row["id"]
        h = {"X-Session-Token": winner["token"]}
        assert http.get(f"/api/session/{row['id']}", headers=h).status_code == 200  # the one key that was handed out works
    # 'New code' racing 'join' on the same session: either order is fine, but exactly one key survives
    sid = r["sessions"][0]["id"]
    nc = http.post(f"/api/session/{sid}/new-code").json()["code"]
    with ThreadPoolExecutor(8) as ex:
        a = [ex.submit(http.post, "/api/join", json={"code": nc}) for _ in range(4)]
        b = [ex.submit(http.post, f"/api/session/{sid}/new-code") for _ in range(4)]
        ra, rb = [f.result() for f in a], [f.result() for f in b]
    assert all(x.status_code < 500 for x in ra + rb)
    assert sum(1 for x in ra if x.status_code == 200) <= 1


def test_class_start_racing_listing_marks_and_export(srv, http):
    stop = threading.Event()
    errors, zips = [], []

    def reader(path):
        while not stop.is_set():
            r = http.get(path)
            if r.status_code >= 500:
                errors.append((path, r.status_code, r.text[:150]))
            if path == "/api/export.zip" and r.status_code == 200:
                zips.append(r.content)
                if len(zips) >= 4:
                    return
            time.sleep(0.01)

    # some finished papers to make the listing and the export do real work
    for i in range(3):
        sid, h = new_session(http)
        u = http.post("/api/clean", json={"text": f"seed paper {i}", "session_id": sid}, headers=h).json()
        p = payload(sid, u, 0)
        p["finished"] = True
        assert http.post("/api/session", json=p, headers=h).status_code == 200
    threads = [threading.Thread(target=reader, args=(p,)) for p in
               ("/api/sessions", "/api/sessions?limit=5", "/api/export.zip", "/api/marks.csv", "/api/sittings",
                f"/print/marks?paper_id={PAPER}")]
    [t.start() for t in threads]
    try:
        def start(i):
            r = http.post("/api/class-start", json={"paper_id": PAPER, "students": [f"S{i}-{j}" for j in range(15)], "lang": "en"})
            assert r.status_code == 200, (r.status_code, r.text[:150])
            return r.json()
        with ThreadPoolExecutor(5) as ex:
            starts = list(ex.map(start, range(5)))
    finally:
        stop.set()
        [t.join(30) for t in threads]
    assert not errors, errors[:3]
    assert zips, "no backup was made during the race"
    for k, z in enumerate(zips):
        p = srv.data_dir.parent / f"race{k}.zip"
        p.write_bytes(z)
        code, rows = verify_backup(p)
        assert code == 0 and all(r["status"] in ("pass", "not started") for r in rows), (k, code, [r for r in rows if r["status"] not in ("pass", "not started")][:3])
    codes = [s["code"] for st in starts for s in st["sessions"]]
    assert len(codes) == len(set(codes)) == 75, "exam codes collided"
