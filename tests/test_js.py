"""Front-end logic that decides what goes into a blind student's answer, run in node.
Skipped when node is not installed (the Docker image has no node)."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

APP = (Path(__file__).resolve().parent.parent / "static" / "app.js").read_text(encoding="utf-8")
pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="node not installed")


def extract(name: str) -> str:
    start = APP.index(f"function {name}(")
    end = APP.index("\n}\n", start) + 3
    return APP[start:end]


def run(js: str):
    out = subprocess.run(["node", "--input-type=module", "-e", js], capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def strip(cases, app_speech, own):
    js = extract("stripLeadingEcho") + f"""
const own = {json.dumps(own, ensure_ascii=False)};
console.log(JSON.stringify({json.dumps(cases, ensure_ascii=False)}.map((c) => stripLeadingEcho(c, {json.dumps(app_speech, ensure_ascii=False)}, 4, own))));"""
    return run(js)


Q_BLANK = "The gas we breathe in to stay alive is ________."
SPOKEN_BLANK = ("Question 1. The gas we breathe in to stay alive is blank . 1 mark. "
                "Say the word that fills the blank.")


def test_echo_of_the_question_being_read_is_removed():
    got = strip(["breathe in to stay alive is blank. One mark. Oxygen.",
                 "eathe in to stay alive is blank Oxygen",
                 "Say the word that fills the blank. Oxygen."], SPOKEN_BLANK, [Q_BLANK])
    assert [g["kept"] for g in got] == ["Oxygen.", "Oxygen", "Oxygen."]


@pytest.mark.parametrize("question,spoken_extra,answer", [
    (Q_BLANK, " 1 mark. Say the word that fills the blank.", "The gas we breathe in to stay alive is oxygen."),
    ("Explain the process of photosynthesis in plants.", " 5 marks.",
     "The process of photosynthesis in plants uses sunlight to make food."),
    ("What are the three states of matter?", " 2 marks.", "The three states of matter are solid liquid and gas."),
    ("நியூட்டனின் முதல் இயக்க விதியைக் கூறுக.", " 2 மதிப்பெண்கள்.",
     "நியூட்டனின் முதல் இயக்க விதி ஒரு பொருள் ஓய்வில் இருக்கும்."),
])
def test_a_student_restating_the_question_keeps_every_word(question, spoken_extra, answer):
    got = strip([answer], "Question 1. " + question + spoken_extra, [question])
    assert got[0]["kept"] == answer and got[0]["removed"] == ""


def test_practice_yes_no_understands_tamil():
    lines = [l for l in APP.splitlines() if l.startswith(("const END", "const YES_RE", "const NO_RE"))]
    words = ["ஆமாம்", "ஆமாம்.", "ஆமா", "சரி", "சரிங்க", "ஓகே", "எஸ்", "yes", "Yes.", "okay",
             "இல்லை", "இல்ல", "வேணாம்", "வேண்டாம்", "நோ", "no", "Not now.", "யெஸ்டர்டே", "noise", "yesterday"]
    js = "\n".join(lines) + f"""
console.log(JSON.stringify({json.dumps(words, ensure_ascii=False)}.map((w) => YES_RE.test(w) ? "y" : NO_RE.test(w) ? "n" : "-")));"""
    got = dict(zip(words, run(js)))
    assert all(got[w] == "y" for w in ["ஆமாம்", "ஆமாம்.", "ஆமா", "சரி", "சரிங்க", "ஓகே", "எஸ்", "yes", "Yes.", "okay"])
    assert all(got[w] == "n" for w in ["இல்லை", "இல்ல", "வேணாம்", "வேண்டாம்", "நோ", "no", "Not now."])
    assert got["noise"] == got["yesterday"] == "-"
