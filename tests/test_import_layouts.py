"""Option layouts of a pasted or uploaded paper that run over more than one line."""
import pytest

from app.papers import import_pasted


def one(text, lang="en"):
    r = import_pasted(text, lang)
    assert len(r["questions"]) == 1, r["questions"]
    return r["questions"][0]


@pytest.mark.parametrize("text", [
    "1. Which is an acid? (1)\n(i) HCl (ii) NaOH\n(iii) NaCl (iv) H2O",
    "1. Which is an acid? (i) HCl (ii) NaOH\n(iii) NaCl (iv) H2O (1)",
    "1. Which is an acid? (1)\n(i) HCl (ii) NaOH (iii) NaCl (iv) H2O",
])
def test_roman_options_over_two_lines(text):
    q = one(text)
    assert q["options"] == ["HCl", "NaOH", "NaCl", "H2O"] and q["text"] == "Which is an acid?" and q["marks"] == 1


def test_numeric_options_do_not_start_a_phantom_question():
    r = import_pasted("1. Sum of 1 and 2? (1)\n1) 3 2) 4\n3) 5 4) 6\n2. Next one? (1)", "en")
    assert [q["options"] for q in r["questions"]] == [["3", "4", "5", "6"], []]
    assert r["questions"][1]["text"] == "Next one?"


@pytest.mark.parametrize("text", [
    "1. Which? (1)\na. HCl b. NaOH c. NaCl d. H2O",
    "1. Which? (1)\na. HCl b. NaOH\nc. NaCl d. H2O",
    "1. Which? (a) HCl (b) NaOH\n(c) NaCl (d) H2O",
    "1. Which? (1)\na) HCl b) NaOH\nc) NaCl d) H2O",
])
def test_letter_options_with_dot_or_bracket(text):
    assert one(text)["options"] == ["HCl", "NaOH", "NaCl", "H2O"]


def test_tamil_options_with_dot():
    q = one("1. எது? (1)\nஅ. கம்பர் ஆ. வள்ளுவர்\nஇ. பாரதி ஈ. ஔவை", "ta")
    assert q["options"] == ["கம்பர்", "வள்ளுவர்", "பாரதி", "ஔவை"] and q["type"] == "choose"
    q = one("1. எது? (1)\nஅ) கம்பர் ஆ) வள்ளுவர்\nஇ) பாரதி ஈ) ஔவை", "ta")
    assert len(q["options"]) == 4


def test_single_label_and_sentences_do_not_split():
    q = one("1. Which? (1)\na. HCl")
    assert q["options"] == ["HCl"] or q["type"] != "choose"
    r = import_pasted("1. Why? Say a. thing b. other\n2. Next", "en")
    assert [q["text"] for q in r["questions"]] == ["Why? Say a. thing b. other", "Next"]
    r = import_pasted("1. Explain.\nNote b. is harder than c. here\n2. Next", "en")
    assert len(r["questions"]) == 2 and r["questions"][0]["options"] == []
    # labels must start at the next one in order
    q = one("1. Which? (1)\n(a) HCl (b) NaOH\nb. NaCl c. H2O")
    assert q["options"][:2] == ["HCl", "NaOH"]


# ---- round 51 ----
@pytest.mark.parametrize("text,opts,texts", [
    ("1) Is 7 a prime number?\n(a) Yes (b) No\n3) Evaluate 2 × (1 + 4)", ["Yes", "No"], ["Is 7 a prime number?", "Evaluate 2 × (1 + 4)"]),
    ("1) Which is prime?\n(a) 4 (b) 6 (c) 7 (d) 9\n5) Find the value of 2(4 + 6)", ["4", "6", "7", "9"],
     ["Which is prime?", "Find the value of 2(4 + 6)"]),
])
def test_a_maths_question_is_not_swallowed_into_the_options_before(text, opts, texts):
    r = import_pasted(text, "en")
    assert [q["text"] for q in r["questions"]] == texts
    assert r["questions"][0]["options"] == opts and r["questions"][1]["options"] == []


def test_marks_after_the_last_option_are_the_questions_marks():
    q = one("1. The unit of force is\n(a) newton (b) joule (c) watt (d) pascal (1)")
    assert q["options"] == ["newton", "joule", "watt", "pascal"] and q["marks"] == 1
    q = one("1. ஒளிச்சேர்க்கை எது?\nஅ. ஒளிச்சேர்க்கை ஆ. சுவாசம் (5)", "ta")
    assert q["options"] == ["ஒளிச்சேர்க்கை", "சுவாசம்"] and q["marks"] == 5


def test_a_lone_option_like_line_goes_back_into_the_question():
    q = one("1. Read the following.\nA. P. J. Abdul Kalam was born in Rameswaram.")
    assert q["type"] != "choose" and "A. P. J. Abdul Kalam was born in Rameswaram." in q["text"]
    q = one("1. Write the answer.\na. m. and p. m. are used for time.")
    assert "a. m. and p. m. are used for time." in q["text"]
