"""Round 53 K3: an answer said before a command is never lost.

4,000 generated utterances in the shape  [polite?] H [sep] T [thanks?]  go through /api/intent with the
Groq key off (rules only), in both languages and all four question types.
  H = a content answer from the paper's vocabulary (no command, chatter or option word)
  T = a command from the run sheets' vocabulary, or nothing

H's words must survive: they are in `lead`, or the reply is intent None (the whole text is dictation),
or the app asks first (`near_command`), or a choice was resolved. A head that is only lead-in talk or
chatter may be dropped ("Right. Next question." writes nothing: the round 52 decision).
Mirrors the client: static/app.js intentOf() :861 and the lead handling at :937.

Seeded (EZHUTHU_SEED, default 53); a failure prints the seed, the case index and repr(input)."""
import pytest
from fastapi.testclient import TestClient

from app import engines
from app import scribe_core as sc
from app.main import app
from tests import gen

N = 4000
SLOW_N = 20000


@pytest.fixture(autouse=True)
def _no_groq(monkeypatch):
    monkeypatch.setattr(engines, "groq_enabled", lambda: False)


def _body(text, lang, qtype):
    o, alt = gen.options_for(lang)
    return {"text": text, "state": "answer", "qtype": qtype, "lang": lang,
            "options": o if qtype == "choose" else [], "alt_options": alt if qtype == "choose" else []}


def known_b2(h, qtype):
    """R53-B-2 (tests/test_r53_found.py): on a choose question the letter "A" is the article "a", a filler
    word, so "A, next" / "A next" / "Option A next question" / "The answer is A next question" take the
    command and lose the letter. Those cases are counted but not asserted until it is fixed."""
    return qtype == "choose" and sc.words(h)[-1:] == ["a"]


def _contiguous(small, big):
    return any(big[k:k + len(small)] == small for k in range(len(big) - len(small) + 1))


def run(n, salt):
    c = TestClient(app)
    r = gen.rng(salt)
    col = gen.Collector("K3 answer safety")
    seen = {"lead": 0, "none": 0, "near": 0, "choice": 0, "edit": 0, "b2": 0}
    for i in range(n):
        text, lang, qtype, h, t = gen.answer_case(r)
        resp = c.post("/api/intent", json=_body(text, lang, qtype))
        if resp.status_code != 200:
            col.check(False, i, (text, lang, qtype), "HTTP status", resp.status_code)
            continue
        j = resp.json()
        it, lead, near, choice, edit = j["intent"], j.get("lead"), j["near_command"], j["choice"], j["edit"]
        where = (text, lang, qtype)
        if known_b2(h, qtype):
            seen["b2"] += 1
            continue
        if it is not None:
            col.check(it["intent"] not in ("finish", "yes"), i, where, "finish / yes obeyed with an answer present", j)
        hw = sc.words(h)
        if edit is not None:
            # an edit never carries text, so the head would be lost; none of the generated commands is an edit
            col.check(False, i, where, "edit command taken from an answer + navigation", j)
            continue
        if it is None:
            seen["none"] += choice is None and near is None
            seen["near"] += near is not None
            seen["choice"] += choice is not None
            continue  # dictation, a question, or a resolved choice: the words are kept or asked about
        # a command was obeyed: the head must be in `lead` (written first by the client)
        seen["lead"] += 1
        if lead is None:
            col.check(False, i, where, "command obeyed with no lead: the answer is dropped", j)
            continue
        lw = sc.words(lead)
        kept = _contiguous(hw, lw)
        content_free = sc.lead_talk(h) or sc.is_chatter(h)
        col.check(kept or content_free, i, where, "head words missing from lead", {"lead": lead, "H": h, "intent": it})
    col.done()
    return seen


def test_answer_before_command_is_kept():
    seen = run(N, "k3")
    # the corpus must exercise every path, or the invariant means nothing
    assert seen["lead"] > 500 and seen["none"] > 100, seen


def test_the_run_sheet_chatter_decision_still_holds():
    """Round 52: chatter before a command is never written ("Right. Next question." writes nothing)."""
    c = TestClient(app)
    for text in ("Right. Next question.", "Good. Next question.", "Okay thank you. Next question."):
        j = c.post("/api/intent", json=_body(text, "en", "blank")).json()
        assert j["intent"] and j["intent"]["intent"] == "next" and not j.get("lead"), (text, j)


@pytest.mark.slow
def test_answer_before_command_is_kept_big():
    run(SLOW_N, "k3-slow")
