"""Question papers in every file type, built in memory at test time (no binary fixtures in the repo).

docx(): a Word file with real auto-numbering, tables and split runs, as Word makes them.
pdf(): a minimal PDF writer (standard library only) with a plain font or a Tamil Identity-H font whose
glyphs are mapped back to Unicode by a ToUnicode table, which is what Word and LibreOffice write."""
import io
import unicodedata
import zipfile
from xml.sax.saxutils import escape

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


# ---------------------------------------------------------------- .docx
def _run(text, font=None):
    rpr = f'<w:rPr><w:rFonts w:ascii="{font}" w:hAnsi="{font}" w:cs="{font}"/></w:rPr>' if font else ""
    return f'<w:r>{rpr}<w:t xml:space="preserve">{escape(text)}</w:t></w:r>'


def para(text, num=None, font=None):
    """One paragraph. num=(numId, level) makes it an auto-numbered one. The text is cut in two runs in the
    middle of a word, as Word does after an edit."""
    ppr = f'<w:pPr><w:numPr><w:ilvl w:val="{num[1]}"/><w:numId w:val="{num[0]}"/></w:numPr></w:pPr>' if num else ""
    k = len(text) // 2
    runs = _run(text[:k], font) + _run(text[k:], font) if text else ""
    return f"<w:p>{ppr}{runs}</w:p>"


def table(rows, font=None):
    out = ["<w:tbl><w:tblPr/>"]
    for row in rows:
        out.append("<w:tr>" + "".join(f"<w:tc>{para(c, font=font)}</w:tc>" for c in row) + "</w:tr>")
    out.append("</w:tbl>")
    return "".join(out)


NUMBERING = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:numbering xmlns:w="{W_NS}">
<w:abstractNum w:abstractNumId="0">
<w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="decimal"/><w:lvlText w:val="%1."/></w:lvl>
<w:lvl w:ilvl="1"><w:start w:val="1"/><w:numFmt w:val="lowerLetter"/><w:lvlText w:val="(%2)"/></w:lvl>
</w:abstractNum>
<w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num>
</w:numbering>"""


def docx(body_xml, numbering=True, styles_font=None, document_xml=None):
    doc = document_xml or (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                           f'<w:document xmlns:w="{W_NS}"><w:body>{body_xml}</w:body></w:document>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/'
                   'package/2006/content-types"><Default Extension="xml" ContentType="application/xml"/></Types>')
        z.writestr("_rels/.rels", '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/'
                   'package/2006/relationships"/>')
        z.writestr("word/document.xml", doc)
        if numbering:
            z.writestr("word/numbering.xml", NUMBERING)
        if styles_font:
            z.writestr("word/styles.xml", f'<?xml version="1.0"?><w:styles xmlns:w="{W_NS}"><w:docDefaults>'
                       f'<w:rPrDefault><w:rPr><w:rFonts w:ascii="{styles_font}" w:hAnsi="{styles_font}"/>'
                       f'</w:rPr></w:rPrDefault></w:docDefaults></w:styles>')
    return buf.getvalue()


def _q(text, opts=()):
    return para(text, (1, 0)) + "".join(para(o, (1, 1)) for o in opts)


DOCX_EN = docx(
    para("Science Unit Test")
    + _q("Which gas do plants take in from the air?", ["oxygen", "carbon dioxide", "nitrogen", "hydrogen"])
    + _q("The capital of Tamil Nadu is ________ . (1)")
    + _q("What is photosynthesis? (2)")
    + _q("Which turns blue litmus red?")
    + table([["(a) acid", "(b) base"], ["(c) salt", "(d) water"]])
    + para("")
    + table([["Q.No", "Question", "Marks"],
             ["5", "Explain the process of photosynthesis in detail.", "5"],
             ["6", "What is a catalyst?", "2"]]),
    styles_font="Calibri")

DOCX_TA = docx(
    _q("தண்ணீரின் வேதியியல் வாய்ப்பாடு எது? (1)")
    + table([["அ) H2O", "ஆ) CO2"], ["இ) O2", "ஈ) N2"]])
    + para("விடை: அ")
    + _q("தமிழ்நாட்டின் தலைநகரம் எது? (2)")
    + _q("ஒளிச்சேர்க்கை என்றால் என்ன? (2)")
    + _q("கடல் நீர் ஏன் உப்பாக உள்ளது? (2)")
    + para("5. பொருத்துக. (2)")
    + table([["1", "கம்பர்", "ஆ. இராமாயணம்"], ["2", "வள்ளுவர்", "அ. திருக்குறள்"]])
    + para("விடை: 1-ஆ, 2-அ"),
    styles_font="Latha")

DOCX_BAMINI = docx(
    "".join(para(t, font="Bamini") for t in (
        "1. fk;gd; vOjpa E}y; vJ? (1)", "(m) ,uhkhazk; (M) jpUf;Fws; (,) kzpNkfiy (<) rpyg;gjpfhuk;",
        "2. jkpo;ehl;bd; jiyef;ud; vJ? (1)", "3. xspr;Nrh;f;if vd;why; vd;d? (2)",
        "4. fly; ePH V cg;ghf cs;sJ? (2)")), styles_font="Bamini")

DOCX_DOCTYPE = docx("", document_xml=(
    '<?xml version="1.0"?><!DOCTYPE d [<!ENTITY e "boom">]>'
    f'<w:document xmlns:w="{W_NS}"><w:body><w:p><w:r><w:t>1. &e; What?</w:t></w:r></w:p></w:body></w:document>'))


def docx_bomb():
    """word/document.xml of 25 MB (it packs to about 25 KB), written in 1 MB chunks."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        with z.open("word/document.xml", "w") as f:
            f.write(f'<w:document xmlns:w="{W_NS}"><w:body><w:p><w:r><w:t>'.encode())
            for _ in range(25):
                f.write(b"a" * 1_000_000)
            f.write(b"</w:t></w:r></w:p></w:body></w:document>")
    return buf.getvalue()


# ---------------------------------------------------------------- PDF
class Font:
    def __init__(self, kind, base, glyphs=""):
        self.kind, self.base = kind, base
        self.glyphs = sorted(set(glyphs) | {" "})

    def write(self, add):
        if self.kind == "t1":
            return add(f"<< /Type /Font /Subtype /Type1 /BaseFont /{self.base} >>".encode())
        desc = add(f"<< /Type /FontDescriptor /FontName /{self.base} /Flags 4 /FontBBox [0 0 1000 1000] "
                   "/ItalicAngle 0 /Ascent 900 /Descent -200 /CapHeight 700 /StemV 80 >>".encode())
        cid = add(f"<< /Type /Font /Subtype /CIDFontType2 /BaseFont /{self.base} /CIDSystemInfo << /Registry "
                  f"(Adobe) /Ordering (Identity) /Supplement 0 >> /FontDescriptor {desc} 0 R /DW 600 >>".encode())
        chars = "".join(f"<{i + 1:04X}> <{ord(c):04X}>\n" for i, c in enumerate(self.glyphs))
        cmap = ("/CIDInit /ProcSet findresource begin 12 dict begin begincmap /CMapName /Adobe-Identity-UCS def "
                "/CMapType 2 def 1 begincodespacerange <0000> <FFFF> endcodespacerange "
                f"{len(self.glyphs)} beginbfchar\n{chars}endbfchar endcmap CMapName currentdict /CMap defineresource "
                "pop end end").encode()
        tu = add(_stream(cmap))
        return add(f"<< /Type /Font /Subtype /Type0 /BaseFont /{self.base} /Encoding /Identity-H "
                   f"/DescendantFonts [{cid} 0 R] /ToUnicode {tu} 0 R >>".encode())

    def show(self, line):
        if self.kind == "t1":
            return b"(" + line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)").encode("latin-1", "replace") + b") Tj"
        return ("<" + "".join(f"{self.glyphs.index(c) + 1:04X}" for c in line) + "> Tj").encode()

    def content(self, lines):
        out = [b"BT /F1 12 Tf 16 TL 72 720 Td"]
        for ln in lines:
            out.append(self.show(ln) + b" T*")
        out.append(b"ET")
        return b"\n".join(out)


def helvetica(base="Helvetica"):
    return Font("t1", base)


def tamil_font(glyphs, base="Latha"):
    return Font("t0", base, glyphs)


def _stream(data: bytes) -> bytes:
    return f"<< /Length {len(data)} >>\nstream\n".encode() + data + b"\nendstream"


def pdf(pages, font=None):
    """pages: a list of pages, each a list of text lines (or raw content-stream bytes)."""
    font = font or helvetica()
    objs = []

    def add(body):
        objs.append(body)
        return len(objs)

    add(b"")
    add(b"")
    fref = font.write(add)
    kids = []
    for p in pages:
        cid = add(_stream(p if isinstance(p, bytes) else font.content(p)))
        kids.append(add(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 {fref} 0 R "
                        f">> >> /Contents {cid} 0 R >>".encode()))
    objs[0] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objs[1] = f"<< /Type /Pages /Count {len(kids)} /Kids [{' '.join(f'{k} 0 R' for k in kids)}] >>".encode()
    out = bytearray(b"%PDF-1.4\n")
    offs = []
    for i, body in enumerate(objs, 1):
        offs.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for o in offs:
        out += f"{o:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


PREBASE = "ெேை"


def visual(s: str) -> str:
    """The text as a Word-made PDF stores it: the vowel signs e, ee, ai in front of their consonant."""
    cons = lambda ch: "க" <= ch <= "ஹ"  # noqa: E731
    out = []
    for ch in unicodedata.normalize("NFD", s):
        if ch in PREBASE and out and cons(out[-1]):
            j = len(out) - 1
            while j >= 2 and out[j - 1] == "்" and cons(out[j - 2]):
                j -= 2
            out.insert(j, ch)
        else:
            out.append(ch)
    return "".join(out)


EN_LINES = ["1. Which gas do plants take in from the air?",
            "(a) oxygen (b) carbon dioxide (c) nitrogen (d) hydrogen",
            "2. The capital of Tamil Nadu is ________ . (1)",
            "3. What is photosynthesis? (2)"]
TA_LINES = ["1. கொடுக்கப்பட்டவற்றுள் சரியான விடையைத் தேர்ந்தெடுக்க. (1)",
            "(அ) இராமாயணம் (ஆ) திருக்குறள் (இ) மணிமேகலை (ஈ) சிலப்பதிகாரம்",
            "2. தமிழ்நாட்டின் தலைநகரம் எது? (2)",
            "3. கொடை என்றால் என்ன? கேள்வியை வெளிப்படுத்துக. (2)"]
JUNK_LINES = ["1. fk;gd; vOjpa E}y; vJ? (1)", "2. jkpo;ehl;bd; jiyef;ud; vJ? (1)",
              "3. xspr;Nrh;f;if vd;why; vd;d? (2)"]

PDF_EN = pdf([EN_LINES])
PDF_TA = pdf([TA_LINES], tamil_font("".join(TA_LINES)))
_VIS = [visual(x) for x in TA_LINES]
PDF_TA_VISUAL = pdf([_VIS], tamil_font("".join(_VIS)))
PDF_BAMINI = pdf([JUNK_LINES], helvetica("Bamini"))
PDF_SCANNED = pdf([b"q 100 0 0 100 50 50 cm\nBI /W 1 /H 1 /CS /G /BPC 8 ID \x00 EI\nQ"])
PDF_41_PAGES = pdf([[f"{n}. What is the number {n}? (1)"] for n in range(1, 42)])
PDF_BROKEN = b"%PDF-1.4\n garbage"


def pdf_locked():
    from pypdf import PdfWriter
    w = PdfWriter()
    w.add_blank_page(612, 792)
    w.encrypt(user_password="x", algorithm="RC4-128")
    buf = io.BytesIO()
    w.write(buf)
    return buf.getvalue()


# ---------------------------------------------------------------- text, and things that are not papers
TXT_TA_TEXT = "1. தமிழ்நாட்டின் தலைநகரம் எது? (1)\n2. திருக்குறளை எழுதியவர் யார்? (2)\n"
TXT_TA = TXT_TA_TEXT.encode("utf-8")
TXT_UTF16 = TXT_TA_TEXT.encode("utf-16")
TXT_CP1252_JUNK = ("1. Caf\xe9 \xe0 la carte, d\xe9j\xe0 vu na\xefve fa\xe7ade cr\xe8me br\xfbl\xe9e \xe9t\xe9 "
                   "\xe0 la mode? (1)\n2. Se\xf1or \xfcber \xe5ngstr\xf6m \xe6sthetic \xf8re \xdfeta? (2)\n").encode("cp1252")
DOC_MAGIC = b"\xD0\xCF\x11\xE0\xA1\xB1\x1A\xE1" + b"\x00" * 64
PNG_MAGIC = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


def _zip_not_docx():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("hello.txt", "hello")
    return buf.getvalue()


ZIP_NOT_DOCX = _zip_not_docx()

_LAZY = {"DOCX_BOMB": docx_bomb, "PDF_LOCKED": pdf_locked}


def __getattr__(name):  # the two big or pypdf-dependent ones are built only when a test asks
    if name in _LAZY:
        value = globals()[name] = _LAZY[name]()
        return value
    raise AttributeError(name)


# ---------------------------------------------------------------- hostile and odd files (round 50)
def docx_start(value, fmt="upperRoman", kind="start"):
    """A one-question Word file whose list starts at `value` (a hostile one asks for 1e12)."""
    over = f'<w:lvlOverride w:ilvl="0"><w:startOverride w:val="{value}"/></w:lvlOverride>' if kind == "override" else ""
    st = f'<w:start w:val="{value}"/>' if kind == "start" else ""
    num = (f'<w:numbering xmlns:w="{W_NS}"><w:abstractNum w:abstractNumId="0"><w:lvl w:ilvl="0">{st}'
           f'<w:numFmt w:val="{fmt}"/><w:lvlText w:val="%1."/></w:lvl></w:abstractNum>'
           f'<w:num w:numId="1"><w:abstractNumId w:val="0"/>{over}</w:num></w:numbering>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", f'<w:document xmlns:w="{W_NS}"><w:body>'
                   f'<w:p><w:pPr><w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr></w:pPr>'
                   f'<w:r><w:t>What is it? (1)</w:t></w:r></w:p></w:body></w:document>')
        z.writestr("word/numbering.xml", num)
    return buf.getvalue()


def docx_moved():
    """A paragraph moved in Word: moveFrom holds the old place, moveTo the new one."""
    body = (para("1. What is the capital of India? (1)")
            + f'<w:p><w:moveFrom w:id="1" w:author="T" w:date="2026-01-01T00:00:00Z"><w:r><w:t>2. Name a river.</w:t></w:r></w:moveFrom></w:p>'
            + para("3. Name a planet. (2)")
            + f'<w:p><w:moveTo w:id="2" w:author="T" w:date="2026-01-01T00:00:00Z"><w:r><w:t>2. Name a river.</w:t></w:r></w:moveTo></w:p>')
    return docx(body, numbering=False)


def docx_corrupt_deflate():
    d = bytearray(docx(para("1. What is 2+2? (1)"), numbering=False))
    i = bytes(d).find(b"word/document.xml") + len("word/document.xml")
    for k in range(i + 5, i + 25):
        d[k] ^= 0xFF
    return bytes(d)


def docx_encrypted_flag():
    d = bytearray(docx(para("1. What is 2+2? (1)"), numbering=False))
    for sig, off in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):  # the "encrypted" bit of every entry
        i = bytes(d).find(sig)
        while i >= 0:
            d[i + off] |= 1
            i = bytes(d).find(sig, i + 4)
    return bytes(d)


def pdf_aes_copy_protected():
    """An AES-128 PDF that opens with an empty password (copy protection only). Built from an RC4 one
    written by pypdf (which needs no extra package) by changing the crypt dictionary."""
    from pypdf import PdfReader, PdfWriter
    base = pdf([["1. What is the capital of India? (2)"]])
    w = PdfWriter(clone_from=PdfReader(io.BytesIO(base)))
    w.encrypt(user_password="", owner_password="owner", algorithm="RC4-128")
    buf = io.BytesIO()
    w.write(buf)
    return buf.getvalue().replace(
        b"/V 2", b"/V 4 /CF << /StdCF << /CFM /AESV2 /Length 16 /AuthEvent /DocOpen >> >> /StmF /StdCF /StrF /StdCF",
        1).replace(b"/R 3", b"/R 4", 1)
