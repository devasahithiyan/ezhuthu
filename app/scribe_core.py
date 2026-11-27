"""Core text logic for Ezhuthu: cleanup, the 'never add content' guard, sentence handling,
spoken-command parsing, and the audit-log replay used for the integrity check.

Pure Python, no network, no keys.
"""
import re
import unicodedata

# ---------------------------------------------------------------- normalisation
ZERO_WIDTH = dict.fromkeys(map(ord, "​‌‍⁠﻿"))


def norm(s: str) -> str:
    """NFC, drop zero-width chars, punctuation/symbols -> space, lowercase, collapse whitespace."""
    s = unicodedata.normalize("NFC", s or "").translate(ZERO_WIDTH)
    s = "".join(" " if unicodedata.category(c)[0] in "PS" else c for c in s)
    return " ".join(s.lower().split())


def words(s: str) -> list:
    return norm(s).split()


# ---------------------------------------------------------------- cleanup + trace guard
FILLER_TOKENS = {"ம்", "ம்ம்", "ம்ம்ம்", "உம்", "ஆ", "ஆஆ", "ஹ்ம்", "அம்", "um", "uh", "umm", "hmm"}
# Hesitation phrases are only dropped at the very start of an utterance: in the middle of a
# sentence "அது வந்து" can be real words ("it came").
LEADING_FILLER_PHRASES = [("அது", "வந்து"), ("என்னன்னா",), ("அதாவது",)]
# Word-final finite-verb endings, used only as a heuristic cue for a sentence break.
FINITE_ENDINGS = ("கிறது", "கிறார்", "கிறேன்", "கிறோம்", "கிறார்கள்", "கின்றன", "கின்றது", "ந்தது",
                  "ந்தன", "ந்தார்", "ந்தார்கள்", "வார்", "வார்கள்", "வோம்", "வேன்", "ஆகும்", "உள்ளது",
                  "உள்ளன", "உண்டு", "ளன", "ாது")
SENT_END = ".?!।"


def cleanup_rules(transcript: str) -> str:
    """Deterministic cleanup: drop fillers, keep every other word in order, add sentence marks.
    It never creates a word, so its output always passes trace_check."""
    toks = [t for t in (transcript or "").split() if norm(t)]
    out, i, leading = [], 0, True
    while i < len(toks):
        if leading:
            hit = next((p for p in LEADING_FILLER_PHRASES
                        if [norm(t) for t in toks[i:i + len(p)]] == list(p)), None)
            if hit:
                i += len(hit)
                continue
        if norm(toks[i]) in FILLER_TOKENS:
            i += 1
            continue
        leading = False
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
    """Split cleaned text into sentences on . ? ! । keeping the mark. A full stop between two
    digits (9.8, 3.14) is a decimal point, not a sentence end."""
    text = text or ""
    out, start = [], 0
    for i, c in enumerate(text):
        if c in SENT_END:
            if c == "." and 0 < i < len(text) - 1 and text[i - 1].isdigit() and text[i + 1].isdigit():
                continue
            out.append(text[start:i + 1])
            start = i + 1
    out.append(text[start:])
    return [p.strip() for p in out if norm(p)]


def clean_utterance(raw: str) -> dict:
    """Cleanup + guard. If the guard ever fails, fall back to the raw words (never add content)."""
    cleaned = cleanup_rules(raw)
    ok, untraced = trace_check(raw, cleaned)
    if not ok:
        cleaned = raw.strip()
    return {"raw": raw, "clean": cleaned, "sentences": split_sentences(cleaned),
            "guard_ok": ok, "untraced": untraced}


# ---------------------------------------------------------------- numbers
ORD = [("முதலாவது", 1), ("முதல்", 1), ("ஒண்ணாவது", 1), ("ஒன்றாவது", 1),
       ("இரண்டாவது", 2), ("இரண்டாம்", 2), ("ரெண்டாவது", 2), ("ரெண்டாம்", 2),
       ("மூன்றாவது", 3), ("மூன்றாம்", 3), ("மூணாவது", 3), ("மூணாம்", 3),
       ("நான்காவது", 4), ("நான்காம்", 4), ("நாலாவது", 4), ("நாலாம்", 4),
       ("ஐந்தாவது", 5), ("ஐந்தாம்", 5), ("அஞ்சாவது", 5), ("அஞ்சாம்", 5),
       ("ஆறாவது", 6), ("ஆறாம்", 6), ("ஏழாவது", 7), ("ஏழாம்", 7), ("எட்டாவது", 8), ("எட்டாம்", 8),
       ("ஒன்பதாவது", 9), ("ஒன்பதாம்", 9), ("பத்தாவது", 10), ("பத்தாம்", 10),
       ("பதினொன்றாவது", 11), ("பதினொண்ணாவது", 11), ("பன்னிரண்டாவது", 12), ("பன்னெண்டாவது", 12),
       ("பதிமூன்றாவது", 13), ("பதிமூணாவது", 13), ("பதினான்காவது", 14), ("பதினாலாவது", 14),
       ("பதினைந்தாவது", 15), ("பதினஞ்சாவது", 15),
       ("first", 1), ("second", 2), ("third", 3), ("fourth", 4), ("fifth", 5), ("sixth", 6),
       ("seventh", 7), ("eighth", 8), ("ninth", 9), ("tenth", 10), ("eleventh", 11), ("twelfth", 12)]
ORD.sort(key=lambda kv: -len(kv[0]))  # longest first, so பதினொன்றாவது is not read as ஒன்றாவது
CARD = {"ஒன்று": 1, "ஒண்ணு": 1, "ஒன்னு": 1, "இரண்டு": 2, "ரெண்டு": 2, "மூன்று": 3, "மூணு": 3,
        "நான்கு": 4, "நாலு": 4, "ஐந்து": 5, "அஞ்சு": 5, "ஆறு": 6, "ஏழு": 7, "எட்டு": 8, "ஒன்பது": 9,
        "பத்து": 10, "பதினொன்று": 11, "பதினொண்ணு": 11, "பன்னிரண்டு": 12, "பன்னெண்டு": 12,
        "பதிமூன்று": 13, "பதிமூணு": 13, "பதினான்கு": 14, "பதினாலு": 14, "பதினைந்து": 15,
        "பதினஞ்சு": 15, "இருபது": 20,
        "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
        "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
        "fifteen": 15, "twenty": 20}


def token_number(tok: str):
    """Number expressed by one token (ordinal with any case ending, cardinal, or digits)."""
    if tok.isdigit():
        return int(tok)
    if tok in CARD:
        return CARD[tok]
    return next((v for k, v in ORD if tok.startswith(k)), None)


def find_number(t: str):
    return next((n for n in (token_number(w) for w in t.split()) if n is not None), None)


# ---------------------------------------------------------------- spoken commands
# A short utterance is a command only if EVERY word in it is a command word, a number or one of
# the harmless filler words below. So "நிலைமம் என்பது" (an answer about inertia) or a one-word
# true/false answer "சரி" in answer mode is never mistaken for a command.
INTENT_WORDS = {
    "start": {"தொடங்கு", "தொடங்கலாம்", "தொடங்குங்கள்", "ஆரம்பி", "ஆரம்பிக்கலாம்", "start", "begin"},
    "finish": {"முடிஞ்சது", "முடிந்தது", "முடித்துவிட்டேன்", "முடிச்சுட்டேன்", "சமர்ப்பி", "finish", "submit", "done"},
    "edit": {"திருத்தம்", "திருத்து", "திருத்தணும்", "edit", "correct"},
    "undo": {"பழையபடி", "undo"},
    "spell": {"எழுத்துக்கூட்டு", "எழுத்துக்கூட்டி", "spell"},
    "status": {"நிலை", "எங்கே", "இருக்கேன்", "இருக்கிறேன்", "status", "where"},
    "time": {"நேரம்", "time"},
    "help": {"உதவி", "help"},
    "readback": {"படி", "படிங்க", "படிச்சு", "படித்துக்", "படித்துக்காட்டு", "read"},
    "repeat": {"மறுபடி", "மறுபடியும்", "மீண்டும்", "திரும்ப", "repeat", "again"},
    "slower": {"மெதுவா", "மெதுவாக", "slow", "slower"},
    "faster": {"வேகமா", "வேகமாக", "fast", "faster"},
    "prev": {"முந்தைய", "முந்தின", "previous", "back"},
    "next": {"அடுத்த", "அடுத்தது", "next"},
    "goto": {"கேள்வி", "கேள்விக்கு", "question"},
    "no": {"இல்லை", "இல்ல", "வேண்டாம்", "தப்பு", "ரத்து", "வெளியே", "போதும்", "no", "cancel", "exit", "wrong"},
    "yes": {"ஆமாம்", "ஆமா", "சரி", "சரியே", "yes", "ok", "okay"},
}
PRIORITY = ["start", "finish", "edit", "undo", "spell", "status", "time", "help", "readback",
            "repeat", "slower", "faster", "prev", "next", "goto", "no", "yes"]
FILLER_WORDS = {"கேள்வி", "கேள்விக்கு", "போ", "போகலாம்", "போங்க", "போய்", "please", "go", "to", "the",
                "my", "answer", "பதில்", "பதிலை", "நான்", "என்", "என்னுடைய", "என்னோட", "கொஞ்சம்",
                "sentence", "வாக்கியம்", "வாக்கியத்தை", "கடைசி", "last", "காட்டு", "now", "இப்போ",
                "தயவுசெய்து", "a", "is", "of", "it", "this", "இந்த"}
COMMAND_MAX_WORDS = 5
ANSWER_STATE_EXCLUDED = {"yes", "no"}  # in answer mode a bare "சரி"/"இல்லை" is answer text


def parse_intent(text: str, state: str = "answer"):
    """Classify a SHORT utterance as a control command, or None if it is answer text.
    Returns {'intent', 'n'}; n is a number (or -1 for 'last' when spelling)."""
    toks = words(text)
    if not toks or len(toks) > COMMAND_MAX_WORDS:
        return None
    found = set()
    for w in toks:
        hits = {name for name, ws in INTENT_WORDS.items() if w in ws}
        if hits:
            found |= hits
        elif w in FILLER_WORDS or token_number(w) is not None:
            continue
        else:
            return None  # a non-command word: this is answer text
    if state == "answer":
        found -= ANSWER_STATE_EXCLUDED
    n = find_number(" ".join(toks))
    if found - {"goto"}:
        found.discard("goto")
    elif "goto" in found and n is None:
        return None
    for name in PRIORITY:
        if name in found:
            if name == "spell" and n is None and ({"கடைசி", "last"} & set(toks)):
                n = -1
            return {"intent": name, "n": n}
    return None


DELETE = ("நீக்க", "நீக்கு", "அழி", "அழிக்க", "delete", "remove")
REPLACE = ("மாற்ற", "மாற்று", "மாத்து", "மாற்றி", "மாத்த", "replace", "change")
APPEND = ("சேர்", "சேர்க்க", "சேர்த்து", "add", "append", "insert")
UNDO = ("பழையபடி", "முன்பு போல", "undo")


def parse_command(text: str):
    """Edit commands spoken in edit mode. Returns {'op','target'} or None.
    op: delete | replace | append | undo.  target: int (1-based), 'last', 'current' or 'end'.
    'current' means the sentence the student last heard or changed.
    The new words for replace/append are collected in a SECOND spoken turn."""
    t = norm(text)
    if any(k in t for k in UNDO):
        return {"op": "undo", "target": None}
    op = ("delete" if any(k in t for k in DELETE) else "replace" if any(k in t for k in REPLACE)
          else "append" if any(k in t for k in APPEND) else None)
    if op is None:
        return None
    n = find_number(t)
    last = any(k in t.split() for k in ("கடைசி", "last"))
    cur = any(k in t.split() for k in ("அந்த", "இந்த", "அதை", "இதை", "இதற்குப்", "இதுக்கு", "that", "this"))
    if op == "append":
        if n:
            return {"op": op, "target": n}
        if cur:
            return {"op": op, "target": "current"}
        return {"op": op, "target": "end"}
    target = n if n else "last" if last else "current" if cur else None
    return {"op": op, "target": target} if target else None


# ---------------------------------------------------------------- audit log integrity
class ReplayError(ValueError):
    pass


def replay(events: list, n_questions: int, utterances: dict):
    """Rebuild every answer from the audit log, taking the words ONLY from the server's own
    utterance records (never from what the browser claims). Returns (answers, sources) where
    sources holds, for every sentence, the recording it came from.
    Raises ReplayError on any event that is invalid."""
    ans = {i: [] for i in range(n_questions)}
    src = {i: [] for i in range(n_questions)}
    hist = {i: [] for i in range(n_questions)}
    used = set()
    for k, e in enumerate(events):
        if not isinstance(e, dict):
            raise ReplayError(f"event {k} is not an object")
        q, kind = e.get("q"), e.get("type")
        if kind not in ("dictate", "replace", "delete", "insert", "undo"):
            continue
        if not isinstance(q, int) or q not in ans:
            raise ReplayError(f"event {k}: bad question index")
        s, so = ans[q], src[q]

        def utt():
            uid = e.get("u")
            if uid not in utterances:
                raise ReplayError(f"event {k}: words were not received by the server")
            if uid in used:
                raise ReplayError(f"event {k}: the same utterance was used twice")
            used.add(uid)
            return utterances[uid]

        def pos(key, lo, hi):
            v = e.get(key)
            if not isinstance(v, int) or not lo <= v <= hi:
                raise ReplayError(f"event {k}: '{key}' out of range")
            return v

        if kind != "undo":
            hist[q].append((list(s), list(so)))
        if kind == "dictate":
            u = utt()
            s.extend(u["sentences"])
            so.extend([u.get("audio")] * len(u["sentences"]))
        elif kind == "replace":
            u, n = utt(), pos("n", 1, len(s))
            s[n - 1], so[n - 1] = " ".join(u["sentences"]), u.get("audio")
        elif kind == "delete":
            n = pos("n", 1, len(s))
            del s[n - 1]
            del so[n - 1]
        elif kind == "insert":
            u, at = utt(), pos("after", 0, len(s))
            s[at:at] = u["sentences"]
            so[at:at] = [u.get("audio")] * len(u["sentences"])
        elif kind == "undo":
            if not hist[q]:
                raise ReplayError(f"event {k}: undo with nothing to undo")
            ans[q], src[q] = hist[q].pop()
    return ans, src


def verify_session(session: dict, utterances: dict) -> dict:
    """Integrity check run on every save: replaying the audit log with the server's own utterance
    records must reproduce the submitted answers exactly."""
    answers = session.get("answers", [])
    problems = []
    try:
        rebuilt, _ = replay(session.get("events", []), len(answers), utterances)
        for q, sents in enumerate(answers):
            if rebuilt.get(q) != sents:
                problems.append(f"question {q + 1}: the audit log does not reproduce this answer")
    except ReplayError as ex:
        problems.append(str(ex))
    return {"ok": not problems, "problems": problems, "events": len(session.get("events", []))}
