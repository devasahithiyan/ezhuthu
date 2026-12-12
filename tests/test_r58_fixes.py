"""Finale fixes: Tamil singular for 1, 423 on a sentence, clock re-sync after time is up, E/T keys."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parent.parent / "static"
APP = (STATIC / "app.js").read_text(encoding="utf-8")
URL = (STATIC / "prompts_ta.js").as_uri()
pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="node not installed")


def node(js: str):
    out = subprocess.run(["node", "--input-type=module", "-e", js], capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def test_tamil_singular_for_one():
    js = f"""import {{ P }} from {json.dumps(URL)};
const t = [P.timeWarn(1).ta, P.status(1, 1, 1, 1, null).ta, P.descCleared(1).ta, P.noSuchSentence(5, 1).ta,
  P.finished(1, null).ta, P.finished(1, true).ta, P.reviewAll ? "" : ""].join(" | ");
console.log(JSON.stringify(t));"""
    t = node(js)
    for bad in ("1 சொற்கள்", "1 கேள்விகளுக்கு", "1 வாக்கியங்கள்", "1 விநாடிகள்", "1 கேள்விகள்"):
        assert bad not in t, bad
    assert "1 சொல்" in t and "1 வாக்கியம்" in t
    plural = node(f"""import {{ P }} from {json.dumps(URL)};
console.log(JSON.stringify(P.status(3, 5, 2, 4, null).ta));""")
    assert "5 கேள்விகள்" in plural and "2 கேள்விகளுக்கு" in plural and "4 வாக்கியங்கள்" in plural


def test_423_on_sentence_says_not_written():
    i = APP.index("async function handle(")
    body = APP[i:APP.index("\n}\n", i)]
    k = body.index("e.status === 423")
    seg = body[k:k + 200]
    assert "setPaused(true)" in seg and "P.stillPaused" in seg


def test_clock_does_not_pull_deadline_back_after_time_up():
    i = APP.index("async function checkClock(")
    body = APP[i:APP.index("\n}\n", i)]
    assert "c.seconds_left <= 0 && S.deadline <= Date.now()" in body


def test_e_t_keys_always_choose():
    i = APP.index("const onKey = (e) => {")
    body = APP[i:APP.index("readChoices();", i)]
    assert 'choose-box").value' not in body


import pytest  # noqa: E402
from app.scribe_core import parse_intent  # noqa: E402


@pytest.mark.parametrize("said", ["Did I attend all the questions?", "Have I answered all the questions?", "How many have I answered?",
                                  "Did I miss any question?", "எல்லா கேள்விக்கும் பதில் சொல்லிட்டேனா?",
                                  "எத்தனை கேள்விக்கு பதில் சொல்லியிருக்கேன்"])
def test_have_i_answered_everything_is_status(said):
    """Owner's exam, 12 Dec: "Did I attend all the questions?" was written as an answer sentence."""
    assert (parse_intent(said, "answer") or {}).get("intent") == "status"


@pytest.mark.parametrize("said", ["I attended all the questions in the lab.", "Did I miss the bus?"])
def test_answer_sentences_stay_answers(said):
    assert (parse_intent(said, "answer") or {}).get("intent") is None


from app import lobby  # noqa: E402


@pytest.mark.parametrize("said,roster,want", [
    ("देवा", ["Deva", "Kavin", "Arun"], "Deva"),
    ("मेरा नाम अरुण है", ["Deva", "Kavin", "Arun"], "Arun"),
    ("मैं कविन हूँ", ["Deva", "Kavin", "Arun"], "Kavin"),
    ("रोल नंबर 12", ["Asha (12)", "Ravi (13)"], "Asha (12)"),
])
def test_a_name_typed_in_hindi_script_matches_the_list(said, roster, want):
    """Owner's check-in, 12 Dec: Wispr Flow typed the spoken name in Devanagari."""
    assert lobby.match_roster(said, roster) == want


def test_a_hindi_script_name_without_a_list_is_kept_in_latin_letters():
    assert lobby.clean_said("मेरा नाम देवा है") == "Deva"
    assert lobby.clean_said("मीना") == "Meena"
