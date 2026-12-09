"""Round 43, item 1: after the computer slept (a gap of over 20 s between ticks) the page does not
submit or warn until a clock check sent after the gap has succeeded. Run in node."""
import json

from tests.test_js import PROMPTS_URL, extract_fn, run
from tests.test_time_up_guard import guard_run

CLOCK_HARNESS = """
console.debug = () => {};
const P = (await import(%(prompts)s)).P;
const said = [], cues = [];
const S = { sid: "s1", mode: "exam", minutes: 60, state: "answer", paused: false, deadline: 0, clockOk: true, lang: "en" };
const say = async (l) => { said.push(l.en); };
const cue = (c) => cues.push(c);
let reply = { finished: false, paused: false, seconds_left: 900, offline_s: 0 };
const api = async () => { if (reply instanceof Error) throw reply; return reply; };
const setPaused = () => {}, showFinished = async () => {}, sayTimeBack = async () => {};
%(fns)s
"""


def clock_run(body: str):
    return run(CLOCK_HARNESS % {"prompts": json.dumps(PROMPTS_URL), "fns": extract_fn("checkClock")} + body + "\nprocess.exit(0);")


def test_a_gap_after_sleep_holds_back_time_up_until_the_clock_is_asked():
    got = guard_run("""
S.clockOk = true; S.tickAt = Date.now() - 900000;
at(-600);
await tick(); await tick();
const held = { fin, said: [...said], stale: S.clockStale > 0 };
S.clockStale = 0;
await tick();
console.log(JSON.stringify({ held, fin, said }));""")
    assert got["held"] == {"fin": 0, "said": [], "stale": True}
    assert got["fin"] == 1 and got["said"] == ["Time is up. Submitting your answers."]


def test_normal_ticks_still_submit():
    got = guard_run("S.tickAt = Date.now() - 1000; at(-20); await tick(); console.log(JSON.stringify({ fin, stale: !!S.clockStale }));")
    assert got["fin"] == 1 and got["stale"] is False


def test_warnings_are_held_while_the_clock_is_stale():
    got = guard_run("""
S.tickAt = Date.now() - 60000;
at(1700); await tick();
const held = [...said];
S.clockStale = 0;
await tick();
console.log(JSON.stringify({ held, said }));""")
    assert got["held"] == [] and got["said"] == ["Only 28 minutes left."]


def test_the_unreachable_notice_still_wins_over_a_stale_clock():
    got = guard_run("""
S.clockOk = false; S.tickAt = Date.now() - 900000;
at(-600);
await tick(); await tick();
console.log(JSON.stringify({ fin, said }));""")
    assert got["fin"] == 0 and len(got["said"]) == 1 and "cannot reach the exam computer" in got["said"][0]


def test_a_check_sent_after_the_jump_clears_the_flag_and_sets_the_deadline():
    got = clock_run("""
S.clockStale = Date.now() - 1;
await checkClock();
console.log(JSON.stringify({ stale: S.clockStale, left: S.deadline - Date.now(), ok: S.clockOk }));""")
    assert got["stale"] == 0 and got["ok"] is True
    assert 895_000 < got["left"] <= 900_000


def test_a_check_sent_before_the_jump_does_not_clear_it():
    got = clock_run("""
const t = Date.now() + 100000;
S.clockStale = t;
await checkClock();
console.log(JSON.stringify({ same: S.clockStale === t }));""")
    assert got["same"] is True


def test_a_failed_check_leaves_the_flag_set():
    got = clock_run("""
const e = new Error("down"); e.status = 0; reply = e;
const t = Date.now() + 5;
S.clockStale = t;
await checkClock();
console.log(JSON.stringify({ same: S.clockStale === t, ok: S.clockOk, said }));""")
    assert got["same"] is True and got["ok"] is False and got["said"] == []
