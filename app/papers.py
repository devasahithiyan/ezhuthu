"""Question papers: loading, and building a paper from text a teacher dictated (e.g. with Wispr Flow).

Builder format, one question per line:
    question text | marks | key term, key term, ...
Marks and key terms are optional. Blank lines are ignored.
"""
import hashlib
import json
import re
from pathlib import Path

MAX_QUESTIONS = 40
MAX_LINE = 600


class PaperError(ValueError):
    pass


def slugify(title: str) -> str:
    """ASCII slug; a Tamil-only title gets 'paper-' plus a short hash of the title."""
    s = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:40]
    if not s:
        s = "paper-" + hashlib.sha1(title.encode("utf-8")).hexdigest()[:8]
    return s


def parse_paper_text(text: str, lang: str = "ta") -> list:
    questions = []
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        if len(line) > MAX_LINE:
            raise PaperError(f"line too long: {line[:40]}…")
        parts = [p.strip() for p in line.split("|")]
        q = parts[0]
        if not q:
            continue
        marks = 1
        if len(parts) > 1 and parts[1]:
            if not re.fullmatch(r"\d{1,3}", parts[1]) or not 1 <= int(parts[1]) <= 100:
                raise PaperError(f"marks must be a whole number from 1 to 100: {line[:60]}")
            marks = int(parts[1])
        terms = [t.strip() for t in parts[2].split(",") if t.strip()] if len(parts) > 2 else []
        questions.append({"id": f"q{len(questions) + 1}", "text_ta": q if lang == "ta" else "",
                          "text_en": q if lang == "en" else "",
                          "marks": marks, "key_terms": terms[:30]})
    if not questions:
        raise PaperError("no questions found")
    if len(questions) > MAX_QUESTIONS:
        raise PaperError(f"at most {MAX_QUESTIONS} questions")
    return questions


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
    return {"title": title[:120], "title_en": title[:120] if lang == "en" else "", "minutes": minutes,
            "lang": lang, "questions": parse_paper_text(text, lang), "created_by": "teacher"}


def save_new_paper(folder: Path, paper: dict) -> str:
    base = slugify(paper["title"])
    pid, k = base, 2
    while (folder / f"{pid}.json").exists():
        pid, k = f"{base}-{k}", k + 1
    (folder / f"{pid}.json").write_text(json.dumps(paper, ensure_ascii=False, indent=1), encoding="utf-8")
    return pid
