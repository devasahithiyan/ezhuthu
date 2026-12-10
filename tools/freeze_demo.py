#!/usr/bin/env python3
"""Round 53, K0: the demo-path freeze guard.

Every line the finale run sheet and the demo video script have the presenter say (plus every
string literal of the two run-sheet tests and the spellings Wispr Flow may type) is run through
the RULES path of the app, with every API key empty:

  /api/intent  (state answer x qtype x lang; state confirm x demo action x qtype x lang),
  clean_utterance, blank_answer, resolve_choice_any, confirm_reply, direct_edit.

The outputs are stored in tests/fixtures/demo_freeze.json. They were taken at commit d28b5be
(round 52). tests/test_demo_freeze.py fails when any output changes, and when any demo-path
static file changes (sha256).

SCOPE: this covers the rules path only. Groq, the browser's speech, Wispr Flow itself and the
timing of the real exam are not covered.

  python tools/freeze_demo.py --check   compare the code with the fixture (exit 1 on a change)
  python tools/freeze_demo.py --write   regenerate the fixture. ONLY with the lead's approval.

The run sheet and the video script live outside the repository, so their lines are copied below
with their source file and line number (verified when they were copied)."""
import argparse
import ast
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
FIXTURE = ROOT / "tests" / "fixtures" / "demo_freeze.json"
BASELINE = "d28b5be"

OPTS_TA = ["அமிலம்", "காரம்", "உப்பு", "நீர்"]
OPTS_EN = ["acid", "base", "salt", "water"]
QTYPES = ["blank", "choose", "short", "long"]
LANGS = ["ta", "en"]
CONFIRM_ACTIONS = ["delete", "finish"]  # the two yes/no questions the demo asks
DEMO_FILES = ["static/app.js", "static/prompts_ta.js", "static/voice.js", "static/recorder.js", "static/demo.js",
              "static/index.html", "static/demo.html", "static/style.css"]
TEST_SOURCES = ["tests/test_run_sheet_lines.py", "tests/e2e/test_run_sheet_tamil.py"]

# (source file, line number, text): copied by hand from the files outside the repository.
RUN_SHEET = "finale_run_sheet.md"
SCRIPT = "demo_video_script.md"
EXTERNAL_LINES = [
    (RUN_SHEET, 55, "கார்பன் டை ஆக்சைடு, இல்ல இல்ல, ஆக்சிஜன்"),
    (RUN_SHEET, 56, "அடுத்த கேள்வி"),
    (RUN_SHEET, 58, "அடுத்த கேள்வி"),
    (RUN_SHEET, 57, "Acid தான்"),
    (RUN_SHEET, 59, "Current voltage-க்கு நேர் விகிதத்தில் இருக்கும்."),
    (RUN_SHEET, 59, "Resistance மாறாது."),
    (RUN_SHEET, 60, "ரெண்டாவது sentence-ஐ delete பண்ணுங்க"),
    (RUN_SHEET, 60, "நீக்காதீங்க"),
    (RUN_SHEET, 61, "முடிஞ்சது"),
    (RUN_SHEET, 61, "ஆமாம்"),
    (RUN_SHEET, 73, "டெலீட்"),
    (RUN_SHEET, 73, "டிலீட்"),
    (RUN_SHEET, 73, "டெலிட்"),
    (RUN_SHEET, 73, "டிலிட்"),
    (RUN_SHEET, 73, "delete"),
    (RUN_SHEET, 67, "ஆசிட்"),
    (RUN_SHEET, 66, "acid"),
    (RUN_SHEET, 75, "2-வது"),
    (RUN_SHEET, 75, "கேள்வி 3-க்கு"),
    (RUN_SHEET, 75, "ரெண்டாவது"),
    (SCRIPT, 22, "Carbon dioxide, no wait, I mean oxygen."),
    (SCRIPT, 23, "Next question."),
    (SCRIPT, 24, "What was the question?"),
    (SCRIPT, 25, "Base, no, acid."),
    (SCRIPT, 26, "Next question."),
    (SCRIPT, 27, "Ohm's law states that current is directly proportional to voltage. The resistance stays the same."),
    (SCRIPT, 28, "Delete the last sentence."),
    (SCRIPT, 29, "No, don't delete it."),
    (SCRIPT, 30, "Read my answer."),
    (SCRIPT, 31, "I am done."),
    (SCRIPT, 32, "Yes."),
]
# Flow variants of the delete line (RUN_SHEET line 73) and of the two choice and ordinal lines
VARIANT_SOURCE = (RUN_SHEET, 73)
DELETE_SPELLINGS = ["delete", "டெலீட்", "டிலீட்", "டெலிட்", "டிலிட்"]
VARIANTS = (
    [f"ரெண்டாவது sentence-ஐ {d} பண்ணுங்க" for d in DELETE_SPELLINGS]
    + [f"2-வது sentence-ஐ {d} பண்ணுங்க" for d in DELETE_SPELLINGS]
    + [f"{d} பண்ணாதீங்க" for d in DELETE_SPELLINGS[1:]]
    + [f"{d} பண்ணுங்க" for d in DELETE_SPELLINGS[1:]]
    + ["ஆசிட் தான்", "ஆசிட்", "Acid", "acid", "Acid தான்.", "ஏசிட் தான்", "அசிட்", "2-வது கேள்வி", "கேள்வி 3-க்கு போங்க",
       "Question 3-க்கு போங்க", "ரெண்டாவது sentence-ஐ delete பண்ணுங்க.", "நீக்காதிங்க", "முடிஞ்சுது", "முடிந்தது"]
)


def _docstrings(tree) -> set:
    ids = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef)):
            body = getattr(node, "body", [])
            if body and isinstance(body[0], ast.Expr) and isinstance(getattr(body[0], "value", None), ast.Constant):
                ids.add(id(body[0].value))
    return ids


def test_literals(rel: str) -> list:
    """Every string literal of a test file that can be something said (not a selector, URL or script)."""
    tree = ast.parse((ROOT / rel).read_text(encoding="utf-8"))
    skip = _docstrings(tree)
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in skip:
            s = node.value
            if len(s) < 2 or len(s) > 300 or s.startswith(("#", "text=", "http", "/", "window.", "()", "(", "ezhuthu:")):
                continue
            if "=>" in s or "\n" in s:
                continue
            out.append((rel, node.lineno, s))
    return sorted(set(out), key=lambda t: (t[0], t[1], t[2]))


def collect_lines() -> list:
    """[{text, sources:[...]}] with the first occurrence order kept, one entry per distinct text."""
    seen: dict = {}
    for src, ln, text in EXTERNAL_LINES + [(VARIANT_SOURCE[0], VARIANT_SOURCE[1], v) for v in VARIANTS] \
            + [t for rel in TEST_SOURCES for t in test_literals(rel)]:
        seen.setdefault(text, []).append(f"{src}:{ln}")
    return [{"text": t, "sources": s} for t, s in seen.items()]


def sha256_of(rel: str) -> str:
    return hashlib.sha256((ROOT / rel).read_bytes()).hexdigest()


def file_hashes() -> dict:
    return {rel: sha256_of(rel) for rel in DEMO_FILES}


def _client():
    """The app and a TestClient, with every API key empty. Nothing is written to disk."""
    os.environ.setdefault("DATA_DIR", tempfile.mkdtemp(prefix="ezhuthu-freeze-"))
    sys.path.insert(0, str(ROOT))
    from fastapi.testclient import TestClient
    import app.main as m
    return TestClient(m.app), m


def _options(qtype: str, lang: str):
    if qtype != "choose":
        return [], []
    return (OPTS_TA, OPTS_EN) if lang == "ta" else (OPTS_EN, OPTS_TA)


def snapshot(texts: list) -> dict:
    """{key: json string} for every (line, check). Keys are 'i|<index>|<check>'. Needs every key empty."""
    from app import engines
    from app.scribe_core import (blank_answer, clean_utterance, confirm_reply, direct_edit, resolve_choice_any)
    saved = {k: os.environ.get(k) for k in ("GROQ_API_KEY", "WISPR_API_KEY", "ANTHROPIC_API_KEY")}
    for k in saved:
        os.environ[k] = ""
    try:
        assert not engines.groq_enabled(), "the freeze check must run with the Groq key empty"
        client, _m = _client()
        out = {}
        for i, text in enumerate(texts):
            def put(check, value):
                out[f"{i}|{check}"] = json.dumps(value, ensure_ascii=False, sort_keys=True)
            put("clean", clean_utterance(text))
            put("blank", blank_answer(text))
            put("direct_edit", direct_edit(text))
            put("choice|ta", resolve_choice_any(text, OPTS_TA, OPTS_EN))
            put("choice|en", resolve_choice_any(text, OPTS_EN, OPTS_TA))
            for action in CONFIRM_ACTIONS:
                put(f"confirm_reply|{action}", confirm_reply(text, action))
            for lang in LANGS:
                for qtype in QTYPES:
                    opts, alt = _options(qtype, lang)
                    body = {"text": text, "state": "answer", "lang": lang, "qtype": qtype, "options": opts, "alt_options": alt}
                    r = client.post("/api/intent", json=body)
                    put(f"intent|answer||{qtype}|{lang}", [r.status_code, r.json()])
                    for action in CONFIRM_ACTIONS:
                        r = client.post("/api/intent", json={**body, "state": "confirm", "action": action})
                        put(f"intent|confirm|{action}|{qtype}|{lang}", [r.status_code, r.json()])
        return out
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def build() -> dict:
    lines = collect_lines()
    snap = snapshot([ln["text"] for ln in lines])
    pool: list = []
    index: dict = {}
    outputs = {}
    for key, val in snap.items():
        if val not in index:
            index[val] = len(pool)
            pool.append(val)
        outputs[key] = index[val]
    return {"baseline": BASELINE, "scope": "rules path only: Groq, browser speech and Wispr Flow are not covered",
            "lines": lines, "pool": pool, "outputs": outputs, "files": file_hashes()}


def compare(fixture: dict) -> list:
    """Human-readable differences between the code now and the fixture (empty list: identical)."""
    texts = [ln["text"] for ln in fixture["lines"]]
    now = snapshot(texts)
    diffs = []
    for key, idx in fixture["outputs"].items():
        want = fixture["pool"][idx]
        if key not in now:
            diffs.append(f"{key}: no longer produced")
        elif now[key] != want:
            i = int(key.split("|", 1)[0])
            diffs.append(f"line {i} {texts[i]!r} [{key.split('|', 1)[1]}] ({'; '.join(fixture['lines'][i]['sources'][:2])})\n"
                         f"    was: {want[:400]}\n    now: {now[key][:400]}")
    for key in now:
        if key not in fixture["outputs"]:
            diffs.append(f"{key}: new output not in the fixture")
    for rel, digest in fixture["files"].items():
        if sha256_of(rel) != digest:
            diffs.append(f"FILE {rel} changed")
    return diffs


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--write", action="store_true", help="regenerate the fixture (lead approval only)")
    a = ap.parse_args()
    if a.write:
        data = build()
        FIXTURE.parent.mkdir(parents=True, exist_ok=True)
        FIXTURE.write_text(json.dumps(data, ensure_ascii=False, indent=0, sort_keys=True) + "\n", encoding="utf-8")
        print(f"wrote {FIXTURE} ({FIXTURE.stat().st_size} bytes, {len(data['lines'])} lines, "
              f"{len(data['outputs'])} outputs, {len(data['pool'])} distinct)")
        return 0
    diffs = compare(json.loads(FIXTURE.read_text(encoding="utf-8")))
    for d in diffs[:30]:
        print(d)
    print(f"{len(diffs)} difference(s) from the snapshot at {BASELINE}")
    return 1 if diffs else 0


if __name__ == "__main__":
    sys.exit(main())
