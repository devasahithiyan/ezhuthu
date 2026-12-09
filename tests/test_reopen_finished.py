"""Round 45, item 2 (client half): a submitted exam that is reopened says it is over and never
invites the student to continue; a tab that was replaced or removed gives no time warnings. Run in node."""
import json

import pytest

from tests.test_js import PROMPTS_URL, extract_fn, run
from tests.test_time_up_guard import guard_run

DO_BEGIN = """
console.debug = () => {};
const P = (await import(%(prompts)s)).P;
const said = [], calls = [], els = {};
const $ = (id) => (els[id] = els[id] || { hidden: false, value: id === "wispr-box" ? "b" : "", textContent: "" });
const window = { removeEventListener() {} };
const diag = () => {}, beginOnKey = () => {}, beginOnPointer = () => {};
const recorder = { startRolling: () => { calls.push("mic"); return Promise.resolve(); } };
const save = () => calls.push("save"), askQuestion = () => calls.push("ask"), finish = () => calls.push("finish");
const offerPractice = () => calls.push("practice"), startExam = () => calls.push("start");
const sayTimeBack = async () => {}, clearPendingCopy = () => {}, render = () => {}, setState = () => {}, showNote = () => {}, cue = () => {};
const platformKey = () => "mac";
const localStorage = { getItem: () => null, setItem() {}, removeItem() {} };
const say = async (l) => { said.push(l.en); };
let settleTimer = null;
%(fn)s
"""


def do_begin(state_js: str):
    js = DO_BEGIN % {"prompts": json.dumps(PROMPTS_URL), "fn": extract_fn("doBegin")} + f"""
const S = {state_js};
await doBegin();
console.log(JSON.stringify({{ said, calls, box: $("wispr-box").value, ready: S.ready }}));
process.exit(0);"""
    return run(js)


def test_a_reopened_submitted_exam_says_it_is_over_and_starts_nothing():
    got = do_begin('{ state: "finished", resumed: true, input: "wispr-app", mode: "exam", lang: "en", prefs: { practiced: true } }')
    assert got["said"] == ["This exam is already over. No more changes can be made."]
    assert got["calls"] == []
    assert got["box"] == "" and got["ready"] is True


def test_control_an_unfinished_resumed_exam_still_welcomes_back():
    got = do_begin('{ state: "answer", resumed: true, input: "wispr-app", mode: "exam", lang: "en", prefs: { practiced: true }, events: [], q: 0 }')
    assert got["said"][0].startswith("Welcome back")
    assert "ask" in got["calls"]


@pytest.mark.parametrize("flag", ["lockedOut", "removedSaid"])
def test_no_time_warning_in_a_replaced_or_removed_tab(flag):
    got = guard_run(f"S.{flag} = true; at(1700); await tick(); console.log(JSON.stringify({{ said }}));")
    assert got["said"] == []


def test_control_the_warning_is_still_said_otherwise():
    got = guard_run("at(1700); await tick(); console.log(JSON.stringify({ said }));")
    assert got["said"] == ["Only 28 minutes left."]
