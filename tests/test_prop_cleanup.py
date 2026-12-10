"""Round 53 K1: cleanup and sentence splitting hold on 5,000 generated utterances.

Seeded (EZHUTHU_SEED, default 53); a failure prints the seed, the case index and repr(input)."""
import re
import unicodedata

import pytest

from app import scribe_core as sc
from tests import gen

N = 5000
SLOW_N = 50000


def _cases(n, salt="k1"):
    r = gen.rng(salt)
    return [gen.utterance(r) for _ in range(n)]


def _has_filler_or_restart(raw):
    """Independent of the cleanup code: does this input contain anything cleanup may remove?"""
    ws = sc.words(raw)
    if any(w in sc.FILLER_TOKENS for w in ws):
        return True
    if any(tuple(ws[:len(p)]) == p for p in sc.LEADING_FILLER_PHRASES):
        return True
    keys = [re.sub(r"[^\w஀-௿]", "", t).lower() for t in raw.split()]
    return any(tuple(keys[i:i + len(c)]) == c for c in sc.RESTART_CUES for i in range(len(keys)))


def run(n, salt="k1"):
    col = gen.Collector("K1 cleanup")
    for i, raw in enumerate(_cases(n, salt)):
        try:
            c = sc.clean_utterance(raw)
            rules = sc.cleanup_rules(raw)
            sc.drop_restart(raw)
            sc.split_sentences(raw)
            ba = sc.blank_answer(raw)
        except Exception as e:  # noqa: BLE001
            col.check(False, i, raw, "raises", repr(e))
            continue
        clean = c["clean"]
        col.check(c["guard_ok"], i, raw, "guard_ok is False (cleanup added a word; the fallback hid it)", c["untraced"])
        col.check(sc.trace_check(raw, clean)[0], i, raw, "trace_check(raw, clean) fails", clean)
        col.check(sc.trace_check(raw, rules)[0] or not c["guard_ok"], i, raw, "cleanup_rules output not traced", rules)
        col.check(sc.words(" ".join(c["sentences"])) == sc.words(clean), i, raw,
                  "words(sentences) != words(clean)", (c["sentences"], clean))
        if not _has_filler_or_restart(raw):
            col.check(sc.words(clean) == sc.words(raw), i, raw, "words changed with no filler/restart", clean)
        if unicodedata.normalize("NFC", raw) == raw:
            col.check(unicodedata.normalize("NFC", clean) == clean, i, raw, "NFC in, not NFC out", clean)
        # A sentence may only start with a combining mark when the INPUT already had a word that starts
        # with one (random-character junk): the invariant is that a split never leaves a mark behind.
        if not any(unicodedata.category(t[:1])[0] == "M" for t in raw.split()):
            for s in c["sentences"]:
                col.check(unicodedata.category(s[:1])[0] != "M", i, raw, "sentence starts with a combining mark", s)
        # blank_answer only drops words
        col.check(_subsequence(sc.words(ba), sc.words(raw)), i, raw, "blank_answer words not a subsequence", ba)
    col.done()


def _subsequence(small, big):
    it = iter(big)
    return all(w in it for w in small)


def test_cleanup_properties_default_seed():
    run(N)


@pytest.mark.slow
def test_cleanup_properties_big():
    run(SLOW_N, "k1-slow")


def test_decimals_and_abbreviations_are_never_split():
    r = gen.rng("k1-decimals")
    col = gen.Collector("K1 decimals")
    for i in range(1500):
        d, ab = r.choice(gen.DECIMALS), r.choice(gen.ABBREVS)
        a, b, c = (gen.pick_sentence(r, "en").rstrip(".") for _ in range(3))
        # the pieces after the number / abbreviation are plain lowercase words
        tail = r.choice(["the value", "of water", "per second", "in the lab"])
        raw = f"{a} {d} {tail}. {b} {ab} {tail} {c}."
        sents = sc.clean_utterance(raw)["sentences"]
        col.check(any(f"{d} {tail.split()[0]}" in s for s in sents), i, raw, "decimal split", sents)
        col.check(any(f"{ab} {tail.split()[0]}" in s for s in sents), i, raw, "abbreviation split", sents)
        sp = sc.split_sentences(f"{d} {tail}. {ab} {tail}.")
        col.check(len(sp) == 2, i, raw, "split_sentences split inside a decimal/abbreviation", sp)
    col.done()


def test_blank_answer_keeps_the_content_word():
    r = gen.rng("k1-blank")
    col = gen.Collector("K1 blank_answer")
    lead = ["", "The answer is", "it is", "I think it's", "um", "Maybe"]
    closing = ["", "that's the answer", "that is right", "அதுதான் பதில்"]
    n = 0
    for i in range(1500):
        lang = r.choice(("ta", "en"))
        term = r.choice(gen.TERMS[lang])
        ws = sc.words(term)
        if (set(ws) & (sc.BLANK_LEAD | sc.BLANK_NOISE | sc.BLANK_CUES | sc.BLANK_CLOSING | sc.MARK_NEG)
                or sc.parse_intent(term, "answer") or sc.is_chatter(term)):
            continue
        n += 1
        raw = f"{r.choice(lead)} {term} {r.choice(closing)}".strip()
        out = sc.blank_answer(raw)
        col.check(set(ws) <= set(sc.words(out)) and bool(sc.words(out)), i, raw, "content word lost", out)
        col.check(_subsequence(sc.words(out), sc.words(raw)), i, raw, "output not a subsequence", out)
    assert n > 300
    col.done()


def _filler_right_after_a_restart_cue(raw):
    """"no wait I mean um chloroplast": drop_restart runs before fillers are removed, so the filler
    hides the word that picks the phrase up again and the first pass keeps the cue (R53-B-1).
    Those inputs are excluded from the idempotence property; test_r53_found.py holds the finding."""
    keys = [re.sub(r"[^\w\u0B80-\u0BFF]", "", t).lower() for t in raw.split()]
    for i in range(len(keys)):
        for cue in sc.RESTART_CUES:
            e = i + len(cue)
            if tuple(keys[i:e]) == cue and e < len(keys) and keys[e] in sc.FILLER_TOKENS:
                return True
    return False


def test_clean_is_idempotent():
    """clean(clean(x)) == clean(x). The first pass adds the sentence marks; a second pass must not
    change a word or add a mark that is not already there. Triage of round 53: the only
    non-idempotent family is R53-B-1 above (a filler right after a restart cue)."""
    col = gen.Collector("K1 idempotence")
    for i, raw in enumerate(_cases(N, "k1-idem")):
        if _filler_right_after_a_restart_cue(raw):
            continue
        a = sc.clean_utterance(raw)["clean"]
        b = sc.clean_utterance(a)["clean"]
        col.check(b == a, i, raw, "clean(clean(x)) != clean(x)", (a, b))
    col.done()
