"""Core text logic for Ezhuthu: cleanup, the 'never add content' guard, sentence handling,
spoken-command parsing, and the audit-log integrity check.

Pure Python, no network, no keys. Adapted from accuracy_test/scribe_eval.py.
"""
import re
import unicodedata

# ---------------------------------------------------------------- normalisation
def norm(s: str) -> str:
    """NFC, drop zero-width chars, punctuation/symbols -> space, lowercase, collapse whitespace."""
    s = unicodedata.normalize("NFC", s or "").replace("​", "").replace("﻿", "")
    s = "".join(" " if unicodedata.category(c)[0] in "PS" else c for c in s)
    return " ".join(s.lower().split())


def words(s: str) -> list:
    return norm(s).split()


# ---------------------------------------------------------------- cleanup + trace guard
FILLER_TOKENS = {"ம்", "ம்ம்", "ம்ம்ம்", "உம்", "ஆ", "ஆஆ", "ஹ்ம்", "அ", "அம்", "ஏ", "um", "uh", "hmm"}
FILLER_PHRASES = [("அது", "வந்து"), ("என்னன்னா",)]
# Word-final finite-verb endings, used only as a heuristic cue for a sentence break.
FINITE_ENDINGS = ("கிறது", "கிறார்", "கிறேன்", "கிறோம்", "கிறார்கள்", "கின்றன", "கின்றது", "ந்தது",
                  "ந்தன", "ந்தார்", "ந்தார்கள்", "வார்", "வார்கள்", "வோம்", "வேன்", "ஆகும்", "உள்ளது",
                  "உள்ளன", "உண்டு", "ளன", "ாது")
SENT_END = ".?!।"


def cleanup_rules(transcript: str) -> str:
    """Deterministic cleanup: drop fillers, keep every other word in order, add sentence marks.
    It never creates a word, so its output always passes trace_check."""
    toks = (transcript or "").split()
    out, i = [], 0
    while i < len(toks):
        hit = next((p for p in FILLER_PHRASES if [norm(t) for t in toks[i:i + len(p)]] == list(p)), None)
        if hit:
            i += len(hit)
            continue
        if norm(toks[i]) in FILLER_TOKENS or norm(toks[i]) == "":
            i += 1
            continue
        out.append(toks[i])
        i += 1
    sents, cur = [], []
    for k, t in enumerate(out):
        cur.append(t)
        has_mark = t[-1] in SENT_END
        cue = len(cur) >= 4 and norm(t).endswith(FINITE_ENDINGS) and k < len(out) - 1
        if has_mark or cue:
            sents.append(" ".join(cur))
            cur = []
    if cur:
        sents.append(" ".join(cur))
    return " ".join(s if s[-1] in SENT_END else s.rstrip(",;:") + "." for s in sents)


def trace_check(transcript: str, output: str):
    """Mechanical 'never add content' guard. Output words must be an in-order subsequence of the
    transcript words (after punctuation/case normalisation). Returns (ok, untraced_words)."""
    src, out = words(transcript), words(output)
    untraced, j = [], 0
    for w in out:
        k = j
        while k < len(src) and src[k] != w:
            k += 1
        if k < len(src):
            j = k + 1
        else:
            untraced.append(w)
    return (not untraced), untraced


def split_sentences(text: str) -> list:
    """Split cleaned text into sentences on . ? ! । keeping the mark."""
    parts = re.findall(r"[^.?!।]+[.?!।]?", text or "")
    return [p.strip() for p in parts if p.strip(" .?!।")]


def clean_utterance(raw: str) -> dict:
    """Cleanup + guard. If the guard ever fails, fall back to the raw words (never add content)."""
    cleaned = cleanup_rules(raw)
    ok, untraced = trace_check(raw, cleaned)
    if not ok:
        cleaned = raw.strip()
    return {"raw": raw, "clean": cleaned, "sentences": split_sentences(cleaned),
            "guard_ok": ok, "untraced": untraced}


# ---------------------------------------------------------------- numbers + intents
ORD = [("முதலாவது", 1), ("முதல்", 1), ("இரண்டாவது", 2), ("இரண்டாம்", 2), ("மூன்றாவது", 3), ("மூன்றாம்", 3),
       ("நான்காவது", 4), ("நான்காம்", 4), ("ஐந்தாவது", 5), ("ஐந்தாம்", 5), ("ஆறாவது", 6), ("ஏழாவது", 7),
       ("எட்டாவது", 8), ("ஒன்பதாவது", 9), ("பத்தாவது", 10),
       ("first", 1), ("second", 2), ("third", 3), ("fourth", 4), ("fifth", 5), ("sixth", 6),
       ("seventh", 7), ("eighth", 8), ("ninth", 9), ("tenth", 10)]
CARD = {"ஒன்று": 1, "ஒண்ணு": 1, "ஒன்னு": 1, "இரண்டு": 2, "ரெண்டு": 2, "மூன்று": 3, "மூணு": 3,
        "நான்கு": 4, "நாலு": 4, "ஐந்து": 5, "அஞ்சு": 5, "ஆறு": 6, "ஏழு": 7, "எட்டு": 8, "ஒன்பது": 9,
        "பத்து": 10, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
        "eight": 8, "nine": 9, "ten": 10}


def find_number(t: str):
    """First ordinal, digit or cardinal number word in normalised text, else None."""
    n = next((v for k, v in ORD if k in t), None)
    if n:
        return n
    m = re.search(r"\d+", t)
    if m:
        return int(m.group())
    return next((CARD[w] for w in t.split() if w in CARD), None)


# Order matters: earlier entries win when several keywords appear.
INTENTS = [
    ("undo", ("ரத்து", "undo")),
    ("no", ("இல்லை", "வேண்டாம்", "இல்ல", "no", "cancel")),
    ("yes", ("ஆமாம்", "ஆமா", "சரி", "yes", "ok", "okay")),
    ("edit", ("திருத்தம்", "திருத்து", "திருத்த", "edit", "correct")),
    ("spell", ("எழுத்துக்கூட்டு", "எழுத்துக்கூட்டி", "எழுத்துகள்", "spell")),
    ("help", ("உதவி", "help")),
    ("time", ("நேரம்", "time")),
    ("status", ("நிலை", "எங்கே", "இருக்கேன்", "status", "where")),
    ("finish", ("முடிஞ்சது", "முடிந்தது", "முடித்துவிட்டேன்", "சமர்ப்பி", "finish", "submit", "done")),
    ("start", ("தொடங்கு", "தொடங்கலாம்", "ஆரம்பி", "start", "begin")),
    ("readback", ("படித்துக்", "படிச்சு", "படி", "read")),
    ("slower", ("மெதுவா", "மெதுவாக", "slow", "slower")),
    ("faster", ("வேகமா", "வேகமாக", "fast", "faster")),
    ("prev", ("முந்தைய", "previous", "back")),
    ("next", ("அடுத்த", "next")),
    ("repeat", ("மறுபடி", "மீண்டும்", "திரும்ப", "repeat", "again")),
    ("goto", ("கேள்வி", "question")),
]
COMMAND_MAX_WORDS = 4


def parse_intent(text: str):
    """Classify a SHORT utterance as a control command. Long utterances are always answer text,
    so a student can say 'delete' or 'next' inside an answer without triggering anything.
    Returns {'intent', 'n'} or None."""
    t = norm(text)
    if not t or len(t.split()) > COMMAND_MAX_WORDS:
        return None
    for name, keys in INTENTS:
        if any(k in t.split() or (len(k) > 3 and k in t) for k in keys):
            n = find_number(t)
            if name == "spell" and n is None and any(k in t for k in ("கடைசி", "last")):
                n = -1  # -1 = last sentence
            if name == "goto" and n is None:
                continue
            return {"intent": name, "n": n}
    return None


DELETE = ("நீக்க", "நீக்கு", "அழி", "அழிக்க", "delete", "remove")
REPLACE = ("மாற்ற", "மாற்று", "மாத்து", "மாற்றி", "replace", "change")
APPEND = ("சேர்", "சேர்க்க", "சேர்த்து", "add", "append", "insert")


def parse_command(text: str):
    """Edit commands spoken in edit mode. Returns {'op','target'} or None.
    op: delete | replace | append | undo.  target: int (1-based), 'last', 'current' or 'end'.
    The new words for replace/append are collected in a SECOND spoken turn."""
    t = norm(text)
    if any(k in t for k in ("ரத்து", "undo")):
        return {"op": "undo", "target": None}
    op = ("delete" if any(k in t for k in DELETE) else "replace" if any(k in t for k in REPLACE)
          else "append" if any(k in t for k in APPEND) else None)
    if op is None:
        return None
    n = find_number(t)
    last = any(k in t for k in ("கடைசி", "last"))
    cur = any(k in t for k in ("அந்த", "இந்த", "that", "this"))
    if op == "append":
        if n and any(k in t for k in ("பிறகு", "அப்புறம்", "after")):
            return {"op": op, "target": n}
        return {"op": op, "target": "end"}
    target = n if n else "last" if last else "current" if cur else None
    return {"op": op, "target": target} if target else None


# ---------------------------------------------------------------- audit log integrity
def replay(events: list, n_questions: int) -> dict:
    """Rebuild every answer from the audit log alone. Returns {q_index: [sentences]}."""
    ans = {i: [] for i in range(n_questions)}
    for e in events:
        q, kind = e.get("q"), e.get("type")
        if q not in ans:
            continue
        s = ans[q]
        if kind == "dictate":
            s.extend(e.get("sentences", []))
        elif kind == "replace":
            s[e["n"] - 1] = " ".join(e.get("sentences", []))
        elif kind == "delete":
            del s[e["n"] - 1]
        elif kind == "insert":
            pos = e.get("after", len(s))
            s[pos:pos] = e.get("sentences", [])
        elif kind == "undo":
            ans[q] = list(e.get("restore", []))
    return ans


def replay_sources(events: list, n_questions: int) -> dict:
    """Same replay as above, but tracks which recording each sentence came from, so the answer
    sheet can offer 'play the student's own voice' next to every sentence.
    Mirrors the client: a snapshot is pushed before every change, and undo pops it."""
    src = {i: [] for i in range(n_questions)}
    stack = {i: [] for i in range(n_questions)}
    for e in events:
        q, kind = e.get("q"), e.get("type")
        if q not in src:
            continue
        s, audio = src[q], e.get("audio")
        if kind in ("dictate", "replace", "delete", "insert"):
            stack[q].append(list(s))
        if kind == "dictate":
            s.extend([audio] * len(e.get("sentences", [])))
        elif kind == "replace":
            s[e["n"] - 1] = audio
        elif kind == "delete":
            del s[e["n"] - 1]
        elif kind == "insert":
            pos = e.get("after", len(s))
            s[pos:pos] = [audio] * len(e.get("sentences", []))
        elif kind == "undo":
            src[q] = stack[q].pop() if stack[q] else []
    return src


def verify_session(session: dict) -> dict:
    """Integrity check run when a session is saved:
    1. every event that brings in words passes trace_check against its own raw transcript, and
    2. replaying the audit log reproduces the submitted answers exactly."""
    events = session.get("events", [])
    answers = session.get("answers", [])
    problems = []
    for i, e in enumerate(events):
        if e.get("type") in ("dictate", "replace", "insert"):
            ok, un = trace_check(e.get("raw", ""), " ".join(e.get("sentences", [])))
            if not ok:
                problems.append(f"event {i}: words not in raw transcript: {un}")
    try:
        rebuilt = replay(events, len(answers))
        for q, sents in enumerate(answers):
            if rebuilt.get(q) != sents:
                problems.append(f"question {q + 1}: audit log does not reproduce the answer")
    except (IndexError, KeyError, TypeError) as ex:
        problems.append(f"audit log could not be replayed: {ex!r}")
    return {"ok": not problems, "problems": problems, "events": len(events)}
