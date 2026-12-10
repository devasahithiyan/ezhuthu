"""Round 53 K5: random question papers, as a teacher pastes or uploads them, through the importers.

Papers are generated in both languages with the numbering styles 1. / 1) / Q1 / Q.1 / Question 1:, options
(a) / a) / a. / (i) / 1) / அ. one or two to a line, marks "(2)" / "[2 marks]" / "2 marks", blanks "____",
true/false, "Ans:" lines, Na+ / grade B+ endings and "Both (1) and (2)". They go through
papers.import_pasted, papers.parse_paper_text / build_paper, the form round trip, and, as a real .docx and
a real PDF (tests/upload_fixtures.py), through /api/papers/upload.

Seeded (EZHUTHU_SEED, default 53); a failure prints the seed, the case index and repr(input)."""
import unicodedata

import pytest

from app import papers
from app.papers import PaperError
from tests import gen
from tests import upload_fixtures as F
from tests.test_api import client  # noqa: F401

N = 1500
N_FILES = 100
TF = ({"True", "False"}, {"சரி", "தவறு"})


def squash(s):
    return " ".join(unicodedata.normalize("NFC", s).split())


def check_questions(col, i, where, qs, source, upper, notes=None):
    """The invariants every importer result must hold."""
    src = squash(source)
    col.check(1 <= len(qs) <= min(upper, papers.MAX_QUESTIONS) or upper > papers.MAX_QUESTIONS and len(qs) == papers.MAX_QUESTIONS,
              i, where, "question count outside 1..numbered lines", (len(qs), upper))
    for q in qs:
        opts = q.get("options") or []
        col.check(all(isinstance(o, str) and o.strip() for o in opts), i, where, "an option is empty", opts)
        if set(opts) not in TF:  # the True / False pair is added, not read from the paper
            for o in opts:
                col.check(squash(o) in src, i, where, "an option's text is not in the source", o)
        col.check(isinstance(q.get("marks"), int) and not isinstance(q.get("marks"), bool) and q["marks"] >= 0, i, where,
                  "marks are not a whole number >= 0", q.get("marks"))
        col.check(q.get("type") in ("blank", "choose", "short", "long", "match"), i, where, "unknown question type", q.get("type"))
        if q.get("type") == "choose" and len(opts) < 2 and q.get("match") is None:
            # allowed only when the teacher is told ("its options or blank were not found"): the form then
            # refuses to save it until the options are typed (build_paper_from_form: 2 to 6 options)
            k = qs.index(q) + 1
            col.check(any(n.startswith(f"question {k}:") for n in (notes or [])), i, where,
                      "a choose question with fewer than 2 options and no note about it", q)
        col.check(isinstance(q.get("text"), str), i, where, "question text is not a string")
        c = q.get("correct")
        col.check(c is None or q.get("type") == "match" and isinstance(c, list)
                  or isinstance(c, int) and 0 <= c < len(opts), i, where, "correct option out of range", (c, len(opts)))


def test_import_pasted_holds_on_random_papers():
    r = gen.rng("k5")
    col = gen.Collector("K5 import_pasted")
    for i in range(N):
        text, lang, n_true = gen.paper_case(r)
        upper = gen.numbered_lines(text)
        try:
            res = papers.import_pasted(text, lang)
        except Exception as e:  # noqa: BLE001
            col.check(False, i, text, "import_pasted raised", f"{type(e).__name__}: {e}")
            continue
        qs = res["questions"]
        check_questions(col, i, text, qs, text, upper, res["notes"])
        col.check(isinstance(res["notes"], list) and all(isinstance(x, str) for x in res["notes"]), i, text, "notes shape")
        col.check(res["notes"] and res["notes"][0].startswith(f"{len(qs)} question"), i, text, "first note does not state the count",
                  res["notes"][:1])
        col.check(len(qs) == n_true, i, text, "the paper's question count was read wrongly", (len(qs), n_true))
    col.done()


def finish_form(q):
    """What the teacher does in the form after the importer's notes: type the missing answer, mark the
    correct option, drop an option that was typed twice, make a question without options a short one."""
    q = dict(q)
    if q["type"] == "choose":
        seen, opts = set(), []
        for o in q["options"]:
            if squash(o).casefold() not in seen:  # "Both (1)  and (2)" and "Both (1) and (2)" are the same option
                seen.add(squash(o).casefold())
                opts.append(o)
        q["options"] = opts
        if len(opts) < 2:
            q["type"], q["options"] = "short", []
        elif not isinstance(q.get("correct"), int) or q["correct"] >= len(opts):
            q["correct"] = 0
    if q["type"] == "blank" and not q.get("accept"):
        q["accept"] = ["Delhi"]
    return q


def test_form_round_trip_builds_a_finished_import():
    """import_pasted -> the teacher finishes the form -> build_paper_from_form -> describe, for every
    generated paper. A paper whose notes were all dealt with must build, and must read out."""
    r = gen.rng("k5-form")
    col = gen.Collector("K5 form round trip")
    built = 0
    for i in range(N):
        text, lang, _ = gen.paper_case(r)
        try:
            qs = [finish_form(q) for q in papers.import_pasted(text, lang)["questions"]]
            paper = papers.build_paper_from_form("Test paper", 30, qs, lang)
            lines = papers.describe(paper)
            form = papers.form_questions(paper)
        except Exception as e:  # noqa: BLE001
            col.check(False, i, text, "a finished import did not build / describe", f"{type(e).__name__}: {e}")
            continue
        built += 1
        col.check(len(lines) == len(paper["questions"]) + 1, i, text, "describe: one line per question and a total", len(lines))
        col.check(len(form) == len(paper["questions"]), i, text, "form_questions lost a question", (len(form), len(paper["questions"])))
    col.done()
    assert built == N, built


def test_dictated_text_never_raises_anything_but_a_paper_error():
    """The dictation route (one question per line) on the same texts: build_paper -> describe."""
    r = gen.rng("k5-dict")
    col = gen.Collector("K5 dictation")
    built = 0
    for i in range(N):
        text, lang, _ = gen.paper_case(r)
        try:
            paper = papers.build_paper("Test paper", 30, text, lang)
        except PaperError:
            continue
        except Exception as e:  # noqa: BLE001
            col.check(False, i, text, "build_paper raised", f"{type(e).__name__}: {e}")
            continue
        built += 1
        try:
            lines = papers.describe(paper)
        except Exception as e:  # noqa: BLE001
            col.check(False, i, text, "describe raised", f"{type(e).__name__}: {e}")
            continue
        col.check(lines and all(isinstance(x, str) for x in lines), i, text, "describe shape")
    col.done()
    assert built > 30, built


def _post(c, path, **kw):
    return c.post(path, **kw)


def test_pasted_text_through_the_api(client):
    c, _ = client
    r = gen.rng("k5-api")
    col = gen.Collector("K5 /api/papers/parse")
    for i in range(300):
        text, lang, _ = gen.paper_case(r)
        resp = c.post("/api/papers/parse", json={"text": text, "lang": lang, "kind": "paste"})
        col.check(resp.status_code < 500, i, text, "HTTP 5xx", resp.status_code)
        if resp.status_code == 200:
            check_questions(col, i, text, resp.json()["questions"], text, gen.numbered_lines(text), resp.json()["notes"])
        else:
            col.check(resp.status_code == 400, i, text, "an unexpected status", resp.status_code)
    col.done()


def _file_cases(r, kind):
    for _ in range(N_FILES):
        text, lang, _ = gen.paper_case(r)
        text = unicodedata.normalize("NFC", text).replace("\r\n", "\n")
        lines = [ln for ln in text.split("\n") if ln.strip()]
        if kind == "docx":
            yield text, lang, F.docx("".join(F.para(ln) for ln in lines), numbering=False)
        else:
            if lang == "en" and not text.isascii():
                continue  # the plain PDF font is Latin-1; the Tamil font covers the Tamil papers
            font = F.tamil_font("".join(lines)) if lang == "ta" else F.helvetica()
            pages = [lines[k:k + 36] for k in range(0, len(lines), 36)]
            yield text, lang, F.pdf(pages, font)


@pytest.mark.parametrize("kind", ["docx", "pdf"])
def test_uploaded_files_through_the_api(client, kind):
    c, _ = client
    col = gen.Collector(f"K5 upload {kind}")
    ok = 0
    for i, (text, lang, data) in enumerate(_file_cases(gen.rng("k5-" + kind), kind)):
        resp = c.post(f"/api/papers/upload?lang={lang}&name=paper.{kind}", content=data,
                      headers={"Content-Type": "application/octet-stream"})
        col.check(resp.status_code < 500, i, text, "HTTP 5xx", resp.status_code)
        if resp.status_code == 200:
            ok += 1
            j = resp.json()
            check_questions(col, i, text, j["questions"], text, gen.numbered_lines(text), j["notes"])
        else:
            col.check(resp.status_code in (400, 413), i, text, "an unexpected status", resp.status_code)
    col.done()
    assert ok > N_FILES * 0.5, ok


@pytest.mark.slow
def test_import_pasted_holds_on_many_papers():
    r = gen.rng("k5-slow")
    col = gen.Collector("K5 import_pasted big")
    for i in range(20000):
        text, lang, _ = gen.paper_case(r)
        try:
            res = papers.import_pasted(text, lang)
        except Exception as e:  # noqa: BLE001
            col.check(False, i, text, "import_pasted raised", f"{type(e).__name__}: {e}")
            continue
        check_questions(col, i, text, res["questions"], text, gen.numbered_lines(text), res["notes"])
    col.done()
