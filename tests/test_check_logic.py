"""The "Test this computer" page: its verdicts (run in node) and guards against drift from the exam."""
import json
import re
import shutil
from pathlib import Path

import pytest

from tests.test_js import APP, PROMPTS, STATIC, run, pytestmark  # noqa: F401

LOGIC = f'import * as L from "file://{STATIC / "check_logic.js"}";\n'
LINES = f'import {{ CHECK }} from "file://{STATIC / "check_lines.js"}";\n'


def call(fn: str, arg: dict | list | str, *more) -> dict:
    args = ", ".join(json.dumps(a, ensure_ascii=False) for a in (arg, *more))
    return run(LOGIC + f"console.log(JSON.stringify(L.{fn}({args})));")


@pytest.mark.parametrize("text,lang,code,level", [
    ("வணக்கம்", "ta", "L_OK", "ok"),
    ("வணக்கம்.", "ta", "L_OK", "ok"),
    ("Vanakkam", "ta", "L_WANT_TA", "fix"),
    ("வணக்கம் hello", "ta", "L_MIXED", "warn"),
    ("123.", "ta", "L_NONE", "warn"),
    ("Hello.", "en", "L_OK", "ok"),
    ("ஹலோ", "en", "L_WANT_EN", "fix"),
    ("வணக்கம் hello", "en", "L_MIXED", "warn"),
    ("", "ta", "L_UNTESTED", "warn"),
])
def test_language_verdict(text, lang, code, level):
    v = call("langVerdict", text, lang)
    assert (v["code"], v["level"]) == (code, level)
    if text and code != "L_OK":
        assert text in v["text"]


def test_language_fix_texts():
    assert "set the language to Tamil" in call("langVerdict", "Vanakkam", "ta")["text"]
    assert "set Wispr Flow's language to English" in call("langVerdict", "ஹலோ", "en")["text"]


def mic(**kw):
    base = {"secure": True, "origin": "http://192.168.1.20:3000", "error": None, "seconds": 2.0, "rms": 0.05}
    return call("micVerdict", {**base, **kw})


def test_microphone_every_branch():
    assert mic()["code"] == "M_OK" and mic()["level"] == "ok"
    ins = mic(secure=False)
    assert ins["code"] == "M_INSECURE" and ins["level"] == "warn"
    assert "http://192.168.1.20:3000" in ins["text"] and "chrome://flags" in ins["text"]
    assert mic(error="NotAllowedError")["code"] == "M_DENIED"
    assert mic(error="SecurityError")["code"] == "M_DENIED"
    assert mic(error="NotFoundError")["code"] == "M_NO_DEVICE"
    assert mic(error="OverconstrainedError")["code"] == "M_NO_DEVICE"
    assert mic(seconds=0.5)["code"] == "M_SILENT"
    assert mic(rms=0.001)["code"] == "M_SILENT"
    assert mic(seconds=0.6, rms=0.002)["code"] == "M_OK"  # the exam's own boundary
    assert mic(error="AbortError")["code"] == "M_ERROR"  # round 51: it never started, so it is not "silent"
    na = mic(error="NoAnswer")
    assert (na["code"], na["level"]) == ("M_NO_ANSWER", "warn")
    assert "not answered in time" in na["text"] and "blocked" not in na["text"]


@pytest.mark.parametrize("mic_code,code,level", [
    ("M_INSECURE", "F_SKIPPED_NO_VOICE", "fix"),
    ("M_DENIED", "F_SKIPPED_NO_VOICE", "fix"),
    ("M_NO_DEVICE", "F_SKIPPED_NO_VOICE", "fix"),
    ("M_NO_ANSWER", "F_SKIPPED_NO_VOICE", "fix"),
    ("M_OK", "F_SKIPPED", "warn"),
    ("M_SILENT", "F_SKIPPED", "warn"),
])
def test_skipped_flow_needs_a_microphone(mic_code, code, level):
    r = call("flowVerdict", {"skipped": True, "micCode": mic_code})
    assert (r["code"], r["level"]) == (code, level)
    assert call("summary", [r])["text"].startswith("Fix" if level == "fix" else "Ready")


def voice(**kw):
    base = {"lang": "ta", "server": True, "fetched": True, "played": True, "heard": True, "browserTamil": True}
    return call("voiceVerdict", {**base, **kw})


def test_voice_every_branch():
    assert voice(heard=False)["code"] == "V_NOT_HEARD"
    assert voice(heard=False, server=False)["code"] == "V_NOT_HEARD"
    assert voice(fetched=False, played=False)["code"] == "V_NO_AUDIO"
    assert voice(played=False)["code"] == "V_NOT_PLAYED"
    ok = voice()
    assert (ok["code"], ok["level"]) == ("V_OK", "ok") and "Tamil voice speaks" in ok["text"]
    assert "English voice speaks" in voice(lang="en")["text"]
    no_ta = voice(server=False, browserTamil=False)
    assert (no_ta["code"], no_ta["level"]) == ("V_NO_TAMIL", "fix")
    ta = voice(server=False)
    assert (ta["code"], ta["level"]) == ("V_BROWSER_TA", "warn")
    en = voice(server=False, lang="en", browserTamil=False)
    assert (en["code"], en["level"]) == ("V_BROWSER_EN", "warn")


def test_net_verdict():
    base = {"ok": True, "ms": 12, "local": True, "origin": "http://127.0.0.1:3000"}
    v = call("netVerdict", base)
    assert v["level"] == "ok" and "12 ms" in v["text"] and "exam computer itself" in v["text"]
    v = call("netVerdict", {**base, "local": False, "origin": "http://192.168.1.5:3000"})
    assert "reaches it at http://192.168.1.5:3000" in v["text"]
    assert call("netVerdict", {**base, "ms": 1500})["level"] == "warn"
    assert call("netVerdict", {**base, "ms": 1000})["level"] == "ok"
    assert call("netVerdict", {**base, "ok": False})["level"] == "fix"


def test_flow_verdict():
    assert call("flowVerdict", {"text": "வணக்கம்"})["level"] == "ok"
    none = call("flowVerdict", {"text": "", "seconds": 30})
    assert none["level"] == "fix" and "Nothing was typed in 30 seconds" in none["text"]
    assert call("flowVerdict", {"skipped": True, "micCode": "M_OK"})["level"] == "warn"


def test_summary_three_cases():
    assert call("summary", [{"level": "ok"}, {"level": "ok"}])["text"] == "Ready for the exam."
    assert call("summary", [{"level": "ok"}, {"level": "warn"}])["text"] == "Ready for the exam. Read the items marked Check."
    assert call("summary", [{"level": "warn"}, {"level": "fix"}])["text"] == "Fix the items marked Fix, then press Test again."


def test_thresholds_match_the_exam():
    assert run(LOGIC + "console.log(JSON.stringify([L.REC_MIN_SECONDS, L.REC_MIN_RMS]));") == [0.6, 0.002]
    assert "rec.seconds < 0.6 || rec.rms < 0.002" in APP  # the copied thresholds cannot drift
    assert "SETTLE_MS = 600" in APP
    assert "SETTLE_MS = 600" in (STATIC / "check.js").read_text(encoding="utf-8")


@pytest.mark.parametrize("name", ["check.js", "check_logic.js", "check.html"])
def test_the_check_never_touches_an_exam_session(name):
    src = (STATIC / name).read_text(encoding="utf-8")
    for path in ("/api/setup", "/api/session", "/api/join", "/api/audio"):
        assert path not in src


def test_every_spoken_line_has_both_languages():
    lines = run(LINES + "console.log(JSON.stringify(CHECK));")
    assert set(lines) == {"intro", "testLine", "sayWord", "arrived", "nothing", "ready", "fix"}
    for key, line in lines.items():
        assert line["ta"].strip() and line["en"].strip(), key
        assert re.search(r"[஀-௿]", line["ta"]), key


def test_the_test_line_is_the_exams_own_so_it_is_already_made():
    js = (f'import {{ P }} from "file://{STATIC / "prompts_ta.js"}";\n' + LINES +
          'const w = P.welcomeGo("exam", "wispr-app", "mac");\n'
          'const first = (s) => s.match(/[^.?!:।]+[.?!:।]*/g)[0].trim();\n'
          'console.log(JSON.stringify({ta: [first(w.ta), CHECK.testLine.ta], en: [first(w.en), CHECK.testLine.en]}));')
    got = run(js)
    assert got["ta"][0] == got["ta"][1] and got["en"][0] == got["en"][1]


def test_the_join_page_links_to_the_check():
    html = (STATIC / "join.html").read_text(encoding="utf-8")
    assert 'href="/static/check.html"' in html and 'id="check-link"' in html


@pytest.mark.parametrize("error", ["NotReadableError", "AbortError", "Error", "TypeError"])
def test_a_microphone_that_could_not_start_is_not_a_working_one(error):
    m = mic(error=error, seconds=0, rms=0)
    assert (m["code"], m["level"]) == ("M_ERROR", "warn")
    assert "could not be started" in m["text"] and "no recordings are kept" in m["text"]
    assert "The microphone is on" not in m["text"]


def test_skipped_flow_with_a_microphone_that_could_not_start_has_no_voice():
    assert call("skippedFlowLeavesNoVoice", "M_ERROR") is True
    assert call("skippedFlowLeavesNoVoice", "M_SILENT") is False
    f = call("flowVerdict", {"skipped": True, "micCode": "M_ERROR", "seconds": 30})
    assert (f["code"], f["level"]) == ("F_SKIPPED_NO_VOICE", "fix")
    s = call("summary", [mic(error="NotReadableError"), f])
    assert s["level"] == "fix"
