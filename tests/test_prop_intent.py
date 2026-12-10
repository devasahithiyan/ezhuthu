"""Round 53 K2: the intent and choice parsers never raise, are deterministic, and stay in range.

Seeded (EZHUTHU_SEED, default 53); a failure prints the seed, the case index and repr(input)."""
import time

import pytest

from app import scribe_core as sc
from tests import gen

N = 1500
STATES = ["answer", "confirm", "welcome", "edit", "pick", "none", ""]
KNOWN = set(sc.INTENT_WORDS) | (set(sc.PHRASE_INTENTS) - {"lastq"}) | {"clear", "goto"}
ACTIONS = ["", "finish", "delete", "clear", "edit", "replace", "maybeCommand", "undo", "unknown-action"]
CONFIRM = {"yes", "no", "move", "unclear"}
SLOW_CALL_S = 0.5  # one parse of one utterance: a regex that backtracks would show here first


def _strings(n, salt):
    r = gen.rng(salt)
    out = [gen.any_string(r) for _ in range(n)]
    # fixed awkward ones: empty, long, control characters, emoji, a number too big for a question
    out += ["", " ", "x" * 5000, "அடுத்த கேள்வி " * 400, "\x00" * 50, "😀" * 200, "go to question 100", "go to question 0",
            "go to question 99999999999999999999", "கேள்வி 0 போங்க", "கேள்வி 1000-க்கு போங்க", "question -3", "go to 100",
            "spell sentence 500", "flag question 123", "நூற்றி ஐம்பது கேள்விக்கு போ"]
    return out


def _opts(r):
    lang = r.choice(("ta", "en"))
    o, alt = gen.options_for(lang)
    k = r.random()
    if k < .1:
        return [], []
    if k < .2:
        return ["", " ", "yes", "no"], []
    if k < .3:
        return list(gen.TERMS[lang][:6]), []
    return o, alt


def _n_ok(n):
    # The plan said 1..99. The parser also returns 0 and numbers up to 3 digits for "go to question 0" /
    # "question 150" on purpose: the page range-checks every n before it acts (static/app.js:1074 for
    # goto, :1110 for flag / spell -> "there is no question N"). What must hold is that n is None, -1 for
    # "last", or a small non-negative integer, never a huge number, a float or a string.
    return n is None or (isinstance(n, int) and not isinstance(n, bool) and (n == -1 or 0 <= n <= 999))


def test_intent_parsers_hold_on_any_string():
    r = gen.rng("k2-opts")
    col = gen.Collector("K2 intent")
    worst = [0.0, None]
    for i, text in enumerate(_strings(N, "k2")):
        opts, alt = _opts(r)
        state = STATES[i % len(STATES)]
        action = ACTIONS[i % len(ACTIONS)]
        t0 = time.perf_counter()
        try:
            a = sc.parse_intent(text, state)
            a2 = sc.parse_intent(text, state)
            sp = sc.split_trailing_command(text, opts)
            sp2 = sc.split_trailing_command(text, opts)
            cr = sc.confirm_reply(text, action)
            nc = sc.near_command(text)
            de = sc.direct_edit(text)
            rc = sc.resolve_choice(text, opts)
            ra = sc.resolve_choice_any(text, opts, alt)
            ra2 = sc.resolve_choice_any(text, opts, alt)
            bl = sc.blank_answer(text)
        except Exception as e:  # noqa: BLE001
            col.check(False, i, text, "raises", f"{type(e).__name__}: {e}")
            continue
        dt = time.perf_counter() - t0
        if dt > worst[0]:
            worst = [dt, text]
        col.check(dt < SLOW_CALL_S, i, text, "one utterance took over 0.5 s", f"{dt:.2f}s")
        col.check((a, sp, ra) == (a2, sp2, ra2), i, text, "not deterministic")
        if a is not None:
            col.check(a["intent"] in KNOWN, i, text, "unknown intent", a)
            col.check(_n_ok(a["n"]), i, text, "intent n out of range (not None, -1 or 0..999)", (state, a))
        if sp is not None:
            lead, it = sp
            col.check(it["intent"] in KNOWN, i, text, "split: unknown intent", it)
            col.check(_n_ok(it["n"]), i, text, "split: n out of range", it)
            wl, wt = sc.words(lead), sc.words(text)
            col.check(wt[:len(wl)] == wl or _subseq(wl, wt), i, text, "split: lead is not a prefix of the text", lead)
            col.check(sc.words(lead) != wt or not wl, i, text, "split: the whole text became the lead", lead)
        col.check(cr["reply"] in CONFIRM, i, text, "confirm_reply: unknown reply", cr)
        col.check(isinstance(cr["rest"], str), i, text, "confirm_reply: rest is not a string", cr)
        col.check(nc is None or nc in KNOWN | {"edit"}, i, text, "near_command: unknown", nc)
        col.check(rc is None or (isinstance(rc, int) and 0 <= rc < len(opts)), i, text, "resolve_choice out of range", (rc, opts))
        col.check(ra is None or (isinstance(ra, int) and 0 <= ra < len(opts)), i, text, "resolve_choice_any out of range", (ra, opts))
        col.check(de is None or isinstance(de, dict), i, text, "direct_edit: not a dict", de)
        col.check(isinstance(bl, str) and _subseq(sc.words(bl), sc.words(text)), i, text, "blank_answer not a subsequence", bl)
    col.done()


def _subseq(small, big):
    it = iter(big)
    return all(w in it for w in small)


def test_resolve_choice_with_the_papers_own_options():
    """Every option, said in either language, picks itself (and only itself)."""
    for lang in ("ta", "en"):
        o, alt = gen.options_for(lang)
        for k, text in enumerate(o):
            assert sc.resolve_choice_any(text, o, alt) == k, (lang, text)
        for k, text in enumerate(alt):
            assert sc.resolve_choice_any(text, o, alt) == k, (lang, text, "other language")


def test_mark_objective_stays_within_the_papers_marks():
    r = gen.rng("k2-marks")
    col = gen.Collector("K2 marks")
    total = sum(q["marks"] for q in gen.PAPER["questions"])
    for i in range(1500):
        lang = r.choice(("ta", "en"))
        answers = []
        for q in gen.PAPER["questions"]:
            k = r.random()
            if k < .15:
                a = []
            elif k < .35:
                a = [gen.junk(r)]
            elif q["type"] == "choose":
                a = [r.choice([o[lang] for o in q["options"]] + gen.LETTERS[lang])]
            elif q["type"] == "blank":
                a = [r.choice(q["accept"] + gen.TERMS[lang] + ["not " + q["accept"][0]])]
            else:
                a = [gen.pick_sentence(r, lang)]
            answers.append(a)
        if r.random() < .1:
            answers = answers[:r.randint(0, len(answers))]  # fewer answers than questions
        try:
            m = sc.mark_objective(gen.PAPER, answers, lang)
        except Exception as e:  # noqa: BLE001
            col.check(False, i, answers, "raises", repr(e))
            continue
        col.check(0 <= m["got"] <= m["possible"] <= total, i, answers, "totals outside the paper's marks", m)
        col.check(0 <= m["unsure"] <= len(m["per"]), i, answers, "unsure count out of range", m)
        col.check(all(0 <= k < len(gen.PAPER["questions"]) for k in m["per"]), i, answers, "per-question index out of range", m)
        col.check(all(v in (True, False, None) for v in m["per"].values()), i, answers, "per-question value", m)
        col.check(m["got"] == sum(gen.PAPER["questions"][k]["marks"] for k, v in m["per"].items() if v), i, answers,
                  "got is not the sum of the marks of the correct ones", m)
    col.done()


@pytest.mark.slow
def test_intent_parsers_big():
    r = gen.rng("k2-big")
    col = gen.Collector("K2 intent big")
    for i in range(60000):
        text = gen.any_string(r)
        for state in ("answer", "confirm"):
            try:
                a = sc.parse_intent(text, state)
                sc.split_trailing_command(text, ())
                sc.confirm_reply(text, "finish")
            except Exception as e:  # noqa: BLE001
                col.check(False, i, text, "raises", repr(e))
                continue
            if a is not None:
                col.check(a["intent"] in KNOWN and _n_ok(a["n"]), i, text, "bad intent", a)
    col.done()
