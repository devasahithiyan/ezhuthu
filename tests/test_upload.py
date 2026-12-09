"""Uploading a question paper that already exists (.docx, a PDF with text, .txt): what it reads, what it
refuses, that nothing is saved, and the two-column options it fixed in import_pasted."""
import re
import time
from pathlib import Path

import pytest

from app import extract
from app.papers import PaperError, import_pasted
from tests import upload_fixtures as F
from tests.test_api import client  # noqa: F401

ROOT = Path(__file__).resolve().parent.parent
OCTET = {"Content-Type": "application/octet-stream"}


def read(data, name="", lang="en"):
    return extract.read_upload(data, name, lang)


def refused(data, message, lang="en", name=""):
    with pytest.raises(PaperError) as e:
        read(data, name, lang)
    assert str(e.value) == message


def types(r):
    return [(q["type"], q["marks"]) for q in r["questions"]]


# ---------------------------------------------------------------- Word
def test_docx_english_numbering_tables_and_two_column_options():
    r = read(F.DOCX_EN, "paper.docx")
    qs = r["questions"]
    assert len(qs) == 6
    assert qs[0]["type"] == "choose" and qs[0]["options"] == ["oxygen", "carbon dioxide", "nitrogen", "hydrogen"]
    assert (qs[1]["type"], qs[1]["marks"]) == ("blank", 1) and qs[1]["text"].startswith("The capital of Tamil Nadu is")
    assert (qs[2]["type"], qs[2]["marks"]) == ("short", 2)
    assert qs[3]["type"] == "choose" and qs[3]["options"] == ["acid", "base", "salt", "water"]
    assert (qs[4]["type"], qs[4]["marks"]) == ("long", 5)
    assert (qs[5]["type"], qs[5]["marks"]) == ("short", 2)
    assert not any(re.search(r"q\.?\s*no|marks", q["text"], re.I) for q in qs)  # the header row is not a question
    assert r["notes"][0].startswith("6 questions were found")
    assert r["file"] == {"name": "paper.docx", "kind": "docx"}


def test_docx_tamil_match_table_and_options_table():
    r = read(F.DOCX_TA, "paper.docx", "ta")
    qs = r["questions"]
    assert qs[0]["type"] == "choose" and qs[0]["options"] == ["H2O", "CO2", "O2", "N2"] and qs[0]["correct"] == 0
    m = qs[4]
    assert m["type"] == "match"
    assert m["left"] == ["கம்பர்", "வள்ளுவர்"] and m["right"] == ["திருக்குறள்", "இராமாயணம்"]
    assert m["correct"] == [1, 0]


# ---------------------------------------------------------------- old Tamil fonts and wrong languages
def test_legacy_tamil_is_refused_not_guessed():
    refused(F.DOCX_BAMINI, extract.LEGACY, "ta")
    refused(F.DOCX_BAMINI, extract.LEGACY, "en")
    refused(F.PDF_BAMINI, extract.LEGACY, "ta")
    refused(F.TXT_CP1252_JUNK, extract.NO_TAMIL, "ta")
    refused(F.PDF_EN, extract.NO_TAMIL, "ta")


def test_english_pdf_under_english():
    r = read(F.PDF_EN, "p.pdf", "en")
    assert len(r["questions"]) == 3
    assert extract.NOTE_PDF in r["notes"]
    assert r["file"]["kind"] == "pdf" and r["file"]["pages"] == 1


def test_tamil_paper_under_english_has_a_note():
    r = read(F.TXT_TA, "p.txt", "en")
    assert extract.NOTE_TAMIL_EN in r["notes"]


# ---------------------------------------------------------------- PDF text
def test_pdf_tamil_text_is_exact_and_visual_order_is_repaired():
    from app import pdf_text
    got = pdf_text.read(F.PDF_TA)["pages"][0].strip().split("\n")
    assert [x.strip() for x in got] == F.TA_LINES
    r = read(F.PDF_TA, "p.pdf", "ta")
    assert extract.NOTE_REORDER not in r["notes"]
    v = read(F.PDF_TA_VISUAL, "p.pdf", "ta")
    assert extract.NOTE_REORDER in v["notes"]
    assert [q["text"] for q in v["questions"]] == [q["text"] for q in r["questions"]]
    raw = pdf_text.read(F.PDF_TA_VISUAL)["pages"][0]
    fixed, moved = extract.reorder_tamil(raw)
    assert moved and [x.strip() for x in fixed.strip().split("\n")] == [__import__("unicodedata").normalize("NFC", x) for x in F.TA_LINES]


def test_valid_tamil_is_never_reordered():
    seen = 0
    texts = re.findall(r"[^\"'\n]*[஀-௿][^\"'\n]*", (ROOT / "tests/test_run_sheet_lines.py").read_text(encoding="utf-8"))
    for p in (ROOT / "data/papers").glob("*.json"):
        texts += re.findall(r"[^\"\n]*[஀-௿][^\"\n]*", p.read_text(encoding="utf-8"))
    for t in texts:
        out, moved = extract.reorder_tamil(t)
        assert not moved and out == t, t
        seen += 1
    assert seen > 50
    big, moved = extract.reorder_tamil("\n".join(texts))
    assert not moved and big == "\n".join(texts)


# ---------------------------------------------------------------- edge cases
def test_pdf_edge_cases(monkeypatch):
    refused(F.PDF_SCANNED, extract.SCANNED)
    refused(F.PDF_BROKEN, extract.DAMAGED.format("PDF"))
    refused(F.PDF_LOCKED, extract.LOCKED)
    r = read(F.PDF_41_PAGES)
    assert extract.NOTE_PAGES in r["notes"] and r["file"]["pages"] == 41
    monkeypatch.setattr(extract, "PDF_TIMEOUT", 0.001)
    refused(F.PDF_EN, extract.PDF_SLOW)


def test_pdf_reader_not_installed(monkeypatch):
    monkeypatch.setattr(extract, "_read_pdf", lambda d: (_ for _ in ()).throw(PaperError(extract.NO_PYPDF)))
    refused(F.PDF_EN, extract.NO_PYPDF)


# ---------------------------------------------------------------- safety
def test_zip_bomb_is_stopped_fast():
    t = time.time()
    refused(F.DOCX_BOMB, extract.ZIP_BIG)
    assert time.time() - t < 3


def test_xml_with_entities_is_refused():
    refused(F.DOCX_DOCTYPE, extract.DAMAGED.format("Word"))


def test_other_files_get_their_own_message():
    refused(b"", extract.EMPTY)
    refused(F.DOC_MAGIC, extract.DOC)
    refused(F.PNG_MAGIC, extract.PICTURE)
    refused(F.ZIP_NOT_DOCX, extract.OTHER)
    refused(b"{\\rtf1 hello}", extract.OTHER)
    refused(b"not a zip at all", extract.DAMAGED.format("Word"), name="paper.docx")
    refused(b"\xff\xfe\x00", extract.DAMAGED.format("text"))
    refused(b"   \n  ", extract.NO_TEXT)
    refused(("x " * 40_000).encode(), extract.TOO_MUCH)


def test_text_encodings():
    assert read(F.TXT_UTF16, "p.txt", "ta")["questions"][0]["text"].startswith("தமிழ்நாட்டின்")
    assert read(b"\xef\xbb\xbf" + F.TXT_TA, "p.txt", "ta")["questions"][1]["marks"] == 2
    assert read(F.TXT_TA, "p.txt", "ta")["questions"][0]["marks"] == 1


# ---------------------------------------------------------------- the API
def test_api_upload_reads_and_saves_nothing(client):
    c, m = client
    papers = c.get("/api/papers").json()
    total = c.get("/api/sessions?limit=1").headers["X-Total-Count"]
    r = c.post("/api/papers/upload?lang=en&name=paper.docx", content=F.DOCX_EN, headers=OCTET)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["file"]["kind"] == "docx" and len(d["questions"]) == 6
    assert c.get("/api/papers").json() == papers
    assert c.get("/api/sessions?limit=1").headers["X-Total-Count"] == total
    assert not list(Path(m.USER_PAPERS).glob("*.json"))


def test_api_errors(client):
    c, m = client
    big = c.post("/api/papers/upload", content=b"a" * (extract.UPLOAD_MAX + 1), headers=OCTET)
    assert big.status_code == 413 and big.json()["detail"] == extract.TOO_BIG
    empty = c.post("/api/papers/upload", content=b"", headers=OCTET)
    assert empty.status_code == 400 and empty.json()["detail"] == extract.EMPTY
    bam = c.post("/api/papers/upload?lang=ta&name=x.docx", content=F.DOCX_BAMINI, headers=OCTET)
    assert bam.status_code == 400 and bam.json()["detail"] == extract.LEGACY
    assert c.post("/api/papers/upload?lang=fr", content=b"1. hi", headers=OCTET).status_code == 422


def test_api_upload_off_with_the_builder(client, monkeypatch):
    c, m = client
    monkeypatch.setattr(m, "PAPER_BUILDER", False)
    assert c.post("/api/papers/upload?lang=en", content=F.DOCX_EN, headers=OCTET).status_code == 403


# ---------------------------------------------------------------- two-column options in a paste
def test_two_column_options_in_a_paste():
    q = "1. Which turns blue litmus red?\n(a) acid (b) base\n(c) salt (d) water"
    for text in (q, q.replace(" (b)", "\t(b)").replace(" (d)", "\t(d)")):
        assert import_pasted(text, "en")["questions"][0]["options"] == ["acid", "base", "salt", "water"]
    ta = import_pasted("1. எது?\n(அ) ஒன்று (ஆ) இரண்டு\n(இ) மூன்று (ஈ) நான்கு", "ta")
    assert ta["questions"][0]["options"] == ["ஒன்று", "இரண்டு", "மூன்று", "நான்கு"]
    r = import_pasted("1. Q\na) Delhi b) Mumbai\nc) Chennai d) Kolkata\n2) What is 2+2?", "en")
    assert len(r["questions"]) == 2 and r["questions"][0]["options"] == ["Delhi", "Mumbai", "Chennai", "Kolkata"]


def test_one_option_per_line_is_unchanged():
    r = import_pasted("1. Pick one\n(a) x\n(b) y (2)\n2. Next q", "en")
    assert len(r["questions"]) == 2
    # Round 51: marks at the end of the last option line are the question's marks.
    assert r["questions"][0]["options"] == ["x", "y"]
    assert r["questions"][0]["marks"] == 2


# ---------------------------------------------------------------- round 50
@pytest.mark.parametrize("data", [F.docx_start(10 ** 12), F.docx_start(10 ** 12, "lowerRoman"),
                                  F.docx_start(10 ** 12, "upperLetter"), F.docx_start(10 ** 30, "lowerLetter"),
                                  F.docx_start(10 ** 12, kind="override"),
                                  F.docx_start(10 ** 12, "lowerRoman", kind="override")])
def test_huge_list_start_returns_at_once(data):
    t = time.time()
    r = read(data, "a.docx")
    assert time.time() - t < 1
    assert len(r["questions"]) == 1


def test_roman_and_letter_formats_are_bounded():
    assert extract._fmt(4, "lowerRoman") == "iv" and extract._fmt(1994, "upperRoman") == "MCMXCIV"
    assert extract._fmt(4000, "upperRoman") == "4000" and extract._fmt(0, "lowerRoman") == "0"
    assert extract._fmt(27, "lowerLetter") == "aa" and extract._fmt(10 ** 40, "lowerLetter")
    assert extract._count("99999999999999") == 10000 and extract._count("-5") == 0 and extract._count("x") == 1


def test_aes_pdf_with_empty_password_is_protected_not_locked():
    pytest.importorskip("pypdf")
    try:
        import cryptography  # noqa: F401
        pytest.skip("cryptography is installed here, so the file can be read")
    except ImportError:
        pass
    refused(F.pdf_aes_copy_protected(), extract.PROTECTED)
    refused(F.PDF_LOCKED, extract.LOCKED)  # a real user password is still "locked"


def test_dependency_error_maps_to_protected(monkeypatch):
    from app import pdf_text
    from pypdf.errors import DependencyError

    class R:
        is_encrypted = True

        def decrypt(self, pw):
            raise DependencyError("cryptography is required")

    monkeypatch.setattr("pypdf.PdfReader", lambda *a, **k: R())
    assert pdf_text.read(b"x")["error"] == "protected"
    monkeypatch.setattr(extract, "_read_pdf", lambda d: (_ for _ in ()).throw(PaperError(extract.PROTECTED)))
    refused(b"%PDF-1.4", extract.PROTECTED)
    assert "protected against copying" in extract.PROTECTED and "Nothing was imported." in extract.PROTECTED


def test_damaged_zip_members_are_damaged_not_a_crash(client):  # noqa: F811
    refused(F.docx_corrupt_deflate(), extract.DAMAGED.format("Word"), name="a.docx")
    refused(F.docx_encrypted_flag(), extract.DAMAGED.format("Word"), name="a.docx")
    c, _ = client
    for data in (F.docx_corrupt_deflate(), F.docx_encrypted_flag()):
        r = c.post("/api/papers/upload?lang=en&name=a.docx", content=data, headers=OCTET)
        assert r.status_code == 400 and "could not be opened" in r.text


def test_moved_text_is_not_read_twice():
    r = read(F.docx_moved(), "a.docx")
    assert [q["text"] for q in r["questions"]].count("Name a river.") == 1
