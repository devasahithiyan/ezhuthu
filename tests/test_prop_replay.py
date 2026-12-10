"""Round 53 K4: a random reference model of a student's session against the audit-log replay.

A model applies dictate, replace, delete, insert, undo and clear across several questions and emits the
events a page would save, plus the utterance records the server would hold. Then:
  - replay() equals the model (answers, which utterance each sentence came from, its recording);
  - verify_session() is ok;
  - with_uids=True gives the same answers;
  - tampering (a changed answer word, a reused uid, an out-of-range n, an unknown uid, a bad question
    index, an undo with nothing to undo) is always flagged;
  - tools/verify_backup.py on a folder of such sessions agrees with verify_session (--json, subprocess).

Seeded (EZHUTHU_SEED, default 53); a failure prints the seed, the case index and repr(input)."""
import copy
import json
import subprocess
import sys
from pathlib import Path

import pytest

from app import scribe_core as sc
from tests import gen
from tests.test_api import client, setup  # noqa: F401

N = 2000
ROOT = Path(__file__).resolve().parent.parent


class Model:
    """The student's answers, kept the simple way: a snapshot list per question (undo pops one)."""

    def __init__(self, nq):
        self.a = [[] for _ in range(nq)]
        self.src = [[] for _ in range(nq)]
        self.snaps = [[] for _ in range(nq)]

    def _snap(self, q):
        self.snaps[q].append((list(self.a[q]), list(self.src[q])))

    def dictate(self, q, u):
        self._snap(q)
        self.a[q] += u["sentences"]
        self.src[q] += [u["uid"]] * len(u["sentences"])

    def replace(self, q, n, u):
        self._snap(q)
        self.a[q][n - 1] = " ".join(u["sentences"])
        self.src[q][n - 1] = u["uid"]

    def delete(self, q, n):
        self._snap(q)
        del self.a[q][n - 1]
        del self.src[q][n - 1]

    def insert(self, q, after, u):
        self._snap(q)
        self.a[q][after:after] = u["sentences"]
        self.src[q][after:after] = [u["uid"]] * len(u["sentences"])

    def clear(self, q):
        self._snap(q)
        self.a[q], self.src[q] = [], []

    def undo(self, q):
        self.a[q], self.src[q] = self.snaps[q].pop()


def make_session(r):
    """(events, utterances, model, n_questions)"""
    nq = r.randint(1, 6)
    m = Model(nq)
    events, utts = [], {}

    def utt():
        for _ in range(20):
            raw = gen.utterance(r)
            c = sc.clean_utterance(raw)
            if c["sentences"]:
                uid = f"u{len(utts):04d}{r.randrange(16 ** 4):04x}"
                audio = f"{uid}.wav" if r.random() < .5 else None
                utts[uid] = {"uid": uid, "t": 1.0 + len(utts), "raw": raw, "sentences": c["sentences"], "audio": audio}
                return utts[uid]
        return None

    for _ in range(r.randint(0, 25)):
        q = r.randrange(nq)
        n = len(m.a[q])
        ops = ["dictate"] * 5 + ["insert"] * 2 + ["replace"] * 2 * (n > 0) + ["delete"] * 2 * (n > 0) \
            + ["clear"] * (n > 0) + ["undo"] * 2 * bool(m.snaps[q]) + ["start"]
        op = r.choice(ops)
        if op == "start":
            events.append({"type": "start", "q": q, "t": 1.0})  # a kind the replay ignores
        elif op == "undo":
            m.undo(q)
            events.append({"type": "undo", "q": q})
        elif op == "clear":
            m.clear(q)
            events.append({"type": "clear", "q": q})
        elif op == "delete":
            k = r.randint(1, n)
            m.delete(q, k)
            events.append({"type": "delete", "q": q, "n": k})
        else:
            u = utt()
            if u is None:
                continue
            if op == "dictate":
                m.dictate(q, u)
                events.append({"type": "dictate", "q": q, "u": u["uid"]})
            elif op == "insert":
                k = r.randint(0, n)
                m.insert(q, k, u)
                events.append({"type": "insert", "q": q, "after": k, "u": u["uid"]})
            else:
                k = r.randint(1, n)
                m.replace(q, k, u)
                events.append({"type": "replace", "q": q, "n": k, "u": u["uid"]})
    return events, utts, m, nq


def test_replay_equals_the_model():
    r = gen.rng("k4")
    col = gen.Collector("K4 replay")
    for i in range(N):
        events, utts, m, nq = make_session(r)
        where = {"events": events, "answers": m.a}
        try:
            ans, audio = sc.replay(events, nq, utts)
            ans2, audio2, uids = sc.replay(events, nq, utts, with_uids=True)
            v = sc.verify_session({"answers": m.a, "events": events}, utts)
        except Exception as e:  # noqa: BLE001
            col.check(False, i, where, "replay raised on a valid log", repr(e))
            continue
        col.check([ans[q] for q in range(nq)] == m.a, i, where, "replay != model", ans)
        col.check(ans == ans2 and audio == audio2, i, where, "with_uids changed the answers or recordings")
        col.check([uids[q] for q in range(nq)] == m.src, i, where, "sentence sources != model", uids)
        col.check([audio[q] for q in range(nq)] == [[utts[u]["audio"] for u in us] for us in m.src], i, where,
                  "recordings per sentence != model", audio)
        col.check(v["ok"] and not v["problems"], i, where, "verify_session not ok on a valid log", v)
        col.check(v["events"] == len(events), i, where, "event count", v)
        for q in range(nq):  # each sentence is one of its utterance's sentences, or a replace's joined text
            for s, u in zip(ans[q], uids[q]):
                us = utts[u]["sentences"]
                col.check(s in us or s == " ".join(us), i, where, "sentence not from its utterance", (s, us))
    col.done()


def _tamper(r, events, utts, m, nq):
    """(kind, session) with one thing wrong, or None when this log cannot take that change."""
    ev, ans = copy.deepcopy(events), copy.deepcopy(m.a)
    kind = r.choice(["word", "uid-twice", "n-high", "n-zero", "n-negative", "unknown-uid", "bad-q", "undo-empty", "insert-high"])
    withu = [k for k, e in enumerate(ev) if "u" in e]
    if kind == "word":
        qs = [q for q in range(nq) if ans[q]]
        if not qs:
            return None
        q = r.choice(qs)
        k = r.randrange(len(ans[q]))
        w = ans[q][k].split()
        w[r.randrange(len(w))] += "zzz"  # a changed word can never match what the server heard
        ans[q][k] = " ".join(w)
    elif kind == "uid-twice":
        if not withu:
            return None
        e = copy.deepcopy(ev[r.choice(withu)])
        e["type"], e["q"] = "dictate", e["q"]
        ev.append(e)
        ans[e["q"]] = ans[e["q"]]  # the answers are not touched: the log is what is wrong
    elif kind in ("n-high", "n-zero", "n-negative"):
        ks = [k for k, e in enumerate(ev) if e["type"] in ("delete", "replace")]
        if not ks:
            return None
        e = ev[r.choice(ks)]
        e["n"] = 10 ** 6 if kind == "n-high" else (0 if kind == "n-zero" else -3)
    elif kind == "insert-high":
        ks = [k for k, e in enumerate(ev) if e["type"] == "insert"]
        if not ks:
            return None
        ev[r.choice(ks)]["after"] = 10 ** 6
    elif kind == "unknown-uid":
        if not withu:
            return None
        ev[r.choice(withu)]["u"] = "no-such-utterance"
    elif kind == "bad-q":
        ks = [k for k, e in enumerate(ev) if e["type"] != "start"]
        if not ks:
            return None
        ev[r.choice(ks)]["q"] = r.choice([nq, -1, 10 ** 9, True, "0", None, 1.5])
    elif kind == "undo-empty":
        q = r.randrange(nq)
        ev = [{"type": "undo", "q": q}] + ev  # nothing happened yet: nothing to undo
    return kind, {"answers": ans, "events": ev}


def test_tampering_is_always_flagged():
    r = gen.rng("k4-tamper")
    col = gen.Collector("K4 tamper")
    done = {}
    for i in range(N):
        events, utts, m, nq = make_session(r)
        t = _tamper(r, events, utts, m, nq)
        if t is None:
            continue
        kind, session = t
        done[kind] = done.get(kind, 0) + 1
        try:
            v = sc.verify_session(session, utts)
        except Exception as e:  # noqa: BLE001
            col.check(False, i, session, f"{kind}: verify_session raised", repr(e))
            continue
        col.check(not v["ok"] and v["problems"], i, session, f"{kind}: tampering not flagged", v)
    col.done()
    assert all(done.get(k, 0) > 20 for k in ("word", "uid-twice", "n-high", "unknown-uid", "bad-q", "undo-empty")), done


def test_verify_backup_agrees_with_verify_session(tmp_path):
    """One sessions folder, valid and tampered papers side by side, checked by the offline tool."""
    r = gen.rng("k4-backup")
    expect = {}
    for i in range(60):
        events, utts, m, nq = make_session(r)
        session = {"answers": m.a, "events": events}
        if i % 3 == 1:
            t = _tamper(r, events, utts, m, nq)
            if t:
                session = t[1]
        ok = sc.verify_session(session, utts)["ok"]
        sid = f"s{i:03d}"
        d = tmp_path / sid
        d.mkdir()
        (d / "setup.json").write_text(json.dumps({"id": sid, "student": f"S{i}", "created": 1.0 + i}), encoding="utf-8")
        session = {**session, "id": sid, "finished": True, "integrity": {"ok": ok}}
        (d / "session.json").write_text(json.dumps(session, ensure_ascii=False), encoding="utf-8")
        (d / "utterances.jsonl").write_text("".join(json.dumps(u, ensure_ascii=False) + "\n" for u in utts.values()),
                                            encoding="utf-8")
        (d / "audio").mkdir()
        for u in utts.values():  # every named recording exists, so only the log can fail
            if u["audio"]:
                (d / "audio" / u["audio"]).write_bytes(b"RIFF")
        expect[sid] = ok
    p = subprocess.run([sys.executable, str(ROOT / "tools/verify_backup.py"), str(tmp_path), "--json"],
                       capture_output=True, text=True, timeout=120)
    assert p.returncode in (0, 1), (p.returncode, p.stderr[-400:])
    rows = {row["id"]: row for row in json.loads(p.stdout)}
    assert set(rows) == set(expect), (sorted(rows)[:3], sorted(expect)[:3])
    bad = [(sid, rows[sid]["status"], rows[sid]["problems"]) for sid, ok in expect.items()
           if (rows[sid]["status"] == "pass") != ok]
    assert not bad, f"seed={gen.SEED}: verify_backup disagrees with verify_session: {bad[:4]}"
    assert (p.returncode == 0) == all(expect.values())
    assert not all(expect.values()) and any(expect.values())  # both kinds were exercised


def test_utterances_survive_the_server_round_trip(client):
    """What /api/clean writes is what the server reads back and what verify_session replays (a real
    session, 150 generated utterances, control characters and all). U+0085/2028/2029 are R53-C5."""
    c, m = client
    sid, h = setup(c, "practice")
    r = gen.rng("k4-api")
    col = gen.Collector("K4 api round trip")
    got = 0
    for i in range(150):
        raw = gen.utterance(r)
        if any(ch in raw for ch in gen.LINE_BREAKERS) or len(raw) > 5000:
            continue
        resp = c.post("/api/clean", json={"text": raw, "session_id": sid}, headers=h)
        col.check(resp.status_code == 200, i, raw, "HTTP status", resp.status_code)
        if resp.status_code != 200 or not resp.json().get("uid"):
            continue
        got += 1
        rec = m.load_utterances(sid).get(resp.json()["uid"])
        col.check(rec is not None and rec["raw"] == raw and rec["sentences"] == resp.json()["sentences"], i, raw,
                  "utterance not read back as written", rec)
    col.done()
    assert got > 80, got
    utts = m.load_utterances(sid)
    ev = [{"type": "dictate", "q": 0, "u": u} for u in utts]
    ans = [[s for u in utts.values() for s in u["sentences"]]] + [[] for _ in range(m.N_QUESTIONS if hasattr(m, "N_QUESTIONS") else 9)]
    assert sc.verify_session({"answers": ans, "events": ev}, utts)["ok"]


@pytest.mark.slow
def test_replay_equals_the_model_big():
    r = gen.rng("k4-slow")
    for i in range(20000):
        events, utts, m, nq = make_session(r)
        ans, _ = sc.replay(events, nq, utts)
        assert [ans[q] for q in range(nq)] == m.a, f"seed={gen.SEED} case={i} input={events!r}"
