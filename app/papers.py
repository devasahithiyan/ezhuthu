"""Question papers: loading, and building a paper from text a teacher dictated (e.g. with Wispr Flow).

One question per line (or per paragraph Wispr Flow types). Start the line with the kind of
question and its marks, a colon, then the question. Fields follow, each with its own colon:

    Blank, 1 mark: The gas we breathe in to stay alive is blank. Answer: oxygen, ஆக்சிஜன்
    Choose: Which turns blue litmus red? Options: acid, base, salt, water. Answer: A
    Short, 2 marks: State Ohm's law. Key words: current, voltage, resistance
    Long, 5 marks: What is photosynthesis? Explain its steps.

In Tamil: கோடிட்ட இடம் / தேர்ந்தெடு / சுருக்கமாக / விரிவாக, "2 மதிப்பெண்", and
தேர்வுகள்: / விடை: / முக்கிய சொற்கள்:. In a blank question the word "blank" (கோடிட்ட இடம்)
marks where the blank goes; without it the blank goes at the end.

The older format still works: question text | marks | key term, key term, ...
"""
import hashlib
import json
import re
from pathlib import Path

MAX_QUESTIONS = 40
MAX_LINE = 600
BLANK = "________"


class PaperError(ValueError):
    pass


def slugify(title: str) -> str:
    """ASCII slug; a Tamil-only title gets 'paper-' plus a short hash of the title."""
    s = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:40]
    if not s:
        s = "paper-" + hashlib.sha1(title.encode("utf-8")).hexdigest()[:8]
    return s


# ---------------------------------------------------------------- the dictation grammar
TYPE_WORDS = [  # checked in this order; Tamil words are stems, so spoken endings still match
    ("blank", ("blank", "fill", "கோடிட்ட", "நிரப்பு")),
    ("choose", ("choose", "choice", "mcq", "multiple", "தேர்ந்தெடு", "தேர்வு செய்", "சரியான விடையை")),
    ("long", ("long", "detail", "essay", "விரிவா", "நெடு")),
    ("short", ("short", "brief", "சுருக்க", "சிறு")),
]
DEFAULT_MARKS = {"blank": 1, "choose": 1, "short": 2, "long": 5}
NUM_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
             "nine": 9, "ten": 10, "ஒரு": 1, "ஒன்று": 1, "இரண்டு": 2, "ரெண்டு": 2, "மூன்று": 3,
             "மூணு": 3, "நான்கு": 4, "நாலு": 4, "ஐந்து": 5, "அஞ்சு": 5, "ஆறு": 6, "ஏழு": 7,
             "எட்டு": 8, "ஒன்பது": 9, "பத்து": 10}
MARKS_RE = re.compile(r"(\d{1,3}|" + "|".join(sorted(NUM_WORDS, key=len, reverse=True)) +
                      r")\s*(?:marks?|மதிப்பெண்\w*|மார்க்\w*)", re.I)
FIELDS = {
    "options": r"options?|choices|தேர்வுகள்|விருப்பங்கள்",
    "answer": r"correct answer|answers?|சரியான விடை|விடைகள்|விடை|பதில்",
    "keys": r"key\s*words?|key\s*terms?|keywords|முக்கிய(?:ச்)?\s*சொற்கள்|முக்கிய(?:ச்)?\s*சொல்",
}
FIELD_RE = re.compile(r"(?:^|(?<=[\s.,;!?]))(" + "|".join(f"(?P<{k}>{v})" for k, v in FIELDS.items()) +
                      r")\s*[:：\-–]\s*", re.I)
BLANK_WORD_RE = re.compile(r"_{2,}|\.{3,}|\bblank\b|கோடிட்ட\s*இடம்|கோடிட்ட\s*இடத்தில்|\bdash dash\b", re.I)
LABEL_RE = re.compile(r"^\s*(?:option\s+)?\(?([a-fA-F]|[அஆஇஈஉஊ]|[1-6])\s*[).:]\s+")
TA_LETTERS = "அஆஇஈஉஊ"
SECTION_TITLES = {
    "blank": ("கோடிட்ட இடங்களை நிரப்புக", "Fill in the blanks"),
    "choose": ("சரியான விடையைத் தேர்ந்தெடுத்து எழுதுக", "Choose the correct answer"),
    "short": ("சுருக்கமாக விடையளி", "Answer briefly"),
    "long": ("விரிவாக விடையளி", "Answer in detail"),
}
KIND_EN = {"blank": "Fill in the blank", "choose": "Choose the answer", "short": "Short answer",
           "long": "Long answer"}


def _split_list(s: str, or_words: bool = False) -> list:
    pat = r"\s*(?:,|;|/|\n|\s(?:or|அல்லது)\s)\s*" if or_words else r"\s*(?:,|;|\n)\s*"
    return [x.strip().strip(".").strip() for x in re.split(pat, s or "") if x.strip().strip(".").strip()]


def _header(line: str):
    """(type, marks, rest) if the line starts with a kind of question and/or marks and a colon."""
    m = re.match(r"^\s*([^:：]{1,60})[:：]\s*(.*)$", line, re.S)
    if not m:
        return None
    head = m.group(1).lower()
    if "?" in head or len(head.split()) > 6:  # a question that happens to contain a colon
        return None
    kind = next((k for k, ws in TYPE_WORDS if any(w in head for w in ws)), None)
    mk = MARKS_RE.search(head)
    if kind is None and mk is None:
        return None
    marks = None
    if mk:
        v = mk.group(1).lower()
        marks = int(v) if v.isdigit() else NUM_WORDS[v]
    return kind or "short", marks, m.group(2).strip()


def _fields(body: str) -> tuple:
    """The question text, then the labelled fields that follow it."""
    parts = FIELD_RE.split(body)
    # re.split with groups: [text, whole, g_options, g_answer, g_keys, value, whole, ...]
    n = 1 + len(FIELDS)
    text, out, i = parts[0], {}, 1
    while i < len(parts):
        group = parts[i:i + n]
        value = parts[i + n] if i + n < len(parts) else ""
        name = next(k for k, g in zip(FIELDS, group[1:]) if g)
        if name in out:
            raise PaperError(f"“{group[0]}” is said twice")
        out[name] = value.strip()
        i += n + 1
    return text.strip(), out


def _choice_index(ans: str, options: list):
    a = ans.strip().strip(".").strip()
    m = re.fullmatch(r"(?:option\s+)?\(?([a-fA-F])\)?", a, re.I)
    if m:
        k = "abcdef".index(m.group(1).lower())
        return k if k < len(options) else None
    if len(a) == 1 and a in TA_LETTERS:
        k = TA_LETTERS.index(a)
        return k if k < len(options) else None
    if re.fullmatch(r"[1-6]", a):
        k = int(a) - 1
        return k if k < len(options) else None
    low = [o.casefold() for o in options]
    if a.casefold() in low:
        return low.index(a.casefold())
    return None


def _question(line: str, lang: str, n: int) -> dict:
    where = f"question {n}"
    if "|" in line and not _header(line):  # the older format
        parts = [p.strip() for p in line.split("|")]
        marks = 1
        if len(parts) > 1 and parts[1]:
            if not re.fullmatch(r"\d{1,3}", parts[1]) or not 1 <= int(parts[1]) <= 100:
                raise PaperError(f"{where}: marks must be a whole number from 1 to 100")
            marks = int(parts[1])
        terms = _split_list(parts[2]) if len(parts) > 2 else []
        return {"text": parts[0], "marks": marks, "key_terms": terms[:30]}
    h = _header(line)
    kind, marks, body = h if h else ("short", None, line)
    if marks is not None and not 1 <= marks <= 100:
        raise PaperError(f"{where}: marks must be from 1 to 100")
    text, f = _fields(body)
    if not text:
        raise PaperError(f"{where}: the question itself is missing")
    q = {"type": kind, "marks": marks or DEFAULT_MARKS[kind]}
    if kind == "blank":
        if BLANK_WORD_RE.search(text):
            text = BLANK_WORD_RE.sub(BLANK, text, count=1)
        else:
            text = text.rstrip() + " " + BLANK
        accept = _split_list(f.get("answer", ""), or_words=True)
        if not accept:
            raise PaperError(f"{where}: say the answer for the blank, e.g. “Answer: oxygen”")
        q.update(accept=accept[:20], key_terms=accept[:30])
    elif kind == "choose":
        opts = [LABEL_RE.sub("", o).strip() for o in _split_list(f.get("options", ""))]
        opts = [o for o in opts if o]
        if not 2 <= len(opts) <= 6:
            raise PaperError(f"{where}: give 2 to 6 options, e.g. “Options: acid, base, salt, water”")
        if len({o.casefold() for o in opts}) != len(opts):
            raise PaperError(f"{where}: two options are the same")
        if "answer" not in f:
            raise PaperError(f"{where}: say which option is right, e.g. “Answer: A”")
        k = _choice_index(f["answer"], opts)
        if k is None:
            raise PaperError(f"{where}: the answer “{f['answer']}” is not one of the options")
        q.update(options=[{lang: o} for o in opts], correct=k, key_terms=_split_list(f.get("keys", ""))[:30])
    else:
        if "options" in f:
            raise PaperError(f"{where}: options belong to a “Choose” question")
        q["key_terms"] = _split_list(f.get("keys", ""))[:30]
    q["text"] = re.sub(r"\s+", " ", text).strip()
    return q


def _lines(text: str) -> list:
    out = []
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        line = re.sub(r"^(?:(?:question|q|கேள்வி)\s*)?\d{1,2}\s*[.)]\s+", "", line, flags=re.I)  # "1. ", "Q2) "
        if len(line) > MAX_LINE:
            raise PaperError(f"line too long: {line[:40]}…")
        out.append(line)
    return out


def parse_paper_text(text: str, lang: str = "ta") -> list:
    questions = []
    for line in _lines(text):
        q = _question(line, lang, len(questions) + 1)
        t = q.pop("text")
        q = {"id": f"q{len(questions) + 1}", **q, "text_ta": t if lang == "ta" else "", "text_en": t if lang == "en" else ""}
        questions.append(q)
        if len(questions) > MAX_QUESTIONS:
            raise PaperError(f"at most {MAX_QUESTIONS} questions")
    if not questions:
        raise PaperError("no questions found")
    return questions


def _sections(questions: list) -> list:
    """One section per kind of question, in the order they first appear (as on a board paper)."""
    kinds = []
    for q in questions:
        if q.get("type") and q["type"] not in kinds:
            kinds.append(q["type"])
    if not kinds:
        return []
    secs = []
    for i, k in enumerate(kinds):
        ta, en = SECTION_TITLES[k]
        secs.append({"id": "ABCD"[i], "type": k, "title_ta": f"பகுதி {TA_LETTERS[i]} — {ta}",
                     "title_en": f"Section {'ABCD'[i]} — {en}"})
    by_kind = {s["type"]: s["id"] for s in secs}
    for q in questions:
        if q.get("type"):
            q["section"] = by_kind[q["type"]]
    return secs


def build_paper(title: str, minutes, text: str, lang: str = "ta") -> dict:
    title = (title or "").strip()
    if not title:
        raise PaperError("title is required")
    try:
        minutes = int(minutes) if minutes not in (None, "") else None
    except (TypeError, ValueError):
        raise PaperError("minutes must be a number")
    if minutes is not None and not (1 <= minutes <= 300):
        raise PaperError("minutes must be between 1 and 300")
    questions = parse_paper_text(text, lang)
    paper = {"title": title[:120], "title_en": title[:120] if lang == "en" else "", "minutes": minutes,
             "lang": lang, "questions": questions, "created_by": "teacher", "source": text}
    secs = _sections(questions)
    if secs:
        paper["sections"] = secs
    return paper


def describe(paper: dict) -> list:
    """The paper as the teacher should check it, one line per question (also read by screen readers)."""
    lang = paper.get("lang", "ta")
    out = []
    for i, q in enumerate(paper["questions"], 1):
        kind = KIND_EN.get(q.get("type"), "Answer")
        m = q["marks"]
        line = f"Question {i} · {kind} · {m} mark{'s' if m != 1 else ''}: {q.get('text_' + lang) or q.get('text_ta')}"
        if q.get("type") == "choose":
            opts = [o.get(lang, "") for o in q["options"]]
            line += " Options: " + "; ".join(f"{'ABCDEF'[k]}) {o}" + (" (correct)" if k == q["correct"] else "")
                                             for k, o in enumerate(opts)) + "."
        elif q.get("type") == "blank":
            line += " Accepted answers: " + ", ".join(q["accept"]) + "."
        elif q.get("key_terms"):
            line += " Key words for the teacher: " + ", ".join(q["key_terms"]) + "."
        out.append(line)
    total = sum(q["marks"] for q in paper["questions"])
    out.append(f"{len(paper['questions'])} questions, {total} marks" +
               (f", {paper['minutes']} minutes." if paper.get("minutes") else ", no time limit."))
    return out


def save_new_paper(folder: Path, paper: dict, replace: str | None = None) -> str:
    folder.mkdir(parents=True, exist_ok=True)
    if replace:
        pid = replace
    else:
        base = slugify(paper["title"])
        pid, k = base, 2
        while (folder / f"{pid}.json").exists():
            pid, k = f"{base}-{k}", k + 1
    (folder / f"{pid}.json").write_text(json.dumps(paper, ensure_ascii=False, indent=1), encoding="utf-8")
    return pid
