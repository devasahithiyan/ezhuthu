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
FILLER_TOKENS = {"ம்", "ம்ம்", "ம்ம்ம்", "உம்", "ஆஆ", "ஹ்ம்", "அம்", "ச்", "ப்", "த்", "க்", "ஸ்", "லொக்", "கொக்", "ஹச்", "um", "uh", "umm", "hmm"}
# Hesitation phrases are only dropped at the very start of an utterance: in the middle of a
# sentence "அது வந்து" can be real words ("it came").
LEADING_FILLER_PHRASES = [("அது", "வந்து"), ("என்னன்னா",), ("அதாவது",)]
# Word-final finite-verb endings, used only as a heuristic cue for a sentence break.
FINITE_ENDINGS = ("கிறது", "கிறார்", "கிறேன்", "கிறோம்", "கிறார்கள்", "கின்றன", "கின்றது", "ந்தது",
                  "ந்தன", "ந்தார்", "ந்தார்கள்", "வார்", "வார்கள்", "வோம்", "வேன்", "ஆகும்", "உள்ளது",
                  "உள்ளன", "உண்டு", "ளன", "ாது")
SENT_END = ".?!।"
ABBREV = re.compile(r"(?:[^\s.]{1,2}\.){1,3}")  # எ.கா. / கி.மீ. / Dr. are not sentence ends


def cleanup_rules(transcript: str) -> str:
    """Deterministic cleanup: drop fillers, keep every other word in order, add sentence marks.
    It never creates a word, so its output always passes trace_check."""
    # keep symbol-only tokens such as "=", "+", "→": "V = IR" must stay "V = IR"
    toks = [t for t in (transcript or "").translate(ZERO_WIDTH).split() if t.strip()]
    out, i, leading = [], 0, True
    while i < len(toks):
        if leading:
            hit = next((p for p in LEADING_FILLER_PHRASES
                        if [norm(t) for t in toks[i:i + len(p)]] == list(p)), None)
            if hit:
                i += len(hit)
                continue
        if norm(toks[i]) in FILLER_TOKENS and norm(toks[i]):
            i += 1
            continue
        leading = False
        out.append(toks[i])
        i += 1
    sents, cur = [], []
    for k, t in enumerate(out):
        cur.append(t)
        has_mark = t[-1] in SENT_END and not ABBREV.fullmatch(t)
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
            # a mark ends a sentence only when followed by a space or the end of the text,
            # so decimals (9.8) and abbreviations (எ.கா.) stay inside the sentence
            if i < len(text) - 1 and not text[i + 1].isspace():
                continue
            word = text[start:i + 1].split()[-1] if text[start:i + 1].split() else ""
            if c == "." and ABBREV.fullmatch(word) and len(word) <= 6 and i < len(text) - 1:
                continue
            out.append(text[start:i + 1])
            start = i + 1
    out.append(text[start:])
    return [p.strip() for p in out if norm(p)]


RESTART_CUES = [("no", "wait", "i", "mean"), ("no", "no", "i", "mean"), ("sorry", "i", "mean"), ("no", "i", "mean"),
                ("wait", "i", "mean"), ("no", "wait"), ("இல்ல", "இல்ல"), ("இல்லை", "இல்லை"), ("இல்ல", "இல்லை"),
                ("ஐயோ", "இல்ல"), ("சாரி", "இல்ல")]


def drop_restart(raw: str) -> str:
    """A student who restarts a phrase mid-sentence: "Provided the temperature stays the same, no
    wait, I mean provided the temperature is constant." The words from where the correction picks
    up again ("provided …") to the cue are dropped, so only the corrected phrase stays. Only when
    the first word after the cue was said before it; otherwise nothing changes. Words are only
    removed, never changed or added (the server keeps the whole utterance and its recording)."""
    toks = (raw or "").split()
    key = [re.sub(r"[^\w\u0B80-\u0BFF]", "", t).lower() for t in toks]
    for _ in range(3):  # at most a few corrections in one breath
        hit = None
        for i in range(len(key)):
            for cue in RESTART_CUES:
                if tuple(key[i:i + len(cue)]) == cue:
                    hit = (i, i + len(cue))
                    break
            if hit:
                break
        if not hit:
            break
        start, end = hit
        after = [k for k in range(end, len(key)) if key[k] and key[k] not in FILLER_TOKENS]  # "no wait, I mean um provided": skip the filler
        if not after or start == 0:
            break
        first = key[after[0]]
        # the same sentence only: never reach back past a full stop
        lo = max((k + 1 for k in range(start) if toks[k][-1:] in ".?!।"), default=0)
        back = [k for k in range(lo, start) if key[k] == first]
        if not back:
            break
        cut = back[-1]
        nxt = toks[after[0]]
        if toks[cut][:1].isupper() and nxt[:1].islower():  # the restart begins the sentence: keep its capital
            nxt = nxt[:1].upper() + nxt[1:]
        toks = toks[:cut] + [nxt] + toks[after[0] + 1:]
        key = key[:cut] + key[after[0]:]
    return " ".join(toks)


def clean_utterance(raw: str) -> dict:
    """Cleanup + guard. If the guard ever fails, fall back to the raw words (never add content)."""
    cleaned = cleanup_rules(drop_restart(raw))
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
       ("seventh", 7), ("eighth", 8), ("ninth", 9), ("tenth", 10), ("eleventh", 11), ("twelfth", 12),
       ("ஃபர்ஸ்ட்", 1), ("பர்ஸ்ட்", 1), ("செகண்ட்", 2), ("செகன்ட்", 2), ("தேர்ட்", 3), ("தேர்டு", 3), ("ஃபோர்த்", 4),
       ("ஃபிஃப்த்", 5)]
ORD.sort(key=lambda kv: -len(kv[0]))  # longest first, so பதினொன்றாவது is not read as ஒன்றாவது
ORD += [("ரெண்டை", 2), ("மூணை", 3)]
CARD = {"ஒன்று": 1, "ஒண்ணு": 1, "ஒன்னு": 1, "இரண்டு": 2, "ரெண்டு": 2, "மூன்று": 3, "மூணு": 3,
        "நான்கு": 4, "நாலு": 4, "ஐந்து": 5, "அஞ்சு": 5, "ஆறு": 6, "ஏழு": 7, "எட்டு": 8, "ஒன்பது": 9,
        "பத்து": 10, "பதினொன்று": 11, "பதினொண்ணு": 11, "பன்னிரண்டு": 12, "பன்னெண்டு": 12,
        "பதிமூன்று": 13, "பதிமூணு": 13, "பதினான்கு": 14, "பதினாலு": 14, "பதினைந்து": 15,
        "பதினஞ்சு": 15, "பதினாறு": 16, "பதினேழு": 17, "பதினெட்டு": 18, "பத்தொன்பது": 19,
        "பத்தொம்பது": 19, "இருபது": 20,
        "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
        "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
        "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20,
        # tens (round 37: "தொண்ணூறு டிகிரி" for an option "90 டிகிரி")
        "முப்பது": 30, "நாற்பது": 40, "நாப்பது": 40, "ஐம்பது": 50, "அம்பது": 50, "அறுபது": 60, "எழுபது": 70,
        "எண்பது": 80, "தொண்ணூறு": 90, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70,
        "eighty": 80, "ninety": 90}


def nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s)


# Tamil numbers 21 to 99 are one joined word (இருபத்தொன்று = 21, நாற்பத்தைந்து = 45). They are
# generated here from the tens stem and the unit word, so every spelling a speech engine gives is read.
_TA_TENS = {"இருபத்": 20, "முப்பத்": 30, "நாற்பத்": 40, "நாப்பத்": 40, "ஐம்பத்": 50, "அம்பத்": 50,
            "அறுபத்": 60, "எழுபத்": 70, "எண்பத்": 80, "தொண்ணூற்": 90}
_TA_UNITS = {"ஒன்று": 1, "ஒண்ணு": 1, "ஒன்னு": 1, "இரண்டு": 2, "ரெண்டு": 2, "மூன்று": 3, "மூணு": 3, "நான்கு": 4,
             "நாலு": 4, "ஐந்து": 5, "அஞ்சு": 5, "ஆறு": 6, "ஏழு": 7, "எட்டு": 8, "ஒன்பது": 9, "ஒம்பது": 9}
_SIGN = {"அ": "", "ஆ": "ா", "இ": "ி", "ஈ": "ீ", "உ": "ு", "ஊ": "ூ", "எ": "ெ", "ஏ": "ே", "ஐ": "ை", "ஒ": "ொ", "ஓ": "ோ"}
TENS_LINK = {}  # "இருபத்து" / "இருபத்தி" -> 20, said before a separate unit word
for _stem, _tens in _TA_TENS.items():
    _c = _stem[-2]
    for _v in ("ு", "ி"):
        TENS_LINK[nfc(_stem + _c + _v)] = _tens
    for _unit, _u in _TA_UNITS.items():
        if _unit[0] in _SIGN:  # a vowel-first unit joins the tens: இருபத்து + ஒன்று = இருபத்தொன்று
            CARD[nfc(_stem + _c + _SIGN[_unit[0]] + _unit[1:])] = _tens + _u
        else:  # a consonant-first unit keeps the linking vowel: இருபத்து + மூணு = இருபத்துமூணு
            for _v in ("ு", "ி"):
                CARD[nfc(_stem + _c + _v + _unit)] = _tens + _u
CARD = {nfc(k): v for k, v in CARD.items()}


CASE_ENDINGS = ("க்கு", "க்குப்", "க்குச்", "ஐ", "ல", "ல்")


def token_number(tok: str):
    """Number expressed by one token (ordinal with any case ending, cardinal, or digits)."""
    for end in CASE_ENDINGS:  # கேள்வி மூணுக்கு போ, ஒன்னுக்கு
        if tok.endswith(end) and tok[: -len(end)] in CARD:
            return CARD[tok[: -len(end)]]
    if tok.endswith("ை") and tok[:-1] + "ு" in CARD:  # "வாக்கியம் இரண்டை நீக்கு": இரண்டு with the object ending
        return CARD[tok[:-1] + "ு"]
    m = re.match(r"^(\d{1,3})(?:வது|ஆவது|ம்|st|nd|rd|th)?\D*$", tok)
    if m:
        return int(m.group(1))
    if tok in CARD:
        return CARD[tok]
    if tok in TENS_LINK:
        return TENS_LINK[tok]
    return ordinal(tok)


def merge_numbers(toks):
    """["twenty", "one"] -> ["21"], ["இருபத்தி", "ஒன்னு"] -> ["21"]. For CLASSIFYING a spoken line
    only: the answer text that is stored is never rewritten."""
    out, i = [], 0
    while i < len(toks):
        a = toks[i]
        if i + 1 < len(toks) and not re.match(r"\d", a) and not re.match(r"\d", toks[i + 1]):
            t, u = token_number(a), token_number(toks[i + 1])
            if t in (20, 30, 40, 50, 60, 70, 80, 90) and u is not None and 1 <= u <= 9:
                out.append(str(t + u))
                i += 2
                continue
        out.append(a)
        i += 1
    return out


def ordinal(tok: str):
    """Ordinal with any case ending: மூன்றாவது, மூன்றாவதை, மூன்றாவதுக்கு -> 3."""
    for k, v in ORD:
        if tok.startswith(k) or (k.endswith("து") and len(k) > 4 and tok.startswith(k[:-1])):
            return v
    return None


def find_number(t: str):
    return next((n for n in (token_number(w) for w in merge_numbers(t.split())) if n is not None), None)


# ---------------------------------------------------------------- spoken commands
# A short utterance is a command only if EVERY word in it is a command word, a number or one of
# the harmless filler words below. So "நிலைமம் என்பது" (an answer about inertia) or a one-word
# true/false answer "சரி" in answer mode is never mistaken for a command.
INTENT_WORDS = {
    "start": {"தொடங்கு", "தொடங்கலாம்", "தொடங்குங்கள்", "ஆரம்பி", "ஆரம்பிக்கலாம்", "ஸ்டார்ட்", "start", "begin"},
    "brief": {"சுருக்கமா", "சுருக்கமாக", "சுருக்கம்", "brief", "short"},
    "full": {"முழுசா", "முழுமையாக", "முழுசும்", "முழுதாக", "full"},
    "wait": {"நிமிஷம்", "நிமிடம்", "நிமிடங்கள்", "இருங்க", "பொறுங்க", "பொறு", "wait", "minute", "moment", "hold"},
    "finish": {"முடிஞ்சது", "முடிந்தது", "முடித்துவிட்டேன்", "முடிச்சுட்டேன்", "முடிச்சிட்டேன்", "சமர்ப்பி",
               "முடிஞ்சுது", "முடிஞ்சிடுச்சு", "முடிஞ்சுடுச்சு",
               "முடிக்கணும்", "முடிக்கலாம்", "முடிக்க", "முடிக்கவும்", "சமர்ப்பிக்கவும்", "சமர்ப்பிக்க",
               "சமர்ப்பிக்கணும்", "சமர்ப்பிக்கிறேன்",
               "சப்மிட்", "finish", "submit", "done"},
    "stop": {"stop", "ஸ்டாப்", "நிறுத்து", "நிறுத்துங்க", "நிறுத்துங்கள்", "நிறுத்தவும்"},
    "unflag": {"unflag", "அன்ஃபிளாக்", "அன்ப்ளாக்"},
    "flag": {"flag", "ஃபிளாக்", "ஃப்ளாக்", "குறியிடு", "குறியிடுங்க", "குறியிடவும்"},
    "review": {"review", "ரிவியூ", "ரிவ்யூ", "சரிபார்", "சரிபார்க்க", "சரிபார்க்கணும்"},
    "edit": {"திருத்தம்", "திருத்து", "திருத்தணும்", "திருத்த", "எடிட்", "edit"},
    "undo": {"பழையபடி", "அன்டூ", "தவறு", "தவறா", "ஸ்கிராட்ச்", "undo", "scratch"},
    "spell": {"எழுத்துக்கூட்டு", "எழுத்துக்கூட்டி", "ஸ்பெல்", "spell"},
    "status": {"நிலை", "எங்கே", "எங்க", "இருக்கேன்", "இருக்கிறேன்", "ஸ்டேட்டஸ்", "status", "where"},
    "time": {"நேரம்", "டைம்", "time"},
    "help": {"உதவி", "ஹெல்ப்", "help"},
    "readback": {"படி", "படிக்கவும்", "படிச்சு", "படிச்சுக்", "படித்துக்", "படித்துக்காட்டு", "படிச்சுக்காட்டு", "ரீட்", "read"},
    "repeat": {"மறுபடி", "மறுபடியும்", "மீண்டும்", "திரும்ப", "சொல்லவும்", "ரிப்பீட்", "repeat", "again"},
    "slower": {"மெதுவா", "மெதுவாக", "ஸ்லோ", "slow", "slower"},
    "faster": {"வேகமா", "வேகமாக", "ஃபாஸ்ட்", "fast", "faster"},
    "prev": {"முந்தைய", "முந்தின", "பிரீவியஸ்", "previous"},
    "next": {"அடுத்த", "அடுத்தது", "நெக்ஸ்ட்", "next"},
    "goto": {"கேள்வி", "கேள்விக்கு", "கேள்விக்குப்", "கேள்விக்குச்", "கேள்வியை", "கேள்விக்", "கொஸ்டின்", "குவெஸ்டின்", "question"},
    "no": {"இல்லை", "இல்ல", "வேண்டாம்", "வேணாம்", "தப்பு", "ரத்து", "வெளியே", "போதும்", "நோ",
           "no", "cancel", "exit", "wrong"},
    "yes": {"ஆமாம்", "ஆமா", "ஆம்", "சரி", "சரியே", "ஓகே", "ஓக்கே", "எஸ்", "yes", "ok", "okay"},
}
PRIORITY = ["start", "stop", "brief", "full", "wait", "finish", "unflag", "flag", "review", "edit", "undo", "spell", "status", "time", "help", "readback",
            "repeat", "slower", "faster", "prev", "next", "goto", "no", "yes"]
FILLER_WORDS = {"கேள்வி", "கேள்விக்கு", "கேள்விக்குச்", "போ", "போங்கள்", "செல்", "செல்லுங்கள்", "செல்லவும்", "போகலாம்", "போய்", "please", "go", "to", "the",
                "my", "answer", "answers", "பதில்", "பதிலை", "நான்", "என்", "என்னுடைய", "என்னோட", "கொஞ்சம்",
                "sentence", "வாக்கியம்", "வாக்கியத்தை", "கடைசி", "last", "காட்டு", "now", "இப்போ",
                "இப்ப", "தயவுசெய்து", "a", "is", "of", "it", "this", "இந்த", "எவ்வளவு", "எத்தனை",
                "இல்லை", "இல்ல",
                "சொல்லு", "சொல்லுங்கள்", "சொல்", "செய்", "செய்யுங்கள்", "பண்ணு", "வேண்டும்", "வேணும்",
                "இருக்கு", "உள்ளது", "how", "much", "what", "is", "left", "me", "help", "ஐ",
                "எண்", "number", "no", "பேசு", "பேசுங்க", "பேசுங்கள்", "ஒரு", "தேர்வை", "தேர்வு", "exam",
                "the", "again", "once", "more", "திரும்பவும்", "நம்பர்", "போகணும்", "போலாம்", "போங்க", "இன்னும்", "நான்", "சொன்னது", "சொன்னேன்",
                "that", "minutes", "பதிலைப்", "அதை", "விடு", "விட்டுடு", "மீதி", "என்ன", "அது",
                # English exams
                "i", "i'm", "im", "am", "need", "give", "say", "tell", "speak", "can", "you", "could",
                "want", "let's", "lets", "move", "on", "out", "aloud", "loud", "up", "do", "we", "are",
                "remaining", "there", "still", "some", "for", "back",
                # Indian English: "Kindly read my answer", "Question 3, ma'am" (ma'am arrives as ma + am)
                "kindly", "just", "ma", "maam", "madam", "sir",
                # contractions arrive split ("let's" -> let s, "what's" -> what s)
                "let", "s", "lets", "have", "with", "take", "bring", "so", "far", "m", "re", "ll", "t",
                "shall", "us", "should", "might", "நாம", "நாமும்", "நாங்க", "நான்", "talking", "speaking", "reading",
                # "question-க்கு": a case ending after an English word arrives as its own word
                "க்கு", "க்குப்", "தேர்வைத்", "ஆன்சர்", "ஆன்சரை"}
NUM_SUFFIX = re.compile(r"(?<=\d)-(?=[\u0b80-\u0bff])")  # "3-க்கு", "2-வது": Flow joins a Tamil case ending to a digit with "-"


Q_NUMBER = re.compile(r"(?<![\w])[Qq]\.?\s?(\d{1,3})(?![\w])")  # "Go to Q3", "Q.3": Flow's short form of "question 3"


def join_number_suffix(text: str) -> str:
    """For CLASSIFYING a spoken line only (the stored words are never changed): "கேள்வி 3-க்கு" -> "கேள்வி 3க்கு"."""
    return Q_NUMBER.sub(r"question \1", NUM_SUFFIX.sub("", text or ""))


# English politeness after a command: "Next question, thank you.", "I'm done. Thank you, ma'am."
THANKS_TAIL = re.compile(r"[\s,]*\b(?:thank\s+you|thanks)(?:\s+(?:so|very)\s+much)?"
                         r"(?:[\s,]+(?:ma['’]?am|madam|sir|teacher))?[\s.!]*$", re.I)


def drop_thanks(text: str) -> str:
    """For CLASSIFYING a spoken line only: "Next question. Thank you." -> "Next question." A line that is
    only thanks is left as it is (it is chatter, asked about before writing)."""
    t = THANKS_TAIL.sub("", text or "")
    return t if norm(t) else (text or "")


POLITE = ("ங்க", "ங்கள்")  # சரிங்க, இல்லைங்க, படிங்க: the polite ending does not change the meaning
COMMAND_MAX_WORDS = 5
# These commands use everyday words that also occur in science answers (நிலை = state, படி = step,
# நேரம் = time, உதவி = help...). In answer mode they count as commands only when said with
# command-ish words like "என் பதிலை", never with content words like இந்த / கடைசி / ஒரு / இல்லை.
AMBIGUOUS_INTENTS = {"status", "readback", "time", "help", "wait", "repeat", "slower", "faster", "brief", "full", "review"}
STRICT_FILLERS = {"என்", "என்னுடைய", "என்னோட", "பதில்", "பதிலை", "பதிலைப்", "கேள்வி", "கேள்வியை", "கேள்விக்",
                  "கொஞ்சம்", "please", "இப்போ", "இப்ப", "எவ்வளவு", "எத்தனை", "மீதி", "சொல்லு", "சொல்லுங்கள்",
                  "சொல்", "நான்", "இருக்கு", "my", "answer", "answers", "question", "how", "much", "left", "me", "the",
                  "காட்டு", "பேசு", "பேசுங்கள்", "பேசுங்க", "again", "once", "more", "என்ன",
                  # English: "how much time is left", "give me a minute", "say that again"
                  "is", "what", "i", "am", "need", "a", "give", "speak", "say", "that", "tell", "can",
                  "you", "where", "to", "go", "out", "aloud", "now", "remaining", "there", "for", "do", "back",
                  "s", "have", "m", "left", "ஆன்சர்", "ஆன்சரை",
                  # Indian English: "Kindly read my answer", "Question 3, ma'am"
                  "kindly", "just", "ma", "maam", "madam", "sir"}
SELF_CORRECTION = {"நான்", "சொன்னது", "சொன்னேன்", "சொல்லிட்டேன்", "ஐயோ", "மன்னிக்கவும்", "சாரி", "sorry"}
WRONG_WORDS = {"தவறு", "தவறா", "தப்பு", "தப்பா"}
ANSWER_STATE_EXCLUDED = {"yes", "no"}  # in answer mode a bare "சரி"/"இல்லை" is answer text


# Whole phrases people actually say, matched exactly (after fillers like "um" and "please"), so
# they work with no AI key at all and the same way when the AI is rate-limited.
PHRASE_INTENTS = {
    "repeat": ["what was the question", "what is the question", "what s the question", "say the question again",
               "read the question", "read the question again", "i didn t hear the question", "repeat that",
               "என்ன கேட்டாங்க", "என்ன கேட்டீங்க", "கேள்வி என்ன", "கேள்வியை மறுபடி சொல்லுங்க", "என்ன கேள்வி",
               "sorry what", "what", "pardon", "come again", "say that again", "what are the options",
               "say the options again", "read the options", "repeat the options", "கேள்வி புரியல",
               "கேள்வி புரியவில்லை", "என்ன கேள்வி சொன்னீங்க", "மறுபடி சொல்லுங்க", "திரும்ப சொல்லுங்க",
               "could you repeat that", "can you repeat that", "can you repeat the question", "what did you say",
               "one more time", "i did not understand", "i didn t understand", "i don t understand",
               "sorry i didn t hear", "sorry i did not hear", "i didn t hear", "i did not hear", "புரியல", "என்ன",
               "புரியவில்லை", "கேட்கல", "கேட்கவில்லை"],
    "readback": ["what did i write", "what did i say", "what have i written", "read it back", "read back",
                 "what is my answer", "what s my answer", "நான் என்ன எழுதினேன்", "என்ன எழுதியிருக்கேன்",
                 "நான் என்ன சொன்னேன்", "what have i written so far", "what did i answer",
                 "read what i wrote", "read my answer so far"],
    "lastq": ["last question", "the last question", "go to the last question", "final question", "the final question",
              "go to the final question", "take me to the last question", "கடைசி கேள்வி", "கடைசி கேள்விக்கு போ"],
    "prev": ["go back", "go back one", "previous one", "the previous one", "go to the previous one", "can we go back",
             "can i go back",
             "முந்தையதுக்கு போ", "முந்தைய கேள்விக்கு போகலாமா", "பின்னாடி போ"],
    "next": ["next one", "the next one", "move on", "skip", "skip this", "skip this one", "skip this question",
             "go on", "go to the next one", "can we move on to the next one", "move on to the next one",
             "can we go to the next one", "can we go to the next question", "can i go to the next question",
             "let s go to the next one", "shall we move on", "let us move on", "let us go to the next question",
             "shall we go to the next question", "shall i go to the next one", "could we move on", "can we skip this",
             "நாம அடுத்த கேள்விக்கு போகலாமா", "அடுத்த கேள்விக்கு போகலாமா", "i want to skip this question", "i want to skip this", "let s move on", "can we move on", "இன்னொரு கேள்விக்கு போகலாமா",
             "அடுத்ததுக்கு போ", "அடுத்ததுக்கு போங்க", "அடுத்தது போலாம்", "அடுத்த கேள்விக்கு போகலாமா"],
    "time": ["how much time left", "how much time is there", "how many minutes", "what time is it", "what s the time", "what is the time", "how much time do i have left", "how much time is left",
             "time left", "how many minutes do i have", "how long do i have", "how many minutes left", "how many minutes are left", "how much time do i have", "how long is left",
             "how much time is remaining", "how much time", "எவ்வளவு நேரம் இருக்கு", "இன்னும் எவ்வளவு நேரம்"],
    "finish": ["i finished", "i m finished", "i am finished", "that is all", "that s all", "i m done", "i am done",
               "i have finished", "முடிச்சாச்சு", "முடிஞ்சு போச்சு", "எல்லாம் முடிஞ்சது", "i am done with the exam",
               "i m done with the exam", "that s it", "that is it", "i want to submit", "submit my exam",
               "submit the paper", "தேர்வு முடிஞ்சது", "i am finished with the exam", "i m finished with the exam",
               "அவ்வளவுதான்", "அவ்ளோதான்"],
    "wait": ["one minute", "one moment", "just a minute", "just a moment", "give me a second", "give me a minute",
             "hold on", "one second", "wait a second", "just a second", "a second", "wait a minute",
             "ஒரு நிமிஷம்", "கொஞ்சம் இருங்க", "ஒரு செகண்ட்"],
    "undo": ["i made a mistake", "undo that", "take that back", "that was wrong", "தப்பா சொல்லிட்டேன்"],
    "goto": ["go to a question", "go to another question", "i want to go to another question",
             "வேறு கேள்விக்கு போ"],
    "status": ["what question is this", "how many questions are left", "is this the last question",
               "how many questions left", "where am i", "which question is this", "what question am i on", "which question am i on",
               "நான் எங்கே இருக்கேன்", "இது எந்த கேள்வி"],
}
# Tamil students' own ways of saying them, often with English words in Tamil script (round 36)
PHRASE_INTENTS["undo"] += ["scratch that", "actually scratch that", "no scratch that", "forget that", "forget it"]
PHRASE_INTENTS.setdefault("flag", [])
PHRASE_INTENTS["flag"] += ["இந்த கேள்வியை குறி வை", "இந்த கேள்வியைக் குறி வை", "குறி வை", "குறிச்சு வை", "இதை குறி வை"]
PHRASE_INTENTS.setdefault("review", [])
PHRASE_INTENTS["review"] += ["மறுபார்வை", "மறுபார்வை செய்", "மறுபார்வை பண்ணு", "எல்லாத்தையும் சரிபார்"]
PHRASE_INTENTS["readback"] += ["நான் எழுதியதைப் படி", "நான் எழுதியதை படி", "எழுதியதைப் படி", "எழுதியதை படி",
                               "நான் எழுதினதை படி", "என் ஆன்சரை படி", "என் ஆன்சர் படி", "ஆன்சரை படி",
                               "என் பதிலைப் படி", "நான் எழுதியதைப் படிச்சுக் காட்டு", "ரீட் மை ஆன்சர்"]
PHRASE_INTENTS["status"] += ["நான் எந்த கேள்வியில் இருக்கேன்", "எந்த கேள்வியில் இருக்கேன்", "நான் எந்த கேள்வியில இருக்கேன்",
                             "இது எந்த கேள்வி", "நான் எங்கே இருக்கேன்"]
# "Did I attend all the questions?" was written as an answer sentence (owner's exam, 12 Dec): a student asking
# whether they have answered everything gets the status, which says how many are answered.
PHRASE_INTENTS["status"] += ["did i attend all the questions", "did i answer all the questions", "did i answer all questions",
                             "did i attend all questions", "have i answered all the questions", "have i answered all questions",
                             "have i attended all the questions", "did i answer every question", "have i answered every question",
                             "have i answered everything", "did i answer everything", "did i finish all the questions",
                             "how many questions have i answered", "how many have i answered", "how many questions did i answer",
                             "did i miss any question", "did i miss any questions", "have i missed any question",
                             "have i missed any questions", "did i leave any question", "did i skip any question",
                             "எல்லா கேள்விக்கும் பதில் சொல்லிட்டேனா", "எல்லா கேள்விக்கும் பதில் சொல்லியிருக்கேனா",
                             "எல்லா கேள்விக்கும் பதில் எழுதிட்டேனா", "எத்தனை கேள்விக்கு பதில் சொல்லியிருக்கேன்",
                             "எத்தனை கேள்விக்கு பதில் சொல்லிருக்கேன்", "ஏதாவது கேள்வி விட்டுட்டேனா", "எல்லா கேள்வியும் முடிஞ்சுதா"]
PHRASE_INTENTS["finish"] += ["ஐ ஆம் டன்", "ஐ அம் டன்", "ஐ ம் டன்", "ஐ ஆம் ஃபினிஷ்ட்", "தேர்வை முடிச்சிடலாம்",
                             "தேர்வை முடிக்கலாம்", "தேர்வை முடிச்சுடலாம்", "முடிச்சிடலாம்", "தேர்வை சமர்ப்பி",
                             "சப்மிட் பண்ணு", "சப்மிட் பண்ணிடு"]
# English said the Indian way, with Flow's contractions ("I've" arrives as i + ve). No bare "finished" or
# "completed": a one-word blank answer ("The reaction is ____" -> "completed") must stay an answer.
PHRASE_INTENTS["finish"] += ["i ve finished", "i ve finished the exam", "i have finished the exam", "i ve completed",
                             "i ve completed the exam", "i have completed", "i have completed the exam", "i completed",
                             "i completed the exam", "i ve done", "i d like to submit", "i would like to submit"]
PHRASE_INTENTS["readback"] += ["read what i ve written", "read what i have written", "can you read what i ve written",
                               "could you read what i ve written", "can you read it back", "could you read it back"]
PHRASE_INTENTS["slower"] = ["speak slowly", "slow down", "speak a little slower", "speak a bit slower",
                            "can you speak a bit slower", "can you speak a little slower"]
PHRASE_INTENTS["faster"] = ["speed up", "speak a little faster", "speak a bit faster"]
PHRASE_INTENTS["repeat"] += ["ஆப்ஷன்ஸ் மறுபடியும் சொல்லு", "ஆப்ஷன்ஸ் சொல்லு", "ஆப்ஷன்ஸ் திரும்ப சொல்லு",
                             "விடைகளை மறுபடியும் சொல்லு", "தேர்வுகளை சொல்லு", "say the options", "say the options again",
                             "read the options", "options again", "what are the options", "what were the options"]
PHRASE_LOOKUP = {tuple(p.split()): name for name, ps in PHRASE_INTENTS.items() for p in ps}
PHRASE_STRIP = {"please", "um", "uh", "hmm", "okay", "ok", "so", "ma'am", "sir", "teacher", "now", "kindly", "ma", "maam", "madam"}

# Short remarks that are neither answer content nor a command. Without an AI key the app still
# asks "shall I write it?" instead of silently writing "hello" into an answer.
CHATTER_WORDS = {"hello", "hi", "hey", "okay", "ok", "yes", "yeah", "yep", "no", "nope", "hmm", "um", "uh", "let",
                 "me", "think", "sorry", "thanks", "thank", "you", "fine", "good", "right", "alright", "wait",
                 "i", "see", "got", "it", "sure", "so", "well", "oh", "ah", "start", "begin", "ready", "am",
                 "வணக்கம்", "ஆமாம்", "ஆமா", "சரி", "ஓகே", "இல்லை", "இல்ல", "சாரி", "நன்றி", "யோசிக்கிறேன்",
                 "தொடங்கு", "ரெடி", "சரிங்க", "ஆமாங்க", "ம்", "ம்ம்", "ஹலோ", "போதும்", "sir", "madam", "ma'am",
                 "miss", "teacher", "சார்", "மேடம்", "மிஸ்", "டீச்சர்", "good", "morning", "காலை",
                 "don", "t", "dont", "know", "not", "sure", "தெரியல", "தெரியாது", "எனக்கு"}


APP_TALK = {"shall", "us", "might", "நாம", "நாமும்", "நாங்க", "last", "final", "many", "are", "did", "does", "hear", "understand", "say", "said", "more", "times",
            "get", "got", "look", "looks", "okay", "marks", "mark", "sentences", "sentence", "written", "have", "has",
            "இது", "அது", "சரியா", "எந்த",
            "can", "we", "could", "would", "like", "to", "go", "one", "on", "move", "which", "am", "was", "let", "s",
            "question", "questions", "please", "the", "next", "previous", "a", "an", "do", "i", "you", "me", "my",
            "again", "is", "are", "what", "how", "many", "much", "left", "time", "minutes", "now", "this", "that",
            "it", "read", "say", "tell", "repeat", "help", "where", "back", "skip", "want", "need", "should", "will"}
APP_TALK_PREFIX = ("போ", "படி", "சொல்", "கேள்வி", "அடுத்", "முந்", "நேர", "மறுபடி", "திரும்ப", "பதில", "கேட்",
                   "எழுதி", "இன்னொ", "உதவி", "நிலை", "முடி")


QUESTION_STARTS = {"what", "how", "is", "are", "can", "could", "would", "will", "do", "did", "does", "where", "which",
                   "when", "who", "why", "shall", "should", "என்ன", "எப்போ", "எங்கே", "எத்தனை", "எவ்வளவு", "எந்த"}


def is_question_to_app(text: str) -> bool:
    """"What time is it?", "How many questions are left?": a question with no answer content."""
    ws = words(text)
    if not ws or len(ws) > 10:
        return False
    shaped = text.strip().endswith("?") or ws[0] in QUESTION_STARTS or text.strip().endswith(("ஆ?", "ஆ"))
    return shaped and not has_content_words(text)


def has_content_words(text: str) -> bool:
    """True if the words carry answer content ("Go to the next STAGE"), not just talk to the app
    ("can we go to the next one"). The AI may only run a command straight away when this is False."""
    known = set().union(*INTENT_WORDS.values()) | FILLER_WORDS | STRICT_FILLERS | CHATTER_WORDS | APP_TALK | PHRASE_STRIP
    for w in words(text):
        if w in FILLER_TOKENS or w in known or strip_polite(w) & known or token_number(w) is not None:
            continue
        if w.startswith(APP_TALK_PREFIX):
            continue
        return True
    return False


def phrase_intent(toks):
    core = [w for w in toks if w not in PHRASE_STRIP]
    hit = PHRASE_LOOKUP.get(tuple(toks)) or PHRASE_LOOKUP.get(tuple(core))
    if hit is None and core:  # polite endings: "பின்னாடி போங்க" = "பின்னாடி போ"
        plain = [min(strip_polite(w), key=len) for w in core]
        hit = PHRASE_LOOKUP.get(tuple(plain))
    return hit


GO_WORDS = {"போ", "போங்க", "போகலாம்", "போலாம்", "போகணும்", "போங்கள்", "போய்", "செல்", "செல்லுங்கள்", "செல்லவும்"}


def number_goto(toks):
    """"எட்டுக்கு போங்க" (go to eight): a number with a go-word."""
    core = [w for w in toks if w not in PHRASE_STRIP and w not in {"please", "go", "to", "the", "number"}]
    if len(core) == 1 and "go" in toks and re.fullmatch(r"\d{1,3}", core[0]):
        return int(core[0])  # "Go to 3." / "Go to number 3." (Flow types the number as digits)
    if len(core) == 2:
        a, b = core
        if token_number(a) is not None and (b in GO_WORDS or strip_polite(b) & GO_WORDS):
            return token_number(a)
    return None


def is_chatter(text: str) -> bool:
    toks = [w for w in words(text) if w not in FILLER_TOKENS]
    return 0 < len(toks) <= 4 and all(w in CHATTER_WORDS or strip_polite(w) & CHATTER_WORDS for w in toks)


# "I want to change my answer", "clear my answer", "பதிலை முழுசா நீக்குங்க": rewrite the WHOLE
# answer to this question. Needs an answer word AND a delete/change verb, nothing else.
ANSWER_WORDS = {"answer", "பதில்", "பதிலை", "பதிலையும்", "பதிலைப்", "பதில"}
CLEAR_PREFIX = ("delete", "clear", "erase", "remove", "change", "rewrite", "redo", "restart", "start",
                "நீக்க", "நீக்கு", "அழி", "மாத்", "மாற்", "எழுத", "திருத்த")
CLEAR_FILLERS = {"my", "the", "whole", "entire", "full", "complete", "i", "want", "to", "again", "this", "all",
                 "please", "can", "you", "let", "me", "over", "fresh", "from", "scratch", "a", "need", "would",
                 "like", "i'd", "i", "and", "என்", "என்னுடைய", "என்னோட", "இந்த", "முழு", "முழுசா", "முழுவதும்",
                 "முழுசும்", "மறுபடி", "மறுபடியும்", "திரும்ப", "புதுசா", "நான்", "வேண்டும்", "வேணும்"}


def is_clear_answer(toks) -> bool:
    if not toks or len(toks) > 10 or not set(toks) & ANSWER_WORDS:
        return False
    verbs = [w for w in toks if w.startswith(CLEAR_PREFIX)]
    if not verbs:
        return False
    return all(w in ANSWER_WORDS or w in CLEAR_FILLERS or w.startswith(CLEAR_PREFIX) or strip_polite(w) & CLEAR_FILLERS
               for w in toks)


FLAG_NOUNS = {"flag", "ஃபிளாக்", "ஃப்ளாக்", "குறி", "குறியை", "குறியைப்"}
UNFLAG_VERBS = {"remove", "clear", "take", "delete", "நீக்கு", "நீக்குங்க", "நீக்கவும்", "எடு", "எடுங்க", "எடுத்துடு",
                "எடுத்துடுங்க", "அழி"}


def is_unflag(toks) -> bool:
    """"remove the flag", "take the flag off", "குறியை நீக்கு": every word is a flag noun, a removal
    verb, a filler or a question number."""
    if not (set(toks) & FLAG_NOUNS and set(toks) & UNFLAG_VERBS):
        return False
    ok = FLAG_NOUNS | UNFLAG_VERBS | FILLER_WORDS | EDIT_TARGET_WORDS | {"off", "from", "question", "கேள்வி", "கேள்வியின்"}
    return all(w in ok or token_number(w) is not None for w in toks)


_SEC_EN = {"a": 1, "b": 2, "c": 3, "d": 4, "e": 5, "f": 6, "one": 1, "two": 2, "three": 3, "four": 4, "1": 1, "2": 2, "3": 3, "4": 4,
           "first": 1, "second": 2, "third": 3, "fourth": 4, "ay": 1, "eh": 1, "hey": 1, "bee": 2, "be": 2,
           "see": 3, "sea": 3, "cee": 3, "si": 3, "dee": 4, "di": 4}
_SEC_TA = {"அ": 1, "ஆ": 2, "இ": 3, "ஈ": 4, "உ": 5, "ஊ": 6, "ஒன்று": 1, "இரண்டு": 2, "மூன்று": 3, "நான்கு": 4, "ஏ": 1, "பி": 2, "சி": 3, "டி": 4}
_SEC_RE_EN = re.compile(r"^(?:ok(?:ay)?\s+|please\s+|can\s+you\s+)*(?:(?:go(?:\s+back)?|move|jump|skip|take\s+me)\s+to\s+|open\s+)?"
                        r"(?:the\s+)?section\s+([a-z0-9]+)(?:\s+please)?$")
_SEC_RE_TA = re.compile(r"^(?:பகுதி\s*(\S+?)(?:க்கு|க்குப்|க்குச்)?|(\S+?)\s*பகுதி(?:க்கு|க்குப்|க்குச்|யை)?)"
                        r"(?:\s+(?:போ|போகவும்|போங்க|போகணும்|செல்|செல்லவும்|செல்லுங்கள்|போகலாம்))?$")


def section_goto(text: str):
    """1-4 for "go to section B" / "section two" / "பகுதி ஆ" / "ஆ பகுதிக்குப் போ", else None. A whole short
    command only: an answer sentence that mentions a section is answer text."""
    t = re.sub(r"[.,!?;:'’]", " ", (text or "").strip().lower())
    t = re.sub(r"\s+", " ", t).strip()
    if not t or len(t.split()) > 7:
        return None
    m = _SEC_RE_EN.match(t)
    if m:
        return _SEC_EN.get(m.group(1))
    m = _SEC_RE_TA.match(t)
    if m:
        w = m.group(1) or m.group(2)
        return _SEC_TA.get(w)
    return None


def parse_intent(text: str, state: str = "answer"):
    """Classify a SHORT utterance as a control command, or None if it is answer text.
    Returns {'intent', 'n'}; n is a number (or -1 for 'last' when spelling)."""
    text = drop_thanks(join_number_suffix(text))
    toks = merge_numbers([w for w in words(text) if w not in FILLER_TOKENS])  # "ம் ஆமா" is still "yes"
    if state == "answer" and is_unflag(toks):
        return {"intent": "unflag", "n": find_number(" ".join(toks))}
    if state == "answer" and is_clear_answer(toks):
        return {"intent": "clear", "n": None}
    if state in ("answer", "welcome"):
        sec = section_goto(text)
        if sec:
            return {"intent": "section", "n": sec}
        hit = phrase_intent(toks)
        if hit == "lastq":
            return {"intent": "goto", "n": -1}  # the final question; the app knows how many there are
        if hit:
            return {"intent": hit, "n": None}
        n_go = number_goto(toks)
        if n_go:
            return {"intent": "goto", "n": n_go}
    # a command has at most 5 meaningful words; fillers ("let's go to the…") do not count
    if not toks or len(toks) > 9 or sum(1 for w in toks if w not in FILLER_WORDS) > COMMAND_MAX_WORDS:
        return None
    if state == "answer" and set(toks) & WRONG_WORDS and (
            SELF_CORRECTION & set(toks) or sum(1 for w in toks if w in ("இல்லை", "இல்ல")) >= 2):
        # "இல்ல இல்ல அது தப்பு", "ஐயோ தப்பா சொல்லிட்டேன்", "மன்னிக்கவும் அது தவறு": scratch that
        if all(w in WRONG_WORDS | SELF_CORRECTION | FILLER_WORDS | {"இல்லை", "இல்ல"} for w in toks):
            return {"intent": "undo", "n": None}
    found = set()
    for w in toks:
        forms = {w} | {w[: -len(p)] for p in POLITE if w.endswith(p) and len(w) > len(p) + 1}
        hits = {name for name, ws in INTENT_WORDS.items() if forms & ws}
        if hits:
            found |= hits
        elif forms & FILLER_WORDS or token_number(w) is not None:
            continue
        else:
            return None  # a non-command word: this is answer text
    n = find_number(" ".join(toks))
    # words of every command matched, except yes/no: "உதவி இல்லை" / "நிலை இல்லை" are answers
    found_words = set().union(*(INTENT_WORDS[i] for i in found - {"yes", "no"})) if found - {"yes", "no"} else set()
    if found & {"brief", "full"} and found - {"brief", "full"} <= {"readback", "repeat"}:
        found = found & {"brief", "full"}  # "முழுசா படிங்க" / "சுருக்கமா சொல்லுங்க": a read-back mode
        found_words |= INTENT_WORDS["readback"] | INTENT_WORDS["repeat"]
    mixed = len(found - {"goto", "yes", "no"}) > 1  # e.g. "அடுத்த நிலை": two commands at once
    question_words = {"கேள்வி", "கேள்வியை", "கேள்விக்", "question", "கொஸ்டின்", "குவெஸ்டின்"}
    if "readback" in found and question_words & set(toks):
        found = (found - {"readback", "goto"}) | {"repeat"}  # "கேள்வியை படிங்க" = read the QUESTION
    if "wait" in found and {"எத்தனை", "எவ்வளவு", "மீதி", "how"} & set(toks):
        found = (found - {"wait"}) | {"time"}  # "எத்தனை நிமிடம் இருக்கு" asks for the time
    if found == {"goto"} and n is None:
        found = {"repeat"}  # "கேள்வி" alone: say the question again
    if state == "answer":
        found -= ANSWER_STATE_EXCLUDED
        # "தவறு" (false) is a true/false answer. It means undo only as an explicit self-correction:
        # "நான் சொன்னது தவறு" or "இல்லை இல்லை தவறு". "பழையபடி" / "undo" always mean undo.
        if found == {"undo"} and {"தவறு", "தவறா"} & set(toks) and not {"பழையபடி", "அன்டூ", "undo", "scratch", "ஸ்கிராட்ச்"} & set(toks):
            if not (SELF_CORRECTION & set(toks) or toks.count("இல்லை") + toks.count("இல்ல") >= 2):
                return None
        if mixed and found & AMBIGUOUS_INTENTS and not {"repeat"} == found:
            return None  # "அடுத்த நிலை" (next state), "கடைசி படி" are answers, not two commands
        if found and found <= AMBIGUOUS_INTENTS:
            allowed = found_words | STRICT_FILLERS
            if "wait" in found:
                allowed |= {"ஒரு", "இன்னும்"}
            if "time" in found:
                allowed |= {"இன்னும்"}
            for w in toks:
                if not ({w} | {w[: -len(p)] for p in POLITE if w.endswith(p) and len(w) > len(p) + 1}) & allowed \
                        and token_number(w) is None:
                    return None
        # Numbers only belong with "go to question N" and "spell sentence N". "முதல் நிலை"
        # (first state), "இரண்டாம் படி" (second step) or "1 டன்" are answers, not commands.
        if n is not None and not found & {"goto", "spell", "flag", "unflag"}:
            return None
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


YES_WORDS = {"ஆமாம்", "ஆமா", "ஆம்", "சரி", "சரியே", "சரிதான்", "ஓகே", "ஓக்கே", "எஸ்", "yes", "ok", "okay", "yeah",
             "sure", "yep", "yup", "correct", "right", "alright", "ahead", "proceed", "do",
             "absolutely", "definitely", "certainly", "course", "கண்டிப்பா", "கண்டிப்பாக",
             "aama", "aamaa", "aamam", "seri", "sari",
             # English said in a Tamil exam, as Wispr writes it in Tamil script
             "யெஸ்", "யேஸ்", "கரெக்ட்", "கரக்ட்", "ரைட்", "ஷூர்"}
NO_WORDS = {"இல்லை", "இல்ல", "வேண்டாம்", "வேணாம்", "தப்பு", "தப்பா", "ரத்து", "போதும்", "நோ", "no", "not", "cancel",
            "illa", "illai", "venam", "vendam", "வேண்டா", "கூடாது", "இருக்கட்டும்", "keep", "yet",
            "இல்லீங்க", "வேணாங்க", "வேண்டாங்க",
            "wrong", "don't", "dont", "nope", "nah", "never", "stop",
            "கேன்சல்", "நோப்", "ராங்"}
# Tamil puts negation at the END of a verb: நீக்காதீங்க (don't delete), முடியல / முடிக்கல (not done),
# சரியில்லை (not right). Any such form in the opening words of a reply means NO.
NEG_ENDINGS = ("ாதீங்க", "ாதிங்க", "ாதீர்கள்", "ாதே", "ாத", "ாது", "யல", "க்கல", "கல", "வில்லை", "ல்லை", "ல்ல",
               "க்கலை", "கலை", "யலை", "டாம்")
# Positive forms of the action a question asks about. "Submit the exam?" needs an explicit yes word.
ACTION_YES = {
    "delete": ("நீக்கு", "நீக்கி", "நீக்கலாம்", "நீக்கணும்", "டெலீட்", "டெலிட்", "டிலிட்", "அழி", "அழிச்சு"),
    "replace": ("மாற்று", "மாற்றி", "மாற்றலாம்", "மாற்றணும்", "மாத்து", "மாத்தி", "மாத்தலாம்", "மாத்தணும்"),
    "finish": ("முடிஞ்சது", "முடிஞ்சுது", "முடிச்சுட்டேன்", "முடிச்சிட்டேன்", "முடிந்தது", "done", "finished", "submit"),
    "insert": ("சேர்", "சேரு", "சேத்து", "சேர்த்து"),
    "undo": ("பழையபடி",),
    "write": ("எழுது", "சேர்", "சேத்து", "write"),
    "clear": ("நீக்கு", "நீக்கி", "அழி", "அழிச்சு", "delete", "clear", "erase"),
}
DO_IT = ("பண்ணுங்க", "பண்ணு", "செய்யுங்க", "செய்யுங்கள்", "செய்")
# verb roots that belong to the reply itself but decide nothing alone ("நீக்க வேண்டாம்", "ஆமா சமர்ப்பிக்கலாம்")
VERB_ROOTS = ("நீக்க", "நீக்கு", "மாத்த", "மாற்ற", "மாத்து", "மாற்று", "சேர்", "சமர்ப்பி", "முடி", "அழி", "submit", "finish")
SUBMIT_DO = ("பண்ணுங்க", "பண்ணுங்கள்", "பண்ணு", "பண்ணிடுங்க", "பண்ணிடு", "செய்யுங்க", "செய்யுங்கள்", "செய்")
SUBMIT_YES = {"சப்மிட்", "சமர்ப்பிக்கவும்", "சமர்ப்பியுங்கள்", "சமர்ப்பியுங்க"}  # exact words only: "சப்மிட்டா?" is a question
REPLY_FILLERS = {"நான்", "இன்னும்", "இப்ப", "இப்போ", "அது", "அதை", "இதை", "அப்படியே", "இருக்கட்டும்",
                 "இருக்கு", "சரியா", "தான்", "அதுதான்", "please", "கொஞ்சம்", "அய்யோ", "ஐயோ", "sir", "சார்",
                 "மிஸ்", "மேடம்", "madam", "maam", "டீச்சர்", "that", "is", "it", "fine", "go", "please", "i", "am", "m", "im", "of", "ive", "thats"}


META_WORDS = {"சரி", "சரிதான்", "வாக்கியம்", "வாக்கியமே", "வாக்கியத்தை", "எழுதணும்", "எழுத", "இருக்கட்டும்",
              "அப்படியே", "பழைய", "keep", "yet", "it", "சொல்லிட்டேன்", "தப்பா", "தேர்வு", "தேர்வை", "கேள்வி",
              "பதில்", "பதிலை", "மாத்த", "நீக்க", "இன்னும்", "இப்ப", "இப்போ", "ஒரு", "நிமிஷம்", "wait", "சார்", "sir"}


def looks_like_dictation(text: str) -> bool:
    """Is this real answer text (so it may be written while a yes/no question is pending), rather
    than a remark about the exam? At least 3 words, mostly content words, and it ends like a
    Tamil sentence (or has a full stop)."""
    toks = [w for w in words(text) if w not in FILLER_TOKENS]
    if len(toks) < 3:
        return False
    content = [w for w in toks if w not in META_WORDS and not is_negative(w) and not strip_polite(w) & YES_WORDS]
    if len(content) < 3:
        return False
    return toks[-1].endswith(FINITE_ENDINGS + ("ும்", "து", "ன", "ம்")) or (text or "").rstrip().endswith((".", "?", "!"))


LET_GO = ("விடு", "விட்டு", "விட்டுடு")  # after a verb: completive "go ahead"; alone: "leave it"


def is_negative(w: str) -> bool:
    return bool(strip_polite(w) & NO_WORDS) or w.endswith(NEG_ENDINGS)


# at "Finish and submit?" these are not a plain yes (a student may say "okay" about anything)
FINISH_WEAK_YES = {"ok", "okay", "sure", "yeah", "yep", "yup", "correct", "alright", "right", "ahead", "sir", "சார்"}
FINISH_PLAIN_YES = {"yes", "ஆமாம்", "ஆம்", "ஆமா", "எஸ்"}  # a reply that opens with one of these is a plain yes ("Yes, that is correct.")


def confirm_reply(text: str, action: str = ""):
    """Read a reply to a yes/no question. Returns {"reply": yes|no|move|unclear, "rest": words}.

    1. The opening run of non-content words (yes/no words, negative verb forms, the action's own
       verb, fillers) is the answer; what follows is "rest", kept only if it is real dictation.
    2. Any negative in that opening run means NO, because Tamil puts negation last ("சரி இல்ல" =
       not right, "நான் இன்னும் முடிக்கல" = I haven't finished). In a short reply that is not
       followed by dictation, a negative ANYWHERE means no ("ஆமா ஆனா நீக்க வேண்டாம்").
    3. Yes needs a yes word or, except for submitting, a positive form of the action asked about.
       Submitting needs a plain yes with nothing more.
    4. No yes/no at all: a clean command or real answer text means the student moved on;
       anything else is unclear and the question is asked again."""
    text = drop_thanks(text)
    if re.search(r"சரி[\s.,!?…]*பார்", text or ""):
        return {"reply": "unclear", "rest": ""}  # "சரி பார்க்கணும்" = I need to check, not "yes"
    raw = [w for w in (text or "").split() if norm(w)]
    toks = [norm(w).replace(" ", "") for w in raw]
    pairs = [(r, t) for r, t in zip(raw, toks) if t not in FILLER_TOKENS]
    if not pairs:
        return {"reply": "unclear", "rest": ""}
    positive = ACTION_YES.get(action, ()) + (DO_IT if action not in ("finish", "maybeCommand") else ())
    # "நீக்கி விடுங்க" / "மாத்தி விடுங்க" = go ahead and do it (yes); "விடுங்க" alone or
    # "அப்படியே விடுங்க" / "அதை விடுங்க" = leave it (no)
    marked = []
    for k, (r, t) in enumerate(pairs):
        if t.startswith(LET_GO):
            prev = pairs[k - 1][1] if k else ""
            after_verb = prev and (prev.startswith(VERB_ROOTS) or (positive and prev.startswith(positive))) \
                and not is_negative(prev)
            marked.append((r, "__go__" if after_verb else "__leave__"))
        else:
            marked.append((r, t))
    pairs = [(r, t) for r, t in marked if t != "__go__"]
    pairs = [(r, "வேண்டாம்" if t == "__leave__" else t) for r, t in pairs]
    if not pairs:
        return {"reply": "unclear", "rest": ""}
    head, i = [], 0
    while i < len(pairs):
        t = pairs[i][1]
        if (is_negative(t) or strip_polite(t) & YES_WORDS or t in REPLY_FILLERS or t.startswith(VERB_ROOTS)
                or (positive and t.startswith(positive))
                or (action == "finish" and (t in SUBMIT_YES or (
                    t in SUBMIT_DO and head and head[-1].startswith(VERB_ROOTS + ("சப்மிட்",)))))):
            head.append(t)
            i += 1
        else:
            break
    rest = " ".join(r for r, _ in pairs[i:])
    # what follows is kept if it is real answer text or a corrected edit command
    # ("இல்ல, மூணாவது வாக்கியத்தை நீக்குங்க")
    dictation_follows = looks_like_dictation(rest) or direct_edit(rest) is not None or (
        bool(rest) and parse_intent(rest, "answer") is not None and action != "finish")
    is_yes = any(strip_polite(t) & YES_WORDS for t in head) or bool(positive and any(t.startswith(positive) for t in head)) \
        or (action == "finish" and bool(SUBMIT_YES & set(head)))
    is_no = any(is_negative(t) for t in head) or (
        not dictation_follows and len(pairs) <= 6 and any(is_negative(t) for _, t in pairs))
    if is_no:
        return {"reply": "no", "rest": rest if dictation_follows else ""}
    if is_yes and pairs[i:] and pairs[i][1] in ("ஆனா", "ஆனால்", "but"):
        return {"reply": "unclear", "rest": ""}  # "சரி ஆனா அடுத்ததை நீக்குங்க": ask again
    if is_yes and rest and dictation_follows and (
            (action == "maybeCommand" and parse_intent(rest, "answer") is not None)
            or (action in ("delete", "replace", "insert", "undo", "clear") and (
                direct_edit(rest) is not None or (parse_intent(rest, "answer") or {}).get("intent") in ("undo", "edit", "clear")))):
        rest = ""  # "Yes, next question" to "did you mean next?", "Yes, delete it": just yes
    if is_yes and action == "finish" and head and head[0] not in FINISH_PLAIN_YES and any(t in FINISH_WEAK_YES for t in head):
        return {"reply": "unclear", "rest": ""}  # "okay", "sure", "that is right": not a plain yes, ask again
    if is_yes:
        if action == "finish" and rest:
            return {"reply": "unclear", "rest": ""}  # never submit on a reply that says more than yes
        return {"reply": "yes", "rest": rest if dictation_follows else ""}
    it = parse_intent(text, "answer")
    if it is not None and it["intent"] == "stop":
        return {"reply": "no", "rest": ""}  # "நிறுத்து" = stop, the same as English "stop": nothing is changed
    if it is not None and it["intent"] in ("wait", "repeat"):
        # "one minute", "repeat", "what?": the yes/no question is asked again; nothing is dropped
        return {"reply": "unclear", "rest": ""}
    if it is not None and not (action == "finish" and it["intent"] == "finish"):
        return {"reply": "move", "rest": ""}
    if direct_edit(text) or looks_like_dictation(text):
        return {"reply": "move", "rest": ""}
    return {"reply": "unclear", "rest": ""}


def near_command(text: str):
    """A short utterance that contains a command word but was not a clean command, e.g.
    "நேரம் பார்க்கணும்". Returns the command it probably meant (so the app can ask "did you
    mean the time?"), or None."""
    text = drop_thanks(join_number_suffix(text))
    toks = [w for w in words(text) if w not in FILLER_TOKENS]
    # Only short phrases with at most one unknown word, no number, and not ending like a sentence.
    # "முதல் நிலை ஒளி வினை" or "நீர் மீண்டும் கடலுக்குச் செல்கிறது" are answers: never interrupt them.
    if not toks or len(toks) > 3 or any(token_number(w) is not None for w in toks):
        return None
    last = toks[-1]
    if len(toks) > 1 and (last.endswith(FINITE_ENDINGS) or (last.endswith("ும்") and not last.endswith("ணும்"))):
        return None  # ends like a sentence ("…நகரும்", "…ஓடும்"): an answer, not a command
    known = set().union(*INTENT_WORDS.values()) | FILLER_WORDS | EDIT_COMMAND_FORMS
    if sum(1 for w in toks if w not in known) > 1:
        return None
    for w in toks:
        forms = {w} | {w[: -len(p)] for p in POLITE if w.endswith(p) and len(w) > len(p) + 1}
        if forms & EDIT_COMMAND_FORMS and len(toks) > 1:
            return "edit"
        for name in PRIORITY:
            # flag / review are never offered as a guess: "national flag" is an answer
            if name not in ("yes", "no", "goto", "start", "undo", "flag", "unflag", "review") and forms & INTENT_WORDS[name]:
                return name
    return None


# Edit commands said straight away in answer mode must be COMMAND-SHAPED: every word is an
# imperative edit verb, a target (sentence / line / this / that / last / after), a number or a
# filler. "இந்த சேர்மம் நீரில் கரையும்" or "இரண்டாவது வேறுபாடு காரம் லிட்மஸை மாற்றும்" are answers.
EDIT_COMMAND_FORMS = {"எடுத்துடு", "எடுத்துடுங்க", "எடு", "அழிச்சிடு", "அழிச்சிடுங்க", "அழிச்சுடு", "நீக்கு", "நீக்கவும்", "நீக்கணும்", "அழி", "அழிக்கவும்", "டெலீட்", "டிலீட்", "டெலிட்", "டிலிட்", "மாற்று",
                      "மாற்றவும்", "மாத்து", "மாத்தணும்", "மாற்றணும்", "ரீப்ளேஸ்", "சேர்", "சேர்க்கவும்",
                      "சேர்க்கணும்", "ஆட்", "delete", "remove", "replace", "change", "add",
                      "நீக்கிடு", "நீக்கிவிடு", "நீக்கிடுங்க", "மாத்திடு", "மாற்றிவிடு", "எடுத்துவிடு", "ரிமூவ்", "சேஞ்ச்"}
EDIT_TARGET_WORDS = {"கடைசி", "கடைசியில்", "கடைசியா", "சொன்னதை", "last", "லாஸ்ட்", "முந்தைய", "முந்தின", "previous",
                     "இப்ப", "இப்போ", "இப்போது", "இப்பொழுது", "just", "now", "அந்த", "இந்த", "அதை", "இதை", "இதுக்கு", "அதுக்கு", "இதற்குப்", "இதற்கு",
                     "அதற்குப்", "அதற்கு", "பிறகு", "அப்புறம்", "after", "this", "that", "the", "a", "ஒரு"}
EDIT_FILLERS = {"பண்ணு", "பண்ணுங்க", "செய்", "செய்யுங்கள்", "please", "என்", "my", "number",
                # "sentence-ஐ delete பண்ணிடுங்க": the case ending arrives as its own word, and helper verbs
                "ஐ", "யை", "ஆ", "அ", "பண்ணிடு", "பண்ணிடுங்க", "பண்ணுங்கள்", "செய்யவும்", "செஞ்சிடு", "செஞ்சிடுங்க", "பண்ணவும்"}


SENTENCE_WORDS = ("வாக்கிய", "லைன்", "லைன", "sentence", "line", "வரி", "சென்டென்", "சென்டன்", "செண்டன்", "செண்டென்")


def is_edit_target(w: str) -> bool:
    return (w in EDIT_TARGET_WORDS or w.startswith(SENTENCE_WORDS)
            or token_number(w) is not None)


def direct_edit(text: str):
    """An edit command said straight away in answer mode, without "திருத்தம்" first:
    "கடைசி வாக்கியத்தை நீக்கு". Returns parse_command's result, or None if any word is not
    part of a command (then it is answer text, or at most a "did you mean edit?" question)."""
    text = drop_thanks(join_number_suffix(text))
    toks = [w for w in words(text) if w not in FILLER_TOKENS]
    if not toks or len(toks) > 5:
        return None
    verbs = [w for w in toks if strip_polite(w) & EDIT_COMMAND_FORMS]
    if not verbs and toks[-1] in ("வேண்டாம்", "வேணாம்") and any(w.startswith(("வாக்கிய", "லைன்", "வரி")) for w in toks):
        # "கடைசி வாக்கியம் வேண்டாம்" (I don't want the last sentence) = delete it
        return parse_command(" ".join(toks[:-1]) + " நீக்கு")
    if not verbs:
        return None
    for w in toks:
        if not (strip_polite(w) & EDIT_COMMAND_FORMS or is_edit_target(w) or w in EDIT_FILLERS):
            return None
    if not any(is_edit_target(w) for w in toks):
        return None
    return parse_command(text)


def strip_polite(w: str) -> set:
    return {w} | {w[: -len(p)] for p in POLITE if w.endswith(p) and len(w) > len(p) + 1}


def sentence_number(toks):
    """Which sentence an edit command names: an ordinal or digits, or a cardinal right after
    'வாக்கியம்'. A bare cardinal like ஒன்னு usually means "something", not sentence 1."""
    for i, w in enumerate(toks):
        if re.match(r"^\d", w) or ordinal(w) is not None:
            return token_number(w)
        if token_number(w) is not None and i > 0 and toks[i - 1].startswith(SENTENCE_WORDS):
            return token_number(w)
    return None


DELETE = ("நீக்க", "நீக்கு", "அழி", "அழிக்க", "அழிச்சி", "எடுத்துடு", "டெலீட்", "டிலீட்", "டெலிட்", "டிலிட்", "delete", "remove")
REPLACE = ("மாற்ற", "மாற்று", "மாத்து", "மாற்றி", "மாத்த", "ரீப்ளேஸ்", "சேஞ்ச்", "replace", "change")
APPEND = ("சேர்", "சேர்க்க", "சேர்த்து", "ஆட்", "ஆட்", "add", "append", "insert")
UNDO = ("பழையபடி", "முன்பு போல", "undo")


def parse_command(text: str):
    """Edit commands spoken in edit mode. Returns {'op','target'} or None.
    op: delete | replace | append | undo.  target: int (1-based), 'last', 'current' or 'end'.
    'current' means the sentence the student last heard or changed.
    The new words for replace/append are collected in a SECOND spoken turn."""
    t = norm(join_number_suffix(text))
    if any(k in t for k in UNDO):
        return {"op": "undo", "target": None}
    op = ("delete" if any(k in t for k in DELETE) else "replace" if any(k in t for k in REPLACE)
          else "append" if any(k in t for k in APPEND) else None)
    if op is None:
        return None
    toks = t.split()
    n = sentence_number(merge_numbers(toks))
    last = any(k in toks for k in ("கடைசி", "கடைசியா", "கடைசியில்", "last", "லாஸ்ட்", "முந்தைய", "முந்தின", "previous",
                                   "சொன்னதை"))
    cur = any(k in toks for k in ("அந்த", "இந்த", "அதை", "இதை", "இதற்குப்", "இதற்கு", "இதுக்கு", "அதுக்கு",
                                  "அதற்குப்", "அதற்கு", "that", "this"))
    if op == "append":
        if cur:
            return {"op": op, "target": "current"}
        if n:
            return {"op": op, "target": n}
        return {"op": op, "target": "end"}
    target = n if n else "last" if last else "current" if cur else None
    return {"op": op, "target": target} if target else None


# ---------------------------------------------------------------- choose-the-answer questions
LETTERS_EN = ["a", "b", "c", "d", "e", "f"]  # papers built here allow 6 options (a match with 6 pairs)
LETTERS_TA = ["அ", "ஆ", "இ", "ஈ", "உ", "ஊ"]  # the letters Tamil Nadu papers use for options
LETTER_SOUNDS = {"ay": 0, "eh": 0, "hey": 0, "aye": 0, "ae": 0, "bee": 1, "be": 1, "bi": 1, "bea": 1,
                 "see": 2, "sea": 2, "cee": 2, "si": 2, "she": 2, "ce": 2, "sie": 2, "sy": 2, "es": 2, "ess": 2,
                 "dee": 3, "di": 3, "thee": 3, "dhee": 3, "ee": 4, "ef": 5, "eff": 5,
                 "ஏ": 0, "பி": 1, "சி": 2, "டி": 3, "எஃப்": 5}
BARE_LETTER = {"s": 2, "es": 2, "ess": 2, "the": 3}
CHOICE_FILLERS = {"option", "options", "answer", "is", "the", "my", "it", "its", "it's", "choice", "letter",
                  "i", "choose", "pick", "select", "think", "one", "விடை", "என்", "பதில்", "ஆப்ஷன்",
                  "தேர்வு", "சரியான", "எழுத்து", "சொல்கிறேன்", "is", "number", "எண்", "correct", "that",
                  # "It's C" ("it s c"), "I'd say B", "maybe A", "I'll go with D"
                  "s", "ll", "maybe", "say", "guess", "probably", "would", "will", "go", "with", "answers",
                  "should", "right", "ok", "okay", "so", "um", "uh", "hmm", "அது", "தான்", "நினைக்கிறேன்",
                  "ன்னு", "னு", "என்று", "என்", "please", "sir", "madam"}


CHOICE_CORRECTION = {"no", "not", "mean", "meant", "sorry", "actually", "wait", "change", "to", "make", "instead",
                     "இல்லை", "இல்ல", "மாத்து", "மாற்று", "மாத்துங்க", "சாரி", "ஸாரி"}


BLANK_CUES = {"no", "wait", "sorry", "mean", "actually", "rather", "இல்ல", "இல்லை", "சாரி", "ஸாரி", "இல்லீங்க",
              "இருங்க", "இரு"}
BLANK_LEAD = {"the", "answer", "is", "it", "s", "its", "i", "think", "maybe", "um", "uh", "hmm", "so", "a", "an", "okay",
              "ok", "and", "says", "என்றால்", "என்னா", "would", "be", "should", "விடை", "பதில்", "அது", "நினைக்கிறேன்", "என்னன்னா"}
# words that never make a blank's answer on their own: hedges, remarks, and talk to the app
BLANK_NOISE = {"i", "am", "im", "not", "sure", "dont", "don", "t", "know", "think", "maybe", "hmm", "um", "uh",
               "what", "was", "the", "question", "is", "it", "that", "right", "correct", "wrong", "said", "say",
               "let", "me", "minute", "moment", "second", "a", "can", "could", "you", "repeat", "again", "time",
               "doubt", "problem", "worries", "no", "yes", "okay", "ok", "wait", "sorry", "please", "hold", "on", "did", "do", "does",
               "hear", "heard", "understand", "this", "one", "of", "course", "mean", "s", "am", "are", "so",
               "எனக்கு", "தெரியல", "தெரியாது", "சரியா", "சரி", "யோசிக்கிறேன்", "யோசிக்கணும்", "இருங்க",
               "ஒரு", "நிமிஷம்", "என்ன", "கேள்வி", "தப்பு", "தப்பா", "சொல்லிட்டேன்", "இல்ல", "இல்லை"}


BLANK_CLOSING = {"that", "s", "thats", "the", "answer", "is", "my", "final", "it", "right", "correct", "yes",
                 "okay", "ok", "அதுதான்", "பதில்", "தான்", "என்", "அது", "விடை", "சரி", "சரியா"}


TA_NEG = {"இல்ல", "இல்லை", "அல்ல", "இல்லீங்க", "இல்லைங்க", "இல்லங்க"}
HEDGE_PHRASES = [("i", "m", "not", "sure"), ("i", "am", "not", "sure"), ("not", "sure"), ("isn", "t", "it"),
                 ("is", "it", "not"), ("i", "don", "t", "know"), ("i", "do", "not", "know"), ("i", "think"),
                 ("let", "me", "think"), ("let", "me", "see"), ("one", "second"), ("யோசிக்கிறேன்",)]


def _drop_hedges(toks):
    """"Ohm, I'm not sure." / "Ohm, isn't it?" / "Is it not chloroplast?": hedges are not the answer."""
    flat = [(i, w) for i, t in enumerate(toks) for w in words(t)]
    drop = set()
    for ph in HEDGE_PHRASES:
        for k in range(len(flat) - len(ph) + 1):
            if tuple(w for _, w in flat[k:k + len(ph)]) == ph:
                drop |= {i for i, _ in flat[k:k + len(ph)]}
    keep = [t for i, t in enumerate(toks) if i not in drop]
    return keep if any(norm(t) for t in keep) else toks


def _drop_negated(toks):
    """Students stress an answer by saying what it is NOT: "Chloroplast, not mitochondria",
    "hundred, not ninety", "nitrogen not oxygen", "பசுங்கணிகம், மைட்டோகாண்ட்ரியா இல்ல". The "not …"
    part is dropped, if something else is left ("Not applicable" alone stays as it is)."""
    clauses, cur = [], []
    for i, t in enumerate(toks):
        w = norm(t).replace(" ", "")
        if w == "not" and cur and not (len(cur) >= 1 and norm(toks[cur[-1]]).replace(" ", "") in ("is", "s", "was", "are")):
            clauses.append(cur)  # "nitrogen not oxygen": a new clause starts at "not"
            cur = []
        cur.append(i)
        if t[-1] in ".,?!;।":
            clauses.append(cur)
            cur = []
    if cur:
        clauses.append(cur)

    def negated(cl):
        ws = [norm(toks[i]).replace(" ", "") for i in cl]
        k = 0
        while k < len(ws) - 1 and ws[k] in BLANK_LEAD:  # "It is not volt", "The answer is not volt"
            k += 1
        if all(w in TA_NEG for w in ws):
            return False  # "இல்ல இல்ல," on its own is a correction cue, not "not X"
        first = ws[k]
        last = norm(toks[cl[-1]]).replace(" ", "")
        return first == "not" or (len(cl) >= 2 and last in TA_NEG)

    keep = [i for cl in clauses if not negated(cl) for i in cl]
    has_content = any(norm(toks[i]).replace(" ", "") not in BLANK_LEAD | BLANK_NOISE for i in keep)
    if keep and has_content and len(keep) < len(toks):
        return [toks[i] for i in keep]
    return toks


def blank_answer(raw: str) -> str:
    """The word(s) for a fill-in-the-blank, the way students say them. The utterance is split into
    parts at sentence marks and correction words (not at commas: "carbon dioxide, water and
    sunlight" is one answer). Parts that are hedges, small talk, requests or closing remarks
    ("that's the answer", "அதுதான் பதில்", "is that right?") never count.
    - After a correction ("no wait, I mean chloroplasts", "இல்ல இல்ல பசுங்கணிகம்") the answer is
      the last part with content; if nothing with content follows it, the part before it.
    - Otherwise it is the FIRST part with content ("Ohm. Ohm is the answer." -> "Ohm").
    Words are only dropped from the edges of a part, never changed or added, and the full
    utterance stays in the server's record with its recording."""
    toks = re.sub(r"\s*[—–]+\s*", " — ", drop_thanks(raw)).split()  # "dioxide—no wait—oxygen": a dash parts words
    # a leading hesitation phrase ("அது வந்து", "அதாவது") is not part of the answer
    for ph in LEADING_FILLER_PHRASES:
        if len(toks) > len(ph) and [norm(t) for t in toks[:len(ph)]] == list(ph):
            toks = toks[len(ph):]
            break
    if not toks:
        return (raw or "").strip()
    toks = _drop_negated(_drop_hedges(toks))
    tail = norm(toks[-1]).replace(" ", "") if toks else ""
    if len(toks) > 1 and tail in TA_NEG and not any(norm(t).replace(" ", "") in TA_NEG for t in toks[:-1]):
        return " ".join(toks).strip(" ,;:-")  # "பசுங்கணிகம் இல்ல" (not chloroplast): kept as said
    normed = [norm(t).replace(" ", "") for t in toks]
    segs, cur, cue_at = [], [], -1
    for i, t in enumerate(toks):
        if normed[i] in BLANK_CUES and not (normed[i] == "mean" and (i == 0 or normed[i - 1] != "i")):
            if cur:
                segs.append(cur)
            cur = []
            cue_at = len(segs)  # parts from here on come after the latest correction
            continue
        cur.append(i)
        # a sentence mark ends a part; a comma only after a correction ("not volt, it's ohm")
        if t[-1] in ".?!;।" or (t[-1] == "," and cue_at >= 0):
            segs.append(cur)
            cur = []
    if cur:
        segs.append(cur)

    def content(seg):
        idx = list(seg)
        while idx and (normed[idx[0]] in BLANK_LEAD or (
                normed[idx[0]] in ("right", "correct", "final") and len(idx) > 1 and normed[idx[1]] == "answer")):
            idx = idx[1:]  # "the answer is", "I think it's", "the right answer is"
        while len(idx) > 1 and normed[idx[-1]] in BLANK_CLOSING:  # ", that's right", "அதுதான் பதில்"
            idx = idx[:-1]
        while idx and toks[idx[0]] == "—":  # a dash at either edge of a part is not part of the answer
            idx = idx[1:]
        while idx and toks[idx[-1]] == "—":
            idx = idx[:-1]
        ws = [normed[i] for i in idx if normed[i]]
        if not ws or all(w in BLANK_NOISE | BLANK_CLOSING or strip_polite(w) & BLANK_NOISE for w in ws):
            return None
        text = " ".join(toks[i] for i in idx)
        if is_chatter(text) or parse_intent(text, "answer") is not None or phrase_intent(words(text)):
            return None
        return idx

    found = [(k, content(seg)) for k, seg in enumerate(segs)]
    found = [(k, idx) for k, idx in found if idx]
    if not found:
        return raw.strip()
    if cue_at >= 0:
        after = [idx for k, idx in found if k >= cue_at]
        pick = after[-1] if after else found[-1][1]
    else:
        pick = found[0][1]
    return " ".join(toks[i] for i in pick).strip(" ,;:-")


SPLIT_EXCLUDE = ("yes", "no", "clear", "undo", "start")
# Words that are never an answer on their own before a command: "Kindly go to the next question",
# "And read my answer", "Ma'am, repeat the question", "I'd like to go to the next question".
LEAD_TALK = {"kindly", "just", "and", "then", "actually", "now", "so", "well", "alright", "ok", "okay", "ma", "am",
             "maam", "madam", "sir", "excuse", "me", "i", "d", "would", "like", "to", "want", "proceed", "please",
             "um", "uh", "hmm", "oh"}


def lead_talk(head: str) -> bool:
    ws = words(head)
    return bool(ws) and all(w in LEAD_TALK for w in ws)


REJECT_START = {"no", "not", "wrong", "இல்லை", "இல்ல", "இல்லீங்க", "தப்பு", "தவறு", "sorry"}
# one word after a full stop is a command only if it cannot be the end of an answer ("…starts again. Repeat.")
ONE_WORD_SPLIT = {"next", "previous", "help", "status", "time", "அடுத்தது", "அடுத்த", "முந்தைய", "உதவி", "நேரம்", "நிலை",
                  # "…நடக்கும். முடிஞ்சது.": the answer, then "I'm done" (which still asks yes / no)
                  "முடிஞ்சது", "முடிச்சுட்டேன்", "முடிச்சிட்டேன்", "முடித்துவிட்டேன்", "done", "finished"}


DETERMINERS = {"the", "a", "an", "this", "that", "my", "your", "our", "its", "his", "her", "their"}
LINK_WORDS = {"in", "as", "from", "to", "of", "at", "on", "with", "like", "than", "about", "for", "into", "by"}


def _answer_head(head: str) -> bool:
    """Words that can stand as an answer before a command: content, a number ("Four."), a letter."""
    if not head or parse_intent(head, "answer") is not None or is_chatter(head):
        return False
    ws = words(head)
    lead_ok = BLANK_LEAD | {"my", "option", "choice", "விடை", "பதில்"}
    # "A.", "Option B.", "The answer is A.": a letter, with only lead-in words before it
    letter = 0 < len(ws) <= 5 and ws[-1] in set(LETTERS_EN) | set(LETTERS_TA) and all(w in lead_ok for w in ws[:-1])
    core = [w for w in ws if w not in lead_ok or token_number(w) is not None]
    number = 0 < len(core) <= 3 and any(token_number(w) is not None for w in core)  # "The answer is 4."
    return has_content_words(head) or letter or number


A_LEAD_WORDS = {"the", "answer", "is", "option", "my", "choice", "its", "it", "s", "ma", "am", "maam", "madam", "sir", "um", "uh", "hmm", "so", "okay", "ok"}


def _letter_a_lead(t: str):
    """Choose questions only: the option letter A before a command. "a" is also a filler word (the article),
    so "A, next" would otherwise parse as a bare "next" and lose the answer. Returns (lead, intent) or None."""
    toks = t.split()
    for i, tok in enumerate(toks[:-1]):
        w = words(tok)
        if w == ["a"]:
            tail = " ".join(toks[i + 1:])
            it = parse_intent(tail, "answer")
            if not it or it["intent"] in SPLIT_EXCLUDE or (it["intent"] != "goto" and it.get("n") is not None):
                return None
            if words(tail)[:1] and words(tail)[0] in REJECT_START:
                return None
            return " ".join(toks[:i + 1]).rstrip(","), it
        if not w or not all(y in A_LEAD_WORDS for y in w):
            return None
    return None


def split_trailing_command(text: str, options=()):
    """"Ohm. Next question." / "Four. Next question." / "பசுங்கணிகம் அடுத்த கேள்வி": an answer
    followed by a command. Returns (answer_words, intent) or None; the answer is written first.
    A one-word command counts only after a full stop ("Ohm. Next."), never after a comma
    ("It is repeated, again." is an answer)."""
    t = drop_thanks(text).strip()
    opt_words = {tuple(words(o)) for o in options or () if words(o)}

    def head_ok(head):  # an option that is itself "yes" / "no" / "stop" is still an answer
        return _answer_head(head) or tuple(words(head)) in opt_words
    if options:  # a choose question: "a" is the option letter A here, not the article ("A, next", "The answer is A next question")
        got = _letter_a_lead(t)
        if got:
            return got
    # "yes next", "ஆம் அடுத்தது", "No, finish": an option said first, then a command, with or without a stop
    toks = t.split()
    for opt in sorted(opt_words, key=len, reverse=True):
        if len(toks) > len(opt) and tuple(words(" ".join(toks[:len(opt)]))) == opt:
            tail = " ".join(toks[len(opt):])
            it = parse_intent(tail, "answer")
            if it and it["intent"] not in SPLIT_EXCLUDE and not (it["intent"] != "goto" and it.get("n") is not None):
                return " ".join(toks[:len(opt)]).rstrip(","), it
    parts = re.split(r"(?<=[.,!?;।])\s+", t)
    for cut in range(len(parts) - 1, 0, -1):
        head, tail = " ".join(parts[:cut]).strip(), " ".join(parts[cut:]).strip()
        it = parse_intent(tail, "answer")
        if not it or it["intent"] in SPLIT_EXCLUDE or words(tail)[:1] and words(tail)[0] in REJECT_START \
                or (it["intent"] != "goto" and it.get("n") is not None):  # a number belongs to the answer
            continue
        if len(words(tail)) < 2 and (not head.endswith((".", "!", "?", "।")) or words(tail)[0] not in ONE_WORD_SPLIT) \
                and not (tuple(words(head)) in opt_words and head.endswith((".", "!", "?", "।"))):
            continue  # ("Yes. Done." on a yes / no question: the option, then the command)
        if lead_talk(head):
            return "", it  # nothing to write, just go on
        if head_ok(head):
            return head.rstrip(","), it
        if is_chatter(head) and len(words(tail)) >= 2:
            return "", it  # "I don't know. Next question.": nothing to write, just go on
    # no punctuation at all (Wispr often leaves none in Tamil): "Ohm next question". Only a tail
    # that clearly names a question or is a known phrase counts ("…comes back again" is an answer).
    if re.search(r"[.,!?;।]", t.rstrip(".!?।")):
        return None
    toks = t.rstrip(".!?।").split()
    for k in range(min(5, len(toks) - 1), 1, -1):
        head, tail = " ".join(toks[:-k]), " ".join(toks[-k:])
        tw = words(tail)
        named = any(w.startswith(("question", "கேள்வி")) for w in tw) or phrase_intent(tw)
        if tw and tw[0] in REJECT_START:
            continue  # "ஐந்து இல்லை நான்கு அடுத்த கேள்வி": the correction belongs to the answer
        it = parse_intent(tail, "answer") if named else None
        if it and it["intent"] != "goto" and it.get("n") is not None:
            continue  # "நான்கு அடுத்த கேள்வி": the number is the answer, not part of "next"
        if it and it["intent"] not in SPLIT_EXCLUDE and lead_talk(head):
            return "", it
        if it and len(words(head)) > 1 and words(head)[-1] in LINK_WORDS | DETERMINERS:
            continue  # "Same as the previous question": the question is part of the answer
        if it and it["intent"] not in SPLIT_EXCLUDE and head_ok(head):
            return head, it
    return None


def option_letter(i: int, lang: str = "ta") -> str:
    return (LETTERS_EN[i].upper() if lang == "en" else LETTERS_TA[i]) if i < 6 else str(i + 1)


# English words as Wispr writes them in Tamil script, for options written in English or Tamil
OPTION_ALIKE = {"ஆசிட்": "acid", "ஏசிட்": "acid", "அசிட்": "acid", "ஆஸிட்": "acid", "பேஸ்": "base", "பே": "base",  # strip_clitic turns பேஸ் into பே
                 "சால்ட்": "salt", "வாட்டர்": "water",
                "ட்ரூ": "true", "ட்ரு": "true", "ஃபால்ஸ்": "false", "ஃபால்": "false", "ஃபால்ஸ": "false",
                "சரி": "சரி", "டிகிரி": "டிகிரி", "degree": "டிகிரி", "degrees": "டிகிரி", "நூறு": "100", "hundred": "100"}


TF_SAID = {"true": True, "correct": True, "right": True, "கரெக்ட்": True, "ரைட்": True,
           "false": False, "wrong": False, "incorrect": False, "ராங்": False, "தப்பு": False}
TF_OPTION = {True: {"true", "சரி", "correct"}, False: {"false", "தவறு", "wrong", "incorrect"}}


def resolve_choice_any(text: str, options: list, alt: list | None = None):
    """resolve_choice in the exam's language first; then, for a paper that also has the options in
    the other language, those words too: a Tamil-medium student often says "acid" for அமிலம்."""
    k = resolve_choice(text, options)
    if k is None and alt and len(alt) == len(options) and all(alt) and parse_intent(text, "answer") is None:
        k = resolve_choice(text, alt)
    return k


def option_texts(q: dict, lang: str) -> tuple:
    """A choose question's options in the exam language, and in the other language when every
    option has it (else None)."""
    opts = [o.get(lang) or o.get("ta", "") for o in q.get("options", [])]
    other = "en" if lang == "ta" else "ta"
    alt = [o.get(other, "") for o in q.get("options", [])]
    return opts, (alt if alt and all(alt) and alt != opts else None)


def resolve_choice(text: str, options: list):
    """Which option a spoken answer picks, or None. Tries, in order: the option's own words
    ("acid", "நிலைமம்"), a letter said alone ("B", "option B", "ஆ", "பி"), then an ordinal
    ("the second one", "இரண்டாவது"). The option's words win, so "4" picks the option "4"."""
    as_digit = lambda w: str(CARD[w]) if w in CARD else w  # "four" matches the option "4"
    toks = [w for w in words(text) if w not in FILLER_TOKENS]
    toks = [w if w in TA_NEG else strip_clitic(w) for w in toks]  # அமிலம்தான், காரம்ங்க
    toks = merge_numbers(toks)  # "forty five" / "நாற்பத்தி ஐந்து" = 45; the options are merged the same way
    owords = lambda o: merge_numbers(words(o))
    if not toks or not options:
        return None
    exact_opt = [i for i, o in enumerate(options) if owords(o) and owords(o) == [w for w in toks if w not in CHOICE_FILLERS]]
    if not exact_opt:
        exact_opt = [i for i, o in enumerate(options) if owords(o)
                     and merge_numbers([strip_clitic(x) for x in words(o)]) == [w for w in toks if w not in CHOICE_FILLERS]]
    if len(exact_opt) == 1:
        return exact_opt[0]  # the option's own words, even "இவை எதுவும் இல்லை"
    # the same words said another way: "நூறு டிகிரி" / "100" for "100 டிகிரி", "ட்ரூ" for "True"
    alike = lambda w: OPTION_ALIKE.get(w, str(CARD[w]) if w in CARD else w)
    spoken = [alike(w) for w in toks if w not in CHOICE_FILLERS]
    opt_alike = [[alike(x) for x in owords(o)] for o in options]
    hits = [i for i, o in enumerate(opt_alike) if o and o == spoken]
    if len(hits) == 1:
        return hits[0]
    if len(spoken) == 1 and spoken[0] in TF_SAID:  # "true" / "ட்ரூ" / "கரெக்ட்" on a சரி / தவறு question
        hits = [i for i, o in enumerate(opt_alike) if len(o) == 1 and o[0] in TF_OPTION[TF_SAID[spoken[0]]]]
        if len(hits) == 1:
            return hits[0]
    if len(spoken) == 1 and spoken[0].isdigit():  # a number alone, found in one option only ("100 டிகிரி")
        hits = [i for i, o in enumerate(opt_alike) if spoken[0] in o]
        if len(hits) == 1:
            return hits[0]
    cues = [k for k, w in enumerate(toks) if w in ("no", "sorry", "wait", "actually", "but", "mean")]
    if cues and cues[-1] < len(toks) - 1 and "not" not in toks:  # "base no acid", "2 no 4", "not sure but acid"
        got = resolve_choice(" ".join(toks[cues[-1] + 1:]), options)
        if got is not None:
            return got
    if "not" in toks and "but" in toks and toks.index("but") > toks.index("not"):
        got = resolve_choice(" ".join(toks[toks.index("but") + 1:]), options)  # "not sure but acid"
        if got is not None:
            return got
    if "not" in toks:  # "Option B is not correct, A is correct": X is the wrong one
        k = toks.index("not")
        if k > 0 and toks[k - 1] in ("is", "was", "s") and set(toks[k + 1:k + 3]) & {"correct", "right", "answer", "the"}:
            j = k + 1
            while j < len(toks) and toks[j] in ("correct", "right", "the", "answer"):
                j += 1
            later = toks[j:]
            return resolve_choice(" ".join(later), options) if later else None
    if "not" in toks:  # "B, not C" / "It is B, not A": what follows "not" is what it is NOT
        k = toks.index("not")
        before = [w for w in toks[:k] if w not in CHOICE_FILLERS]
        if before:
            got = resolve_choice(" ".join(toks[:k]), options)
            if got is not None:
                return got
        # "Not A. It is B." / "not acid, base": only a separate part after the rejection can answer
        after = re.split(r"\bnot\b", text, maxsplit=1, flags=re.I)
        later = re.split(r"[,.;!?]", after[1], maxsplit=1) if len(after) > 1 else []
        if len(later) > 1 and later[1].strip():
            return resolve_choice(later[1], options)
        return None  # "definitely not base", "not the first one": a rejection names no answer
    if set(toks) & {"wrong", "incorrect", "தவறு", "தப்பு", "தப்பா"}:  # "base is wrong", "காரம் தப்பு"
        parts = re.split(r"[,.;!?]", text)
        for part in reversed(parts):
            pw = set(words(part))
            if part.strip() and not pw & {"wrong", "incorrect", "தவறு", "தப்பு", "தப்பா"}:
                return resolve_choice(part, options)
        return None
    neg = [k for k, w in enumerate(toks) if w in TA_NEG]
    if neg:  # Tamil puts "not" after: "அமிலம் இல்ல, காரம்" = not acid, base
        after = toks[neg[-1] + 1:]
        if after:
            return resolve_choice(" ".join(after), options)
        head = text.rsplit(",", 1)  # "அமிலம், காரம் இல்லை" = acid, not base
        return resolve_choice(head[0], options) if len(head) > 1 and head[0].strip() else None
    dtoks = [as_digit(w) for w in toks]
    opts = [[as_digit(strip_clitic(w)) for w in owords(o)] for o in options]
    exact = [i for i, o in enumerate(opts) if o and o == [w for w in dtoks if w not in CHOICE_FILLERS]]
    if len(exact) == 1:
        return exact[0]
    inside = [i for i, o in enumerate(opts) if o and all(w in dtoks for w in o)]
    if len(inside) == 1 and len(toks) <= 8:
        return inside[0]
    core = [w for w in toks if w not in CHOICE_FILLERS]
    # A letter heard as a filler word, said alone (owner's test, 13 Dec): "C" typed as "S" / "es", "D" as "The".
    # Only when it is the whole answer, and S is never one of the options.
    if not core and len(toks) == 1 and toks[0] in BARE_LETTER and BARE_LETTER[toks[0]] < len(options):
        return BARE_LETTER[toks[0]]
    if not core and len(toks) >= 2 and toks[-1] == "one" and toks[-2] in ("option", "number", "choice"):
        if not any(token_number(x) is not None for o in options for x in words(o)):
            return 0  # "option one" (when no option is itself a number)
    if core in (["last"], ["last", "one"], ["final", "one"], ["கடைசி"], ["கடைசியது"]):
        return len(options) - 1
    if len(core) >= 3 and core[1] in ("for", "as") and core[0] in LETTERS_EN:
        core = core[:1]  # "D for dog", "B as in ball"
    if len(core) > 1 and set(core[:-1]) <= CHOICE_CORRECTION | set(LETTERS_EN) | set(LETTERS_TA):
        core = core[-1:]  # "no, I mean option A", "B இல்ல அ": the last letter said is the answer
    if len(core) == 1:
        w = core[0].strip("()")
        for table in (LETTERS_EN, LETTERS_TA):
            if w in table and table.index(w) < len(options):
                return table.index(w)
        if w in LETTER_SOUNDS and LETTER_SOUNDS[w] < len(options):
            return LETTER_SOUNDS[w]
        n = ordinal(w) if not re.match(r"^\d", w) else None
        if n is not None and 1 <= n <= len(options):
            return n - 1
        numeric_opts = any(token_number(x) is not None for o in options for x in words(o))
        n = token_number(w)
        if not numeric_opts and n is not None and 1 <= n <= len(options):
            return n - 1  # "option one", "number two", "ஒன்று" when no option is itself a number
    return None


# ---------------------------------------------------------------- provisional marking
MARK_NEG = {"not", "no", "isn", "never", "அல்ல", "இல்ல", "இல்லை", "கிடையாது", "இல்லாத", "இல்லீங்க"}
MARK_IGNORE = {"the", "a", "an", "in", "inside", "of", "is", "it", "its", "s", "called", "answer", "my", "i", "think",
               "degrees", "degree", "celsius", "c", "per", "unit", "units", "டிகிரி", "செல்சியஸ்", "விடை", "பதில்",
               "அது", "தான்", "centigrade", "சென்டிகிரேட்", "ஆகும்", "at", "are", "was"}


TA_CLITICS = ("தான்", "ங்கள்", "ங்க", "ஸ்")


def strip_clitic(w: str) -> str:
    """ஓம்தான் -> ஓம், நூறுங்க -> நூறு, ஓம்ஸ் -> ஓம்: a joined spoken suffix is not part of the word."""
    for suf in TA_CLITICS:
        if w.endswith(suf) and len(w) > len(suf) + 1:
            return w[: -len(suf)]
    return w


def sound_key(w: str) -> str:
    """A rough English sound of one word, for telling a mishearing from a different word: "ice" and "eyes"
    both give "as"; "see" and "sea" both give "sa". Not a dictionary: it folds spellings that sound alike."""
    w = re.sub(r"[^a-z]", "", (w or "").lower())
    if not w:
        return ""
    for a, b in (("ph", "f"), ("ck", "k"), ("wh", "w"), ("kn", "n"), ("gn", "n"), ("wr", "r"), ("mb$", "m"),
                 ("gh", ""), ("(?<=[aeiou])w", ""), ("tch", "ch"), ("dge", "j"), ("c(?=[eiy])", "s"), ("c", "k"), ("q", "k"), ("x", "ks"),
                 ("z", "s"), ("(?<=[^aeiouy])e$", ""), ("(?<=[aeiouy])s$", "s")):
        w = re.sub(a, b, w)
    w = re.sub(r"^y(?=[aeiou])", "j", w)
    w = re.sub(r"[aeiouy]+", "a", w)
    return re.sub(r"(.)\1+", r"\1", w)


def sounds_like(a: str, b: str) -> bool:
    """Two different words that are probably the same word heard wrongly ("ice" for "eyes")."""
    a, b = (a or "").lower(), (b or "").lower()
    if a == b or not a.isalpha() or not b.isalpha() or abs(len(a) - len(b)) > 2:
        return False
    ka, kb = sound_key(a), sound_key(b)
    return len(ka) >= 2 and ka == kb


def _near(w: str, a: str) -> bool:
    """A close spelling of the same word: similar overall AND the same ending, so a different word
    with a shared start ("chloroplasm", "குளோரோபில்" = chlorophyll) is not taken for it."""
    import difflib
    return (len(a) >= 4 and len(w) >= 4 and w[-3:] == a[-3:]
            and difflib.SequenceMatcher(None, w, a).ratio() >= 0.75)


def _mark_blank(ans: str, accept: list):
    """True / False / None (unsure: the teacher looks). Strict on purpose:
    - a negation near the answer ("not chloroplast", "பசுங்கணிகம் அல்ல") is not correct;
    - a number answer must be that whole number ("two hundred" is not "hundred");
    - an accepted word with another candidate ("mitochondria or chloroplast") is unsure;
    - a word that only SOUNDS like an accepted one ("ice" for "eyes") is unsure: the speech engine may
      have misheard, and the teacher can replay what was said."""
    keep = MARK_NEG | MARK_IGNORE | TA_NEG  # negations and units are never shortened
    ws = [w if w in keep else strip_clitic(w) for w in words(ans)]
    if not ws:
        return False
    hits = [a for a in accept if _contains(ws, words(a))]
    if not hits:
        # a close spelling of an accepted word ("க்ளோரோபிளாஸ்ட்", "chloroplst"): the teacher checks
        near = any(_near(w, aw) or sounds_like(w, aw) for w in ws for a in accept for aw in words(a))
        return None if near and not (MARK_NEG & set(ws)) else False
    if MARK_NEG & set(ws):
        return False
    numeric = all(re.fullmatch(r"\d+", w) or w in CARD or w in ("hundred", "thousand", "நூறு", "ஆயிரம்")
                  for a in accept for w in words(a))
    core = [w for w in ws if w not in MARK_IGNORE]
    if numeric:
        if any(core == words(a) for a in accept):
            return True
        said = {token_number(w) for w in ws if token_number(w) is not None}
        if "hundred" in ws or "நூறு" in ws:
            said = (said - {1}) | {100}  # "one hundred" / "hundred" / "நூறு"
        want = set()
        for a in accept:
            for w in words(a):
                want.add(100 if w in ("hundred", "நூறு") else token_number(w))
        want.discard(None)
        if not said or said - want or {"and", "மற்றும்"} & set(ws):
            return False  # a different number ("two hundred", "110", "hundred and ten")
        return None  # the right number with other words ("100 degrees centigrade"): the teacher checks
    covered = set()
    for a in hits:
        aw = words(a)
        for k in range(len(core) - len(aw) + 1):
            if _contains(core[k:k + len(aw)], aw):
                covered |= set(range(k, k + len(aw)))
    extra = [w for i, w in enumerate(core) if i not in covered]
    return True if not extra else None


def mark_objective(paper: dict, answers: list, lang: str = "ta") -> dict:
    """Provisional marks for the objective questions (blanks with accepted answers, choices with a
    correct option). Returns {"per": {index: True/False/None}, "got", "possible", "unsure"}.
    None means "the teacher should look". The teacher confirms everything: this only saves counting."""
    per, got, possible, unsure = {}, 0, 0, 0
    for i, q in enumerate(paper.get("questions", [])):
        ans = " ".join(answers[i]) if i < len(answers) else ""
        if q.get("type") == "blank" and q.get("accept"):
            ok = _mark_blank(ans, q["accept"])
        elif q.get("type") == "choose" and isinstance(q.get("correct"), int):
            opts, alt = option_texts(q, lang)
            ok = bool(ans) and resolve_choice_any(ans, opts, alt) == q["correct"]
        else:
            continue
        per[i] = ok
        possible += q.get("marks", 1)
        got += q.get("marks", 1) if ok else 0
        unsure += 1 if ok is None else 0
    return {"per": per, "got": got, "possible": possible, "unsure": unsure}


def _ta_stem(w: str) -> str:
    """பசுங்கணிகம் -> பசுங்கணிக (drop a final consonant + virama, which case endings replace)."""
    return w[:-2] if w.endswith("\u0BCD") and len(w) > 4 else w


def _contains(ws, term):
    """The accepted term appears in the answer; a Tamil word may carry a case ending
    (பசுங்கணிகத்தில்), so Tamil words match by their start."""
    if not term:
        return False
    for k in range(len(ws) - len(term) + 1):
        if all(a == b or (re.search(r"[\u0B80-\u0BFF]", b) and len(b) > 3 and a.startswith(_ta_stem(b)))
               for a, b in zip(ws[k:k + len(term)], term)):
            return True
    return False


# ---------------------------------------------------------------- audit log integrity
class ReplayError(ValueError):
    pass


def replay(events: list, n_questions: int, utterances: dict, with_uids: bool = False):
    """Rebuild every answer from the audit log, taking the words ONLY from the server's own
    utterance records (never from what the browser claims). Returns (answers, sources) where
    sources holds, for every sentence, the recording it came from. With with_uids=True it returns
    (answers, sources, uids), where uids holds, for every sentence, the utterance it came from.
    Raises ReplayError on any event that is invalid."""
    ans = {i: [] for i in range(n_questions)}
    src = {i: [] for i in range(n_questions)}
    hist = {i: [] for i in range(n_questions)}
    used = set()
    for k, e in enumerate(events):
        if not isinstance(e, dict):
            raise ReplayError(f"event {k} is not an object")
        q, kind = e.get("q"), e.get("type")
        if kind not in ("dictate", "replace", "delete", "insert", "undo", "clear"):
            continue
        if not isinstance(q, int) or isinstance(q, bool) or q not in ans:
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
            so.extend([e["u"]] * len(u["sentences"]))
        elif kind == "replace":
            u, n = utt(), pos("n", 1, len(s))
            s[n - 1], so[n - 1] = " ".join(u["sentences"]), e["u"]
        elif kind == "delete":
            n = pos("n", 1, len(s))
            del s[n - 1]
            del so[n - 1]
        elif kind == "insert":
            u, at = utt(), pos("after", 0, len(s))
            s[at:at] = u["sentences"]
            so[at:at] = [e["u"]] * len(u["sentences"])
        elif kind == "clear":  # the whole answer to this question, to be said again
            s.clear()
            so.clear()
        elif kind == "undo":
            if not hist[q]:
                raise ReplayError(f"event {k}: undo with nothing to undo")
            ans[q], src[q] = hist[q].pop()
    audio = {i: [utterances[u].get("audio") for u in us] for i, us in src.items()}  # src held utterance ids
    return (ans, audio, src) if with_uids else (ans, audio)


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


# ---------------------------------------------------------------- talk written into an answer
# A student can talk to the app and have it written down as an answer sentence ("Did I attend all
# the questions?"). Before submitting, the app asks about such sentences. The rules are
# deliberately narrow: a missed one costs nothing, a wrong flag only costs one yes/no question.
_TALK_STARTS = ("did i ", "have i ", "am i ", "can you ", "could you ", "will you ", "should i ", "do i ",
                "is it time", "how much time", "how many ")
_TALK_META = {"question", "questions", "answer", "answers", "exam", "time", "submit", "minutes", "marks",
              "finish", "done", "me", "you"}
_TALK_TA_META = ("கேள்வி", "பதில்", "நேரம்", "தேர்வு", "முடி", "சப்மிட்")
_TALK_TA_Q = ("என்ன", "எவ்வளவு", "எத்தனை")
_NOT_CONTENT = _TALK_META | {"what", "this", "that", "with", "have", "does", "from", "your", "about", "which",
                             "there", "their", "these", "those", "were", "when", "where", "into", "also"}


def _content_words(s: str) -> set:
    return {w for w in words(s) if len(w) >= 4 and w not in _NOT_CONTENT}


def repeats_question(sentence: str, question: str) -> bool:
    """The sentence shares two or more content words with the question: it is an answer."""
    return bool(question) and len(_content_words(sentence) & _content_words(question)) >= 2


def looks_like_talk(sentence: str, lang: str = "en", question: str = "") -> bool:
    """True if an answer sentence looks like talk to the app rather than answer content.
    Never true for a sentence sharing two or more content words with the question."""
    s = (sentence or "").strip()
    if not s or len(words(s)) > 14:
        return False
    if repeats_question(s, question):
        return False
    if parse_intent(s, "answer"):
        return True
    low = " ".join(words(s))
    toks = set(low.split())
    if any(low.startswith(p) for p in _TALK_STARTS) and toks & _TALK_META:
        return True
    plain = s.rstrip(" ?.!।")
    if re.search(r"[஀-௿]", s) and any(m in s for m in _TALK_TA_META):
        if plain.endswith(("ா", "ஆ")) or any(q in s for q in _TALK_TA_Q):
            return True
    return False
