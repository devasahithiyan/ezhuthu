"""Round 46, item 3: tools/preflight.py, with fake get/post/stat (no server, no real files read)."""
import builtins
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import preflight  # noqa: E402
from preflight import Resp, run_checks  # noqa: E402

URL = "http://x:3000"


def fakes(health="ok", storage=None, config=None, total="0", tts=200, raises=()):
    storage = {"free_mb": 20000, "level": "ok"} if storage is None else storage
    config = {"tts": "macos", "notes": []} if config is None else config
    import json as j

    def get(path, timeout=5):
        for r in raises:
            if path.startswith(r):
                raise OSError("boom")
        if path == "/healthz":
            return Resp(200, health.encode())
        if path == "/api/storage":
            return Resp(200, j.dumps(storage).encode())
        if path == "/api/config":
            return Resp(200, j.dumps(config).encode())
        if path.startswith("/api/sessions"):
            return Resp(200, b"[]", {"X-Total-Count": total})
        raise AssertionError(path)

    def post(path, body, timeout=15):
        assert path == "/api/tts" and body == {"text": "வணக்கம்.", "lang": "ta"}
        return Resp(tts, b"audio" if tts == 200 else b"")
    return get, post


@pytest.fixture()
def root(tmp_path):
    d = tmp_path / "repo" / "data" / "tts" / "ta"
    d.mkdir(parents=True)
    for i in range(3):
        (d / f"{i}.m4a").write_bytes(b"x")
    return tmp_path / "repo"


def run(root, home=None, **kw):
    stat = kw.pop("stat", os.stat)
    g, p = fakes(**kw)
    return run_checks(g, p, root, stat=stat, home=home or "/nowhere", url=URL)


def texts(res, lvl=None):
    return [t for level, t in res if lvl in (None, level)]


def test_all_pass(root):
    res = run(root)
    assert [l for l, _ in res] == ["PASS"] * len(res), res
    assert f"Ezhuthu answers at {URL}." in texts(res)
    assert "All 3 recorded prompts are on this Mac." in texts(res)
    assert "Voice: macOS (Vani)." in texts(res)
    assert f"Running from {root}." in texts(res)


def test_not_answering_stops_everything(root):
    res = run(root, health="nope")
    assert res == [("FAIL", f"Ezhuthu is not answering at {URL}. Start it first.")]
    g, p = fakes(raises=("/healthz",))
    assert run_checks(g, p, root, home="/nowhere", url=URL)[0][0] == "FAIL"


def test_icloud_folder_warns(root, tmp_path):
    home = tmp_path
    (home / "Desktop").mkdir()
    r2 = home / "Desktop" / "ezhuthu"
    r2.mkdir()
    res = run(r2, home=home)
    assert any(l == "WARN" and "Desktop, which iCloud may sync" in t for l, t in res)
    r3 = home / "Documents"
    r3.mkdir()
    assert any("Documents, which iCloud" in t for t in texts(run(r3, home=home)))


def test_dataless_files_fail_and_none_found(root):
    real = os.stat

    def stat(p, *a, **k):
        class S:
            st_flags = 0x40000000 if str(p).endswith(("0.m4a", "1.m4a")) else 0
        return S() if str(p).endswith(".m4a") else real(p)
    res = run(root, stat=stat)
    assert ("FAIL", "2 of 3 recorded prompts are in iCloud, not on this Mac. Copy the folder off iCloud first.") in res
    empty = root.parent / "empty"
    empty.mkdir()
    assert ("FAIL", "No recorded prompts found in data/tts.") in run(empty)


def test_a_stat_without_flags_passes(root):
    class S:
        pass
    assert "All 3 recorded prompts are on this Mac." in texts(run(root, stat=lambda p, *a, **k: S()))


def test_voice_files_are_never_opened(root, monkeypatch):
    calls = []
    real_stat, real_open = os.stat, builtins.open

    def stat(p, *a, **k):
        calls.append(str(p))
        return real_stat(p, *a, **k)

    def no_open(f, *a, **k):
        if str(f).endswith(".m4a"):
            raise AssertionError("a voice file was opened")
        return real_open(f, *a, **k)
    monkeypatch.setattr(builtins, "open", no_open)
    monkeypatch.setattr(Path, "read_bytes", lambda self: (_ for _ in ()).throw(AssertionError("read")))
    res = run(root, stat=stat)
    assert sum(c.endswith(".m4a") for c in calls) == 3
    assert "All 3 recorded prompts are on this Mac." in texts(res)


@pytest.mark.parametrize("storage,lvl,text", [
    ({"free_mb": 300, "level": "very_low"}, "FAIL", "Free space is low: 300 MB. The teacher pane will show a low-space banner."),
    ({"free_mb": 1200, "level": "low"}, "FAIL", "Free space is low: 1200 MB. The teacher pane will show a low-space banner."),
    ({"free_mb": 4000, "level": "ok"}, "WARN", "Free space: 4000 MB. The run-sheet asks for over 5,000 MB."),
    ({"free_mb": 9000, "level": "ok"}, "PASS", "Free space: 9000 MB."),
])
def test_storage(root, storage, lvl, text):
    assert (lvl, text) in run(root, storage=storage)


@pytest.mark.parametrize("cfg,lvl,text", [
    ({"tts": "macos", "notes": []}, "PASS", "Voice: macOS (Vani)."),
    ({"tts": "espeak", "notes": []}, "WARN", "Voice: espeak-ng: Tamil will sound robotic."),
    ({"tts": "browser", "notes": []}, "FAIL", "No server voice: Chrome on a Mac may not speak Tamil."),
    ({"tts": "macos", "notes": ["GROQ_API_KEY not set: x"]}, "WARN",
     "Groq key not set. The built-in rules handle every scripted line, but the run-sheet asks for an active key."),
    ({"tts": "macos", "notes": []}, "PASS", "Groq key is set (not checked against Groq)."),
])
def test_config(root, cfg, lvl, text):
    assert (lvl, text) in run(root, config=cfg)


def test_leftover_papers(root):
    assert ("WARN", "4 answer papers are already on this server. Start the finale with empty data "
                    "(finale_run_sheet.md, Clean data).") in run(root, total="4")
    assert ("PASS", "No answer papers on this server yet.") in run(root, total="0")


def test_tts_branches(root, monkeypatch):
    assert ("FAIL", "The server made no audio.") in run(root, tts=204)
    assert any(t.startswith("A spoken line took ") and l == "PASS" for l, t in run(root))
    seq = iter([0.0, 5.0])
    monkeypatch.setattr(preflight.time, "monotonic", lambda: next(seq, 5.0))
    assert ("WARN", "A spoken line took 5000 ms.") in run(root)


def test_main_exit_codes(root, monkeypatch, capsys):
    monkeypatch.setattr(preflight, "make_client", lambda url: fakes(tts=204))
    assert preflight.main(["--url", URL]) == 1
    assert "Fix the FAIL lines before the demo." in capsys.readouterr().out
    monkeypatch.setattr(preflight, "make_client", lambda url: fakes())
    monkeypatch.setattr(preflight, "run_checks", lambda *a, **k: [("PASS", "ok")])
    assert preflight.main(["--url", URL]) == 0
    assert "Ready for the demo." in capsys.readouterr().out
