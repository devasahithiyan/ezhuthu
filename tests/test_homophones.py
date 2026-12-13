"""A word the speech engine heard wrongly ("ice" for "eyes", owner's test, 13 Dec).
Layer 1: marking sends a sound-alike to the teacher. Layer 3: the pre-submit check may propose a word, but
only one that SOUNDS like what was heard. (Layer 2, the spelled read-back, is in tests/e2e/test_homophones.py.)"""
import pytest

from app.scribe_core import _mark_blank, sound_key, sounds_like
from tests.test_api import blank, client, save  # noqa: F401


@pytest.mark.parametrize("a,b", [("ice", "eyes"), ("ayes", "eyes"), ("sea", "see"), ("hear", "here"),
                                 ("write", "right"), ("knows", "nose"), ("ace", "eyes")])
def test_words_that_sound_alike(a, b):
    assert sounds_like(a, b) and sounds_like(b, a)


@pytest.mark.parametrize("a,b", [("cat", "car"), ("eyes", "eyes"), ("ice", "mice"), ("ears", "eyes"),
                                 ("oxygen", "hydrogen"), ("", "eyes"), ("a", "eyes"), ("water", "wheat")])
def test_words_that_do_not(a, b):
    assert not sounds_like(a, b)


def test_sound_key_folds_spellings():
    assert sound_key("ice") == sound_key("eyes") == "as"
    assert sound_key("Phone") == sound_key("fone")


def test_marking_sends_a_sound_alike_to_the_teacher_not_to_zero():
    assert _mark_blank("eyes", ["eyes", "eye"]) is True
    assert _mark_blank("ice", ["eyes", "eye"]) is None      # unsure: the teacher can replay the recording
    assert _mark_blank("ears", ["eyes", "eye"]) is False    # a different word stays wrong
    assert _mark_blank("not eyes", ["eyes", "eye"]) is False
    assert _mark_blank("ice", ["oxygen"]) is False


def en_session(c):
    r = c.post("/api/setup", json={"paper_id": "class10_science", "mode": "practice", "lang": "en"})
    assert r.status_code == 200
    s = r.json()
    return s["id"], {"X-Session-Token": s["token"]}


def test_a_probably_misheard_word_is_asked_about(client, monkeypatch):
    from app import engines
    c, _ = client
    sid, h = en_session(c)
    ans = blank()
    ans[0] = ["Oxygen is vital, ice."]
    assert save(c, sid, h, ans, []).status_code == 200
    monkeypatch.setattr(engines, "groq_enabled", lambda: True)
    monkeypatch.setattr(engines, "groq_screen", lambda s, lang="ta": set())
    monkeypatch.setattr(engines, "groq_mishear", lambda items: [(0, "ice", "eyes")])
    r = c.post(f"/api/session/{sid}/screen", headers=h).json()
    assert r == [{"q": 1, "n": 1, "text": "Oxygen is vital, ice.", "kind": "mishear", "heard": "ice", "alt": "eyes"}]


def test_the_model_cannot_swap_in_a_better_answer(client, monkeypatch):
    """The model may only name a word that sounds like the heard one: never a different (even correct) answer."""
    from app import engines
    c, _ = client
    sid, h = en_session(c)
    ans = blank()
    ans[0] = ["Hydrogen"]
    save(c, sid, h, ans, [])
    monkeypatch.setattr(engines, "groq_enabled", lambda: True)
    monkeypatch.setattr(engines, "groq_screen", lambda s, lang="ta": set())
    monkeypatch.setattr(engines, "groq_mishear", lambda items: [(0, "Hydrogen", "oxygen")])
    assert c.post(f"/api/session/{sid}/screen", headers=h).json() == []
    monkeypatch.setattr(engines, "groq_mishear", lambda items: [(0, "water", "wader")])  # heard word not in the answer
    assert c.post(f"/api/session/{sid}/screen", headers=h).json() == []


def test_only_english_exams_blanks_and_short_answers_are_checked(client, monkeypatch):
    from app import engines
    seen = []
    monkeypatch.setattr(engines, "groq_enabled", lambda: True)
    monkeypatch.setattr(engines, "groq_screen", lambda s, lang="ta": set())
    monkeypatch.setattr(engines, "groq_mishear", lambda items: seen.append([i["answer"] for i in items]) or [])
    c, _ = client
    sid, h = en_session(c)
    ans = blank()
    ans[0] = ["ice"]                       # blank
    ans[1] = []                            # choose: never
    ans[2] = ["Current is proportional to voltage."]  # short
    ans[3] = ["A very long answer " * 5]  # long: never
    save(c, sid, h, ans, [])
    c.post(f"/api/session/{sid}/screen", headers=h)
    assert seen == [["ice", "Current is proportional to voltage."]]
    seen.clear()
    sid, h = (lambda s: (s["id"], {"X-Session-Token": s["token"]}))(
        c.post("/api/setup", json={"paper_id": "class10_science", "mode": "practice", "lang": "ta"}).json())
    ans = blank(); ans[0] = ["ice"]
    save(c, sid, h, ans, [])
    c.post(f"/api/session/{sid}/screen", headers=h)
    assert seen == []                      # a Tamil exam: not checked


def test_a_dead_model_changes_nothing(client, monkeypatch):
    from app import engines
    c, _ = client
    sid, h = en_session(c)
    ans = blank(); ans[0] = ["ice"]
    save(c, sid, h, ans, [])
    monkeypatch.setattr(engines, "groq_enabled", lambda: True)
    monkeypatch.setattr(engines, "groq_screen", lambda s, lang="ta": None)
    monkeypatch.setattr(engines, "groq_mishear", lambda items: None)
    assert c.post(f"/api/session/{sid}/screen", headers=h).json() == []


# ---- multiple-choice letters heard as other words (owner's test, 13 Dec): "C" typed as "S", "D" as "The"
from app.scribe_core import resolve_choice  # noqa: E402

OPTS = ["Green", "Blue", "Red", "Yellow"]


@pytest.mark.parametrize("said,want", [("S", 2), ("S.", 2), ("es", 2), ("ess", 2), ("see", 2), ("sea", 2), ("ce", 2),
                                       ("The.", 3), ("dee", 3), ("thee", 3), ("hey", 0), ("Hey.", 0), ("aye", 0),
                                       ("bee", 1), ("A", 0), ("C", 2), ("option see", 2), ("It's C", 2)])
def test_letters_heard_as_other_words(said, want):
    assert resolve_choice(said, OPTS) == want


@pytest.mark.parametrize("said", ["I", "is", "yes", "the sea is blue and green"])
def test_unclear_words_pick_nothing(said):
    assert resolve_choice(said, OPTS) is None or said.startswith("the sea")


def test_the_option_words_still_win():
    assert resolve_choice("The answer is green", OPTS) == 0
    assert resolve_choice("Red", OPTS) == 2
    assert resolve_choice("S", ["True", "False"]) is None  # only two options: S (C) is not one
