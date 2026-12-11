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

MAX_QUESTIONS = 60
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
# The kind of question, said at the start of the line (whole words; Tamil stems take spoken endings).
KIND_PHRASES = [
    ("blank", r"fill\s+in\s+the\s+blanks?|fill\s+in\s+the\s+blank|blanks?|கோடிட்ட\s*இட[\w஀-௿]*(?:\s+நிரப்பு[\w஀-௿]*)?|நிரப்பு[\w஀-௿]*"),
    ("choose", r"choose(?:\s+the\s+(?:correct|right)\s+answer)?|multiple\s+choice|mcq|choice|"
               r"சரியான\s+விடையைத்?\s+தேர்ந்தெடு[\w஀-௿]*|தேர்ந்தெடு[\w஀-௿]*|தேர்வு\s+செய்[\w஀-௿]*"),
    ("long", r"long(?:\s+answer|\s+question)?|essay|detailed(?:\s+answer)?|விரிவாக?[\w஀-௿]*|நெடு\s*வினா[\w஀-௿]*"),
    ("short", r"short(?:\s+answer|\s+question)?|brief(?:ly)?|சுருக்கமாக?[\w஀-௿]*|சிறு\s*வினா[\w஀-௿]*"),
]
KIND_RE = "|".join(f"(?P<{k}>{v})" for k, v in KIND_PHRASES)
DEFAULT_MARKS = {"blank": 1, "choose": 1, "short": 2, "long": 5}
NUM_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
             "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
             "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20,
             "ஒரு": 1, "ஒன்று": 1, "இரண்டு": 2, "ரெண்டு": 2, "மூன்று": 3, "மூணு": 3, "நான்கு": 4,
             "நாலு": 4, "ஐந்து": 5, "அஞ்சு": 5, "ஆறு": 6, "ஏழு": 7, "எட்டு": 8, "ஒன்பது": 9,
             "பத்து": 10, "பதினொன்று": 11, "பன்னிரண்டு": 12, "பதிமூன்று": 13, "பதினான்கு": 14,
             "பதினைந்து": 15, "பதினாறு": 16, "பதினேழு": 17, "பதினெட்டு": 18, "பத்தொன்பது": 19, "இருபது": 20}
NUM_RE = r"\d{1,3}(?:[.,]\d+)?|" + "|".join(sorted(NUM_WORDS, key=len, reverse=True))
MARK_WORD = r"marks?|மதிப்பெண்[\w஀-௿]*|மார்க்[\w஀-௿]*"
MARKS_RE = re.compile(rf"(?P<num>{NUM_RE})\s*(?:{MARK_WORD})", re.I)
SEP = r"\s*(?:[:：.,;\-–]\s*)"
# kind [, marks] then a separator (or marks alone): "Blank, 1 mark:", "Blank. one mark.", "Short 2 marks"
HEAD_RE = re.compile(rf"^\s*(?:(?:{KIND_RE})(?:{SEP}|\s+)?(?:(?P<m1>{NUM_RE})\s*(?:{MARK_WORD}))?"
                     rf"|(?P<m2>{NUM_RE})\s*(?:{MARK_WORD})(?:{SEP}|\s+)?(?:{KIND_RE.replace('?P<', '?P<x')})?)"
                     rf"(?P<sep>{SEP})?", re.I)
FIELDS = {
    "options": r"options?|choices|தேர்வுகள்|விருப்பங்கள்|ஆப்ஷன்[\w஀-௿]*",
    "answer": r"correct\s+answer|answers?|சரியான\s+விடை|விடைகள்|விடை|பதில்|ஆன்சர்[\w஀-௿]*",
    "keys": r"key\s*words?|key\s*terms?|keywords|முக்கிய(?:ச்)?\s*சொற்கள்|முக்கிய(?:ச்)?\s*சொல்|கீ\s*வேர்ட்[\w஀-௿]*",
    "model": r"model\s+answer|மாதிரி\s+விடை",
}
FIELD_RE = re.compile(r"(?:^|(?<=[\s.,;!?]))(?:the\s+)?(" + "|".join(f"(?P<{k}>{v})" for k, v in FIELDS.items()) +
                      r")\s*[:：\-–]\s*", re.I)
# "… water. The answer is A" / "Options are …": only right after a full stop or comma, so
# "Which answer is correct?" stays the question
IS_FIELD_RE = re.compile(r"((?:^|[.?!;,])\s*)(?:the\s+)?(" + "|".join(FIELDS.values()) + r")\s+(?:is|are)\s+", re.I)
# a second question on the same line: ". Short, 2 marks: …" (only with a colon, to be safe)
KIND_NC = re.sub(r"\?P<\w+>", "?:", KIND_RE)  # the same, without groups (for re.split)
TA_W = "\\w\u0B80-\u0BFF"  # word characters, Tamil vowel signs included (Python's \\b stops at them)
ORDINALS = (r"first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|"
            r"முதல்|முதலாவது|இரண்டாம்|இரண்டாவது|மூன்றாம்|மூன்றாவது|நான்காம்|நான்காவது|ஐந்தாம்|"
            r"ஐந்தாவது|ஆறாம்|ஆறாவது|ஏழாம்|ஏழாவது|எட்டாம்|எட்டாவது|ஒன்பதாம்|ஒன்பதாவது|பத்தாம்|பத்தாவது")
QNUM_HEAD = (rf"(?:question|q|கேள்வி)\s*(?:number|no\.?|எண்)?\s*(?:\d{{1,2}}|{'|'.join(NUM_WORDS)})(?![{TA_W}])"
             rf"|(?:{ORDINALS})\s*(?:question|கேள்வி)(?![{TA_W}])")
QNUM_RE = re.compile(rf"^(?:(?:{QNUM_HEAD})\s*[.):,\-–]?|\d{{1,2}}\s*[.)])\s+", re.I)
CONNECT = r"(?:(?:and|then|next|மற்றும்|அடுத்து|அடுத்தது)[\s,]+)"
NEXT_Q_RE = re.compile(rf"(?<=[.?!।])\s+(?={CONNECT}?(?:{KIND_NC})(?:(?:[\s,]+(?:{NUM_RE})\s*(?:{MARK_WORD}))?\s*[:：]"
                       rf"|[\s,.]+(?:{NUM_RE})\s*(?:{MARK_WORD})))"
                       rf"|(?<=[.?!।])\s+(?=(?:{QNUM_HEAD})\s*[.):,\-–]?\s)"
                       rf"|\s+(?=\d{{1,2}}\s*[.)]\s+(?:{KIND_NC}))", re.I)
# a question that still runs into the next one: refused, never guessed
EMBED_RE = re.compile(rf"(?<![{TA_W}])(?:(?:{KIND_NC})[\s,]+(?:{NUM_RE})\s*(?:{MARK_WORD})"
                      rf"|(?:{NUM_RE})\s*(?:{MARK_WORD})\s*[:：]|(?:{QNUM_HEAD}))"
                      rf"|(?<=[.?!।]\s)(?:{KIND_NC})\s*[.:：]", re.I)
BLANK_WORD_RE = re.compile(r"_{2,}|\.{3,}|\bblank\b|கோடிட்ட\s*இடம்|கோடிட்ட\s*இடத்தில்|\bdash dash\b", re.I)
LABEL_RE = re.compile(r"^\s*(?:option\s+)?\(?([a-fA-F]|[அஆஇஈஉஊ]|[1-6])\s*[).:]\s+")
TA_LETTERS = "அஆஇஈஉஊஎஏ"
SECTION_TITLES = {
    "blank": ("கோடிட்ட இடங்களை நிரப்புக", "Fill in the blanks"),
    "choose": ("சரியான விடையைத் தேர்ந்தெடுத்து எழுதுக", "Choose the correct answer"),
    "short": ("சுருக்கமாக விடையளி", "Answer briefly"),
    "long": ("விரிவாக விடையளி", "Answer in detail"),
    "match": ("பொருத்துக", "Match the following"),
}
KIND_EN = {"blank": "Fill in the blank", "choose": "Choose the answer", "short": "Short answer",
           "long": "Long answer"}


def _split_list(s: str, or_words: bool = False) -> list:
    pat = r"\s*(?:,|;|/|\n|\s(?:or|அல்லது)\s)\s*" if or_words else r"\s*(?:,|;|\n)\s*"
    out = []
    for x in re.split(pat, s or ""):
        x = re.sub(r"^(?:and|or|மற்றும்)\s+", "", x.strip(), flags=re.I).strip().strip(".").strip()
        if x:
            out.append(x)
    return out


def _marks(v: str, where: str) -> int:
    v = v.lower()
    if re.search(r"[.,]", v):
        raise PaperError(f"{where}: marks must be a whole number (heard “{v}”)")
    return int(v) if v.isdigit() else NUM_WORDS[v]


def _header(line: str, where: str = "question"):
    """(kind, marks, rest) when the line starts with the kind of question and/or its marks."""
    m = HEAD_RE.match(line)
    if not m or not m.group(0).strip():
        return None
    kind = next((k for k, _ in KIND_PHRASES if m.group(k) or m.groupdict().get("x" + k)), None)
    num = m.group("m1") or m.group("m2")
    rest = line[m.end():].strip()
    # a kind word alone must be followed by a separator or marks ("Long ago, …" is not a header)
    if kind and not num and not m.group("sep") and not re.match(rf"^\s*(?:{KIND_RE})\s*[:：.,;\-–]", line, re.I):
        return None
    if not kind and not num:
        return None
    if not rest:
        return None
    return kind or "short", (_marks(num, where) if num else None), rest


def _fields(body: str) -> tuple:
    """The question text, then the labelled fields that follow it."""
    parts = FIELD_RE.split(IS_FIELD_RE.sub(r"\1\2: ", body))
    # re.split with groups: [text, whole, g_options, g_answer, g_keys, g_model, value, whole, ...]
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


def _choice_index(ans: str, options: list, where: str):
    a = re.sub(r"^(?:option|ஆப்ஷன்)\s+", "", ans.strip().strip(".").strip(), flags=re.I).strip("() ")
    by_label = None
    if re.fullmatch(r"[a-fA-F]", a):
        by_label = "abcdef".index(a.lower())
    elif len(a) == 1 and a in TA_LETTERS:
        by_label = TA_LETTERS.index(a)
    elif re.fullmatch(r"[1-6]", a):
        by_label = int(a) - 1
    low = [o.casefold() for o in options]
    by_text = low.index(a.casefold()) if a.casefold() in low else None
    # options that are themselves letters or numbers ("3, 4, 5, 6"): "Answer: 4" means the option "4"
    # (a letter "b" on options "3, 4, 5" is still option B; "4" on them is the option "4")
    if by_text is None and by_label is not None and any(re.fullmatch(r"[A-Fa-f]" if a.isalpha() else r"[\dA-Fa-f]", o.strip())
                                                        for o in options):
        return None  # options that are numbers or letters: "3" must be one of them
    labels_only = all(re.fullmatch(rf"[\dA-Fa-f{TA_LETTERS}]", o.strip()) for o in options)
    if by_text is not None and by_label is not None and by_text != by_label and not labels_only:
        # mixed options ("x, y, a, b"): "a" could mean either; options that are all letters or
        # numbers ("3, 4, 5, 6") always mean the option itself
        raise PaperError(f"{where}: “{a}” could be option number {by_label + 1} or the option “{options[by_text]}”; "
                         "say the option's words")
    k = by_text if by_text is not None else by_label
    return k if k is not None and k < len(options) else None


def _question(line: str, lang: str, n: int) -> dict:
    where = f"question {n}"
    h = _header(line, where)
    if "|" in line and not h:  # the older format
        parts = [p.strip() for p in line.split("|")]
        marks = 1
        if len(parts) > 1 and parts[1]:
            if not re.fullmatch(r"\d{1,3}", parts[1]) or not 1 <= int(parts[1]) <= 100:
                raise PaperError(f"{where}: marks must be a whole number from 1 to 100")
            marks = int(parts[1])
        terms = _split_list(parts[2]) if len(parts) > 2 else []
        return {"text": parts[0], "marks": marks, "key_terms": terms[:30]}
    kind, marks, body = h if h else ("short", None, line)
    if marks is not None and not 1 <= marks <= 100:
        raise PaperError(f"{where}: marks must be from 1 to 100")
    if h is None and re.match(rf"^\s*(?:{MARK_WORD})(?![{TA_W}])", line, re.I):
        raise PaperError(f"{where}: say the number of marks, e.g. “Short, 2 marks: …”")
    if h is None and re.fullmatch(rf"\s*(?:{KIND_NC})(?:[\s,]+(?:{NUM_RE})\s*(?:{MARK_WORD}))?\s*[:：.,;\-–]?\s*",
                                  line, re.I):
        raise PaperError(f"{where}: the question itself is missing")
    text, f = _fields(body)
    for v in (text, *f.values()):
        m = EMBED_RE.search(v)
        if m:
            raise PaperError(f"{where} runs into the next question (at “{v[max(0, m.start() - 15):m.end() + 15].strip()}”). "
                             "Say a full stop and then the next question's kind, e.g. “… Answer: blue. Short, 2 marks: …”")
    if not text:
        raise PaperError(f"{where}: the question itself is missing")
    if re.search(rf"(?<![{TA_W}])(?:{MARK_WORD})(?![{TA_W}])", text.split(":")[0][:40], re.I) and marks is None:
        raise PaperError(f"{where}: I could not hear how many marks; say e.g. “2 marks”")
    q = {"type": kind, "marks": marks or DEFAULT_MARKS[kind]}
    missing_colon = lambda word: re.search(rf"\b{word}\b", text, re.I)
    if kind == "blank":
        if "options" in f:
            raise PaperError(f"{where}: options belong to a “Choose” question; this one is a blank")
        if len(BLANK_WORD_RE.findall(text)) > 1:
            raise PaperError(f"{where}: one blank per question, please; make the second blank its own question")
        if BLANK_WORD_RE.search(text):
            text = BLANK_WORD_RE.sub(BLANK, text, count=1)
        else:
            text = text.rstrip() + " " + BLANK
        accept = _split_list(f.get("answer", ""), or_words=True)
        if any(len(seg.split()) >= 3 for a in accept for seg in re.split(r"[.?!।]\s+", a)[1:]):  # not "Dr. B. R. Ambedkar"
            raise PaperError(f"{where}: the answer for a blank should be only the word(s), e.g. “Answer: oxygen” "
                             f"(heard “{f.get('answer', '')[:60]}”)")
        if not accept:
            hint = " (say a colon after “Answer”)" if missing_colon("answer|விடை") else ""
            raise PaperError(f"{where}: say the answer for the blank, e.g. “Answer: oxygen”{hint}")
        q.update(accept=accept[:20], key_terms=accept[:30])
    elif kind == "choose":
        if "options" not in f:
            hint = " (say a colon after “Options”)" if missing_colon("options?|choices") else ""
            raise PaperError(f"{where}: give the options, e.g. “Options: acid, base, salt, water”{hint}")
        opts = [LABEL_RE.sub("", o).strip() for o in _split_list(f["options"])]
        opts = [o for o in opts if o]
        if not 2 <= len(opts) <= 6:
            raise PaperError(f"{where}: give 2 to 6 options, separated by commas (heard {len(opts)})")
        if len({o.casefold() for o in opts}) != len(opts):
            raise PaperError(f"{where}: two options are the same")
        if "answer" not in f:
            raise PaperError(f"{where}: say which option is right, e.g. “Answer: A”")
        k = _choice_index(f["answer"], opts, where)
        if k is None:
            raise PaperError(f"{where}: the answer “{f['answer']}” is not one of the options")
        q.update(options=[{lang: o} for o in opts], correct=k, key_terms=_split_list(f.get("keys", ""))[:30])
    else:
        if "options" in f:
            raise PaperError(f"{where}: options belong to a “Choose” question")
        q["key_terms"] = _split_list(f.get("keys", ""))[:30]
        model = f.get("model") or f.get("answer")
        if model:
            q["model_answer"] = model[:2000]  # for the teacher only; never sent to the student
    if "model" in f and kind in ("blank", "choose"):
        raise PaperError(f"{where}: a model answer is for short and long questions; use “Answer:”")
    q["text"] = re.sub(r"\s+", " ", text).strip()
    return q


def _lines(text: str) -> list:
    out = []
    for raw in (text or "").splitlines():
        # "1. ", "Q2) ", "Question 3: ", "Question one.", "கேள்வி 4 -" (removed before splitting, so
        # "2. Choose: …" is not cut after "2.")
        for line in NEXT_Q_RE.split(QNUM_RE.sub("", raw.strip())):
            line = QNUM_RE.sub("", line.strip()).strip()
            line = re.sub(rf"^{CONNECT}(?=(?:{KIND_NC}))", "", line, flags=re.I)
            if re.fullmatch(rf"(?:{QNUM_HEAD})\s*[.):,\-–]?|\d{{1,2}}\s*[.)]?", line, re.I):
                continue  # "… blue 2. Blank, 1 mark: …" leaves the number "2." alone
            if not line:
                continue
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


def _skind(q: dict) -> str:
    return "match" if q.get("match") else (q.get("type") or "short")


def _sections(questions: list) -> list:
    """A new section each time the kind of question changes, in the teacher's order."""
    if not any(q.get("type") for q in questions):
        return []
    runs = sum(1 for i, q in enumerate(questions) if i == 0 or _skind(q) != _skind(questions[i - 1]))
    if runs > len(TA_LETTERS):  # kinds alternate a lot: one section per kind instead
        order = list(dict.fromkeys(_skind(q) for q in questions))
        secs = []
        for i, k in enumerate(order):
            ta, en = SECTION_TITLES[k]
            secs.append({"id": "ABCDEFGH"[i], "type": k, "title_ta": f"பகுதி {TA_LETTERS[i]} — {ta}",
                         "title_en": f"Section {'ABCDEFGH'[i]} — {en}"})
        for q in questions:
            q["section"] = "ABCDEFGH"[order.index(_skind(q))]
        return secs
    secs = []
    for q in questions:
        k = _skind(q)
        if not secs or secs[-1]["type"] != k:
            i = len(secs)
            ta, en = SECTION_TITLES[k]
            letter = "ABCDEFGH"[i]
            secs.append({"id": letter, "type": k, "title_ta": f"பகுதி {TA_LETTERS[i]} — {ta}",
                         "title_en": f"Section {letter} — {en}"})
        q["section"] = secs[-1]["id"]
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
        kind = "Match the following" if q.get("match") else KIND_EN.get(q.get("type"), "Answer")
        m = q["marks"]
        line = f"Question {i} · {kind} · {m} mark{'s' if m != 1 else ''}: {q.get('text_' + lang) or q.get('text_ta')}"
        if q.get("type") == "choose":
            opts = [o.get(lang, "") for o in q["options"]]
            line += " Options: " + "; ".join(f"{'ABCDEF'[k]}) {o}" + (" (correct)" if k == q["correct"] else "")
                                             for k, o in enumerate(opts)) + "."
        elif q.get("type") == "blank":
            line += " Accepted answers: " + ", ".join(q["accept"]) + "."
        else:
            if q.get("key_terms"):
                line += " Key words for the teacher: " + ", ".join(q["key_terms"]) + "."
            if q.get("model_answer"):
                line += " Model answer (teacher only): " + q["model_answer"]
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
    tmp = folder / f".{pid}.json.tmp"
    tmp.write_text(json.dumps(paper, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(folder / f"{pid}.json")  # never half-written while an exam is being set up
    return pid


# ---------------------------------------------------------------- the typed form (and pasted papers)
# The teacher page edits a paper as a list of plain questions; dictation and pasted papers are
# turned into the same list first, so a teacher can dictate, paste or type, then correct anything.
FORM_KEYS = ("type", "text", "marks", "options", "correct", "accept", "key_terms", "model_answer")


def _meta(title, minutes):
    title = (title or "").strip()
    if not title:
        raise PaperError("title is required")
    if isinstance(minutes, bool) or not (minutes in (None, "") or isinstance(minutes, int)
                                         or isinstance(minutes, str) and re.fullmatch(r"[0-9]{1,3}", minutes)):
        raise PaperError("minutes must be a number")
    minutes = int(minutes) if minutes not in (None, "") else None
    if minutes is not None and not (1 <= minutes <= 300):
        raise PaperError("minutes must be between 1 and 300")
    return title[:120], minutes


def _clean_list(v, limit: int, where: str = "", what: str = "list") -> list:
    if v is None:
        return []
    if isinstance(v, str):
        v = _split_list(v, or_words=False)
    if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
        raise PaperError(f"{where}: {what} must be words separated by commas")
    out = []
    for x in v:
        x = re.sub(r"\s+", " ", x).strip()
        if x and x.casefold() not in {o.casefold() for o in out}:
            out.append(x[:200])
    return out[:limit]


def form_question(item: dict, lang: str, n: int) -> dict:
    """One typed question, checked the same way as a dictated one. Errors name the question."""
    where = f"question {n}"
    kind = item.get("type")
    if not isinstance(kind, str) or kind not in DEFAULT_MARKS:
        raise PaperError(f"{where}: choose the kind of question")
    if not isinstance(item.get("text") or "", str):
        raise PaperError(f"{where}: the question must be text")
    text = re.sub(r"\s+", " ", item.get("text") or "").strip()
    if not text:
        raise PaperError(f"{where}: the question is empty")
    if len(text) > 2000:
        raise PaperError(f"{where}: the question is too long (at most 2000 characters)")
    marks = item.get("marks")
    if marks in (None, ""):
        marks = DEFAULT_MARKS[kind]
    if isinstance(marks, bool) or not (isinstance(marks, int) or isinstance(marks, str) and re.fullmatch(r"\s*[0-9]{1,3}\s*", marks)):
        raise PaperError(f"{where}: marks must be a whole number")
    marks = int(marks)
    if not 1 <= marks <= 100:
        raise PaperError(f"{where}: marks must be from 1 to 100")
    q = {"type": kind, "marks": marks}
    if kind == "blank":
        n_blanks = len(BLANK_WORD_RE.findall(text))
        if n_blanks > 1:
            raise PaperError(f"{where}: one blank per question, please; make the second blank its own question")
        text = BLANK_WORD_RE.sub(BLANK, text, count=1) if n_blanks else text + " " + BLANK
        accept = _clean_list(item.get("accept"), 20, where, "the accepted answers")
        if not accept:
            raise PaperError(f"{where}: give the answer for the blank (more than one: separate them with commas)")
        from .scribe_core import parse_intent  # (late import: papers stays usable on its own)
        if all(parse_intent(a, "answer") for a in accept):
            raise PaperError(f"{where}: a student cannot say “{accept[0]}” as the answer, because it is also a voice "
                             "command; use another word, add another accepted answer, or make it a choose question")
        q.update(accept=accept, key_terms=accept[:30])
    elif kind == "choose":
        raw = item.get("options") or []
        if not isinstance(raw, list) or not all(isinstance(o, str) for o in raw):
            raise PaperError(f"{where}: the options must be a list of words")
        opts = [re.sub(r"\s+", " ", o).strip()[:300] for o in raw]
        opts = [o for o in opts if o]
        if not 2 <= len(opts) <= 6:
            raise PaperError(f"{where}: give 2 to 6 options (now {len(opts)})")
        if len({o.casefold() for o in opts}) != len(opts):
            raise PaperError(f"{where}: two options are the same")
        k = item.get("correct")
        if not isinstance(k, int) or isinstance(k, bool) or not 0 <= k < len(opts):
            raise PaperError(f"{where}: mark which option is correct")
        q.update(options=[{lang: o} for o in opts], correct=k,
                 key_terms=_clean_list(item.get("key_terms"), 30, where, "the key words"))
    else:
        q["key_terms"] = _clean_list(item.get("key_terms"), 30, where, "the key words")
        model = item.get("model_answer") or ""
        if not isinstance(model, str):
            raise PaperError(f"{where}: the model answer must be text")
        model = model.strip()
        if model:
            q["model_answer"] = model[:2000]  # for the teacher only; never sent to the student
    q["text_ta"], q["text_en"] = (text, "") if lang == "ta" else ("", text)
    return q


MATCH_ASK = {"ta": "பொருத்துக: {left}. இதனுடன் பொருந்துவது எது?", "en": "Match the following: {left}. Which one goes with it?"}


def form_match(item: dict, lang: str, n: int) -> list:
    """Match the following, as one choose question per item on the left (each pair is asked on its own,
    so the student answers it by voice like any other choice; the right column is the options)."""
    where = f"question {n} (match the following)"
    left = _clean_list(item.get("left"), 7, where, "the items on the left")
    raw = item.get("right") or []
    if not isinstance(raw, list) or not all(isinstance(o, str) for o in raw):
        raise PaperError(f"{where}: the items on the right must be a list of words")
    right = [re.sub(r"\s+", " ", o).strip()[:300] for o in raw]
    right = [o for o in right if o]
    if not 2 <= len(left) <= 6:
        raise PaperError(f"{where}: give 2 to 6 items on the left (now {len(left)})")
    if not len(left) <= len(right) <= 6:
        raise PaperError(f"{where}: give {len(left)} to 6 items on the right (now {len(right)})")
    if len({o.casefold() for o in right}) != len(right):
        raise PaperError(f"{where}: two items on the right are the same")
    corr = item.get("correct")
    if not isinstance(corr, list) or len(corr) != len(left):
        raise PaperError(f"{where}: choose the matching item for each item on the left")
    for i, k in enumerate(corr):
        if not isinstance(k, int) or isinstance(k, bool) or not 0 <= k < len(right):
            raise PaperError(f"{where}: choose the matching item for “{left[i]}”")
    if len(set(corr)) != len(corr):
        raise PaperError(f"{where}: two items on the left have the same match")
    marks = item.get("marks")
    if marks in (None, ""):
        marks = 1
    if isinstance(marks, bool) or not (isinstance(marks, int) or isinstance(marks, str) and re.fullmatch(r"\s*[0-9]{1,2}\s*", marks)):
        raise PaperError(f"{where}: marks for each pair must be a whole number")
    marks = int(marks)
    if not 1 <= marks <= 20:
        raise PaperError(f"{where}: marks for each pair must be from 1 to 20")
    instr = item.get("text") if isinstance(item.get("text"), str) else ""
    instr = re.sub(r"\s+", " ", instr).strip()[:300]
    out = []
    plain = re.fullmatch(r"(?:match(?:\s+the\s+following)?|பொருத்துக)\s*[:.]?", instr, re.I)
    for i, l in enumerate(left):
        text = MATCH_ASK.get(lang, MATCH_ASK["en"]).format(left=l)
        if i == 0 and instr and not plain:  # the teacher's instruction is heard once, with the first pair
            text = f"{instr.rstrip(' .:')}. {text}"
        q = {"type": "choose", "marks": marks, "options": [{lang: o} for o in right], "correct": corr[i],
             "key_terms": [], "match": {"group": n, "left": l, "text": instr}}
        q["text_ta"], q["text_en"] = (text, "") if lang == "ta" else ("", text)
        out.append(q)
    return out


def build_paper_from_form(title: str, minutes, items: list, lang: str = "ta") -> dict:
    title, minutes = _meta(title, minutes)
    if not items:
        raise PaperError("add at least one question")
    if len(items) > MAX_QUESTIONS:
        raise PaperError(f"at most {MAX_QUESTIONS} questions")
    questions = []
    for n, it in enumerate(items, 1):
        it = it if isinstance(it, dict) else {}
        qs = form_match(it, lang, n) if it.get("type") == "match" else [form_question(it, lang, n)]
        for q in qs:
            questions.append({"id": f"q{len(questions) + 1}", **q})
    if len(questions) > MAX_QUESTIONS:
        raise PaperError(f"at most {MAX_QUESTIONS} questions (each pair of a match-the-following counts as one)")
    paper = {"title": title, "title_en": title if lang == "en" else "", "minutes": minutes, "lang": lang,
             "questions": questions, "created_by": "teacher"}
    secs = _sections(questions)
    if secs:
        paper["sections"] = secs
    return paper


def form_questions(paper: dict) -> list:
    """A saved (or dictated) paper as the form shows it."""
    lang = paper.get("lang", "ta")
    out = []
    for q in paper.get("questions", []):
        text = q.get("text_" + lang) or q.get("text_ta") or q.get("text_en") or ""
        opts = [o.get(lang) or next(iter(o.values()), "") for o in q.get("options", [])]
        m = q.get("match")
        if isinstance(m, dict):
            prev = out[-1] if out else None
            if prev and prev.get("type") == "match" and prev.get("_group") == m.get("group"):
                prev["left"].append(m.get("left", "")); prev["correct"].append(q.get("correct"))
            else:
                out.append({"type": "match", "_group": m.get("group"), "text": m.get("text", ""),
                            "marks": q.get("marks"), "left": [m.get("left", "")], "right": opts,
                            "correct": [q.get("correct")], "options": [], "accept": [], "key_terms": [],
                            "model_answer": ""})
            continue
        out.append({"type": q.get("type") or "short", "text": text, "marks": q.get("marks"),
                    "options": opts, "correct": q.get("correct"), "accept": q.get("accept", []),
                    "key_terms": [] if q.get("type") == "blank" else q.get("key_terms", []),
                    "model_answer": q.get("model_answer", "")})
    for o in out:
        o.pop("_group", None)
    return out


# A paper pasted from Word: numbered questions, options "(a) … (b) …" / "அ) … ஆ) …" / "(i) (ii)" /
# "1) 2)", marks in brackets, blanks as ____ or ....., section headings ("I. Choose the correct answer.
# 10 x 1 = 10"). Answers are usually not in it: the form then asks for them before saving. Anything it
# cannot be sure of is listed for the teacher; it never quietly merges or drops a question.
P_QSTART = re.compile(r"^\s*(?:(?:q(?:uestion)?|கேள்வி)\s*\.?\s*(?:no\.?|எண்)?\s*)?\(?(\d{1,3})\s*[.)\]:]\s*(.*)$"
                      r"|^\s*(\d{1,2})\s+(?=(?-i:[A-Z])|[\u0B80-\u0BFF])(.*)$"
                      r"|^\s*(?:q(?:uestion)?|கேள்வி)\s*\.?\s*(?:no\.?|எண்)?\s*(\d{1,3})\s+(.*)$", re.I)
P_ANS_INLINE = re.compile(r"\s(?:ans(?:wer)?|விடை)\s*[:.\-–]\s*(\S.*)$", re.I)
ROMAN_L = ["i", "ii", "iii", "iv", "v", "vi"]
P_OPT = re.compile(r"(?:^|\s)\(?([a-fA-F]|[அஆஇஈஉஊ]|(?<=\()(?:iv|vi|v|i{1,3})|[1-6])\s*\)\s*")
P_OPT_LINE = re.compile(r"^\s*\(?([a-fA-F]|[அஆஇஈஉஊ])\s*[.)]\s+")
P_HEAD = re.compile(r"^\s*(?:[IVX]{1,4}\s*[.)]|part\b|section\b|பகுதி)", re.I)
P_MARKS = re.compile(rf"(?:\s(?:in|for))?\s*(?:[\(\[]\s*(\d{{1,3}})\s*(?:(?:{MARK_WORD})\s*)?[\)\]]|(?<![{TA_W}])(\d{{1,3}})\s*(?:{MARK_WORD}))\s*\.?\s*$", re.I)
P_EACH = re.compile(r"(\d{1,3})\s*[x×*]\s*(\d{1,3})\s*=\s*\d{1,4}")
P_ANSWER = re.compile(r"^\s*(?:ans(?:wer)?|விடை)\s*[:.\-–]\s*(.+)$", re.I)
P_BLANK = re.compile(r"_{3,}|\.{4,}|…{2,}")
P_TF = re.compile(r"\(?\s*(?:true\s*(?:/|or)\s*false|சரியா\s*(?:/|அல்லது)?\s*தவறா|சரி\s*/\s*தவறு)\s*\)?\s*\.?\s*$", re.I)
P_PAIR_SEP = re.compile(r"\s+[-–—=:]+\s+|\t+|\s{3,}")
P_PAIR_LAB = re.compile(r"^\(?([a-fA-F]|[அஆஇஈஉஊ]|[1-6])\s*[.)]\s*")
P_PAIR_ANS = re.compile(r"(\d)\s*[-–—:=→>]+\s*\(?([a-fA-F]|[அஆஇஈஉஊ])\)?(?![\w஀-௿])")
P_KIND = [("match", r"match|பொருத்து"), ("tf", r"true\s*(?:/|or)\s*false|சரியா\s*(?:/|அல்லது)?\s*தவறா|சரி\s*(?:/|அல்லது)\s*தவறு"),
          ("blank", r"fill|blank|கோடிட்ட|நிரப்பு"), ("choose", r"choose|correct answer|multiple|mcq|தேர்ந்தெ|தேர்வு செய்"),
          ("long", r"detail|essay|long|விரிவ|நெடு"), ("short", r"brief|short|சுருக்க|சிறு|two or three")]


def _p_kind(line: str):
    return next((k for k, pat in P_KIND if re.search(pat, line, re.I)), None)


def _labels_ok(labels: list) -> bool:
    low = [x.lower() for x in labels]
    n = len(low)
    return n >= 2 and (low == list("abcdef")[:n] or "".join(labels) == TA_LETTERS[:n] or low == ROMAN_L[:n]
                       or low == [str(k) for k in range(1, n + 1)])


P_OPT_SEQ = re.compile(r"(?:^|(?<=\s))\(?([a-fA-F]|[அஆஇஈஉஊ]|(?<=\()(?:iv|vi|v|i{1,3})|[1-6])\s*\)")  # P_OPT, spaces left in place
_SEQ_FAMILIES = [list("abcdef"), list(TA_LETTERS[:6]), ROMAN_L, [str(k) for k in range(1, 7)]]


def _seq_options(line: str, have: int = 0):
    """(lead, options) for labels that go on in order from `have`, where a "(1)" or "(2)" inside an option's
    own text ("(c) Both (1) and (2) (d) iron", "3) Both (1) and (2)   4) iron") breaks the plain split; else None.
    Only a bracketed digit that does not carry the sequence on is kept as option text; any other label out of
    order gives None, so this only adds to what the plain split already reads."""
    ms = list(P_OPT_SEQ.finditer(" " + line))
    if len(ms) < 2:
        return None
    first = ms[0].group(1)
    fam = next((f for f in _SEQ_FAMILIES if have < len(f) and first.lower() == f[have]), None)
    if fam is None:
        return None
    src = " " + line
    lead, opts, cur, pos, k, glued = src[:ms[0].start()], [], None, ms[0].start(), have, False
    for mt in ms:
        lab = mt.group(1).lower()
        if k < len(fam) and lab == fam[k]:
            if cur is not None:
                opts.append(cur + src[pos:mt.start()])
            cur, pos, k = "", mt.end(), k + 1
        elif lab.isdigit() and "(" in mt.group(0) and cur is not None:
            glued = True  # "Both (1) and (2)": the bracketed digit is part of the option
        else:
            return None
    opts.append(cur + src[pos:])
    opts = [o.strip(" ;,") for o in opts]
    if not glued or len(opts) < 2 or any(not o for o in opts):
        return None
    return lead.strip(), opts


def _split_options(text: str):
    """("Which?", ["acid", "base"]) when the text carries labelled options in order, else (text, [])."""
    parts = P_OPT.split(" " + text)
    if len(parts) >= 5 and _labels_ok(parts[1::2]):
        return parts[0].strip(), [p.strip(" ;,") for p in parts[2::2]]
    seq = _seq_options(text)  # "(c) Both (1) and (2)" inside the options (R53-B-5)
    if seq:
        return seq
    return text, []


P_OPT_DOT = re.compile(r"(?:^|\s)\(?([a-fA-F]|[அஆஇஈஉஊ])\s*[.)]\s+")


_OPT_BAD_END = tuple("(+-−–—×÷*/=^<>")


def _more_options(line: str, have: int, digit: bool = False) -> list:
    """Options on a line of their own that go on from the ones already found ("(c) salt (d) water" after
    "(a) acid (b) base"; "(iii) .. (iv) .."; "3) 5 4) 6"; "c. salt d. water"), else []. Only when at least
    two labels carry on in order from the `have` options found so far, so nothing else is split. Digit labels
    ("3) 5 4) 6") only go on from options that are themselves digit-labelled (`digit`), or start a list
    (`have` 0), and a part that is empty or ends in "(" or an operator is a sum, not an option."""
    for pat in (P_OPT, P_OPT_DOT):
        parts = pat.split(" " + line)
        if len(parts) < 5 or parts[0].strip():
            continue
        labels = parts[1::2]
        n = len(labels)
        low = [x.lower() for x in labels]
        digits = low == [str(k) for k in range(have + 1, have + n + 1)]
        if (low == list("abcdef")[have:have + n] or "".join(labels) == TA_LETTERS[have:have + n]
                or (pat is P_OPT and (low == ROMAN_L[have:have + n] or (digits and (digit or have == 0))))):
            opts = [p.strip(" ;,") for p in parts[2::2]]
            if any(not o or (digits and o.endswith(_OPT_BAD_END)) for o in opts):  # Na+, AB+, O-, grade B+ are real options
                continue
            return opts
    seq = _seq_options(line, have)  # "3) Both (1) and (2)   4) iron" (R53-B-4)
    if seq and not seq[0]:
        low0 = P_OPT_SEQ.search(" " + line).group(1).lower()
        if not low0.isdigit() or digit or have == 0:
            return seq[1]
    return []


class _QM:  # P_QSTART's two forms, as (number, rest)
    def __init__(self, m):
        self.m = m

    def group(self, k):
        base = next(b for b in (0, 2, 4) if self.m.group(b + 1) is not None)
        return self.m.group(base + k)


def _qstart(line: str):
    m = P_QSTART.match(line)
    return _QM(m) if m else None


def _pair(line: str):
    """("நூல்", "அ", "கம்பர்") for a line of a match-the-following, else None."""
    parts = P_PAIR_SEP.split(line.strip(), maxsplit=1)
    if len(parts) != 2 or not parts[0].strip() or not parts[1].strip():
        return None
    left, right = parts[0].strip(" .:-"), parts[1].strip()
    lab = P_PAIR_LAB.match(right)
    if lab:
        right = right[lab.end():].strip()
    if not left or not right or len(left) > 150 or len(right) > 150:
        return None
    return left, (lab.group(1) if lab else ""), right


P_QPAREN = re.compile(r"^\s*(?:(?:q(?:uestion)?|கேள்வி)\s*\.?\s*(?:no\.?|எண்)?\s*)?\(?\d{1,3}\s*\)", re.I)
P_DIGIT_OPT = re.compile(r"^\s*\(?([1-6])\s*\)\s*(\S.*)$")


def _digit_option(cur, line: str):
    """The option text of a line "2) nitrogen" that goes on from the options of a question numbered in
    another style ("1. Which gas …?" then "1) oxygen", "2) nitrogen" …), else None. Only under a question that
    reads as a choice (a "?", a blank or a choose heading), with no options of another kind, and never when
    the line is itself a question ("1) What is …?"): sub-questions stay questions."""
    if cur is None or cur.get("qparen", True) or cur["kind"] == "match" or (cur["opts"] and not cur["digit"]):
        return None
    d = P_DIGIT_OPT.match(line)
    if not d or int(d.group(1)) != len(cur["opts"]) + 1:
        return None
    opt = d.group(2).strip()
    body = " ".join(cur["lines"]).strip()
    if (opt.endswith("?") or len(opt) > 150 or _split_options(opt)[1] or _split_options(body)[1]
            or not (cur["kind"] == "choose" or body.endswith("?") or P_BLANK.search(body))):
        return None
    return opt


def import_pasted(text: str, lang: str = "ta") -> dict:
    """Best effort: questions for the form, and a note for each thing the teacher must still check."""
    if len(text or "") > 60_000:
        raise PaperError("the pasted text is too long")
    qs, notes = [], []
    hint = {"kind": None, "marks": None, "any": None}
    cur = None

    def note(msg):
        notes.append(f"question {len(qs) + 1}: {msg}")

    def finish():
        nonlocal cur
        if cur is None:
            return
        back = ""
        if (cur["opts"] and cur["kind"] != "choose" and cur["kind"] != "match"
                and len(_split_options(" ".join(cur["lines"]))[1]) + len(cur["opts"]) < 2):
            back = " ".join(cur["optlines"])  # a lone "A. P. J. Abdul Kalam…" line is text, not an option
            cur["opts"] = []
        body = re.sub(r"[ \t]+", " ", " ".join(cur["lines"])).strip()
        m = P_MARKS.search(body)
        marks, mtail = None, ""
        if m and m.start() > 0:
            marks = int(m.group(1) or m.group(2))
            mtail = m.group(0)
            body = body[:m.start()].strip()
        if back:
            body = re.sub(r"[ \t]+", " ", body + " " + back).strip()
            m = P_MARKS.search(body)
            if marks is None and m and m.start() > 0:
                marks, body = int(m.group(1) or m.group(2)), body[:m.start()].strip()
        if marks is None and cur.get("m0"):
            marks = cur["m0"]
        body, opts = _split_options(body)
        if (opts and not cur["opts"] and mtail and re.fullmatch(r"\s*\(\s*\d{1,3}\s*\)\s*", mtail)
                and re.search(r"\(\s*\d", opts[-1])
                and (opts[-1].split() or [""])[-1].lower() in ("and", "or", "&", "மற்றும்", "அல்லது")):
            opts[-1] = opts[-1] + " " + mtail.strip()  # "(d) Both (1) and (2)" at the end: "(2)" is the option's, not marks
            marks = cur.get("m0")
        opts += cur["opts"]
        if marks is None and opts:  # "(a) newton (b) joule … (d) pascal (1)": the marks are not part of the last option
            mo = P_MARKS.search(opts[-1])
            # only a spaced "(1)" ending the line, and only when no option has another "(digit":
            # "Both (1) and (2)", "f(4)", "2(3)", "Statement (3)" in a list of statements are option text
            if (mo and mo.start() > 0 and mo.group(0)[:1].isspace()
                    and (opts[-1][:mo.start()].split() or [""])[-1].lower() not in ("and", "or", "of", "to", "with", "by", "than", "&")
                    and not any(re.search(r"\(\s*\d", o) for o in opts[:-1] + [opts[-1][:mo.start()]])):
                marks = int(mo.group(1) or mo.group(2))
                opts[-1] = opts[-1][:mo.start()].strip()
        kind = cur["kind"]
        if kind == "match" and len(cur["pairs"]) >= 2:
            pairs = cur["pairs"][:6]
            if len(cur["pairs"]) > 6:
                note("match-the-following has more than 6 pairs; only 6 were kept")
            labs = [lab for _, lab, _ in pairs]
            rights = [r for _, _, r in pairs]
            order = list(range(len(pairs)))
            if all(labs) and _labels_ok(sorted(labs, key=lambda x: ("abcdef" + TA_LETTERS).find(x.lower()))):
                order.sort(key=lambda k: ("abcdef" + TA_LETTERS).find(labs[k].lower()))
            right = [rights[k] for k in order]
            rlabs = [labs[k] for k in order]
            correct = [None] * len(pairs)
            for num, lab in P_PAIR_ANS.findall(cur["answer"] or ""):
                i = int(num) - 1
                if 0 <= i < len(pairs) and lab in rlabs:
                    correct[i] = rlabs.index(lab)
                elif 0 <= i < len(pairs) and lab.lower() in [x.lower() for x in rlabs if x]:
                    correct[i] = [x.lower() if x else x for x in rlabs].index(lab.lower())
            q = {"type": "match", "text": body, "marks": marks or cur["marks"], "left": [l for l, _, _ in pairs],
                 "right": right, "correct": correct, "options": [], "accept": [], "key_terms": [],
                 "model_answer": ""}
            if None in correct:
                note("choose the matching item for each item on the left")
            if q["marks"] is None:
                q["marks"] = 1
                note("check the marks for each pair (1 was guessed)")
            qs.append(q)
            cur = None
            return
        if kind == "match" and _p_kind(body) != "match":
            kind = None  # a question under a match heading that is not itself a match
        if kind == "match":
            kind = "short"
            note("the pairs of this match-the-following were not found; it was kept as one short-answer question. "
                 "Check it, or change it to match the following and type the pairs")
        elif kind == "tf" or P_TF.search(body):
            body = P_TF.sub("", body).strip()
            kind, opts = "choose", (["True", "False"] if lang == "en" else ["சரி", "தவறு"])
        elif len(opts) >= 2:
            kind = "choose"
        elif P_BLANK.search(body):
            kind = "blank"
        elif kind in ("blank", "choose"):
            note("its options or blank were not found; check the kind of question")
        else:
            kind = kind or ("long" if (marks or cur["marks"] or 0) >= 5 else "short")
        if kind == "blank" and len(P_BLANK.findall(body)) > 1:
            note("it has more than one blank; make each blank its own question")
        if len(opts) > 6:
            note("it has more than 6 options; only 6 are allowed")
        q = {"type": kind, "text": P_BLANK.sub(BLANK, body, count=1).strip(), "marks": marks or cur["marks"],
             "options": opts[:6] if kind == "choose" else [], "correct": None, "accept": [], "key_terms": [],
             "model_answer": ""}
        ans = cur["answer"]
        if ans:
            if kind == "choose":
                lab = re.match(r"^\(?([a-fA-F]|[அஆஇஈஉஊ]|[1-6])\s*\)?(?:\s|$)", ans)
                try:
                    q["correct"] = _choice_index(lab.group(1) if lab else ans, q["options"], "")
                except PaperError:
                    pass
            elif kind == "blank":
                q["accept"] = _clean_list(_split_list(ans, or_words=True), 20)
            else:
                q["model_answer"] = ans
        if q["type"] == "blank" and not q["accept"]:
            note("type the answer for the blank")
        elif q["type"] == "choose" and q["correct"] is None:
            note("mark the correct option")
        if q["marks"] is None:
            q["marks"] = DEFAULT_MARKS[q["type"]]
            note(f"check the marks ({q['marks']} was guessed)")
        qs.append(q)
        cur = None

    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        inline = P_ANS_INLINE.search(line)  # "Capital of India? Ans: Delhi": the answer is never read aloud
        if inline and not P_ANSWER.match(line):
            ans_text = inline.group(1).strip()
            mk = P_MARKS.search(ans_text)  # "… Ans: a naming word (2)": the marks belong to the question
            line = line[:inline.start()].strip() + (" " + ans_text[mk.start():].strip() if mk and mk.start() > 0 else "")
            ans_text = ans_text[:mk.start()].strip() if mk and mk.start() > 0 else ans_text
        else:
            inline = None
        a = P_ANSWER.match(line)
        m = _qstart(line)
        if a and cur is not None:
            cur["answer"] = a.group(1).strip()
        elif cur is not None and cur["opts"] and _more_options(line, len(cur["opts"]), cur["digit"]):
            cur["opts"] += _more_options(line, len(cur["opts"]), cur["digit"])  # "(iii) NaCl (iv) H2O" / "3) 5 4) 6" go on from the options before
        elif cur is not None and not cur["opts"] and _more_options(line, 0):
            cur["opts"] += _more_options(line, 0)  # "a. HCl b. NaOH" / "அ. … ஆ. …"
            cur["digit"] = bool(re.match(r"\s*\(?\d", line))
            cur["optlines"].append(line)
        elif cur is not None and not cur["opts"] and _split_options(line)[1] and not _split_options(line)[0]:
            cur["opts"] += _split_options(line)[1]  # "1) 3 2) 4 3) 5" / "(i) one (ii) two": options, not a question
            cur["digit"] = bool(re.match(r"\s*\(?\d", line))
            cur["optlines"].append(line)
        elif cur is not None and P_OPT_LINE.match(line) and not P_HEAD.match(line):
            have = len(cur["opts"]) or len(_split_options(" ".join(cur["lines"]))[1])  # options may be in the question line
            qdig = bool(re.search(r"(?:^|\s)\(?1\s*\)", " ".join(cur["lines"])))
            cur["opts"] += _more_options(line, have, cur["digit"] or (not cur["opts"] and qdig)) or [P_OPT_LINE.sub("", line).strip()]
            cur["optlines"].append(line)
        elif (cur is not None and not m and not cur["opts"] and not _p_kind(line)
              and re.match(r"\s*(?:iv|vi|v|i{1,3})\s*\)\s*\S", line)):
            mm = P_MARKS.search(cur["lines"][0])  # "1. Answer the following. (5)" then "i) …": the marks stay the question's
            if mm and mm.start() > 0 and not cur.get("m0"):
                cur["m0"] = int(mm.group(1) or mm.group(2))
                cur["lines"][0] = cur["lines"][0][:mm.start()].strip()
            cur["lines"].append(line)  # "i) is used here…": a lower-case roman item is text, not a heading (headings are "I." / "II)")
        elif P_HEAD.match(line) and not m or (cur is None and not m):
            finish()
            k = _p_kind(line)
            e = P_EACH.search(line)
            hint = {"kind": k, "marks": int(e.group(2)) if e else None,
                    "any": re.search(r"\bany\s+\w+|ஏதேனும்", line, re.I)}
            if hint["any"]:
                notes.append(f"the heading “{line[:140]}” lets students choose questions; every question will be "
                             "asked, so tell students which ones to answer")
        elif cur is not None and cur["kind"] == "match" and _pair(m.group(2) if m else line):
            cur["pairs"].append(_pair(m.group(2) if m else line))  # "1. நூல் - அ. கம்பர்"
        elif m and _digit_option(cur, line):
            cur["opts"].append(_digit_option(cur, line))  # "1. Which gas?" then "1) oxygen" "2) nitrogen" (R53-B-3)
            cur["digit"] = True
            cur["optlines"].append(line)
        elif m:
            finish()
            k = _p_kind(m.group(2))
            cur = {"lines": [m.group(2)], "opts": [], "optlines": [], "digit": False, "pairs": [], "answer": "", "number": m.group(1),
                   "kind": "match" if k == "match" and len(m.group(2)) < 80 else hint["kind"], "marks": hint["marks"],
                   "qparen": bool(P_QPAREN.match(line))}
        else:
            cur["lines"].append(line)
        if inline and cur is not None and not a:
            cur["answer"] = ans_text
    finish()
    if not qs:  # no numbers at all: one question per line
        for line in (text or "").splitlines():
            if line.strip() and not (P_HEAD.match(line) and (P_EACH.search(line) or _p_kind(line))):  # a heading
                cur = {"lines": [line.strip()], "opts": [], "optlines": [], "digit": False, "pairs": [], "kind": None, "marks": None, "answer": "",
                       "number": None}
                finish()
    if not qs:
        raise PaperError("no questions found in the pasted text")
    if len(qs) > MAX_QUESTIONS:
        notes.insert(0, f"the paper has {len(qs)} questions; only the first {MAX_QUESTIONS} were kept (at most "
                        f"{MAX_QUESTIONS} per paper): make a second paper for the rest")
        qs = qs[:MAX_QUESTIONS]
    n = len(qs)
    notes.insert(0, f"{n} question{'' if n == 1 else 's'} {'was' if n == 1 else 'were'} found: check that your paper has {n} too")
    return {"questions": qs, "notes": notes}
