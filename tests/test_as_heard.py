"""Round 41, A2: "as heard" lines on the answer paper, and replay() giving utterance ids on request."""
import pytest

from app.scribe_core import ReplayError, replay
from tests.test_api import N_Q, blank, client, save  # noqa: F401  (client is the fixture)


def utt(uid, sentences, audio=None, raw=None):
    return {"uid": uid, "sentences": sentences, "audio": audio, "raw": raw if raw is not None else " ".join(sentences)}


UTTS = {"a": utt("a", ["One.", "Two."], "ea.wav"), "b": utt("b", ["Three."], "eb.wav"), "c": utt("c", ["Four."], None),
        "d": utt("d", ["Five."], "ed.wav")}


def both(events, n=2):
    plain = replay(events, n, UTTS)
    full = replay(events, n, UTTS, with_uids=True)
    assert len(plain) == 2 and len(full) == 3
    assert full[:2] == plain  # the same answers and the same sources, with or without ids
    return full


def test_replay_without_uids_is_the_old_two_tuple_of_audio_names():
    ans, src = replay([{"type": "dictate", "q": 0, "u": "a"}, {"type": "dictate", "q": 0, "u": "c"}], 1, UTTS)
    assert ans == {0: ["One.", "Two.", "Four."]} and src == {0: ["ea.wav", "ea.wav", None]}


def test_uids_line_up_after_say_replace_delete_and_undo():
    ev = [{"type": "dictate", "q": 0, "u": "a"}]
    ans, src, uids = both(ev)
    assert uids[0] == ["a", "a"] and src[0] == ["ea.wav", "ea.wav"]
    ev.append({"type": "replace", "q": 0, "n": 2, "u": "b"})
    ans, src, uids = both(ev)
    assert ans[0] == ["One.", "Three."] and uids[0] == ["a", "b"] and src[0] == ["ea.wav", "eb.wav"]
    ev.append({"type": "insert", "q": 0, "after": 1, "u": "d"})
    ans, src, uids = both(ev)
    assert ans[0] == ["One.", "Five.", "Three."] and uids[0] == ["a", "d", "b"]
    ev.append({"type": "delete", "q": 0, "n": 1})
    ans, src, uids = both(ev)
    assert uids[0] == ["d", "b"] and src[0] == ["ed.wav", "eb.wav"]
    ev.append({"type": "undo", "q": 0})
    ans, src, uids = both(ev)
    assert uids[0] == ["a", "d", "b"] and ans[0] == ["One.", "Five.", "Three."]
    ev.append({"type": "clear", "q": 0})
    assert both(ev)[2][0] == []


def test_replay_still_refuses_what_it_refused():
    with pytest.raises(ReplayError):
        replay([{"type": "dictate", "q": 0, "u": "nope"}], 1, UTTS, with_uids=True)
    with pytest.raises(ReplayError):
        replay([{"type": "dictate", "q": 0, "u": "a"}, {"type": "dictate", "q": 0, "u": "a"}], 1, UTTS, with_uids=True)


# ---------------------------------------------------------------- the paper
def setup(c, mode="exam", lang="en"):
    r = c.post("/api/setup", json={"paper_id": "class10_science", "mode": mode, "lang": lang, "student": "Asha"}).json()
    return r["id"], {"X-Session-Token": r["token"]}


def say(c, sid, h, text, kind="text"):
    r = c.post("/api/clean", json={"text": text, "session_id": sid, "kind": kind}, headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def finish(c, sid, h, per_q):
    """per_q: {question index: [utterance, ...]} saved the proper way. Returns the sheet's HTML."""
    ans, ev = blank(), [{"type": "start", "q": 0}]
    for q, us in per_q.items():
        for u in us:
            ans[q] = ans[q] + u["sentences"] if not (u.get("replace")) else u["sentences"]
            ev.append({"type": "dictate", "q": q, "u": u["uid"]})
    r = save(c, sid, h, ans, ev, finished=True)
    assert r.status_code == 200 and r.json()["integrity"]["ok"], r.text
    return c.get(f"/sheet/{sid}", params={"k": h["X-Session-Token"]}).text


def test_a_corrected_blank_shows_what_was_heard(client):
    c, _ = client
    sid, h = setup(c)
    page = finish(c, sid, h, {0: [say(c, sid, h, "carbon dioxide, no wait, I mean oxygen", "blank")]})
    assert 'class="as-heard"' in page and "<span>Heard:</span> “carbon dioxide, no wait, I mean oxygen”" in page
    assert "Nothing was added." in page and 'class="as-heard-key"' in page
    assert "/static/sheet.css" in page and "Answers verified" in page


def test_a_clean_answer_shows_no_line_and_no_key(client):
    c, _ = client
    sid, h = setup(c)
    page = finish(c, sid, h, {2: [say(c, sid, h, "Current is proportional to voltage.")]})
    assert 'class="as-heard"' not in page and 'class="as-heard-key"' not in page


def test_case_and_punctuation_alone_are_not_a_difference(client):
    c, _ = client
    sid, h = setup(c)
    page = finish(c, sid, h, {2: [say(c, sid, h, "current   flows , always")]})
    assert 'class="as-heard"' not in page


def test_a_filler_in_a_sentence_answer_is_shown_once_with_its_number(client):
    c, _ = client
    sid, h = setup(c)
    page = finish(c, sid, h, {2: [say(c, sid, h, "Current flows."), say(c, sid, h, "Um, Resistance stays the same.")]})
    assert '<ul class="as-heard">' in page and page.count("as heard:") == 1
    assert "<span>Sentence 2 as heard:</span> “Um, Resistance stays the same.”" in page


def test_the_paper_prints_the_lines_too(client):
    c, _ = client
    sid, h = setup(c)
    page = finish(c, sid, h, {0: [say(c, sid, h, "carbon dioxide, no wait, I mean oxygen", "blank")]})
    import app.main as m  # printing=True keeps them: no sound and no boxes, but the same words
    printed = "".join(m._sheet_parts(sid, printing=True)["rows"])
    assert "no wait" in printed and 'class="as-heard"' in printed


def test_markup_in_what_was_heard_is_escaped(client):
    c, _ = client
    sid, h = setup(c)
    page = finish(c, sid, h, {2: [say(c, sid, h, "Um, <script>alert(1)</script> the current flows.")]})
    assert "<script>alert(1)</script>" not in page
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page


def test_tamil_labels(client):
    c, _ = client
    sid, h = setup(c, lang="ta")
    page = finish(c, sid, h, {0: [say(c, sid, h, "கார்பன் டை ஆக்சைடு இல்ல இல்ல ஆக்சிஜன்", "blank")]})
    assert "கேட்டது:" in page and "எதுவும் சேர்க்கப்படவில்லை." in page and "Heard:" not in page
