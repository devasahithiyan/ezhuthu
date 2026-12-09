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
