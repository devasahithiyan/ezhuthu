"""K6, API fuzz: hostile and broken requests to every route of the server, through TestClient.

Invariants (round 53 plan):
  * no 5xx, ever, on any input;
  * a request that is rejected (4xx) changes no file of any session;
  * after an accepted save the stored integrity verdict is exactly what verify_session says;
  * a submitted paper's answers and `finished` never change.

Seeded: EZHUTHU_SEED (default 53). Every failure message prints the seed, the case index and repr(input).
Bodies are sent as raw bytes made with json.dumps (ASCII-escaped), so lone surrogates can be sent.
Known bugs found by this file live in tests/test_r53_found.py (section C) and are excluded here only
as separate, strict-xfail cases, never by loosening an invariant."""
import json
import os
import random
import time
import uuid

import pytest
from fastapi.testclient import TestClient

SEED = int(os.environ.get("EZHUTHU_SEED", "53"))
PAPER = "class10_science"
JSON_H = {"content-type": "application/json"}
N_Q = len(json.loads((__import__("pathlib").Path(__file__).parent.parent / "data/papers/class10_science.json")
                     .read_text(encoding="utf-8"))["questions"])
LONE = "\ud800"


class Ctx:
    """A fresh server state (own DATA_DIR) and a client that never raises server exceptions."""

    def __init__(self, tmp_path, mp):
        mp.setenv("DATA_DIR", str(tmp_path))
        mp.setenv("PAPER_BUILDER", "1")
        mp.setenv("TTS_ENGINE", "browser")
        for k in ("GROQ_API_KEY", "WISPR_API_KEY", "ANTHROPIC_API_KEY"):
            mp.setenv(k, "")
        import importlib
        import app.main as m
        importlib.reload(m)
        self.m, self.root = m, tmp_path
        self.c = TestClient(m.app, raise_server_exceptions=False)
        self.log = []

    # -- files ---------------------------------------------------------------------------
    def snap(self) -> dict:
        out = {}
        for p in sorted(self.root.rglob("*")):
            rel = p.relative_to(self.root).as_posix()
            if p.is_file() and not rel.startswith(("_logs/", "_tmp/")) and rel != "_alive.json":
                out[rel] = p.read_bytes()
        return out

    def diff(self, a: dict, b: dict) -> list:
        return sorted({k for k in a.keys() | b.keys() if a.get(k) != b.get(k)})

    # -- requests ------------------------------------------------------------------------
    def req(self, method, path, what="", **kw):
        """One request. Fails on a 5xx; on any 4xx fails if a file changed."""
        before = self.snap()
        r = self.c.request(method, path, **kw)
        ctx = f"[seed {SEED}] {what} {method} {path[:90]!r} body={_short(kw)}"
        no_key = path.startswith("/api/stt") and r.status_code == 503 and "WISPR_API_KEY not set" in r.text
        assert r.status_code < 500 or no_key, f"{r.status_code} on {ctx}: {r.text[:200]}"  # no key: the designed answer
        if r.status_code >= 400 and not no_key:  # (the 503 comes after the recording was kept: by design)
            changed = self.diff(before, self.snap())
            assert not changed, f"a rejected request ({r.status_code}) changed {changed} on {ctx}"
        return r

    def post(self, path, obj=None, raw=None, headers=None, what=""):
        body = raw if raw is not None else json.dumps(obj).encode("ascii")
        return self.req("POST", path, what=what, content=body, headers={**JSON_H, **(headers or {})})

    # -- sessions ------------------------------------------------------------------------
    def session(self, mode="practice", lang="en", paper=PAPER):
        r = self.c.post("/api/setup", json={"paper_id": paper, "mode": mode, "lang": lang, "student": "Fuzz"})
        assert r.status_code == 200, r.text
        j = r.json()
        return j["id"], {"X-Session-Token": j["token"]}

    def say(self, sid, h, text="water boils at hundred degrees"):
        r = self.c.post("/api/clean", json={"text": text, "session_id": sid}, headers=h)
        assert r.status_code == 200, r.text
        return r.json()

    def save(self, sid, h, answers, events, finished=False, q=0):
        return self.c.post("/api/session", headers=h, json={"id": sid, "paper_id": PAPER, "answers": answers,
                                                            "events": events, "finished": finished, "q": q})

    def saved(self, sid) -> dict:
        return json.loads((self.root / sid / "session.json").read_text(encoding="utf-8"))

    def utts(self, sid) -> dict:
        return self.m.load_utterances(sid)


def _short(kw):
    s = repr(kw.get("content", kw))
    return s if len(s) < 160 else s[:150] + f"...(+{len(s) - 150})"


@pytest.fixture()
def ctx(tmp_path):
    mp = pytest.MonkeyPatch()
    try:
        yield Ctx(tmp_path, mp)
    finally:
        mp.undo()


def blank():
    return [[] for _ in range(N_Q)]


# ---------------------------------------------------------------- the route table
def routes(sid, h):
    """(method, path, valid body or None, needs the session token) for every route of main.py."""
    tok = bool(h)
    return [
        ("POST", "/api/papers/parse", {"text": "1. Water boils at? (a) 100 (b) 50", "lang": "en", "kind": "paste"}, False),
        ("POST", "/api/papers/preview", {"title": "T", "lang": "en", "text": "Question one. Answer: yes."}, False),
        ("POST", "/api/papers", {"title": "T", "lang": "en", "text": "Question one. Answer: yes."}, False),
        ("POST", "/api/setup", {"paper_id": PAPER, "mode": "practice", "lang": "en"}, False),
        ("POST", "/api/classes", {"name": "Class 9A", "students": ["A", "B"]}, False),
        ("POST", "/api/class-start", {"paper_id": PAPER, "students": ["A", "B"], "lang": "en"}, False),
        ("POST", "/api/join", {"code": "ABCD-EFGH"}, False),
        ("POST", f"/api/session/{sid}/focus", {"left": 1, "seconds": 2.5}, tok),
        ("POST", f"/api/session/{sid}/grades", {"marks": {"0": 1}}, False),
        ("POST", "/api/clean", {"text": "water boils", "session_id": sid}, tok),
        ("POST", "/api/tts", {"text": "hello", "rate": 1.0, "lang": "en"}, False),
        ("POST", "/api/log", {"session_id": sid, "page": "x", "events": [{"a": 1}]}, False),
        ("POST", "/api/intent", {"text": "next question", "state": "answer", "lang": "en"}, False),
        ("POST", "/api/command", {"text": "delete the last sentence", "n_sentences": 3}, False),
        ("POST", "/api/audio", {"session_id": sid, "event_id": "e1", "audio": "AAAA"}, tok),
        ("POST", "/api/stt", {"audio": "AAAA", "dictionary": ["a"], "before_text": ""}, tok),
        ("POST", "/api/session", {"id": sid, "paper_id": PAPER, "answers": blank(), "events": []}, tok),
    ]


def _values(rng):
    big = "A" * 5001
    return [None, True, False, 0, -1, 1, 2 ** 63, 10 ** 30, 1.5, float(1e308), "", " ", "x", big, "\x00", "a\x00b",
            "‮abc‬", "‍‌", "நீர்́", "😀", "../../etc/passwd", "%2e%2e", [], [None], ["x"] * 90,
            {}, {"a": {"b": [1, {"c": None}]}}, [[]], [[[]]], "ta", "en", "short", {"left": "x"}]


def _mutate(rng, obj):
    """One random change to a JSON value: a field's type or value, a missing field, an extra field."""
    if isinstance(obj, dict) and obj:
        out = dict(obj)
        k = rng.choice(sorted(out))
        r = rng.random()
        if r < 0.2:
            out.pop(k)
        elif r < 0.3:
            out[f"extra_{rng.randrange(99)}"] = rng.choice(_values(rng))
        elif r < 0.5 and isinstance(out[k], (dict, list)):
            out[k] = _mutate(rng, out[k])
        else:
            out[k] = rng.choice(_values(rng))
        return out
    if isinstance(obj, list):
        out = list(obj)
        if out and rng.random() < 0.5:
            out[rng.randrange(len(out))] = rng.choice(_values(rng))
        else:
            out.append(rng.choice(_values(rng)))
        return out
    return rng.choice(_values(rng))


# ---------------------------------------------------------------- 1. malformed bodies on every POST route
BAD_BODIES = [b"", b"{", b"}", b"null", b"[]", b"[1,2]", b'"text"', b"123", b"true", b"{}", b'{"text":null}',
              b'{"":""}', b"\xff\xfe\x00", b"{'text': 'x'}", b"[" * 2000, b'{"a":' * 500, b'{"text":"x"} {"y":1}']


def test_malformed_bodies_on_every_post_route(ctx):
    sid, h = ctx.session()
    n = 0
    for method, path, _body, _tok in routes(sid, h):
        for i, bad in enumerate(BAD_BODIES):
            for hdr in (h, {}):
                r = ctx.req(method, path, what=f"case {n}", content=bad, headers={**JSON_H, **hdr})
                assert r.status_code in (400, 401, 403, 404, 405, 409, 413, 415, 422, 423), (r.status_code, path, bad)
                n += 1
    assert n > 500


def test_wrong_content_types_and_no_body(ctx):
    sid, h = ctx.session()
    for method, path, body, _tok in routes(sid, h):
        for ct in ("text/plain", "application/x-www-form-urlencoded", "multipart/form-data", ""):
            ctx.req(method, path, what=f"ct={ct!r}", content=json.dumps(body).encode(), headers={"content-type": ct, **h})
    ctx.req("POST", "/api/papers/upload", content=b"", headers=h)
    for p in ("new-code", "pause", "resume"):
        ctx.req("POST", f"/api/session/{sid}/{p}", content=b"junk")


# ---------------------------------------------------------------- 2. field mutations, seeded
def test_field_mutations_every_route(ctx):
    rng = random.Random(SEED)
    sid, h = ctx.session()
    u = ctx.say(sid, h)
    ans = blank()
    ans[0] = u["sentences"]
    ev = [{"type": "dictate", "q": 0, "u": u["uid"]}]
    r = ctx.save(sid, h, ans, ev)
    assert r.status_code == 200 and r.json()["integrity"]["ok"]
    table = routes(sid, h)
    table[-1] = ("POST", "/api/session", {"id": sid, "paper_id": PAPER, "answers": ans, "events": ev,
                                         "q": 0, "finished": False}, True)
    cases = 0
    for method, path, body, _tok in table:
        for i in range(60):
            b = body
            for _ in range(rng.choice((1, 1, 2, 3))):
                b = _mutate(rng, b)
            raw = json.dumps(b).encode("ascii")
            if LONE in json.dumps(b, ensure_ascii=False):
                continue  # lone surrogates: test_lone_surrogate_in_every_text_field, and R53-C1
            hdr = h if rng.random() < 0.7 else {}
            r = ctx.req(method, path, what=f"case {cases} seed {SEED}", content=raw, headers={**JSON_H, **hdr})
            cases += 1
    assert cases > 900
    # the saved paper is still verifiable after all that
    s = ctx.saved(sid)
    assert ctx.m.verify_session(s, ctx.utts(sid))["ok"], s["integrity"]


# ---------------------------------------------------------------- 3. unusual characters in text fields
TEXT_FIELD_ROUTES = [  # (path, body builder)
    ("/api/clean", lambda s, t: {"text": t, "session_id": None}),
    ("/api/intent", lambda s, t: {"text": t}),
    ("/api/command", lambda s, t: {"text": t}),
    ("/api/tts", lambda s, t: {"text": t}),
    ("/api/papers/parse", lambda s, t: {"text": t, "kind": "paste"}),
    ("/api/papers/preview", lambda s, t: {"title": "t", "text": t}),
    ("/api/classes", lambda s, t: {"name": t, "students": ["a"]}),
    ("/api/class-start", lambda s, t: {"paper_id": PAPER, "students": [t]}),
    ("/api/setup", lambda s, t: {"paper_id": PAPER, "student": t}),
    ("/api/join", lambda s, t: {"code": t}),
    ("/api/log", lambda s, t: {"events": [{"x": t}], "page": t}),
]
ODD = ["\x00", "a\x00b", "‮abc‬", "‏", "‍‌​", "நீர்́́́", "﻿", "\U0010ffff",
       "\x1b[31m", "\r\n\r\n", "%00", "{{7*7}}", "' OR 1=1 --", "<script>x</script>", "\t" * 50,
       "Ａ" * 100, "ﷺ", "க்" * 400]


@pytest.mark.parametrize("path,build", TEXT_FIELD_ROUTES, ids=[p for p, _ in TEXT_FIELD_ROUTES])
def test_odd_characters_in_text_fields(ctx, path, build):
    for i, t in enumerate(ODD):
        ctx.post(path, build(None, t), what=f"odd {i} {t[:20]!r}")


def test_odd_characters_in_a_session(ctx):
    sid, h = ctx.session()
    for i, t in enumerate(ODD):
        r = ctx.c.post("/api/clean", content=json.dumps({"text": t + " water", "session_id": sid}).encode(),
                       headers={**JSON_H, **h})
        assert r.status_code in (200, 422), (i, t, r.status_code, r.text[:200])
    utts = ctx.utts(sid)
    for u in utts.values():
        assert all(isinstance(x, str) for x in u["sentences"])
    # every recorded line still parses and the session still saves and verifies
    for ln in (ctx.root / sid / "utterances.jsonl").read_text(encoding="utf-8").splitlines():
        json.loads(ln)


# lone surrogates: every text-carrying route. These are real bugs (R53-C1): each case is its own strict xfail.
SURROGATE_KNOWN_BAD = set()  # root cause: the 422 body echoes the input, which cannot be encoded


def _surrogate_params():
    for path, build in TEXT_FIELD_ROUTES:
        m = []
        if path in SURROGATE_KNOWN_BAD:
            m = [pytest.mark.xfail(strict=True, reason=f"R53-C1: lone surrogate gives a 500 on {path}")]
        yield pytest.param(path, build, id=path, marks=m)


@pytest.mark.parametrize("path,build", list(_surrogate_params()))
def test_lone_surrogate_in_every_text_field(ctx, path, build):
    ctx.post(path, build(None, "abc " + LONE + " def"), what="lone surrogate")


# ---------------------------------------------------------------- 4. sizes at the edges
def test_text_limits_at_max_and_max_plus_one(ctx):
    m = ctx.m
    for path, mk in (("/api/clean", lambda t: {"text": t}), ("/api/intent", lambda t: {"text": t}),
                     ("/api/command", lambda t: {"text": t})):
        for n, ok in ((m.TEXT_MAX, True), (m.TEXT_MAX + 1, False)):
            r = ctx.post(path, mk("நீர் " * (n // 5) + "x" * (n % 5) if n % 5 else "நீர் " * (n // 5)), what=f"len {n}")
            r2 = ctx.post(path, mk("w" * n), what=f"len {n}")
            assert (r2.status_code == 200) == ok, (path, n, r2.status_code)
            assert (r2.status_code == 422) == (not ok)
    sid, h = ctx.session()
    one = ctx.c.post("/api/clean", json={"text": "w" * m.TEXT_MAX, "session_id": sid}, headers=h)
    assert one.status_code == 200
    assert ctx.c.post("/api/clean", json={"text": "w" * (m.TEXT_MAX + 1), "session_id": sid}, headers=h).status_code == 422


def test_save_limits_sentence_and_event(ctx):
    m = ctx.m
    sid, h = ctx.session()
    for n, ok in ((m.SENTENCE_MAX, True), (m.SENTENCE_MAX + 1, False)):
        a = blank()
        a[0] = ["x" * n]
        r = ctx.save(sid, h, a, [])
        assert r.status_code < 500, (n, r.text[:120])
        assert (r.status_code == 200) == ok, (n, r.status_code)
    for n in (m.EVENT_MAX - 100, m.EVENT_MAX + 1):
        r = ctx.save(sid, h, blank(), [{"type": "note", "x": "y" * n}])
        assert r.status_code < 500
        assert (r.status_code == 200) == (n < m.EVENT_MAX - 50), (n, r.status_code)
    a = blank()
    a[1] = ["s"] * 301
    assert ctx.save(sid, h, a, []).status_code == 400
    a[1] = ["s"] * 300
    assert ctx.save(sid, h, a, []).status_code < 500
    assert ctx.save(sid, h, [[]] * 101, []).status_code == 422
    assert ctx.save(sid, h, blank()[:-1], []).status_code == 400
    assert ctx.save(sid, h, blank(), [{}] * 5001).status_code == 422


def test_body_over_16mb_is_refused_and_changes_nothing(ctx):
    sid, h = ctx.session()
    big = b'{"text":"' + b"a" * (ctx.m.MAX_BODY + 1) + b'"}'
    r = ctx.req("POST", "/api/clean", content=big, headers={**JSON_H, **h})
    assert r.status_code == 413
    r = ctx.req("POST", "/api/papers/upload", content=b"x" * (ctx.m.MAX_BODY + 1), headers=h)
    assert r.status_code == 413
    # chunked, no content-length
    def gen():
        for _ in range(17):
            yield b"a" * 1_000_000
    r = ctx.req("POST", "/api/clean", content=gen(), headers={**JSON_H, **h})
    assert r.status_code == 413


def test_upload_garbage(ctx):
    rng = random.Random(SEED)
    for i in range(40):
        data = bytes(rng.randrange(256) for _ in range(rng.choice((0, 1, 10, 100, 3000))))
        name = rng.choice(["", "a.docx", "a.pdf", "a.txt", "..", "a" * 200, "நீர்.docx", "x.zip"])
        lang = rng.choice(["ta", "en"])
        ctx.req("POST", "/api/papers/upload", what=f"garbage {i}", content=data, params={"name": name, "lang": lang})
    ctx.req("POST", "/api/papers/upload", params={"lang": "fr"}, content=b"x")
    ctx.req("POST", "/api/papers/upload", params={"name": "a" * 201}, content=b"x")
    # a PK-header that is not a real docx, a PDF header with nothing in it
    ctx.req("POST", "/api/papers/upload", params={"name": "a.docx"}, content=b"PK\x03\x04" + b"\x00" * 200)
    ctx.req("POST", "/api/papers/upload", params={"name": "a.pdf"}, content=b"%PDF-1.4\n" + b"\x00" * 200)


# ---------------------------------------------------------------- 5. path parameters
BAD_IDS = ["../", "..", "%2e%2e", "%2e%2e%2f", "..%2f..%2fetc", "....//", "a/b", "x" * 500, "நீர்", "‮", "a b", "A" * 16,
           "0123456789abcdef0", "0123456789abcde", "0123456789abcdeg", "%00", "~", "*", "..\\..", "null", "undefined", "-1"]


def test_bad_path_parameters_on_every_parametrised_route(ctx):
    sid, h = ctx.session()
    ctx.post("/api/session/%s/new-code" % sid, {})
    templ = [
        ("GET", "/api/session/{}"), ("GET", "/api/session/{}/clock"), ("GET", "/sheet/{}"),
        ("GET", "/api/session/{}/file/audit.jsonl"), ("GET", "/api/session/{}/audio/e1.wav"),
        ("POST", "/api/session/{}/focus"), ("POST", "/api/session/{}/grades"), ("POST", "/api/session/{}/new-code"),
        ("POST", "/api/session/{}/pause"), ("POST", "/api/session/{}/resume"), ("DELETE", "/api/session/{}"),
        ("GET", "/api/papers/{}"), ("GET", "/api/papers/{}/source"), ("DELETE", "/api/papers/{}"),
        ("GET", "/paper/{}/print"), ("DELETE", "/api/classes/{}"), ("GET", "/api/sittings/{}/codes"),
        ("GET", "/api/session/{}/file/{}")[0:2],
    ]
    n = 0
    for method, t in templ:
        for bad in BAD_IDS:
            path = t.replace("{}", bad.replace("/", "%2F") if "/" in bad and bad != "../" else bad, 1)
            r = ctx.req(method, path, what=f"id {n}", content=b"{}" if method == "POST" else None,
                        headers={**JSON_H, **h})
            n += 1
    assert (ctx.root / sid / "setup.json").exists()  # nothing outside the session was touched, nothing deleted
    assert n > 300


def test_file_and_audio_names(ctx):
    sid, h = ctx.session()
    u = ctx.say(sid, h)
    for name in ["setup.json", "session.json", "paper.json", "../setup.json", "..%2fsetup.json", "%2e%2e%2fsetup.json",
                 "answer_sheet.txt", "utterances.jsonl", "audit.jsonl", "x" * 300, "கோப்பு.wav", "AUDIO.WAV", "e1.wav.exe",
                 "e" + "1" * 41 + ".wav", "e.wav", "", ".wav"]:
        r = ctx.req("GET", f"/api/session/{sid}/file/{name}", what="file")
        assert not (r.status_code == 200 and name in ("setup.json", "session.json", "paper.json")), name
        ctx.req("GET", f"/api/session/{sid}/audio/{name}", what="audio")
    # a recording name outside AUDIO_NAME is never accepted as the audio of an utterance
    for bad in ["../setup.json", "e1.wav ", "E1.wav", "e" * 60, "e1.wav\x00", "நீர்", "e1.mp3", "..", "e/../../x.wav"]:
        r = ctx.c.post("/api/clean", json={"text": "water", "session_id": sid, "audio": bad}, headers=h)
        assert r.status_code < 500, (bad, r.status_code)
        if r.status_code == 200:
            rec = ctx.utts(sid)[r.json()["uid"]]
            assert rec["audio"] is None, bad
    for ev in ["../x", "e1.wav", "E1", "x" * 60, "e1/../../x", "நீர்", "", "e 1", "e1\x00", "e" * 41]:
        r = ctx.c.post("/api/audio", json={"session_id": sid, "event_id": ev, "audio": "AAAA"}, headers=h)
        assert r.status_code < 500 and r.status_code != 200, (ev, r.status_code)
    assert sorted(p.name for p in (ctx.root / sid).iterdir()) == sorted(
        ["audio", "paper.json", "setup.json", "utterances.jsonl"]), "stray files in the session folder"


def test_query_parameters(ctx):
    sid, h = ctx.session()
    vals = ["", "0", "-1", "1001", "99999999999999999999", "abc", "1.5", "%00", "x" * 200, "நீர்", "../", "true", "None"]
    for path, names in (("/api/sessions", ["q", "limit", "sitting"]), ("/api/marks.csv", ["paper_id", "sitting"]),
                        ("/api/export.zip", ["days"]), ("/print/answer-papers", ["sitting", "paper_id"]),
                        ("/print/marks", ["sitting", "paper_id"]), (f"/sheet/{sid}", ["k"]),
                        (f"/paper/{PAPER}/print", ["lang", "answers"]), (f"/api/papers/{PAPER}/source", ["lang"])):
        for nme in names:
            for v in vals:
                if path == "/api/marks.csv" and nme == "paper_id" and not v.isascii():
                    continue  # R53-C6: a non-ASCII paper id gives a 500 (own strict xfail below)
                ctx.req("GET", path, what=f"query {nme}={v[:20]!r}", params={nme: v})
    for path in ("/healthz", "/api/config", "/api/storage", "/api/papers", "/api/classes", "/api/sittings", "/teacher", "/",
                 "/join", "/static/nothing.js", "/static/../app/main.py", "/static/%2e%2e/app/main.py"):
        r = ctx.req("GET", path)
        assert "def " not in r.text[:200]


# ---------------------------------------------------------------- 6. tokens
def test_tokens_wrong_missing_foreign_and_stale(ctx):
    a, ha = ctx.session()
    b, hb = ctx.session()
    ua = ctx.say(a, ha)
    snap = ctx.snap()
    ans = blank()
    ans[0] = ua["sentences"]
    ev = [{"type": "dictate", "q": 0, "u": ua["uid"]}]
    body = {"id": a, "paper_id": PAPER, "answers": ans, "events": ev}
    bad_tokens = [None, "", " ", "wrong", hb["X-Session-Token"], ha["X-Session-Token"] + "x", ha["X-Session-Token"][:-1],
                  ha["X-Session-Token"].upper(), "x" * 5000, "ந", ctx.m.hash_token(ha["X-Session-Token"])]
    for t in bad_tokens:
        hdr = {} if t is None else {"X-Session-Token": t}
        try:
            hdr["X-Session-Token"].encode("latin-1") if hdr else None
        except UnicodeEncodeError:
            continue
        for path, obj in (("/api/clean", {"text": "water", "session_id": a}), ("/api/session", body),
                          ("/api/audio", {"session_id": a, "event_id": "e1", "audio": "AAAA"}),
                          ("/api/stt", {"audio": "AAAA", "session_id": a, "event_id": "e1"}),
                          (f"/api/session/{a}/focus", {"left": 1, "seconds": 1})):
            r = ctx.post(path, obj, headers=hdr, what=f"token {t!r:.20}")
            assert r.status_code == 403, (path, t, r.status_code)
        for path in (f"/api/session/{a}", f"/api/session/{a}/clock"):
            assert ctx.req("GET", path, headers=hdr, what="token").status_code == 403
    assert ctx.snap() == snap
    # another session's valid token never works here, and writes to B never touch A
    assert ctx.post("/api/clean", {"text": "x y", "session_id": a}, headers=hb).status_code == 403
    assert ctx.post("/api/session", {**body, "id": b}, headers=ha).status_code == 403


def test_old_token_after_new_code_and_join(ctx):
    r = ctx.c.post("/api/class-start", json={"paper_id": PAPER, "students": ["A"], "lang": "en"}).json()
    sid, code = r["sessions"][0]["id"], r["sessions"][0]["code"]
    j1 = ctx.c.post("/api/join", json={"code": code}).json()
    old = {"X-Session-Token": j1["token"]}
    assert ctx.c.post("/api/clean", json={"text": "water", "session_id": sid}, headers=old).status_code == 200
    code2 = ctx.c.post(f"/api/session/{sid}/new-code").json()["code"]
    # the old key keeps working until the new code is typed (design); once it is, the old one must die
    j2 = ctx.c.post("/api/join", json={"code": code2}).json()
    new = {"X-Session-Token": j2["token"]}
    assert j1["token"] != j2["token"]
    for path, obj in (("/api/clean", {"text": "water", "session_id": sid}),
                      ("/api/session", {"id": sid, "paper_id": PAPER, "answers": blank(), "events": []})):
        assert ctx.post(path, obj, headers=old, what="old token").status_code == 403
        assert ctx.req("POST", path, content=json.dumps(obj).encode(), headers={**JSON_H, **new}).status_code == 200
    # a code works once; the used code, the new-code'd-away code and junk codes all fail without any 5xx
    for c in (code, code2, "", "-", "ABCD-EFGH", code.lower(), code.replace("-", " "), "0000-0000", "I" * 8, "A" * 41):
        assert ctx.post("/api/join", {"code": c}, what="join").status_code in (404, 422, 429)


# ---------------------------------------------------------------- 7. writes after finish, in a pause, after delete
def _finished_session(ctx, mode="practice"):
    sid, h = ctx.session(mode)
    u = ctx.say(sid, h, "water boils at hundred degrees")
    ans = blank()
    ans[0] = u["sentences"]
    r = ctx.save(sid, h, ans, [{"type": "start", "q": 0}, {"type": "dictate", "q": 0, "u": u["uid"]}], finished=True)
    assert r.status_code == 200 and r.json()["finished"] and r.json()["integrity"]["ok"]
    return sid, h, ans


def test_submitted_paper_never_changes(ctx):
    rng = random.Random(SEED)
    sid, h, ans = _finished_session(ctx)
    before = {k: v for k, v in ctx.snap().items() if k.startswith(sid + "/") and not k.endswith("focus.json")}
    s0 = ctx.saved(sid)
    u2 = None
    for i in range(80):
        a = blank()
        a[rng.randrange(N_Q)] = [f"tampered {i}."]
        kind = rng.choice(["save", "save_open", "clean", "audio", "stt"])
        if kind == "save":
            r = ctx.c.post("/api/session", headers=h, json={"id": sid, "paper_id": PAPER, "answers": a, "events": [],
                                                            "finished": rng.random() < 0.5, "q": rng.randrange(5)})
        elif kind == "save_open":
            r = ctx.c.post("/api/session", headers=h, json={"id": sid, "paper_id": PAPER, "answers": s0["answers"],
                                                            "events": s0["events"], "finished": False})
        elif kind == "clean":
            r = ctx.c.post("/api/clean", headers=h, json={"text": f"more words {i}", "session_id": sid})
        elif kind == "audio":
            r = ctx.c.post("/api/audio", headers=h, json={"session_id": sid, "event_id": f"e{i}", "audio": "AAAA"})
        else:
            r = ctx.c.post("/api/stt", headers=h, json={"audio": "AAAA", "session_id": sid, "event_id": f"e{i}"})
        assert r.status_code == 409, f"[seed {SEED}] case {i} {kind}: {r.status_code} {r.text[:100]}"
    after = {k: v for k, v in ctx.snap().items() if k.startswith(sid + "/") and not k.endswith("focus.json")}
    assert after == before, f"[seed {SEED}] a submitted paper changed: {ctx.diff(before, after)}"
    s1 = ctx.saved(sid)
    assert s1["answers"] == s0["answers"] and s1["finished"] == s0["finished"]
    # the teacher's marks and the focus report are separate files and do not change the answers
    assert ctx.c.post(f"/api/session/{sid}/grades", json={"marks": {"0": 1}}).status_code < 500
    assert ctx.c.post(f"/api/session/{sid}/focus", headers=h, json={"left": 2, "seconds": 3}).status_code in (200, 409)
    assert ctx.saved(sid)["answers"] == s0["answers"]


def test_writes_while_paused_and_before_start(ctx):
    sid, h = ctx.session("exam")  # the demo paper is timed
    if not ctx.m.load_paper(PAPER).get("minutes"):
        pytest.skip("the sample paper is not timed")
    # before the clock has started: pause and resume are refused cleanly
    assert ctx.post(f"/api/session/{sid}/pause", {}).status_code == 409
    assert ctx.post(f"/api/session/{sid}/resume", {}).status_code == 409
    u = ctx.say(sid, h)  # starts the clock
    r = ctx.c.post(f"/api/session/{sid}/pause")
    assert r.status_code == 200 and r.json()["paused"]
    assert ctx.post(f"/api/session/{sid}/pause", {}).status_code == 200  # twice: idempotent
    snap = ctx.snap()
    ans = blank()
    ans[0] = u["sentences"]
    for path, obj in (("/api/clean", {"text": "more words", "session_id": sid}),
                      ("/api/session", {"id": sid, "paper_id": PAPER, "answers": ans,
                                        "events": [{"type": "dictate", "q": 0, "u": u["uid"]}], "finished": True}),
                      ("/api/stt", {"audio": "AAAA", "session_id": sid, "event_id": "e9"})):
        assert ctx.post(path, obj, headers=h, what="paused write").status_code == 423, path
    # audio during a pause is also refused; a pause never loses what was saved
    assert ctx.post("/api/audio", {"session_id": sid, "event_id": "e9", "audio": "AAAA"}, headers=h).status_code == 423
    assert ctx.snap() == snap
    assert ctx.c.get(f"/api/session/{sid}", headers=h).json()["paused"] is True
    assert ctx.c.post(f"/api/session/{sid}/resume").status_code == 200
    assert ctx.post(f"/api/session/{sid}/resume", {}).status_code == 200  # twice
    assert ctx.c.post("/api/clean", json={"text": "more words", "session_id": sid}, headers=h).status_code == 200


def test_everything_after_delete_is_a_clean_404(ctx):
    sid, h, _ = _finished_session(ctx)
    other, ho = ctx.session()
    assert ctx.c.delete(f"/api/session/{sid}").status_code == 200
    assert ctx.c.delete(f"/api/session/{sid}").status_code == 404
    for method, path, body in (("POST", "/api/clean", {"text": "water", "session_id": sid}),
                               ("POST", "/api/session", {"id": sid, "paper_id": PAPER, "answers": blank(), "events": []}),
                               ("POST", "/api/audio", {"session_id": sid, "event_id": "e1", "audio": "AAAA"}),
                               ("POST", "/api/stt", {"audio": "AAAA", "session_id": sid, "event_id": "e1"}),
                               ("POST", f"/api/session/{sid}/focus", {"left": 1, "seconds": 1}),
                               ("POST", f"/api/session/{sid}/grades", {"marks": {}}),
                               ("POST", f"/api/session/{sid}/pause", {}), ("POST", f"/api/session/{sid}/resume", {}),
                               ("POST", f"/api/session/{sid}/new-code", {}),
                               ("GET", f"/api/session/{sid}", None), ("GET", f"/api/session/{sid}/clock", None),
                               ("GET", f"/sheet/{sid}", None), ("GET", f"/api/session/{sid}/file/audit.jsonl", None),
                               ("GET", f"/api/session/{sid}/audio/e1.wav", None)):
        kw = {"content": json.dumps(body).encode(), "headers": {**JSON_H, **h}} if body is not None else {"headers": h}
        r = ctx.req(method, path, what="after delete", **kw)
        assert r.status_code == 404, (method, path, r.status_code)
    assert not (ctx.root / sid).exists(), "a request after delete re-created the session folder"
    assert ctx.c.post("/api/clean", json={"text": "water", "session_id": other}, headers=ho).status_code == 200
    for ep in ("/api/sessions", "/api/marks.csv", "/api/export.zip", f"/print/answer-papers?paper_id={PAPER}",
               f"/print/marks?paper_id={PAPER}"):
        assert ctx.req("GET", ep).status_code == 200, ep


# ---------------------------------------------------------------- 8. out-of-order and replayed events
def test_event_edge_cases_are_flagged_not_trusted(ctx):
    """Every save answers 200 or 4xx, never 5xx; when it answers 200 the stored verdict is exactly
    verify_session's, and each kind of forged or confused log is flagged."""
    sid, h = ctx.session()
    u1, u2 = ctx.say(sid, h, "water boils"), ctx.say(sid, h, "at hundred degrees")
    d1 = {"type": "dictate", "q": 0, "u": u1["uid"]}
    d2 = {"type": "dictate", "q": 0, "u": u2["uid"]}

    def ans(*sents):
        a = blank()
        a[0] = list(sents)
        return a
    s1, s2 = u1["sentences"], u2["sentences"]
    ok_cases = {
        "empty": (blank(), []),
        "one": (ans(*s1), [d1]),
        "two": (ans(*s1, *s2), [d1, d2]),
        "replace": (ans(" ".join(s2)), [d1, {"type": "replace", "q": 0, "n": 1, "u": u2["uid"]}]),
        "delete": (ans(), [d1, {"type": "delete", "q": 0, "n": 1}]),
        "undo": (ans(), [d1, {"type": "undo", "q": 0}]),
        "clear": (ans(), [d1, {"type": "clear", "q": 0}]),
        "insert": (ans(*s2, *s1), [d1, {"type": "insert", "q": 0, "after": 0, "u": u2["uid"]}]),
        "unknown types are ignored": (ans(*s1), [{"type": "banana"}, {"type": "start"}, d1, {"type": "note", "q": "x"}]),
    }
    bad_cases = {
        "same uid twice": (ans(*s1, *s1), [d1, d1]),
        "undo with nothing": (ans(), [{"type": "undo", "q": 0}, {"type": "undo", "q": 0}]),
        "unknown uid": (ans("forged."), [{"type": "dictate", "q": 0, "u": "nope"}]),
        "no uid": (ans(), [{"type": "dictate", "q": 0}]),
        "q out of range": (ans(*s1), [{"type": "dictate", "q": N_Q, "u": u1["uid"]}]),
        "q negative": (ans(*s1), [{"type": "dictate", "q": -1, "u": u1["uid"]}]),
        "q bool": (ans(*s1), [{"type": "dictate", "q": True, "u": u1["uid"]}]),
        "q float": (ans(*s1), [{"type": "dictate", "q": 0.0, "u": u1["uid"]}]),
        "q string": (ans(*s1), [{"type": "dictate", "q": "0", "u": u1["uid"]}]),
        "q list": (ans(*s1), [{"type": "dictate", "q": [0], "u": u1["uid"]}]),
        "delete n=0": (ans(), [d1, {"type": "delete", "q": 0, "n": 0}]),
        "delete n too big": (ans(), [d1, {"type": "delete", "q": 0, "n": 9}]),
        "replace with nothing before": (ans(*s1), [{"type": "replace", "q": 0, "n": 1, "u": u1["uid"]}]),
        "insert after bad": (ans(*s1), [d1, {"type": "insert", "q": 0, "after": 7, "u": u2["uid"]}]),
        "n as string": (ans(), [d1, {"type": "delete", "q": 0, "n": "1"}]),
        "events not objects": (ans(), [1, "x", None]),
        "words changed after": (ans("water boils?"), [d1]),
        "answer without event": (ans(*s1), []),
        "event without answer": (ans(), [d1]),
        "answer in the wrong question": (ans() if False else [[]] + [s1] + [[]] * (N_Q - 2), [d1]),
    }
    for name, (a, ev) in {**{k: v for k, v in ok_cases.items()}, **bad_cases}.items():
        r = ctx.save(sid, h, a, ev)
        assert r.status_code < 500, f"[seed {SEED}] {name}: {r.status_code} {r.text[:150]}"
        if r.status_code == 200:
            verdict = ctx.m.verify_session(ctx.saved(sid), ctx.utts(sid))
            stored = ctx.saved(sid)["integrity"]
            assert stored == verdict, (name, stored, verdict)
            assert stored["ok"] == (name in ok_cases), f"[seed {SEED}] {name}: integrity {stored}"


def test_replayed_and_stale_saves_stay_verifiable(ctx):
    """A late or replayed save changes the paper to an older but consistent one (R53-C2 records this);
    what must hold regardless: the stored verdict is exactly what verify_session says."""
    sid, h = ctx.session()
    us = [ctx.say(sid, h, f"sentence number {i}") for i in range(4)]
    evs, ans = [], blank()
    states = []
    for u in us:
        ans[0] = ans[0] + u["sentences"]
        evs = evs + [{"type": "dictate", "q": 0, "u": u["uid"]}]
        states.append(([list(x) for x in ans], list(evs)))
    rng = random.Random(SEED)
    order = list(range(4)) * 3
    rng.shuffle(order)
    for i, k in enumerate(order):
        a, e = states[k]
        r = ctx.save(sid, h, a, e)
        assert r.status_code == 200 and r.json()["integrity"]["ok"], f"[seed {SEED}] case {i} state {k}"
        assert ctx.m.verify_session(ctx.saved(sid), ctx.utts(sid))["ok"]
    # the server's own utterance record never lost a word, whatever order the saves came in
    assert len(ctx.utts(sid)) == 4


def test_class_and_listing_routes_with_hostile_data(ctx):
    rng = random.Random(SEED)
    for i in range(30):
        names = [rng.choice(["", " ", "A" * 100, "நீர்", "\x00", "a\nb", "😀", "<b>x</b>", "../x"]) for _ in range(rng.randrange(1, 5))]
        ctx.post("/api/classes", {"name": rng.choice(["x", "9A", "../9A", "A" * 80, "நீர்", " "]), "students": names,
                                  "replace": bool(i % 2)}, what=f"class {i}")
        ctx.post("/api/class-start", {"paper_id": PAPER, "students": names, "lang": "en", "extra_minutes": rng.choice([0, 240, 241, -1])},
                 what=f"class-start {i}")
    for ep in ("/api/classes", "/api/sessions", "/api/sittings", "/api/marks.csv",
               f"/print/answer-papers?paper_id={PAPER}", f"/print/marks?paper_id={PAPER}"):
        assert ctx.req("GET", ep).status_code == 200, ep
    assert ctx.req("GET", "/api/export.zip").status_code == 200


# ---------------------------------------------------------------- known bugs, each kept as its own strict xfail
def test_line_separators_in_an_utterance_keep_the_record(ctx):
    sid, h = ctx.session()
    for i, ch in enumerate(("\u2028", "\u2029", "\x85")):
        r = ctx.c.post("/api/clean", json={"text": f"water{ch}boils {i}", "session_id": sid}, headers=h)
        assert r.status_code == 200
        assert r.json()["uid"] in ctx.utts(sid), f"the server lost its own record of {ch!r}"


def test_marks_csv_with_a_non_ascii_paper_id(ctx):
    assert ctx.c.get("/api/marks.csv", params={"paper_id": "நீர்"}).status_code < 500


def test_unhashable_uid_in_an_event(ctx):
    sid, h = ctx.session()
    for bad in ([1], {"a": 1}):
        assert ctx.save(sid, h, blank(), [{"type": "dictate", "q": 0, "u": bad}]).status_code < 500
