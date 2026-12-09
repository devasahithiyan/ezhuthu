"""Reads the text of a PDF. Runs as a separate process (see extract.py), so a malformed or hostile PDF
can hang or use up memory without touching the exam server. Only the standard library and pypdf are
used here. The PDF comes on stdin; one JSON line goes to stdout."""
import io
import json
import re
import sys


def _font_names(page) -> list:
    names = []
    try:
        fonts = (page.get("/Resources") or {}).get_object().get("/Font") or {}
        for f in fonts.get_object().values():
            f = f.get_object()
            base = str(f.get("/BaseFont") or "")
            if not base:
                kids = f.get("/DescendantFonts")
                if kids:
                    base = str(kids.get_object()[0].get_object().get("/BaseFont") or "")
            base = re.sub(r"^/?[A-Z]{6}\+", "", base).lstrip("/")
            if base and base not in names:
                names.append(base)
    except Exception:  # noqa: BLE001  (a broken font table only means fewer names)
        pass
    return names


def read(data: bytes, max_pages: int = 40, max_chars: int = 60000) -> dict:
    from pypdf import PdfReader
    from pypdf.errors import DependencyError

    out = {"pages": [], "total": 0, "fonts": [], "error": None}
    try:
        rd = PdfReader(io.BytesIO(data))
        if rd.is_encrypted:
            try:
                ok = rd.decrypt("")
            except DependencyError:
                # AES needs the optional "cryptography" package, which is not installed. We cannot tell a
                # copy-protected file from a password-locked one, and most are copy-protected only.
                out["error"] = "protected"
                return out
            if not ok:
                out["error"] = "encrypted"
                return out
        out["total"] = len(rd.pages)
        chars = 0
        for i, page in enumerate(rd.pages):
            if i >= max_pages or chars > max_chars:
                break
            text = page.extract_text() or ""
            out["pages"].append(text)
            chars += len(text)
            for n in _font_names(page):
                if n not in out["fonts"]:
                    out["fonts"].append(n)
    except DependencyError:
        out = {"pages": [], "total": 0, "fonts": [], "error": "protected"}
    except Exception:  # noqa: BLE001  (anything pypdf cannot parse is a damaged file)
        out = {"pages": [], "total": 0, "fonts": [], "error": "damaged"}
    return out


if __name__ == "__main__":
    try:
        import resource  # Linux and macOS; not on Windows
        if sys.platform.startswith("linux"):
            resource.setrlimit(resource.RLIMIT_AS, (1 << 30, 1 << 30))
    except Exception:  # noqa: BLE001
        pass
    raw = sys.stdin.buffer.read()
    try:
        import pypdf  # noqa: F401
    except ImportError:
        print(json.dumps({"pages": [], "total": 0, "fonts": [], "error": "no_pypdf"}))
        sys.exit(0)
    sys.stdout.write(json.dumps(read(raw)))
