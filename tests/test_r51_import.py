"""Round 51: paper import honesty fixes (numbered sums, marks after options, lone option-like lines)."""
import pytest

from app.papers import import_pasted


def qs(text, lang="en"):
    return import_pasted(text, lang)["questions"]


def test_round_50_numeric_options_still_carry_on():
    r = qs("1. Sum of 1 and 2? (1)\n1) 3 2) 4\n3) 5 4) 6\n2. Next one? (1)")
    assert [q["options"] for q in r] == [["3", "4", "5", "6"], []]


def test_letter_options_do_not_continue_with_digit_labels():
    r = qs("1) Is 7 prime?\n(a) Yes (b) No\n3) Evaluate 2 × (1 + 4)")
    assert len(r) == 2 and r[0]["options"] == ["Yes", "No"]


def test_sums_ending_in_an_operator_are_not_options():
    r = qs("1. Pick\n1) 3 2) 4\n3) 5 + 4) 6")
    assert r[0]["options"] == ["3", "4"]


def test_no_marks_in_the_last_option():
    q = qs("1. Which is a metal?\n(a) Na (b) Cl (c) O (d) N [2 marks]")[0]
    assert q["options"] == ["Na", "Cl", "O", "N"] and q["marks"] == 2


@pytest.mark.parametrize("line", ["i) is used here in place of a bullet.", "A. P. J. Abdul Kalam was born in Rameswaram."])
def test_option_like_continuation_lines_are_kept(line):
    q = qs(f"1. Read the following.\n{line}\n2. Define osmosis. (2)")
    assert len(q) == 2 and line in q[0]["text"]


# round 52: ions, blood groups and grades end in + / - and are real options
@pytest.mark.parametrize("text,opts", [
    ("1. Which is an anion?\n(a) Na+ (b) K+\n(c) Cl- (d) Ca2+", ["Na+", "K+", "Cl-", "Ca2+"]),
    ("1. Blood group?\n(a) A+ (b) B+\n(c) AB+ (d) O-", ["A+", "B+", "AB+", "O-"]),
    ("1. Best grade?\n(a) A+ (b) B-\n(c) C+ (d) D-", ["A+", "B-", "C+", "D-"]),
])
def test_options_ending_in_plus_or_minus(text, opts):
    r = qs(text)
    assert len(r) == 1 and r[0]["options"] == opts


def test_digit_labelled_sum_still_not_options():
    assert qs("1. Pick\n1) 3 2) 4\n3) 5 + 4) 6")[0]["options"] == ["3", "4"]


# round 52: marks are taken from the last option only when it is clearly marks
@pytest.mark.parametrize("last,text", [
    ("(d) Both (1) and (2)", "Both (1) and (2)"),
    ("(d) f(4)", "f(4)"),
    ("(d) 2(3)", "2(3)"),
])
def test_last_option_text_is_not_cut(last, text):
    q = qs(f"1. Pick one\n(a) x (b) y (c) z {last}")[0]
    assert q["options"][-1] == text


def test_statement_options_keep_their_numbers():
    q = qs("1. Which?\n(a) Statement (1) (b) Statement (2) (c) Statement (3) (d) Statement (3)")[0]
    assert q["options"][-1] == "Statement (3)"


def test_real_marks_after_last_option_still_taken():
    q = qs("1. Unit of pressure?\n(a) newton (b) joule (c) watt (d) pascal (1)")[0]
    assert q["options"][-1] == "pascal" and q["marks"] == 1
    q = qs("1. எது?\nஅ. உயிர் ஆ. சுவாசம் (5)", "ta")[0]
    assert q["options"] == ["உயிர்", "சுவாசம்"] and q["marks"] == 5


# round 52: a lower-case roman line is a continuation, but keeps the marks and never swallows headings
def test_roman_continuation_keeps_marks():
    q = qs("1. Answer the following. (5)\ni) What is an acid?\nii) What is a base?")[0]
    assert q["marks"] == 5 and "(5)" not in q["text"]


def test_roman_heading_stays_a_heading():
    r = qs("1. Name a gas. (1)\ni) Fill in the blanks\n2. Name a metal. (1)")
    assert len(r) == 2 and "Fill in the blanks" not in r[0]["text"]


def test_conjunction_before_number_is_option_text():
    q = qs("1. Which is correct?\n(a) Only 1 (b) Only 2 (c) Neither (d) Both 1 and (2)")[0]
    assert q["options"][-1] == "Both 1 and (2)"
