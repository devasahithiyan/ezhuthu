"""Round 43, item 4: the answer paper's offline line names every gap, not one big span."""
import time

from tests.test_api import client  # noqa: F401  (the fixture)
from tests.test_time_back import exam


def hm(t):
    return time.strftime("%H:%M", time.localtime(t))


def offline_lines(m, sid):
    return [x for x in m.exam_record(sid) if x.startswith("The exam computer was off")]


def put(m, sid, spans):
    import json
    p = m.SESSIONS / sid / "setup.json"
    cfg = json.loads(p.read_text(encoding="utf-8"))
    cfg["offline"] = spans
    p.write_text(json.dumps(cfg), encoding="utf-8")


def test_two_separate_gaps(client):
    c, m = client
    sid, _h = exam(c, m, started_ago=100)
    now = time.time()
    a1, b1 = now - 7200, now - 7200 + 300     # 5 minutes
    a2, b2 = now - 3600, now - 3600 + 600     # 10 minutes
    put(m, sid, [[a2, b2], [a1, b1]])
    (line,) = offline_lines(m, sid)
    assert "off twice" in line
    assert f"{hm(a1)} to {hm(b1)}, {hm(a2)} to {hm(b2)}" in line
    assert "15 minutes in all" in line
    assert line.endswith("That time was added to the exam, so no time was lost.")


def test_three_gaps_count(client):
    c, m = client
    sid, _h = exam(c, m, started_ago=100)
    now = time.time()
    put(m, sid, [[now - 9000 + i * 2000, now - 9000 + i * 2000 + 120] for i in range(3)])
    (line,) = offline_lines(m, sid)
    assert "off 3 times" in line and "6 minutes in all" in line


def test_overlapping_gaps_are_one_sentence(client):
    c, m = client
    sid, _h = exam(c, m, started_ago=100)
    now = time.time()
    a, b = now - 3600, now - 3600 + 300
    put(m, sid, [[a, b], [a + 120, b + 120]])
    (line,) = offline_lines(m, sid)
    assert line.startswith(f"The exam computer was off from {hm(a)} to {hm(b + 120)} (7 minutes)")
    assert "twice" not in line


def test_one_gap_keeps_the_old_sentence(client):
    c, m = client
    sid, _h = exam(c, m, started_ago=100)
    now = time.time()
    a, b = now - 3600, now - 3600 + 300
    put(m, sid, [[a, b]])
    (line,) = offline_lines(m, sid)
    assert line == (f"The exam computer was off from {hm(a)} to {hm(b)} (5 minutes). "
                    "That time was added to the exam, so no time was lost.")
