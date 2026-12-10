"""Round 53, K0: the demo path is frozen at commit d28b5be (round 52).

Scope: the RULES path only (Groq keys empty). Groq, the browser's speech, Wispr Flow and the timing
of the real exam are not covered. See tools/freeze_demo.py."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import freeze_demo  # noqa: E402

FIXTURE = json.loads((ROOT / "tests" / "fixtures" / "demo_freeze.json").read_text(encoding="utf-8"))
HINT = "lead must approve; regenerate with tools/freeze_demo.py --write"


def test_fixture_covers_the_run_sheet_and_script():
    sources = " ".join(s for ln in FIXTURE["lines"] for s in ln["sources"])
    assert "finale_run_sheet.md" in sources and "demo_video_script.md" in sources
    assert "tests/test_run_sheet_lines.py" in sources and "tests/e2e/test_run_sheet_tamil.py" in sources
    texts = {ln["text"] for ln in FIXTURE["lines"]}
    for must in ("கார்பன் டை ஆக்சைடு, இல்ல இல்ல, ஆக்சிஜன்", "Acid தான்", "ரெண்டாவது sentence-ஐ delete பண்ணுங்க",
                 "நீக்காதீங்க", "முடிஞ்சது", "ஆமாம்", "Delete the last sentence.", "I am done.",
                 "ரெண்டாவது sentence-ஐ டெலீட் பண்ணுங்க", "ரெண்டாவது sentence-ஐ டிலிட் பண்ணுங்க", "2-வது sentence-ஐ delete பண்ணுங்க"):
        assert must in texts, must
    assert len(FIXTURE["lines"]) >= 100 and len(FIXTURE["outputs"]) >= 3000


def test_every_output_equals_the_snapshot_at_d28b5be():
    assert FIXTURE["baseline"] == "d28b5be"
    diffs = [d for d in freeze_demo.compare(FIXTURE) if not d.startswith("FILE ")]
    assert not diffs, (f"{len(diffs)} demo-path output(s) changed ({HINT}). First ones:\n" + "\n".join(diffs[:10]))


@pytest.mark.parametrize("rel", freeze_demo.DEMO_FILES)
def test_demo_files_are_unchanged(rel):
    assert freeze_demo.sha256_of(rel) == FIXTURE["files"][rel], f"{rel} changed: {HINT}"


def test_fixture_hashes_exactly_the_demo_files():
    assert sorted(FIXTURE["files"]) == sorted(freeze_demo.DEMO_FILES)
