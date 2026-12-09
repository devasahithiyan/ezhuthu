"""Round 46, item 2: tools/verify_backup.py re-checks a backup offline."""
import json
import sys
import zipfile
from pathlib import Path

import pytest

from app.scribe_core import blank_answer, clean_utterance, trace_check
from tests.test_api import client, setup, say, save, blank, wav  # noqa: F401

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import verify_backup  # noqa: E402

# Every line the run sheets and demo say, copied as literals (not imported), so a cleanup change
# that adds a word fails here before it fails on stage.
LINES = [
    "கார்பன் டை ஆக்சைடு, இல்ல இல்ல, ஆக்சிஜன்", "கார்பன் டை ஆக்சைடு, இல்ல இல்ல, ஆக்சிஜன்.",
    "கார்பன் டை ஆக்சைடு. இல்ல இல்ல, ஆக்சிஜன்.", "கார்பன் டை ஆக்சைடு இல்ல இல்ல ஆக்சிஜன்",
    "Carbon dioxide, இல்ல இல்ல, oxygen", "பசுங்கணிகம், மைட்டோகாண்ட்ரியா இல்ல", "மைட்டோகாண்ட்ரியா இல்ல",
    "Acid தான்", "ஆசிட் தான்", "ஆசிட்", "அசிட்", "அமிலம்", "அ", "பேஸ்", "வாட்டர்", "ஏசிட் தான்",
    "ரெண்டாவது sentence-ஐ delete பண்ணுங்க", "ரெண்டாவது sentence-அ delete பண்ணுங்க",
    "ரெண்டாவது sentence ஐ delete பண்ணுங்க", "ரெண்டாவது சென்டென்ஸை டிலீட் பண்ணுங்க",
    "ரெண்டாவது sentence-ஐ டெலிட் பண்ணுங்க.", "ரெண்டாவது சென்டென்ஸ டிலிட் பண்ணுங்க",
    "ரெண்டாவது sentence-ஐ டிலிட் பண்ணுங்க", "நீக்காதீங்க", "நீக்க வேண்டாம்", "டெலீட் பண்ணாதீங்க",
    "நீக்காதிங்க", "நீக்காதிங்க.", "டெலிட் பண்ணாதிங்க", "டெலிட் பண்ணுங்க",
    "முடிஞ்சது", "முடிஞ்சுது", "முடிந்தது", "முடிஞ்சிடுச்சு", "வேலை முடிஞ்சுது", "ஒளிச்சேர்க்கை பகலில் முடிஞ்சுது.",
    "ஆமாம்", "ஆமா.", "ஆமாங்க", "அடுத்த கேள்வி",
    "Current voltage-க்கு நேர் விகிதத்தில் இருக்கும். Resistance அதிகமானால் current குறையும்.",
    "Current voltage-க்கு நேர் விகிதத்தில் இருக்கும் Resistance அதிகமானால் current குறையும்",
    "Current voltage-க்கு நேர் விகிதத்தில் இருக்கும்.", "Resistance மாறாது.",
    "Can we move on to the next one?", "What was the question?", "முடிச்சாச்சு", "கேள்வி ஐந்து",
    "Carbon dioxide, no wait, I mean oxygen", "Um, Ohm's law says the current is proportional to the voltage",
    "I am done", "next question", "yes", "Shall we move on?", "shall we move on", "Let us move on.",
    "Shall we go to the next question?", "Shall I go to the next one?", "நாம அடுத்த கேள்விக்கு போகலாமா?",
    "Could we move on?", "Can we skip this?", "நிலைமம் அடுத்த கேள்வி", "ஐந்து இல்லை நான்கு அடுத்த கேள்வி",
    "three no four next question", "நான்கு அடுத்த கேள்வி", "The cycle starts again. Repeat.",
    "நீர் ஆவியாகிறது. மீண்டும்.", "100 degrees Celsius.", "one hundred degrees", "degrees", "நூறு டிகிரி செல்சியஸ்",
    "chloroplast.", "Read the meter to find the current.",
]


@pytest.mark.parametrize("raw", LINES)
def test_corpus_cleanup_never_adds_a_word(raw):
    for out in (clean_utterance(blank_answer(raw))["sentences"], clean_utterance(raw)["sentences"]):
        ok, extra = trace_check(raw, " ".join(out))
        assert ok, (raw, extra)


# ------------------------------------------------------------------ a real backup
def _make(c):
    """A finished paper (blank correction, 2-sentence answer with a recording, a delete and an undo),
    one unstarted setup and one practice session."""
    sid, h = setup(c, "exam")
    a = say(c, sid, h, "Carbon dioxide, no wait, I mean oxygen")
    name = "e1.wav"
    assert c.post("/api/audio", headers=h, json={"session_id": sid, "event_id": "e1", "audio": wav()}).status_code == 200
    b = say(c, sid, h, "Um, Ohm's law is proportional. The voltage rises.", audio=name)
    d = say(c, sid, h, "One more thing.")
    ans = blank()
    ans[0] = a["sentences"]
    ans[2] = [b["sentences"][0]]
    events = [{"type": "start", "q": 0}, {"type": "dictate", "q": 0, "u": a["uid"]},
              {"type": "dictate", "q": 2, "u": b["uid"]}, {"type": "dictate", "q": 2, "u": d["uid"]},
              {"type": "delete", "q": 2, "n": 3}, {"type": "undo", "q": 2}, {"type": "delete", "q": 2, "n": 3}]
    full = list(b["sentences"]) + list(d["sentences"])
    ans[2] = full[:-1] if len(full) > 2 else full
    r = save(c, sid, h, ans, events, finished=True)
    assert r.status_code == 200
    return sid, h, r.json()


@pytest.fixture()
def backup(client, tmp_path):
    c, _ = client
    sid, h, saved = _make(c)
    if not saved["integrity"]["ok"]:
        pytest.skip(f"fixture problem: {saved['integrity']}")
    setup(c, "exam")      # unstarted
    psid, ph = setup(c, "practice")
    pu = say(c, psid, ph, "water boils")
    pa = blank()
    pa[0] = pu["sentences"]
    assert save(c, psid, ph, pa, [{"type": "dictate", "q": 0, "u": pu["uid"]}]).status_code == 200
    z = tmp_path / "b.zip"
    z.write_bytes(c.get("/api/export.zip").content)
    return z, sid, tmp_path


def test_clean_backup_passes(backup, capsys):
    z, sid, _ = backup
    rows = {r["id"]: r for r in verify_backup.check(z)}
    r = rows[sid]
    assert r["status"] == "pass" and r["recorded"] == 2 and r["finished"], r  # 2 sentences, one recording
    assert sorted(x["status"] for x in rows.values()).count("not started") == 1
    assert verify_backup.main([str(z)]) == 0
    out = capsys.readouterr().out
    assert "answer papers checked" in out and "cannot show who was speaking" in out


def _rewrite(z, out, change):
    with zipfile.ZipFile(z) as zin, zipfile.ZipFile(out, "w") as zout:
        for n in zin.namelist():
            data = zin.read(n)
            data = change(n, data)
            if data is not None:
                zout.writestr(n, data)
    return out


def _tamper(tmp_path, z, name_end, fn):
    out = tmp_path / "t.zip"

    def change(n, data):
        if n is not None and n.endswith(name_end):
            return fn(data)
        return data
    return _rewrite(z, out, change)


def test_edited_answer_fails(backup, tmp_path):
    z, sid, _ = backup

    def fn(d):
        j = json.loads(d)
        j["answers"][0] = ["something the student never said."]
        return json.dumps(j)
    t = _tamper(tmp_path, z, "session.json", lambda d: fn(d) if sid.encode() in d else d)
    rows = {r["id"]: r for r in verify_backup.check(t)}
    assert rows[sid]["status"] == "fail" and "question 1" in " ".join(rows[sid]["problems"])
    assert verify_backup.main([str(t)]) == 1


def test_word_removed_from_raw_fails(backup, tmp_path):
    z, sid, _ = backup

    def fn(d):
        lines = [json.loads(x) for x in d.decode().splitlines() if x.strip()]
        for u in lines:
            if "Carbon" in u["raw"]:
                u["raw"] = "no wait, I mean oxygen"
        return "\n".join(json.dumps(x) for x in lines) + "\n"
    t = _tamper(tmp_path, z, "utterances.jsonl", fn)
    r = {x["id"]: x for x in verify_backup.check(t)}[sid]
    assert r["status"] == "fail" and "not in what the voice app typed" in " ".join(r["problems"])
    assert verify_backup.main([str(t)]) == 1


def test_flipped_integrity_fails(backup, tmp_path):
    z, sid, _ = backup

    def fn(d):
        j = json.loads(d)
        if j.get("id") == sid:
            j["integrity"]["ok"] = False
        return json.dumps(j)
    t = _tamper(tmp_path, z, "session.json", fn)
    r = {x["id"]: x for x in verify_backup.check(t)}[sid]
    assert r["status"] == "fail" and "the re-check says" in " ".join(r["problems"])
    assert verify_backup.main([str(t)]) == 1


def test_missing_recording_fails(backup, tmp_path):
    z, sid, _ = backup
    t = _tamper(tmp_path, z, ".wav", lambda d: None)
    r = {x["id"]: x for x in verify_backup.check(t)}[sid]
    assert r["status"] == "fail" and "missing from the backup" in " ".join(r["problems"])
    assert verify_backup.main([str(t)]) == 1


def test_damaged_entry_is_reported(backup, tmp_path):
    z, sid, _ = backup
    t = tmp_path / "d.zip"
    with zipfile.ZipFile(z) as zin, zipfile.ZipFile(t, "w") as zout:
        for n in zin.namelist():
            zout.writestr(n, zin.read(n))
        zout.writestr("damaged_abc123/answer_sheet.txt", "x")
    rows = verify_backup.check(t)
    assert [r for r in rows if r["status"] == "damaged"]
    assert verify_backup.main([str(t)]) == 1


def test_folder_mode_matches_and_prints_no_keys(backup, capsys):
    z, sid, folder = backup
    rows = {r["id"]: r for r in verify_backup.check(folder)}
    assert rows[sid]["status"] == "pass" and rows[sid]["recorded"] == 2  # both sentences of the one recorded utterance
    assert verify_backup.main([str(folder)]) == 0
    out = capsys.readouterr().out.lower()
    assert "token" not in out and "key_hash" not in out and "token_hash" not in out
    verify_backup.main([str(folder), "--json"])
    assert "token_hash" not in capsys.readouterr().out


def test_bad_input(tmp_path, capsys):
    assert verify_backup.main([str(tmp_path / "nope.zip")]) == 2
    f = tmp_path / "x.txt"
    f.write_text("hello")
    assert verify_backup.main([str(f)]) == 2
    assert "Not a backup ZIP or a sessions folder" in capsys.readouterr().err
