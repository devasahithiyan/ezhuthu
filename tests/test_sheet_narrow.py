"""Round 47, item 4: the sticky marking band is compact on narrow answer-paper panes."""
from pathlib import Path

CSS = (Path(__file__).resolve().parent.parent / "static" / "sheet.css").read_text(encoding="utf-8")


def test_narrow_media_query_shrinks_the_give_bar():
    assert "@media screen and (max-width: 760px)" in CSS
    assert ".give-bar" in CSS.split("@media screen and (max-width: 760px)", 1)[1]
