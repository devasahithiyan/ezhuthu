"""Round 42, item 4: help that fits the question. Prompt wording runs in node; every command the
help names must be understood by the parser."""
import json
import re

import pytest

from app.scribe_core import direct_edit, parse_intent
from tests.test_js import PROMPTS_URL, run

HEAD = f"const {{ P, HELP_COMMANDS }} = await import({json.dumps(PROMPTS_URL)});\n"
QS = {
    "blank": {"type": "blank", "text_ta": "ஒளிச்சேர்க்கையில் ___ வெளிவிடப்படுகிறது.", "text_en": "Plants release ___.", "marks": 1},
    "choose": {"type": "choose", "text_ta": "எது?", "text_en": "Which?", "marks": 1,
               "options": [{"ta": "அமிலம்", "en": "Acid"}, {"ta": "காரம்", "en": "Base"}]},
    "short": {"type": "short", "text_ta": "விளக்குக.", "text_en": "Explain.", "marks": 2},
}


def js(body: str):
    return run(HEAD + body)


def test_short_help_starts_with_the_right_sentence_in_both_languages():
    got = js("""console.log(JSON.stringify(["blank", "choose", "short"].map((t) => P.helpFor(t, "wispr-app"))));""")
    blank, choose, short = got
    assert blank["en"].startswith("Say the word for the blank;") and blank["ta"].startswith("கோடிட்ட இடத்திற்கான சொல்லைச் சொல்லுங்கள்;")
    assert choose["en"].startswith("Say the letter, for example B,") and choose["ta"].startswith("விடையின் எழுத்தைச் சொல்லுங்கள்")
    assert short["en"].startswith("Speak your answer; I read each sentence back.") and short["ta"].startswith("உங்கள் பதிலைச் சொல்லுங்கள்;")
    for h in got:
        assert h["en"].endswith("Say help again for all commands.")
        assert h["ta"].endswith("மீண்டும் 'உதவி' என்று சொல்லுங்கள்.")
        assert "All commands" not in h["en"]


def test_full_help_has_every_group():
    got = js("""console.log(JSON.stringify(P.helpFull("wispr-app")));""")
    assert got["en"].startswith("All commands.")
    for g in ("To move:", "To hear:", "To fix:", "To come back later:", "Speed:", "To finish:"):
        assert g in got["en"]
    for g in ("நகர:", "கேட்க:", "திருத்த:", "பின்னர் வர:", "வேகம்:", "முடிக்க:"):
        assert g in got["ta"]
    assert "Press any key while I am talking to stop me." in got["en"]


def _commands():
    got = js("console.log(JSON.stringify(HELP_COMMANDS));")
    return [(lang, ph) for lang in ("en", "ta") for grp in got[lang] for ph in grp]


@pytest.mark.parametrize("lang,phrase", _commands())
def test_every_command_named_in_help_is_understood(lang, phrase):
    assert parse_intent(phrase, "answer") or direct_edit(phrase), f"{phrase!r} is in the help but not understood"


def test_help_commands_have_the_same_groups_in_both_languages():
    got = js("console.log(JSON.stringify(HELP_COMMANDS));")
    assert len(got["en"]) == len(got["ta"]) == 6
    assert all(len(a) == len(b) for a, b in zip(got["en"], got["ta"]))


def test_question_without_how_leaves_the_how_sentence_out():
    got = js(f"""const QS = {json.dumps(QS, ensure_ascii=False)};
const out = {{}};
for (const [t, q] of Object.entries(QS)) {{
  const a = P.question(1, q, "wispr-app"), b = P.question(1, q, "wispr-app", true), c = P.question(1, q, "wispr-app", false);
  out[t] = {{ same: a.en === b.en && a.ta === b.ta, en: c.en, ta: c.ta, full: b.en, fullTa: b.ta }};
}}
console.log(JSON.stringify(out));""")
    for t, o in got.items():
        assert o["same"]
        assert len(o["en"]) < len(o["full"]) and len(o["ta"]) < len(o["fullTa"])
        assert o["full"].startswith(o["en"]) and o["fullTa"].startswith(o["ta"])
        assert not re.search(r"Say the (letter|word)|Hold the", o["en"])
    assert got["blank"]["en"].endswith("1 mark.") and got["choose"]["en"].endswith("1 mark.")
    assert got["short"]["en"].endswith("2 marks.")


def test_finish_and_last_question_wording():
    got = js("""console.log(JSON.stringify({ c: P.confirmFinish(3, 4, [4], []), l: P.lastQuestion }));""")
    assert got["c"]["en"].endswith("Finish and submit the exam? Say yes to submit, or no to keep writing.")
    assert "சமர்ப்பிக்கவா" in got["c"]["ta"] and got["c"]["ta"].endswith("'இல்லை' என்று சொல்லுங்கள்.")
    assert got["l"]["en"] == "This is the last question. Say 'I am done' to finish the exam."
    assert "முடிஞ்சது" in got["l"]["ta"]
