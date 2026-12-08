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
    if by_text is None and by_label is not None and any(re.fullmatch(r"[\dA-Fa-f]", o.strip()) for o in options):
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


def _sections(questions: list) -> list:
    """A new section each time the kind of question changes, in the teacher's order."""
    if not any(q.get("type") for q in questions):
        return []
    runs = sum(1 for i, q in enumerate(questions) if i == 0 or q.get("type") != questions[i - 1].get("type"))
    if runs > len(TA_LETTERS):  # kinds alternate a lot: one section per kind instead
        order = list(dict.fromkeys(q.get("type") or "short" for q in questions))
        secs = []
        for i, k in enumerate(order):
            ta, en = SECTION_TITLES[k]
            secs.append({"id": "ABCDEFGH"[i], "type": k, "title_ta": f"பகுதி {TA_LETTERS[i]} — {ta}",
                         "title_en": f"Section {'ABCDEFGH'[i]} — {en}"})
        for q in questions:
            q["section"] = "ABCDEFGH"[order.index(q.get("type") or "short")]
        return secs
    secs = []
    for q in questions:
        k = q.get("type") or "short"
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
        kind = KIND_EN.get(q.get("type"), "Answer")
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
