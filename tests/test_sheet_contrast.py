"""The answer paper's header (status of "Read this paper aloud", "Every other paper is marked")
sits on the light paper background, so it must not inherit the student screen's light ink."""
from pathlib import Path

CSS = (Path(__file__).resolve().parent.parent / "static" / "sheet.css").read_text(encoding="utf-8")


def test_sheet_header_has_dark_ink():
    assert "body.sheet .no-print-head { color: #2b2a26; }" in CSS
