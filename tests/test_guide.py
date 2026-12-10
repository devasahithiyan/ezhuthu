"""Round 53: the printable teacher guide (static/guide.html) says only what the app does.

Every button name in the guide is checked against the screens, every command against the files, the
flag and the port against the code that uses them. Unit tests only; the print test is in tests/e2e."""
import html
import re
import unicodedata
from html.parser import HTMLParser
from pathlib import Path

import pytest

from tests.test_api import client  # noqa: F401

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "static"
GUIDE = (STATIC / "guide.html").read_text(encoding="utf-8")
# the screens a label may come from: the teacher page, the join page and the computer check
LABEL_FILES = ["teacher.html", "teacher.js", "join.html", "check.html", "check.js", "check_logic.js", "check_lines.js"]
TAMIL = re.compile("[஀-௿]")
# labels that live inside a longer instruction in check_logic.js ("set it to Enabled, press Relaunch")
IN_MESSAGE = {"Enabled", "Relaunch"}


class Page(HTMLParser):
    """Collects what the tests need from an HTML file."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack, self.ui, self.cmd, self.flag, self.hrefs, self.tags = [], [], [], [], [], []
        self.texts, self.h2_ta, self.in_ta_text, self.bad_ta, self.h1 = [], [], [], [], 0
        self._buf = None  # (kind, parts)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        self.tags.append((tag, a))
        self.stack.append((tag, a))
        if tag == "h1":
            self.h1 += 1
        for k in ("href", "src"):
            if a.get(k):
                self.hrefs.append(a[k])
        cls = (a.get("class") or "").split()
        if tag == "b" and "ui" in cls:
            self._buf = ("ui", [])
        elif tag == "code" and "cmd" in cls:
            self._buf = ("cmd", [])
        elif tag == "code" and "flag" in cls:
            self._buf = ("flag", [])

    def handle_endtag(self, tag):
        if self._buf and tag in ("b", "code"):
            kind, parts = self._buf
            getattr(self, kind).append(" ".join("".join(parts).split()))
            self._buf = None
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        if self._buf:
            self._buf[1].append(data)
        if data.strip():
            self.texts.append(" ".join(data.split()))
        if TAMIL.search(data) and not any((a.get("lang") or "").startswith("ta") for _t, a in self.stack):
            self.bad_ta.append(data.strip())


def parse(text) -> Page:
    p = Page()
    p.feed(text)
    return p


PAGE = parse(GUIDE)


def source_labels():
    """Exact texts of elements and exact string literals of the screens' own files."""
    exact = set()
    for name in LABEL_FILES:
        text = (STATIC / name).read_text(encoding="utf-8")
        if name.endswith(".html"):
            exact |= set(parse(text).texts)
        else:
            exact |= {" ".join(m.split()) for m in re.findall(r"""["'`]([^"'`\n]{1,160})["'`]""", text)}
    return exact


def test_every_ui_label_is_on_a_screen():
    assert len(PAGE.ui) >= 25, "the guide should name the buttons it talks about"
    exact = source_labels()
    blob = html.unescape(" ".join((STATIC / n).read_text(encoding="utf-8") for n in LABEL_FILES))
    missing = []
    for label in sorted(set(PAGE.ui)):
        if label in IN_MESSAGE:
            if not re.search(rf"\b{re.escape(label)}\b", blob):
                missing.append(label)
        elif label not in exact:
            missing.append(label)
    assert not missing, f"labels in the guide that no screen has (a button was renamed?): {missing}"


def test_every_command_names_a_file_that_exists():
    paths = {m for c in PAGE.cmd for m in re.findall(r"tools/[\w./-]+\.py", c)}
    assert {"tools/verify_backup.py", "tools/preflight.py"} <= paths
    for rel in paths:
        assert (ROOT / rel).is_file(), rel
    assert "docker compose up --build" in " ".join(PAGE.cmd)
    assert "docker compose up --build" in (ROOT / "README.md").read_text(encoding="utf-8")


def test_the_flag_is_the_one_the_check_page_shows():
    logic = (STATIC / "check_logic.js").read_text(encoding="utf-8")
    flags = set(re.findall(r"chrome://flags/#[a-z-]+", logic))
    assert len(flags) == 1
    assert PAGE.flag == list(flags)


def test_the_port_is_the_one_docker_uses():
    docker = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    port = re.search(r"^EXPOSE (\d+)", docker, re.M).group(1)
    assert re.search(rf'"{port}:{port}"', compose)
    assert f'"--port", "{port}"' in docker
    ports = set(re.findall(r"localhost:(\d+)", GUIDE)) | set(re.findall(r"192\.168\.1\.20:(\d+)", GUIDE))
    assert ports == {port}, ports


def test_settings_the_guide_names_exist_in_the_code():
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    main = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
    assert "ezhuthu-data:/data" in compose and "<code>ezhuthu-data</code>" in GUIDE
    assert "EZHUTHU_ADDRESS" in compose and "EZHUTHU_ADDRESS=" in GUIDE
    assert '"DATA_DIR"' in main and "<code>DATA_DIR</code>" in GUIDE
    assert 'ROOT / "sessions"' in main and "<code>sessions</code>" in GUIDE
    assert "Student laptops: " in main and "Student laptops: …/join" in GUIDE
    assert "K7PQ-2MXD" in (STATIC / "join.html").read_text(encoding="utf-8") and "K7PQ-2MXD" in GUIDE


def test_numbers_match_the_code():
    main = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
    assert "JOIN_TTL = 24 * 3600" in main and "only for 24 hours" in GUIDE
    assert "OFFLINE_MAX_S = 3 * 3600" in main and "OFFLINE_MIN_S = 60" in main and "up to 3 hours" in GUIDE
    app_js = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "setTimeout(async () => {" in app_js and "}, 5000);" in app_js and "every 5 seconds" in GUIDE
    teacher = (STATIC / "teacher.js").read_text(encoding="utf-8")
    assert "r.seen_ago >= 90" in teacher and "about 90 seconds" in GUIDE
    assert "if (secs < 2) return;" in app_js and "2 seconds or more" in GUIDE
    assert "No contact from this laptop" in teacher and "No contact from this laptop" in GUIDE
    # the word-for-word sentences of the check page that the guide paraphrases
    logic = (STATIC / "check_logic.js").read_text(encoding="utf-8")
    assert "fn on a Mac; Ctrl and the Windows key on Windows" in logic and "fn on a Mac; Ctrl and the Windows key on Windows" in GUIDE
    assert "Settings › Network &amp; internet › Wi-Fi › your network › IPv4 address" in (STATIC / "teacher.html").read_text(encoding="utf-8")
    assert "Settings › Network &amp; internet › Wi-Fi › your network › IPv4 address" in GUIDE


def test_every_link_resolves(client):  # noqa: F811
    c, _ = client
    hrefs = [h for h in PAGE.hrefs]
    assert "/static/guide.css" in hrefs and "/teacher" in hrefs
    for h in hrefs:
        assert h.startswith("/"), f"{h}: the guide links only to this server"
        assert c.get(h).status_code == 200, h
    assert c.get("/static/guide.html").status_code == 200


def test_the_teacher_page_and_readme_link_to_it(client):  # noqa: F811
    c, _ = client
    page = parse(c.get("/teacher").text)
    link = [a for t, a in page.tags if t == "a" and a.get("id") == "guide-open"]
    assert link and link[0]["href"] == "/static/guide.html"
    html_ = (STATIC / "teacher.html").read_text(encoding="utf-8")
    assert html_.count("/static/guide.html") == 1
    assert "static/guide.html" in (ROOT / "README.md").read_text(encoding="utf-8")


def test_text_is_nfc_and_the_page_has_no_script():
    for f in ("guide.html", "guide.css"):
        text = (STATIC / f).read_text(encoding="utf-8")
        assert unicodedata.normalize("NFC", text) == text, f
        assert "​" not in text
    assert not any(t == "script" for t, _a in PAGE.tags)
    assert not any(k.startswith("on") or (v or "").lower().startswith("javascript:") for _t, a in PAGE.tags for k, v in a.items())
    assert "<script" not in GUIDE.lower() and "src=" not in GUIDE


def test_structure_one_h1_tamil_marked():
    assert PAGE.h1 == 1
    assert 'lang="en"' in GUIDE.split(">", 2)[1] + GUIDE[:200]
    assert not PAGE.bad_ta, f"Tamil text outside an element with lang=ta: {PAGE.bad_ta}"
    h2s = re.findall(r"<h2>(.*?)</h2>", GUIDE)
    assert len(h2s) >= 10 and all('<span lang="ta">' in h for h in h2s)


def test_the_exam_pages_import_maps_are_unchanged(client):  # noqa: F811
    """_versioned lists every static/*.js: the guide adds none, so the import maps are what they were."""
    import json
    c, _ = client
    assert not list(STATIC.glob("guide*.js"))
    for path in ("/", "/teacher", "/join"):
        text = c.get(path).text
        m = re.search(r'<script type="importmap">(.*?)</script>', text)
        assert m, path
        assert not any("guide" in k for k in json.loads(m.group(1))["imports"]), path
    # the two exam pages do not mention the guide at all (the teacher page has its one link)
    assert "guide" not in c.get("/").text and "guide" not in c.get("/join").text
