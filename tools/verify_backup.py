#!/usr/bin/env python3
"""Re-check every answer paper in an Ezhuthu backup, offline.

    python tools/verify_backup.py backup.zip          (the file from the teacher page's backup)
    python tools/verify_backup.py data/sessions       (a sessions folder)
    python tools/verify_backup.py backup.zip --json

It rebuilds each paper from the record Ezhuthu kept during the exam and checks that cleanup never
added a word. It imports only app.scribe_core (pure Python), never the server. Nothing is
extracted, played or sent anywhere, and no key is ever printed.

It checks that a backup is consistent with itself. It cannot show who was speaking, and someone who
rewrote both the record and the answers on the exam computer would not be caught.
"""
import argparse
import json
import sys
import time
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.scribe_core import ReplayError, replay, trace_check, verify_session  # noqa: E402

LIMIT = ("This checks that each paper matches the record Ezhuthu kept during the exam, and that cleanup added "
         "no word. It cannot show who was speaking: that is the invigilator's job, helped by the recordings.")
BAD_INPUT = "Not a backup ZIP or a sessions folder: {}"


class _Folder:
    """One paper's files, from a ZIP or a folder. Only names and small text files are ever read."""

    def __init__(self, name, read, audio):
        self.name, self.read, self.audio = name, read, audio  # read(rel) -> bytes | None; audio: set of names


def _zip_papers(z):
    groups = {}
    for n in z.namelist():
        if n.endswith("/"):
            continue
        first, _, rest = n.partition("/")
        if not rest or first == "_question_papers_made_here":
            continue
        groups.setdefault(first, {})[rest] = n
    for first in sorted(groups):
        files = groups[first]

        def read(rel, files=files):
            return z.read(files[rel]) if rel in files else None

        audio = {r[len("audio/"):] for r in files if r.startswith("audio/") and "/" not in r[len("audio/"):]}
        yield _Folder(first, read, audio)


def _dir_papers(path):
    for d in sorted(path.iterdir()):
        if not d.is_dir() or d.name.startswith("_"):
            continue
        if not (d / "setup.json").exists() and not (d / "session.json").exists():
            continue

        def read(rel, d=d):
            f = d / rel
            return f.read_bytes() if f.is_file() else None

        adir = d / "audio"
        audio = {f.name for f in adir.iterdir() if f.is_file()} if adir.is_dir() else set()
        yield _Folder(d.name, read, audio)


def _json(raw):
    try:
        return json.loads(raw.decode("utf-8")) if raw is not None else None
    except (ValueError, UnicodeDecodeError):
        return None


def _utterances(raw):
    """Parsed the way the server reads utterances.jsonl: a damaged line is skipped (and counted)."""
    out, bad = {}, 0
    for raw_line in (raw or b"").split(b"\n"):  # "\n" only, as the server reads it (U+2028 may sit inside a record)
        line = raw_line.decode("utf-8", "replace")
        if line.strip():
            try:
                u = json.loads(line)
                out[u["uid"]] = u
            except (ValueError, KeyError, TypeError):
                bad += 1
    return out, bad


def _when(t):
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(t)) if isinstance(t, (int, float)) else "unknown time"


def _paper(f):
    name = f.name
    row = {"id": name, "student": "", "created": None, "status": "pass", "finished": False, "problems": [],
           "utterances": 0, "recorded": 0, "sentences": 0, "skipped_lines": 0}
    if name.startswith("damaged_"):
        row.update(id=name[len("damaged_"):], status="damaged",
                   problems=["the exam's settings file was damaged; this paper was not checked"])
        return row
    setup = _json(f.read("setup.json"))
    setup = setup if isinstance(setup, dict) else {}
    session = _json(f.read("session.json"))
    for k in ("id", "student", "created"):  # the only settings ever read: never the key hash
        if k in setup:
            row[k] = setup[k]
    if not setup and f.read("setup.json") is not None:
        row.update(status="damaged", problems=["the exam's settings file was damaged; this paper was not checked"])
        return row
    row["student"] = row["student"] if isinstance(row["student"], str) else ""
    if not isinstance(session, dict):
        row["status"] = "not started" if f.read("session.json") is None else "fail"
        if row["status"] == "fail":
            row["problems"].append("the saved answer file is damaged")
        return row
    row["finished"] = bool(session.get("finished"))
    row["id"] = session.get("id", row["id"])
    if not row["student"] and isinstance(session.get("student"), str):
        row["student"] = session["student"]
    if row["created"] is None:
        row["created"] = session.get("created")
    utts, row["skipped_lines"] = _utterances(f.read("utterances.jsonl"))
    row["utterances"] = len(utts)
    problems = row["problems"]
    # 1. the paper rebuilt from the record
    check = verify_session(session, utts)
    problems.extend(check["problems"])
    # 2. what the paper said about itself
    stored = (session.get("integrity") or {}).get("ok")
    if stored is not check["ok"]:
        problems.append(f"the paper's own check said {'ok' if stored else 'not ok'}; "
                        f"the re-check says {'ok' if check['ok'] else 'not ok'}")
    # 3. nothing added by cleanup
    for u in utts.values():
        raw = u.get("raw")
        if isinstance(raw, str) and raw.strip() and isinstance(u.get("sentences"), list):
            ok, extra = trace_check(raw, " ".join(str(s) for s in u["sentences"]))
            if not ok:
                problems.append(f"words not in what the voice app typed at {_when(u.get('t'))[11:]}: {' '.join(extra)}")
    # 4. recordings
    answers = session.get("answers") if isinstance(session.get("answers"), list) else []
    try:
        _, audio = replay(session.get("events", []), len(answers), utts)
        names = [n for q in sorted(audio) for n in audio[q]]
    except ReplayError:
        names = []
    row["sentences"] = len(names) if names else sum(len(a) for a in answers if isinstance(a, list))
    for n in names:
        if n:
            if n in f.audio:
                row["recorded"] += 1
            else:
                problems.append(f"recording {n} is named in the record but missing from the backup")
    row["status"] = "fail" if problems else "pass"
    return row


def check(path):
    """Check every paper in a backup ZIP or a sessions folder. Raises ValueError for any other input."""
    p = Path(path)
    try:
        if p.is_dir():
            return [_paper(f) for f in _dir_papers(p)]
        if p.is_file() and zipfile.is_zipfile(p):
            with zipfile.ZipFile(p) as z:
                return [_paper(f) for f in _zip_papers(z)]
    except (OSError, zipfile.BadZipFile) as ex:
        raise ValueError(BAD_INPUT.format(path)) from ex
    raise ValueError(BAD_INPUT.format(path))


def _line(r):
    who = r["student"] or "No name"
    when = _when(r["created"])
    if r["status"] == "pass":
        return (f"✓ {who} · {when} · {'submitted' if r['finished'] else 'not submitted'} · "
                f"rebuilt exactly from Ezhuthu's record · {r['utterances']} answer{'' if r['utterances'] == 1 else 's'} as received, no word added · "
                f"{r['recorded']} of {r['sentences']} sentence{'' if r['sentences'] == 1 else 's'} "
                f"{'has' if r['sentences'] == 1 else 'have'} a recording")
    if r["status"] == "not started":
        return f"- {who} · {when} · not started"
    return f"✗ {who} · {when} · " + "; ".join(r["problems"])


def main(argv=None):
    ap = argparse.ArgumentParser(description="Re-check every answer paper in a backup, offline.")
    ap.add_argument("path", help="a backup ZIP, or a sessions folder")
    ap.add_argument("--json", action="store_true", help="print the results as JSON")
    args = ap.parse_args(argv)
    try:
        rows = check(args.path)
    except ValueError as ex:
        print(ex, file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=1))
    else:
        for r in rows:
            print(_line(r))
        n = {s: sum(1 for r in rows if r["status"] == s) for s in ("pass", "fail", "damaged", "not started")}
        bad = n["fail"] + n["damaged"]
        print(f"\n{len(rows)} answer paper{'' if len(rows) == 1 else 's'} checked: {n['pass']} pass, {bad} need checking, "
              f"{n['not started']} not started.")
        print(LIMIT)
    return 1 if any(r["status"] in ("fail", "damaged") for r in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
