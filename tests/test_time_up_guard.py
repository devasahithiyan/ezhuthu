"""Round 42, item 3 (client half): when the exam computer cannot be reached, time up is not
submitted by the page itself, and time the server gave back is announced once. Run in node."""
import json

import pytest

from tests.test_js import PROMPTS_URL, TICK_HARNESS, extract_fn, run

SAY_HARNESS = """
console.debug = () => {};
const P = (await import(%(prompts)s)).P;
const said = [], store = new Map();
const localStorage = { setItem: (k, v) => store.set(k, v), getItem: (k) => store.get(k) ?? null };
const S = { sid: "s1", lang: "en" };
const say = async (l) => { said.push(l.en); };
%(fns)s
"""


def guard_run(body: str):
    harness = TICK_HARNESS.replace("const finish = async () => {}", "let fin = 0; const finish = async () => { fin++; }")
    fns = "\n".join(extract_fn(n) for n in ("warnPoints", "markPassedWarnings", "tick"))
    return run(harness % {"prompts": json.dumps(PROMPTS_URL), "fns": fns} + body + "\nprocess.exit(0);")


def test_time_up_with_the_clock_unreachable_does_not_submit_and_says_so_once():
    got = guard_run("""
S.clockOk = false;
at(-20);
await tick(); await tick(); await tick();
console.log(JSON.stringify({ fin: fin, said, timeUpSaid: !!S.timeUpSaid }));""")
    assert got["fin"] == 0 and got["timeUpSaid"] is False
    assert len(got["said"]) == 1 and "cannot reach the exam computer" in got["said"][0]


def test_time_up_with_the_clock_reachable_submits():
    got = guard_run("""
S.clockOk = true;
at(-20);
await tick();
console.log(JSON.stringify({ fin: fin, said }));""")
    assert got["fin"] == 1 and got["said"] == ["Time is up. Submitting your answers."]


def test_time_up_before_any_clock_check_still_submits():
    got = guard_run("at(-20); await tick(); console.log(JSON.stringify({ fin }));")
    assert got["fin"] == 1


def test_a_successful_check_after_the_notice_lets_time_up_go_through():
    got = guard_run("""
S.clockOk = false; at(-20);
await tick();
const held = fin;
S.clockOk = true; S.timeCheckSaid = false;
await tick();
console.log(JSON.stringify({ held, fin }));""")
    assert got["held"] == 0 and got["fin"] == 1


def test_the_guard_does_not_touch_a_running_exam():
    got = guard_run("S.clockOk = false; at(3000); await tick(); console.log(JSON.stringify({ fin, said }));")
    assert got["fin"] == 0 and got["said"] == []


def say_run(body: str):
    js = SAY_HARNESS % {"prompts": json.dumps(PROMPTS_URL), "fns": extract_fn("sayTimeBack")} + body + "\nprocess.exit(0);"
    return run(js)


def test_time_given_back_is_said_once_per_gap_and_a_missing_field_is_zero():
    got = say_run("""
await sayTimeBack(undefined, 600);
await sayTimeBack(0, 600);
const none = said.length;
await sayTimeBack(300, 900);
await sayTimeBack(300, 900);
await sayTimeBack(900, 900);
console.log(JSON.stringify({ none, said, stored: store.get("ezhuthu:s1:offline") }));""")
    assert got["none"] == 0
    assert len(got["said"]) == 2
    assert got["said"][0].startswith("The exam computer was off for 5 minutes. That time has been given back to you.")
    assert "15 minutes left." in got["said"][0]
    assert got["said"][1].startswith("The exam computer was off for 10 minutes.")
    assert got["stored"] == "900"


def test_one_minute_is_singular_and_both_languages_exist():
    got = say_run("""
console.log(JSON.stringify({ one: P.timeBack(1, 120), check: P.timeCheck }));""")
    assert "off for 1 minute." in got["one"]["en"] and "1 நிமிடம் இயங்கவில்லை" in got["one"]["ta"]
    assert got["one"]["important"] and got["check"]["important"] and got["check"]["ta"]
