"""Round 46, item 2: a backup of a real browser exam (with Tamil corrections) passes the offline re-check."""
import sys
import time
from pathlib import Path

import pytest

from .conftest import api, begin, new_exam, open_exam, speak, unique, wait_heard

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "tools"))
import verify_backup  # noqa: E402

pytestmark = pytest.mark.e2e


def test_a_real_tamil_exam_backup_passes(new_page, base, tmp_path):
    ex = new_exam(base, unique("Verify"), lang="ta")
    page = new_page()
    open_exam(page, base, ex["id"], ex["token"])
    begin(page, "வேண்டாம்")
    speak(page, "கார்பன் டை ஆக்சைடு, இல்ல இல்ல, ஆக்சிஜன்")
    speak(page, "அடுத்த கேள்வி")
    speak(page, "அடுத்த கேள்வி")
    speak(page, "Current voltage-க்கு நேர் விகிதத்தில் இருக்கும்.")
    speak(page, "Resistance மாறாது.")
    speak(page, "ரெண்டாவது sentence-ஐ delete பண்ணுங்க")
    wait_heard(page, "நீக்கவா")
    speak(page, "ஆமாம்")
    speak(page, "முடிஞ்சது")
    wait_heard(page, "சமர்ப்பிக்கவா")
    speak(page, "ஆமாம்")
    z = tmp_path / "b.zip"
    for _ in range(40):  # the submit is saved a moment after the spoken confirmation
        z.write_bytes(api(base, "GET", "/api/export.zip").content)
        r = {x["id"]: x for x in verify_backup.check(z)}[ex["id"]]
        if r["finished"]:
            break
        time.sleep(0.25)
    assert r["finished"], r
    assert r["status"] == "pass", r
    assert r["utterances"] >= 3
    assert page.errors == []
