"""Round 53 findings: one strict-xfail reproduction per real bug, in sections by engineer.
A fixed bug turns its test into a failure: remove the mark then."""

# =====================================================================================================
# SECTION C (engineer C: server and browser chaos). Append-only; each test is a minimal reproduction
# of a real bug. Strict xfail: when someone fixes the bug the test fails, as a reminder to remove the mark.
# =====================================================================================================
import json as _c_json
import pytest as _c_pytest
from fastapi.testclient import TestClient as _C_TestClient

_C_JSON = {"content-type": "application/json"}
_C_PAPER = "class10_science"
_C_NQ = len(_c_json.loads((__import__("pathlib").Path(__file__).parent.parent / "data/papers/class10_science.json")
                          .read_text(encoding="utf-8"))["questions"])


@_c_pytest.fixture()
def cc(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("PAPER_BUILDER", "1")
    monkeypatch.setenv("TTS_ENGINE", "browser")
    for k in ("GROQ_API_KEY", "WISPR_API_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.setenv(k, "")
    import importlib
    import app.main as m
    importlib.reload(m)
    c = _C_TestClient(m.app, raise_server_exceptions=False)
    r = c.post("/api/setup", json={"paper_id": _C_PAPER, "mode": "practice", "lang": "en"}).json()
    return c, m, r["id"], {"X-Session-Token": r["token"]}, tmp_path


def _c_blank():
    return [[] for _ in range(_C_NQ)]


def _c_say(c, sid, h, text):
    r = c.post("/api/clean", json={"text": text, "session_id": sid}, headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def _c_save(c, sid, h, answers, events, finished=False):
    return c.post("/api/session", headers=h, json={"id": sid, "paper_id": _C_PAPER, "answers": answers,
                                                   "events": events, "finished": finished})


@_c_pytest.mark.parametrize("path", ["/api/clean", "/api/intent", "/api/session"])
def test_R53_C1_lone_surrogate_gives_500(cc, path):
    c, _m, sid, h, _d = cc
    body = {"/api/clean": '{"text":"water \\ud800 boils"}', "/api/intent": '{"text":"water \\ud800 boils"}',
            "/api/session": _c_json.dumps({"id": sid, "paper_id": _C_PAPER, "answers": [["a \ud800"]] + [[]] * (_C_NQ - 1),
                                           "events": []})}[path]
    r = c.post(path, content=body.encode(), headers={**_C_JSON, **h})
    assert r.status_code < 500, (path, r.status_code)


@_c_pytest.mark.xfail(strict=True, reason="R53-C2: no version check on /api/session: an older save that arrives later replaces newer answers "
                      "(two tabs, or a retry that overtakes). The words stay in utterances.jsonl but leave the paper. Exam path.")
def test_R53_C2_stale_save_overwrites_newer_answers(cc):
    c, m, sid, h, d = cc
    u1, u2 = _c_say(c, sid, h, "water boils"), _c_say(c, sid, h, "at hundred degrees")
    e1 = [{"type": "dictate", "q": 0, "u": u1["uid"]}]
    e2 = e1 + [{"type": "dictate", "q": 0, "u": u2["uid"]}]
    a1, a2 = _c_blank(), _c_blank()
    a1[0], a2[0] = u1["sentences"], u1["sentences"] + u2["sentences"]
    assert _c_save(c, sid, h, a2, e2).status_code == 200  # the newer save is acknowledged
    _c_save(c, sid, h, a1, e1)  # the stale one arrives afterwards
    saved = _c_json.loads((d / sid / "session.json").read_text(encoding="utf-8"))
    assert saved["answers"][0] == a2[0], "an acknowledged answer was lost"


@_c_pytest.mark.xfail(strict=True, reason="R53-C3: deferred by lead: self-heal for students mid-exam outweighs the rare damaged+submitted case")
def test_R53_C3_damaged_session_json_reopens_a_submitted_paper(cc):
    c, m, sid, h, d = cc
    u = _c_say(c, sid, h, "water boils")
    a = _c_blank()
    a[0] = u["sentences"]
    assert _c_save(c, sid, h, a, [{"type": "dictate", "q": 0, "u": u["uid"]}], finished=True).json()["finished"]
    p = d / sid / "session.json"
    p.write_bytes(p.read_bytes()[:50])  # truncated
    r = _c_save(c, sid, h, _c_blank(), [])
    assert r.status_code != 200, "a paper that was submitted accepted a new save after its file was damaged"


@_c_pytest.mark.xfail(strict=True, reason="R53-C4: save_session writes session.json, then audit.jsonl, then answer_sheet.txt as three "
                      "atomic writes: a kill between them leaves the Exam log (and sheet text) one save behind. verify_backup reads "
                      "session.json, so the verdict is unaffected. Not on the answer path.")
def test_R53_C4_exam_log_can_lag_session_json(cc):
    c, m, sid, h, d = cc
    u1, u2 = _c_say(c, sid, h, "water boils"), _c_say(c, sid, h, "at hundred degrees")
    e1 = [{"type": "dictate", "q": 0, "u": u1["uid"]}]
    e2 = e1 + [{"type": "dictate", "q": 0, "u": u2["uid"]}]
    a1, a2 = _c_blank(), _c_blank()
    a1[0], a2[0] = u1["sentences"], u1["sentences"] + u2["sentences"]
    _c_save(c, sid, h, a1, e1)
    real = m.write_text_atomic

    class Killed(BaseException):
        pass

    def die_at_audit(p, text):
        if p.name == "audit.jsonl":
            raise Killed()  # the process dies between the two writes
        return real(p, text)
    m.write_text_atomic = die_at_audit
    try:
        _c_save(c, sid, h, a2, e2)
    except BaseException:
        pass
    finally:
        m.write_text_atomic = real
    n_session = len(_c_json.loads((d / sid / "session.json").read_text(encoding="utf-8"))["events"])
    n_audit = len((d / sid / "audit.jsonl").read_text(encoding="utf-8").splitlines())
    assert n_audit == n_session, f"session.json has {n_session} events, the Exam log has {n_audit}"


@_c_pytest.mark.parametrize("ch", [" ", " ", "\x85"])
def test_R53_C5_line_separator_in_an_utterance_loses_the_record(cc, ch):
    c, m, sid, h, d = cc
    u = _c_say(c, sid, h, f"water{ch}boils")
    assert u["uid"] in m.load_utterances(sid)
    a = _c_blank()
    a[0] = u["sentences"]
    r = _c_save(c, sid, h, a, [{"type": "dictate", "q": 0, "u": u["uid"]}])
    assert r.json()["integrity"]["ok"]


def test_R53_C6_marks_csv_non_ascii_paper_id(cc):
    c, *_ = cc
    assert c.get("/api/marks.csv", params={"paper_id": "நீர்"}).status_code < 500


@_c_pytest.mark.parametrize("bad", [[1], {"a": 1}])
def test_R53_C7_unhashable_uid_in_an_event(cc, bad):
    c, _m, sid, h, _d = cc
    assert _c_save(c, sid, h, _c_blank(), [{"type": "dictate", "q": 0, "u": bad}]).status_code < 500


@_c_pytest.mark.parametrize("damage", ["truncated", "binary", "list", "no token_hash"])
def test_R53_C8_damaged_setup_json_is_a_500(cc, damage):
    c, m, sid, h, d = cc
    p = d / sid / "setup.json"
    raw = p.read_bytes()
    p.write_bytes({"truncated": raw[:30], "binary": b"\x00\xff" * 30, "list": b"[]",
                   "no token_hash": _c_json.dumps({k: v for k, v in _c_json.loads(raw).items() if k != "token_hash"}).encode()}[damage])
    assert c.get(f"/api/session/{sid}", headers=h).status_code < 500
    assert c.post("/api/clean", json={"text": "water", "session_id": sid}, headers=h).status_code < 500


@_c_pytest.mark.parametrize("content", ["[1, 2, 3]", "{}", '{"answers": [[]], "events": []}'])
def test_R53_C9_session_json_of_the_wrong_shape(cc, content):
    c, m, sid, h, d = cc
    u = _c_say(c, sid, h, "water")
    a = _c_blank()
    a[0] = u["sentences"]
    assert _c_save(c, sid, h, a, [{"type": "dictate", "q": 0, "u": u["uid"]}]).status_code == 200
    (d / sid / "session.json").write_text(content)
    assert c.get(f"/sheet/{sid}").status_code < 500
    assert c.post("/api/clean", json={"text": "more", "session_id": sid}, headers=h).status_code < 500


def test_R53_C10_utterances_torn_inside_a_letter_locks_the_student_out(cc):
    c, m, sid, h, d = cc
    u = _c_say(c, sid, h, "water boils")
    p = d / sid / "utterances.jsonl"
    p.write_bytes(p.read_bytes() + '{"uid": "abc", "raw": "\u0ba8\u0bc0'.encode("utf-8")[:-1])  # cut inside the last letter
    a = _c_blank()
    a[0] = u["sentences"]
    r = _c_save(c, sid, h, a, [{"type": "dictate", "q": 0, "u": u["uid"]}])
    assert r.status_code == 200, f"every save now answers {r.status_code}"
    assert c.get(f"/sheet/{sid}").status_code < 500


@_c_pytest.mark.parametrize("victim", ["paper.json", "grades.json"])
def test_R53_C11_one_damaged_file_takes_down_the_list(cc, victim):
    c, m, sid, h, d = cc
    c.post("/api/class-start", json={"paper_id": _C_PAPER, "students": ["A"], "lang": "en", "mode": "practice"})
    u = _c_say(c, sid, h, "water")
    a = _c_blank()
    a[0] = u["sentences"]
    assert _c_save(c, sid, h, a, [{"type": "dictate", "q": 0, "u": u["uid"]}], finished=True).status_code == 200
    (d / sid / victim).write_text("{nope")
    assert c.get("/api/sessions").status_code < 500
    assert c.get("/api/marks.csv").status_code < 500


@_c_pytest.mark.parametrize("where,url", [("_classes", "/api/classes"), ("_papers", "/api/papers")])
def test_R53_C12_damaged_list_files(cc, where, url):
    c, m, sid, h, d = cc
    (d / where).mkdir(exist_ok=True)
    (d / where / "broken.json").write_text("{nope")
    assert c.get(url).status_code < 500


# =====================================================================================================
# SECTION A (engineer A: guide, teacher tour, accessibility). Append-only.
# Every section A finding needs a real browser, so its strict-xfail reproduction lives in tests/e2e (this file is a
# unit file with no browser): run them with `pytest tests/e2e/test_teacher_tour.py tests/e2e/test_a11y_pages.py`.
#   R53-A-1  tests/e2e/test_teacher_tour.py::test_R53_A1_focus_after_esc_on_make_exam_codes / _on_pause
#            busy() disables the button that opened a confirm dialog; after Esc the focus falls to <body>. Teacher page.
#   R53-A-2  tests/e2e/test_a11y_pages.py::test_R53_A2_teacher_page_marks_tamil_with_lang           Teacher page.
#   R53-A-3  tests/e2e/test_a11y_pages.py::test_R53_A3_student_page_marks_tamil_with_lang           STUDENT page (exam path).
#   R53-A-4  tests/e2e/test_a11y_pages.py::test_R53_A4_student_exam_view_has_one_h1                 STUDENT page (exam path).
#   R53-A-5  tests/e2e/test_a11y_pages.py::test_R53_A5_student_mode_pill_contrast                   STUDENT page (exam path).
#   R53-A-6  tests/e2e/test_a11y_pages.py::test_R53_A6_check_page_contrast_and_lang                 Check page.
#   R53-A-7  tests/e2e/test_a11y_pages.py::test_R53_A7_answer_paper_is_readable_and_has_headings    Answer paper (teacher).
#   R53-A-8  tests/e2e/test_a11y_pages.py::test_R53_A8_live_cards_do_not_skip_a_heading_level       Teacher page.
# =====================================================================================================


# =====================================================================================================
# SECTION B (engineer B: property tests and corpora). Append-only; strict xfail, one minimal reproduction
# per real bug. A fixed bug turns its test into a failure: remove the mark then.
# R53-B-1 is low; B-2 can lose a choose-question answer; B-3 .. B-5 are teacher-side (paper import).
# =====================================================================================================
from fastapi.testclient import TestClient as _B_TestClient  # noqa: E402

from app import engines as _b_engines  # noqa: E402
from app import papers as _b_papers  # noqa: E402
from app import scribe_core as _b_sc  # noqa: E402


@_c_pytest.mark.xfail(strict=True, reason="R53-B-1: a filler right after a restart cue hides the word that picks the phrase up again "
                      "(drop_restart runs before cleanup_rules removes fillers, scribe_core.py:110-146 vs :37-66), so 'no wait, I mean um "
                      "provided ...' keeps the cue and the first attempt; clean() is then not idempotent. Exam path (cleanup), but it only "
                      "KEEPS words the student said, never loses one; low. Fix: skip FILLER_TOKENS when looking for `after[0]`.")
def test_R53_B1_filler_after_restart_cue_keeps_the_first_attempt():
    raw = "Provided the temperature stays the same, no wait, I mean um provided the temperature is constant."
    assert _b_sc.clean_utterance(raw)["clean"] == "Provided the temperature is constant."


@_c_pytest.fixture()
def b_intent(monkeypatch):
    monkeypatch.setattr(_b_engines, "groq_enabled", lambda: False)
    from app.main import app as _app
    c = _B_TestClient(_app)

    def post(text, qtype="choose", lang="en"):
        opts = ["acid", "base", "salt", "water"]
        j = c.post("/api/intent", json={"text": text, "state": "answer", "qtype": qtype, "lang": lang,
                                        "options": opts if qtype == "choose" else []}).json()
        return j
    return post


# R53-B-2 fixed: scribe_core._letter_a_lead (choose questions only). Mark removed.
@_c_pytest.mark.parametrize("text", ["A, next", "A next", "The answer is A next question", "Option A next question",
                                     "Ma'am, A. where am I"])
def test_R53_B2_letter_A_before_a_command_is_dropped(b_intent, text):
    j = b_intent(text)
    assert j["intent"] is not None, text
    lead_words = _b_sc.words(j.get("lead") or "")
    assert "a" in lead_words, f"the answer A was dropped: {j}"


@_c_pytest.mark.xfail(strict=True, reason="R53-B-3: digit-labelled options one per line under a question numbered 'N.' are read as "
                      "numbered questions (papers.py import_pasted :684, P_OPT_LINE :593 takes letters only): 1 question + 4 options "
                      "becomes 5 questions. The count note ('5 questions were found: check that your paper has 5 too') is the only "
                      "warning. Teacher side, no exam path; low. Fix: treat 1) 2) 3) lines right after a question as options when "
                      "they number from 1 and the question uses another number style.")
def test_R53_B3_digit_options_one_per_line_become_questions():
    r = _b_papers.import_pasted("1. Which gas do plants take in?\n1) oxygen\n2) nitrogen\n3) argon\n4) helium", "en")
    assert len(r["questions"]) == 1 and r["questions"][0]["options"] == ["oxygen", "nitrogen", "argon", "helium"]


@_c_pytest.mark.xfail(strict=True, reason="R53-B-4: two digit-labelled options to a line, one of them containing '(1)': "
                      "'3) Both (1) and (2)   4) iron' splits at '(1)' and '(2)' (papers.py _more_options :633, P_OPT :592): the "
                      "second line becomes a new question with options ['and', '4) iron']. Teacher side; the count note warns; low. "
                      "Letter labels ('c. Both (1) and (2)   d. iron') are read correctly.")
def test_R53_B4_digit_options_with_numbers_inside_split_wrongly():
    r = _b_papers.import_pasted("1. Describe\n1) Cl-   2) Na+\n3) Both (1) and (2)   4) iron", "en")
    assert len(r["questions"]) == 1 and r["questions"][0]["options"] == ["Cl-", "Na+", "Both (1) and (2)", "iron"]


@_c_pytest.mark.xfail(strict=True, reason="R53-B-5: options inline on the question line are not read when one option contains '(1)': "
                      "'(c) Both (1) and (2)' breaks the label sequence, so the question stays a 'short' question with the options "
                      "in its text, and no note says the options were missed (papers.py _split_options :619). Teacher side; low.")
def test_R53_B5_inline_options_with_numbers_inside_are_not_read():
    r = _b_papers.import_pasted("1. Which? (a) hydrogen (b) neither (c) Both (1) and (2) (d) iron", "en")
    assert r["questions"][0]["type"] == "choose" and len(r["questions"][0]["options"]) == 4


# SECTION C (continued): findings that need a real browser live in tests/e2e/test_chaos_slow.py as strict xfails, because this
# file runs without Chrome:
#   R53-C2  (browser form)  test_two_tabs_keep_every_acknowledged_answer
#   R53-C13 test_reload_while_the_submit_question_is_waiting  (a reload between "I am done" and "yes" drops the pending submit)
#   R53-C14 test_teacher_results_tab_fits_a_phone             (select#sitting makes the Answer papers tab scroll sideways at 375 px)


@_c_pytest.mark.parametrize("content", [b"{nope", b""])
def test_R53_C15_damaged_exam_code_file_gives_a_500_on_join(cc, content):
    c, m, sid, h, d = cc
    r = c.post("/api/class-start", json={"paper_id": _C_PAPER, "students": ["A"], "lang": "en"}).json()["sessions"][0]
    (d / "_join" / (r["code"].replace("-", "") + ".json")).write_bytes(content)
    assert c.post("/api/join", json={"code": r["code"]}).status_code < 500
