"""Round 54 (cloud session): the fixes for R53-B-3, B-4 and B-5 must not turn other layouts into options."""
from app import papers


def qs(text, lang="en"):
    return papers.import_pasted(text, lang)["questions"]


def test_sub_questions_under_a_numbered_question_stay_questions():
    r = qs("1. Answer the following.\n1) What is a cell?\n2) What is a tissue?")
    assert [q["text"] for q in r] == ["Answer the following.", "What is a cell?", "What is a tissue?"]


def test_paren_numbered_questions_stay_questions():
    r = qs("1) Which gas do plants take in?\n2) Which gas do we breathe out?")
    assert len(r) == 2 and all(not q["options"] for q in r)


def test_digit_options_one_per_line_under_a_blank():
    r = qs("1. Plants take in ______ .\n1) oxygen\n2) carbon dioxide\n3) argon\n4) helium")
    assert len(r) == 1 and r[0]["type"] == "choose" and r[0]["options"] == ["oxygen", "carbon dioxide", "argon", "helium"]


def test_digit_options_must_count_from_one():
    r = qs("1. Which gas?\n2) oxygen\n3) nitrogen")
    assert len(r) == 3


def test_bracketed_digits_in_letter_options_two_to_a_line():
    r = qs("1. Which?\n(a) Na+   (b) Cl-\n(c) Both (1) and (2)   (d) neither")
    assert len(r) == 1 and r[0]["options"] == ["Na+", "Cl-", "Both (1) and (2)", "neither"]


def test_tamil_options_with_bracketed_digits_inline():
    r = qs("1. எது? அ) அமிலம் ஆ) காரம் இ) (1) மற்றும் (2) இரண்டும் ஈ) நீர்", "ta")
    assert r[0]["type"] == "choose" and len(r[0]["options"]) == 4


def test_a_trailing_bracketed_digit_after_and_stays_in_the_option():
    q = qs("1. Which? (i) Na+ (ii) Both (1) and (2)")[0]
    assert q["options"] == ["Na+", "Both (1) and (2)"]
    q = qs("1. எது? (i) இரும்பு (ii) இரண்டும் (1) மற்றும் (2)", "ta")[0]
    assert q["options"] == ["இரும்பு", "இரண்டும் (1) மற்றும் (2)"]


def test_marks_at_the_end_still_read_as_marks():
    q = qs("1. Which? (a) hydrogen (b) neither (c) Both (1) and (2) (d) iron (2)")[0]
    assert q["options"][-1] == "iron" and q["marks"] == 2
