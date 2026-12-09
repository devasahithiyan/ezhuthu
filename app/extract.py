"""A question paper the teacher already has (.docx, a PDF with text in it, .txt), read into text and handed
to papers.import_pasted, exactly like a pasted paper. Nothing is saved and the file is never written to disk.

Anything that cannot be read honestly is refused with a plain message (a picture, a scan, an old Tamil
font): a wrong guess would be read aloud to a blind student."""
import io
import json
import re
import subprocess
import sys
import threading
import unicodedata
import zipfile
import zlib
from pathlib import Path
from xml.etree import ElementTree as ET

from .papers import PaperError, import_pasted

APP = Path(__file__).resolve().parent
UPLOAD_MAX = 10 * 1024 * 1024
MAX_PDF_PAGES = 40
MAX_TEXT = 60_000
PDF_TIMEOUT = 20
DOCX_XML_MAX = 20 * 1024 * 1024
DOCX_SMALL_MAX = 5 * 1024 * 1024
DOCX_MEMBERS = 3000
_PDF_SLOTS = threading.BoundedSemaphore(2)

TOO_BIG = "The file is larger than 10 MB. Upload only the question paper, or paste the questions."
EMPTY = "The file is empty."
DOC = ("This is an old Word file (.doc). In Word, choose File › Save As › Word Document (.docx), then upload "
       "the new file.")
PICTURE = ("This is a picture, not a document. Ezhuthu cannot read pictures of text. Upload the Word file (.docx), "
           "a PDF made from it, or a .txt file, or paste the questions.")
OTHER = "Ezhuthu can read Word (.docx), PDF and text (.txt) files. Save the paper as one of these, or paste the questions."
DAMAGED = ("This file could not be opened: it may be damaged, or not really a {} file. Open it on this computer and "
           "save it again, or paste the questions.")
ZIP_BIG = ("This Word file holds far more text than a question paper, so it was not opened. Save the paper on its own "
           "and upload that, or paste the questions.")
PROTECTED = ("This PDF is protected against copying, so Ezhuthu cannot read its text. Open it and save or print it "
             "as a new PDF (or upload the Word file it was made from), or paste the questions. Nothing was imported.")
LOCKED = "This PDF is locked with a password. Save an unlocked copy, or paste the questions."
PDF_SLOW = "Reading this PDF took too long, so it was stopped. Paste the questions instead."
NO_PYPDF = ("PDF reading is not installed on this computer (run: pip install -r requirements.txt). Upload the Word "
            "file instead, or paste the questions.")
SCANNED = ("This PDF has no text in it, only pictures of the pages (it was scanned or photographed). Ezhuthu cannot "
           "read pictures of text. Type the questions in the form, or upload the Word file the paper was made from. "
           "Nothing was imported.")
NO_TEXT = "No text was found in this file. Nothing was imported."
LEGACY = ("This file's Tamil is typed in an old Tamil font (such as Bamini, TAM or TAB), so it comes out as English "
          "letters that make no sense. Ezhuthu cannot convert old fonts. Ask for a copy typed in a Unicode Tamil font "
          "(such as Latha, Nirmala UI or Vijaya) and upload that, or paste the questions from it. Nothing was imported.")
NO_TAMIL = ("This file has no Tamil letters. If the paper is in Tamil, it was typed in an old Tamil font (such as "
            "Bamini), which Ezhuthu cannot read: upload or paste a Unicode copy instead. If the paper is in English, "
            "choose English as the language of the questions above, then upload it again. Nothing was imported.")
UNREADABLE = ("The letters in this PDF cannot be read: the file does not say which letters its font draws. Upload the "
              "Word file the paper was made from, or paste the questions. Nothing was imported.")
TOO_MUCH = ("The file has more than 60,000 letters of text, more than one question paper. Upload only the question "
            "paper.")
NO_QUESTIONS = "No questions were found in this file. Nothing was imported."

NOTE_PDF = "This was read from a PDF: check the wording of each question against the paper."
NOTE_REORDER = ("The Tamil letters in this PDF were stored out of order and were put back in order: check the Tamil "
                "spelling of each question.")
NOTE_PAGES = "Only the first 40 pages of the PDF were read."
NOTE_PICTURES = ("This file has pictures or equations. Pictures cannot be read aloud and were left out, and equations "
                 "were kept as plain text: check the questions that use them.")
NOTE_TAMIL_EN = ("Most of this paper is in Tamil, but English is chosen as the language of the questions. If the paper "
                 "is in Tamil, choose Tamil above and upload it again.")

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
M = "http://schemas.openxmlformats.org/officeDocument/2006/math"
MC = "http://schemas.openxmlformats.org/markup-compatibility/2006"


def _w(tag):
    return f"{{{W}}}{tag}"


# ---------------------------------------------------------------- what kind of file
def _sniff(data: bytes, name: str) -> str:
    if data.startswith(b"%PDF-"):
        return "pdf"
    if data.startswith(b"PK\x03\x04"):
        return "zip"
    if data.startswith(b"\xD0\xCF\x11\xE0"):
        return "doc"
    if data.startswith(b"{\\rtf"):
        return "rtf"
    head = data[:16]
    if (head.startswith(b"\x89PNG") or head.startswith(b"\xff\xd8\xff") or head.startswith(b"GIF8")
            or (head[:4] == b"RIFF" and data[8:12] == b"WEBP")
            or (data[4:8] == b"ftyp" and data[8:12] in (b"heic", b"heix", b"hevc", b"mif1", b"msf1", b"avif"))):
        return "picture"
    ext = name.lower().rsplit(".", 1)[-1] if "." in name else ""
    return "damaged-" + ext if ext in ("docx", "pdf") else "text"


def _decode(data: bytes) -> str:
    if data.startswith(b"\xef\xbb\xbf"):
        return data.decode("utf-8-sig", errors="replace")
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return data.decode("utf-16")
        except UnicodeDecodeError:
            raise PaperError(DAMAGED.format("text"))
    if b"\x00" in data:
        raise PaperError(DAMAGED.format("text"))
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")  # old Windows text


# ---------------------------------------------------------------- .docx
def _member(z, name, limit):
    with z.open(name) as f:
        d = f.read(limit + 1)
    if len(d) > limit:
        raise PaperError(ZIP_BIG)
    return d


def _xml(raw: bytes):
    if re.search(rb"<!\s*(?:DOCTYPE|ENTITY)", raw, re.I):
        raise PaperError(DAMAGED.format("Word"))
    return ET.fromstring(raw)


def _fmt(n: int, kind: str) -> str:
    if kind in ("lowerLetter", "upperLetter"):
        if n <= 0:
            return str(n)
        s, k = "", n
        while k > 0:
            k, r = divmod(k - 1, 26)
            s = chr(97 + r) + s
        return s.upper() if kind == "upperLetter" else s
    if kind in ("lowerRoman", "upperRoman"):
        if not 0 < n < 4000:
            return str(n)
        out = ""
        for v, sym in ((1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"), (90, "xc"), (50, "l"),
                       (40, "xl"), (10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i")):
            while n >= v:
                out += sym
                n -= v
        return out.upper() if kind == "upperRoman" else out
    return str(n)


def _val(e, tag="val"):
    return e.get(_w(tag)) if e is not None else None


def _int(s, default=0):
    try:
        return int(s)
    except (TypeError, ValueError):
        return default


def _count(s, default=1):
    """A list start value: kept inside 0..10000, so a hostile file cannot ask for a huge number."""
    return max(0, min(10000, _int(s, default)))


class _Numbering:
    """Word keeps "1." and "(a)" as numbering, not as text: count them again here."""

    def __init__(self, root):
        self.abstract, self.nums = {}, {}
        if root is not None:
            for a in root.findall(_w("abstractNum")):
                lv = {}
                for l in a.findall(_w("lvl")):
                    lv[_int(l.get(_w("ilvl")))] = (_val(l.find(_w("numFmt"))) or "decimal",
                                                   _val(l.find(_w("lvlText"))) or "",
                                                   _count(_val(l.find(_w("start"))), 1))
                self.abstract[a.get(_w("abstractNumId"))] = lv
            for n in root.findall(_w("num")):
                over = {}
                for o in n.findall(_w("lvlOverride")):
                    s = o.find(_w("startOverride"))
                    if s is not None:
                        over[_int(o.get(_w("ilvl")))] = _count(_val(s), 1)
                self.nums[n.get(_w("numId"))] = (_val(n.find(_w("abstractNumId"))), over)
        self.count, self.used = {}, set()

    def label(self, num_id, ilvl) -> str:
        if num_id not in self.nums:
            return ""
        abs_id, over = self.nums[num_id]
        levels = self.abstract.get(abs_id, {})
        fmt, text, start = levels.get(ilvl, ("decimal", "%" + str(ilvl + 1) + ".", 1))
        st = self.count.setdefault(abs_id, {})
        for k in [k for k in st if k > ilvl]:
            del st[k]  # going up a level starts the deeper ones again
        if (num_id, ilvl) not in self.used and ilvl in over:
            st[ilvl] = over[ilvl]
        elif ilvl in st:
            st[ilvl] += 1
        else:
            st[ilvl] = start
        self.used.add((num_id, ilvl))
        if fmt in ("bullet", "none"):
            return ""

        def fill(m):
            k = int(m.group(1)) - 1
            f, _, s = levels.get(k, ("decimal", "", 1))
            return _fmt(st.get(k, s), f if f not in ("bullet", "none") else "decimal")

        return re.sub(r"%([1-9])", fill, text).strip()


HEADER_CELL = re.compile(r"^(q\.?\s*no\.?|s\.?\s*no\.?|no\.?|questions?|marks?|வ\.?\s*எண்|கேள்வி(கள்)?|"
                         r"மதிப்பெண்(கள்)?)$", re.I)


class _Docx:
    def __init__(self, document, numbering, styles):
        self.root = document
        self.num = _Numbering(numbering)
        self.style_num = {}
        self.fonts = set()
        for tree in (document, styles):
            if tree is None:
                continue
            for e in tree.iter(_w("rFonts")):
                for a in ("ascii", "hAnsi", "cs"):
                    if e.get(_w(a)):
                        self.fonts.add(e.get(_w(a)))
        if styles is not None:
            for s in styles.findall(_w("style")):
                npr = s.find(f"{_w('pPr')}/{_w('numPr')}")
                if npr is not None and _val(npr.find(_w("numId"))):
                    self.style_num[s.get(_w("styleId"))] = (_val(npr.find(_w("numId"))),
                                                           _int(_val(npr.find(_w("ilvl")))))
        self.pictures = any(e.tag in (_w("drawing"), _w("pict"), _w("object"), f"{{{M}}}oMath")
                            for e in document.iter())

    def run_text(self, el) -> str:
        out = []
        for c in el:
            t = c.tag
            if t in (_w("t"), f"{{{M}}}t"):
                out.append(c.text or "")
            elif t == _w("tab"):
                out.append("\t")
            elif t in (_w("br"), _w("cr")):
                out.append("\n")
            elif t in (f"{{{MC}}}Fallback", _w("delText"), _w("instrText"), _w("del"),
                     _w("moveFrom")):
                continue
            else:
                out.append(self.run_text(c))
        return "".join(out)

    def paragraph(self, p) -> str:
        text = self.run_text(p)
        ppr = p.find(_w("pPr"))
        num_id = ilvl = None
        if ppr is not None:
            npr = ppr.find(_w("numPr"))
            if npr is not None and _val(npr.find(_w("numId"))) is not None:
                num_id, ilvl = _val(npr.find(_w("numId"))), _int(_val(npr.find(_w("ilvl"))))
            elif _val(ppr.find(_w("pStyle"))) in self.style_num:
                num_id, ilvl = self.style_num[_val(ppr.find(_w("pStyle")))]
        if num_id not in (None, "0"):
            label = self.num.label(num_id, ilvl)
            if label and text.strip():
                text = label + " " + text.lstrip()
        return text

    def blocks(self, parent) -> list:
        lines = []
        for c in parent:
            t = c.tag
            if t == _w("p"):
                lines.extend(self.paragraph(c).split("\n"))
            elif t == _w("tbl"):
                lines.extend(self.table(c))
            elif t == _w("sdt"):
                content = c.find(_w("sdtContent"))
                if content is not None:
                    lines.extend(self.blocks(content))
            elif t == f"{{{MC}}}AlternateContent":
                choice = c.find(f"{{{MC}}}Choice")
                if choice is not None:
                    lines.extend(self.blocks(choice))
            elif t in (_w("ins"), _w("customXml"), _w("smartTag")):
                lines.extend(self.blocks(c))
        return lines

    def table(self, tbl) -> list:
        lines = []
        for row in tbl.findall(_w("tr")):
            cells = []
            for tc in row.findall(_w("tc")):
                cells.append(re.sub(r"\s+", " ", " ".join(self.blocks(tc))).strip())
            if sum(bool(HEADER_CELL.match(c)) for c in cells) >= 2:
                continue
            nonempty = [c for c in cells if c]
            if not nonempty:
                continue
            if re.fullmatch(r"\d{1,3}\.?", cells[0]):
                rest = [c for c in cells[1:] if c]
                marks = ""
                if len(cells) >= 3 and re.fullmatch(r"\d{1,2}", cells[-1]):
                    marks = f" ({cells[-1]})"
                    rest = [c for c in cells[1:-1] if c]
                lines.append(cells[0].rstrip(".") + ". " + "\t".join(rest) + marks)
            else:
                lines.append("\t".join(nonempty))
        return lines


def _read_docx(data: bytes):
    """(text, fonts, has_pictures) of a Word file."""
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
        names = z.namelist()
        if len(names) > DOCX_MEMBERS:
            raise PaperError(ZIP_BIG)
        document = _xml(_member(z, "word/document.xml", DOCX_XML_MAX))
        numbering = _xml(_member(z, "word/numbering.xml", DOCX_SMALL_MAX)) if "word/numbering.xml" in names else None
        styles = _xml(_member(z, "word/styles.xml", DOCX_SMALL_MAX)) if "word/styles.xml" in names else None
        body = document.find(_w("body"))
        d = _Docx(document, numbering, styles)
        lines = d.blocks(body if body is not None else document)
        return "\n".join(lines), sorted(d.fonts), d.pictures
    except PaperError:
        raise
    except (zipfile.BadZipFile, ET.ParseError, KeyError, RecursionError, ValueError, OSError, NotImplementedError,
            zlib.error, RuntimeError, EOFError):
        raise PaperError(DAMAGED.format("Word"))


# ---------------------------------------------------------------- PDF
def _read_pdf(data: bytes) -> dict:
    try:
        with _PDF_SLOTS:
            p = subprocess.run([sys.executable, "-I", str(APP / "pdf_text.py")], input=data, capture_output=True,
                               timeout=PDF_TIMEOUT)
    except subprocess.TimeoutExpired:
        raise PaperError(PDF_SLOW)
    except OSError:
        raise PaperError(DAMAGED.format("PDF"))
    try:
        if p.returncode != 0:
            raise ValueError
        r = json.loads(p.stdout.decode("utf-8"))
        if not isinstance(r.get("pages"), list):
            raise ValueError
    except ValueError:
        raise PaperError(DAMAGED.format("PDF"))
    if r.get("error") == "no_pypdf":
        raise PaperError(NO_PYPDF)
    if r.get("error") == "protected":
        raise PaperError(PROTECTED)
    if r.get("error") == "encrypted":
        raise PaperError(LOCKED)
    if r.get("error"):
        raise PaperError(DAMAGED.format("PDF"))
    return r


PREBASE = "ெேை"
PULLI = "்"


def _consonant(ch: str) -> bool:
    return "க" <= ch <= "ஹ"


def reorder_tamil(text: str):
    """Word-made PDFs often keep the vowel signs e, ee, ai in front of their consonant (the order they are
    drawn in). Unicode wants them after. Decided for the whole document, so valid Tamil is never touched."""
    signs = [i for i, ch in enumerate(text) if ch in PREBASE]
    bad = [i for i in signs if i == 0 or not _consonant(text[i - 1])]
    if len(bad) < 2 or len(bad) < 0.10 * len(signs):
        return text, False
    out, i, n = [], 0, len(text)
    while i < n:
        ch = text[i]
        if ch in PREBASE and i + 1 < n and _consonant(text[i + 1]):
            k = i + 2
            if i == 0 or text[i - 1] != PULLI:  # a whole syllable such as க்ஷ takes the sign after all of it
                while k + 1 < n and text[k] == PULLI and _consonant(text[k + 1]):
                    k += 2
            out.append(text[i + 1:k] + ch)
            i = k
        else:
            out.append(ch)
            i += 1
    return unicodedata.normalize("NFC", "".join(out)), True


# ---------------------------------------------------------------- is it really Tamil?
LEGACY_FONT = re.compile(r"bamini|baamini|^tam[-_ ]|^tab[-_ ]|^tscu?[-_ ]|vanavil|kalaham|elango|shree-tam|suntommy", re.I)
EN_JUNK = re.compile(r"[A-Za-z][;\\\[\]{}|^`~][A-Za-z]")


def legacy(text: str, fonts, lang: str):
    """None when the text can be trusted, else the message that refuses it."""
    ta = len(re.findall("[஀-௿]", text))
    latin = len(re.findall("[A-Za-z]", text))
    pua = len(re.findall("[-]", text))
    l1 = len(re.findall("[À-ÿ]", text))
    if ta > 0 and ta >= 0.3 * (ta + latin):
        return None
    if any(LEGACY_FONT.search(f) for f in fonts):
        return LEGACY
    if lang == "ta" and latin + pua + l1 >= 40 and ta < 0.1 * (ta + latin + pua + l1):
        return NO_TAMIL
    if pua > 20 and pua >= 0.1 * (ta + latin + pua):
        return UNREADABLE
    if lang == "en":
        tokens = [t for t in text.split() if re.search("[A-Za-z]", t)]
        if len(tokens) >= 10:
            bad = sum(bool(EN_JUNK.search(t)) or bool(re.search(r"[A-Za-z];$", t)) for t in tokens)
            if bad >= 0.2 * len(tokens):
                return LEGACY
    return None


# ---------------------------------------------------------------- the one entry point
def read_upload(data: bytes, name: str, lang: str) -> dict:
    name = name or ""
    if not data:
        raise PaperError(EMPTY)
    if len(data) > UPLOAD_MAX:
        raise PaperError(TOO_BIG)
    kind = _sniff(data, name)
    notes, fonts, pages, pictures = [], [], None, False
    if kind == "pdf":
        r = _read_pdf(data)
        text = "\n".join(r["pages"])
        fonts, pages = r["fonts"], r["total"]
        if len(text) > MAX_TEXT:
            raise PaperError(TOO_MUCH)
        if not text.strip():
            raise PaperError(SCANNED)
        text, moved = reorder_tamil(text)
        notes.append(NOTE_PDF)
        if moved:
            notes.append(NOTE_REORDER)
        if r["total"] > MAX_PDF_PAGES:
            notes.append(NOTE_PAGES)
    elif kind == "zip":
        try:
            names = zipfile.ZipFile(io.BytesIO(data)).namelist()
        except zipfile.BadZipFile:
            raise PaperError(DAMAGED.format("Word"))
        if "word/document.xml" not in names:
            raise PaperError(OTHER)
        kind = "docx"
        text, fonts, pictures = _read_docx(data)
        if pictures:
            notes.append(NOTE_PICTURES)
    elif kind == "doc":
        raise PaperError(DOC)
    elif kind == "picture":
        raise PaperError(PICTURE)
    elif kind == "rtf":
        raise PaperError(OTHER)
    elif kind.startswith("damaged-"):
        raise PaperError(DAMAGED.format("Word" if kind.endswith("docx") else "PDF"))
    else:
        kind = "txt"
        text = _decode(data)
    if kind != "pdf":
        if len(text) > MAX_TEXT:
            raise PaperError(TOO_MUCH)
        if not text.strip():
            raise PaperError(NO_TEXT)
    msg = legacy(text, fonts, lang)
    if msg:
        raise PaperError(msg)
    if lang == "en":
        ta = len(re.findall("[஀-௿]", text))
        if ta and ta > len(re.findall("[A-Za-z]", text)):
            notes.append(NOTE_TAMIL_EN)
    try:
        r = import_pasted(text, lang)
    except PaperError:
        raise PaperError(NO_QUESTIONS)
    r["notes"][1:1] = notes  # right after "N questions were found"
    f = {"name": name[:120], "kind": kind}
    if pages is not None:
        f["pages"] = pages
    return {"questions": r["questions"], "notes": r["notes"], "file": f}
