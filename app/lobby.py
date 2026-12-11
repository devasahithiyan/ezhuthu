"""Check-in for the exam list (round 56): finds the student a teacher listed, from the name or roll
number they say.

Wispr Flow types what the student says, so a name can arrive in Tamil script ("மீனா") while the
teacher typed it in English letters ("Meena"), or the other way round. Both are turned into the same
rough sound key (Tamil letters spelled out in Latin, then the spellings that sound alike folded
together) and compared. A roll number, when the student says one, must match exactly.

Pure functions only: no files, no network, so every case can be tested directly.
"""
import difflib
import re
import unicodedata

# ---------------------------------------------------------------- Tamil letters in Latin, roughly
_CONS = {"க": "k", "ங": "n", "ச": "s", "ஞ": "n", "ட": "t", "ண": "n", "த": "t", "ந": "n", "ப": "p", "ம": "m",
         "ய": "y", "ர": "r", "ல": "l", "வ": "v", "ழ": "l", "ள": "l", "ற": "r", "ன": "n", "ஜ": "j", "ஷ": "s",
         "ஸ": "s", "ஹ": "h"}
_VOWELS = {"அ": "a", "ஆ": "aa", "இ": "i", "ஈ": "ii", "உ": "u", "ஊ": "uu", "எ": "e", "ஏ": "ee", "ஐ": "ai",
           "ஒ": "o", "ஓ": "oo", "ஔ": "au"}
_SIGNS = {"ா": "aa", "ி": "i", "ீ": "ii", "ு": "u", "ூ": "uu", "ெ": "e", "ே": "ee", "ை": "ai", "ொ": "o",
          "ோ": "oo", "ௌ": "au", "்": ""}
_TA_DIGITS = str.maketrans("௦௧௨௩௪௫௬௭௮௯", "0123456789")


def tamil_to_latin(s: str) -> str:
    s = unicodedata.normalize("NFC", s or "")
    out = []
    i = 0
    while i < len(s):
        c = s[i]
        if c in _CONS:
            nxt = s[i + 1] if i + 1 < len(s) else ""
            if nxt in _SIGNS:
                out.append(_CONS[c] + _SIGNS[nxt])
                i += 2
                continue
            out.append(_CONS[c] + "a")
        elif c in _VOWELS:
            out.append(_VOWELS[c])
        elif c in _SIGNS:
            pass  # a stray sign
        else:
            out.append(c)
        i += 1
    return "".join(out)


_FOLD = [("th", "t"), ("dh", "d"), ("sh", "s"), ("ch", "s"), ("zh", "l"), ("ph", "p"), ("bh", "b"),
         ("kh", "k"), ("gh", "g"), ("ks", "s"), ("aa", "a"), ("ee", "i"), ("ii", "i"), ("oo", "u"), ("uu", "u"),
         ("ai", "i"), ("au", "u")]
_CHARS = str.maketrans({"d": "t", "b": "p", "g": "k", "c": "k", "q": "k", "x": "s", "z": "s", "w": "v",
                        "y": "i", "e": "i", "o": "u", "j": "s", "h": ""})


def sound_key(s: str) -> str:
    """'Meena', 'meena', 'மீனா' -> 'mina'. Letters only; the spellings that sound alike become one."""
    t = tamil_to_latin(s).lower()
    t = unicodedata.normalize("NFKD", t)
    t = re.sub(r"[^a-z]", "", t)
    for a, b in _FOLD:
        t = t.replace(a, b)
    t = t.translate(_CHARS)
    return re.sub(r"(.)\1+", r"\1", t)


# ---------------------------------------------------------------- what the student said
_LEAD = re.compile(
    r"^\s*(?:(?:hi|hello|ok|okay|so|um+|uh+)[\s,.]+)*"
    r"(?:my\s+name\s+is|my\s+name's|name\s*(?:is|:)?|i\s+am|i'm|im|this\s+is|it\s+is|it's|"
    r"my\s+roll\s+(?:number|no\.?)\s+is|roll\s+(?:number|no\.?)\s*(?:is|:)?|number|"
    r"என்\s*(?:பெயர்|பேர்|பெயரு|பேரு)|என்னுடைய\s*(?:பெயர்|பேர்)|நான்|ரோல்\s*(?:நம்பர்|எண்)|பதிவு\s*எண்)"
    r"(?:[\s,:.-]+|$)", re.I)
_TAIL = re.compile(r"[\s,.!?।]*(?:தான்|ங்க|ங்கள்|please|sir|madam|ma'am|miss)?[\s,.!?।]*$", re.I)


def clean_said(said: str) -> str:
    """What is left of 'My name is Meena.' / 'என் பெயர் மீனா தான்': the name or the number."""
    t = unicodedata.normalize("NFC", re.sub(r"\s+", " ", said or "")).strip()
    for _ in range(2):  # "Hello, I am, my name is Meena"
        t = _LEAD.sub("", t, count=1)
    t = _TAIL.sub("", t).strip(" ,.;:-–'\"")
    return t[:74]


def numbers_in(s: str) -> list:
    return re.findall(r"\d+", (s or "").translate(_TA_DIGITS))


def _name_part(entry: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[\d()\[\],.:#-]+", " ", entry)).strip()


def match_roster(said: str, roster: list) -> str | None:
    """The one entry of the teacher's list the student means, or None.

    A number said must equal a number in exactly one entry ("12" finds "12 Meena" and "Meena (12)").
    Otherwise the name: an exact match first, then the closest sound key, when it is close enough and
    clearly closer than the next best (two similar names never get picked by a guess)."""
    t = clean_said(said)
    if not t or not roster:
        return None
    nums = numbers_in(t)
    if nums:
        n = str(int(nums[0]))
        hits = [e for e in roster if n in [str(int(x)) for x in numbers_in(e)]]
        if len(hits) == 1:
            return hits[0]
        if hits:
            return None
        if not _name_part(t):
            return None  # only a number, and nobody has it
    name = _name_part(t).casefold()
    exact = [e for e in roster if _name_part(e).casefold() == name or e.strip().casefold() == t.casefold()]
    if len(exact) == 1:
        return exact[0]
    key = sound_key(name)
    if len(key) < 2:
        return None
    scored = []
    for e in roster:
        ek = sound_key(_name_part(e))
        if not ek:
            continue
        r = difflib.SequenceMatcher(None, key, ek).ratio()
        # a first name alone ("Meena" for "Meena K") counts as the whole name
        first = sound_key(_name_part(e).split(" ")[0]) if " " in _name_part(e) else ""
        if first:
            r = max(r, difflib.SequenceMatcher(None, key, first).ratio() - 0.02)
        scored.append((r, e))
    if not scored:
        return None
    scored.sort(key=lambda x: -x[0])
    best, who = scored[0]
    second = scored[1][0] if len(scored) > 1 else 0.0
    if best >= 0.75 and best - second >= 0.08:
        return who
    return None


def same_student(a: str, b: str) -> bool:
    return re.sub(r"\s+", " ", a or "").strip().casefold() == re.sub(r"\s+", " ", b or "").strip().casefold()


# ---------------------------------------------------------------- name and roll number (round 57)
# A teacher writes a roll number in a class list the way they like: "12 Kavin", "12. Kavin", "Kavin (12)",
# "Kavin, 12", "Kavin - 21CS045", "Kavin roll no 12". The answer paper shows the name and the roll
# number apart. Two students with one name get "Kumar (2)" from the class list itself: that "(2)" is
# not a roll number.
_ROLL = r"(?:roll\s*(?:no\.?|number|num)?\s*[:.#]?\s*)?([A-Za-z]{0,4}\d[A-Za-z0-9/-]{0,15})"
_HAS_LETTER = re.compile(r"[^\W\d_]")
_ROLL_FORMS = [
    ("lead", re.compile(rf"^{_ROLL}(?:\s*[.):,–-]\s*|\s+)(.+)$", re.I)),
    ("paren", re.compile(rf"^(.+?)\s*[(\[]\s*{_ROLL}\s*[)\]]$", re.I)),
    ("sep", re.compile(rf"^(.+?)\s*[,:–-]\s*{_ROLL}$", re.I)),
    ("tail", re.compile(r"^(.+?)\s+(?:roll\s*(?:no\.?|number|num)?\s*[:.#]?\s*)?(\d{1,8})$", re.I)),
]


def split_roll(entry: str, others=(), paren: bool = True) -> tuple:
    """(name, roll number) of one class-list entry; roll is "" when it has none. others: the rest of the
    class list, so that "Kumar (2)" next to "Kumar" stays a name."""
    s = re.sub(r"\s+", " ", entry or "").strip()
    for kind, rx in _ROLL_FORMS:
        if kind == "paren" and not paren:
            continue
        m = rx.match(s)
        if not m:
            continue
        roll, name = (m.group(1), m.group(2)) if kind == "lead" else (m.group(2), m.group(1))
        name = name.strip(" ,.-–:")
        if not _HAS_LETTER.search(name) or len(name) < 2:
            continue
        if kind == "lead" and re.match(r"^[^\W\d_](?:\s|$)", name):
            continue  # "10 A Meena": a class and section, not a roll number
        if kind == "paren" and any(same_student(o, name) for o in others if not same_student(o, s)):
            return s, ""  # the class list's own "(2)" for a second student of that name
        return name, roll
    return s, ""
