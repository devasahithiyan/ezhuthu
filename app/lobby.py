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


# Wispr Flow sometimes guesses a short spoken name is Hindi and types it in Devanagari ("देवा"):
# read it the same way, as Latin letters (owner's check-in, 12 Dec).
_DV_CONS = {"क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "n", "च": "ch", "छ": "chh", "ज": "j", "झ": "jh",
            "ञ": "n", "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n", "त": "t", "थ": "th", "द": "d",
            "ध": "dh", "न": "n", "प": "p", "फ": "ph", "ब": "b", "भ": "bh", "म": "m", "य": "y", "र": "r",
            "ल": "l", "ळ": "l", "व": "v", "श": "sh", "ष": "sh", "स": "s", "ह": "h", "ज़": "z", "फ़": "f",
            "ड़": "r", "ढ़": "rh", "क़": "k", "ख़": "kh", "ग़": "g"}
_DV_VOWELS = {"अ": "a", "आ": "aa", "इ": "i", "ई": "ee", "उ": "u", "ऊ": "oo", "ऋ": "ri", "ए": "e", "ऐ": "ai",
              "ओ": "o", "औ": "au", "ऑ": "o"}
_DV_SIGNS = {"ा": "aa", "ि": "i", "ी": "ee", "ु": "u", "ू": "oo", "ृ": "ri", "े": "e", "ै": "ai", "ो": "o",
             "ौ": "au", "ॉ": "o", "्": ""}
_DV_MARKS = {"ं": "n", "ँ": "n", "ः": "h", "़": ""}
_DV_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
_DEVA = re.compile(r"[ऀ-ॿ]")


def devanagari_to_latin(s: str) -> str:
    """'देवा' -> 'Deva', 'मीना' -> 'Meena'. A final inherent 'a' is dropped as Hindi speakers do,
    except after a long-vowel ending."""
    s = unicodedata.normalize("NFC", s or "").translate(_DV_DIGITS)
    for k in ("ज़", "फ़", "ड़", "ढ़", "क़", "ख़", "ग़"):  # nukta forms as one letter
        s = s.replace(unicodedata.normalize("NFD", k), k)
    out, i = [], 0
    while i < len(s):
        c = s[i]
        two = s[i:i + 2]
        cons = _DV_CONS.get(two) if two in _DV_CONS else _DV_CONS.get(c)
        step = 2 if two in _DV_CONS else 1
        if cons is not None:
            nxt = s[i + step] if i + step < len(s) else ""
            if nxt in _DV_SIGNS:
                out.append(cons + _DV_SIGNS[nxt])
                i += step + 1
                continue
            end = not nxt or not _DEVA.match(nxt) or nxt in _DV_MARKS and (i + step + 1 >= len(s) or not _DEVA.match(s[i + step + 1]))
            out.append(cons if end and out else cons + "a")
        elif c in _DV_VOWELS:
            out.append(_DV_VOWELS[c])
        elif c in _DV_MARKS:
            out.append(_DV_MARKS[c])
        elif c in _DV_SIGNS:
            pass
        else:
            out.append(c)
        i += step
    t = re.sub(r"aa\b", "a", "".join(out))  # names are written "Deva", "Meena", not "Devaa"
    return re.sub(r"[a-z]+", lambda m: m.group(0)[0].upper() + m.group(0)[1:], t)


_FOLD = [("th", "t"), ("dh", "d"), ("sh", "s"), ("ch", "s"), ("zh", "l"), ("ph", "p"), ("bh", "b"),
         ("kh", "k"), ("gh", "g"), ("ks", "s"), ("aa", "a"), ("ee", "i"), ("ii", "i"), ("oo", "u"), ("uu", "u"),
         ("ai", "i"), ("au", "u")]
_CHARS = str.maketrans({"d": "t", "b": "p", "g": "k", "c": "k", "q": "k", "x": "s", "z": "s", "w": "v",
                        "y": "i", "e": "i", "o": "u", "j": "s", "h": ""})


def sound_key(s: str) -> str:
    """'Meena', 'meena', 'மீனா' -> 'mina'. Letters only; the spellings that sound alike become one."""
    t = tamil_to_latin(devanagari_to_latin(s)).lower()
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

_HI_LEAD = re.compile(r"^\s*(?:(?:नमस्ते|हेलो|हाय)[\s,.।]+)?(?:मेरा\s+नाम|मैं|मेरा\s+रोल\s+नंबर|रोल\s+नंबर)[\s,:.।-]*")
_HI_TAIL = re.compile(r"[\s,.!?।]*(?:है|हूँ|हूं|हैं)?[\s,.!?।]*$")


def clean_said(said: str) -> str:
    """What is left of 'My name is Meena.' / 'என் பெயர் மீனா தான்': the name or the number."""
    t = unicodedata.normalize("NFC", re.sub(r"\s+", " ", said or "")).strip()
    if _DEVA.search(t):  # Hindi script: "मेरा नाम देवा है" -> "देवा" -> "Deva"
        t = _HI_LEAD.sub("", t)
        t = _HI_TAIL.sub("", t).strip(" ,.;:-–'\"।")
        t = devanagari_to_latin(t)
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
    if re.fullmatch(r"\d{1,12}", s):  # roll number only (13 Dec): no name
        return "", s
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


# ---------------------------------------------------------------- roll number only (13 Dec)
# The owner's decision: students check in with their roll number only, never a name. Wispr Flow
# usually types digits ("12"), but may write the number in words ("twelve", "one two",
# "பன்னிரண்டு") or in Tamil or Devanagari digits.
_EN_UNITS = {"zero": 0, "oh": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
             "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
             "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19}
_EN_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
_TA_NUM = {"பூஜ்யம்": 0, "சுழியம்": 0, "ஒன்று": 1, "ஒண்ணு": 1, "இரண்டு": 2, "ரெண்டு": 2, "மூன்று": 3, "மூணு": 3,
           "நான்கு": 4, "நாலு": 4, "ஐந்து": 5, "அஞ்சு": 5, "ஆறு": 6, "ஏழு": 7, "எட்டு": 8, "ஒன்பது": 9,
           "பத்து": 10, "பதினொன்று": 11, "பன்னிரண்டு": 12, "பதிமூன்று": 13, "பதினான்கு": 14, "பதினைந்து": 15,
           "பதினாறு": 16, "பதினேழு": 17, "பதினெட்டு": 18, "பத்தொன்பது": 19, "இருபது": 20}
_ROLL_WORDS = re.compile(r"\b(?:roll|number|no|my|is|it|its|it's|i|am|the|sir|madam|please)\b|"
                         r"பதிவு|எண்|என்|என்னுடைய|நம்பர்|ரோல்|நான்|தான்|ங்க", re.I)


def roll_in(said: str) -> str | None:
    """The roll number in what was said, as plain digits ("12"), or None when there is none.
    "Roll number 12", "௧௨", "twelve", "one two", "twenty one" and "பன்னிரண்டு" all give "12"/"21"."""
    t = unicodedata.normalize("NFC", said or "").translate(_TA_DIGITS)
    if _DEVA.search(t):
        t = devanagari_to_latin(t)
    digits = re.findall(r"\d+", t)
    if digits:
        return str(int(digits[0])) if len(digits) == 1 else str(int("".join(digits))) if all(len(d) == 1 for d in digits) else str(int(digits[0]))
    words = [w for w in re.split(r"[\s,.\-–!?]+", _ROLL_WORDS.sub(" ", t.lower())) if w]
    if not words:
        return None
    vals = []
    for w in words:
        if w in _EN_UNITS:
            vals.append(("u", _EN_UNITS[w]))
        elif w in _EN_TENS:
            vals.append(("t", _EN_TENS[w]))
        elif w in _TA_NUM:
            vals.append(("u" if _TA_NUM[w] < 10 else "n", _TA_NUM[w]))
        else:
            return None  # a word that is not a number: a name or talk, not a roll number
    if all(k == "u" for k, _ in vals):  # "one two" = 12
        return str(int("".join(str(v) for _, v in vals)))
    if len(vals) == 1:
        return str(vals[0][1])
    if len(vals) == 2 and vals[0][0] == "t" and vals[1][0] == "u" and vals[1][1] < 10:  # "twenty one"
        return str(vals[0][1] + vals[1][1])
    return None


def roster_by_roll(roll: str, roster: list) -> str | None:
    """The one class-list entry carrying this roll number ("12" finds "12", "Meena (12)", "12 Meena")."""
    hits = [e for e in roster if roll in [str(int(x)) for x in numbers_in(e)]]
    return hits[0] if len(hits) == 1 else None
