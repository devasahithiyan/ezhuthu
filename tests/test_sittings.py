"""Round 40, item 2: a class exam stays together (sitting id, class name, codes, joined, per-class marks)."""
import json
import re
import time

from tests.test_api import client  # noqa: F401  (the fixture)

PAPER = "class10_science"


def start_class(c, names, class_name="Class 10 A", **extra):
    r = c.post("/api/class-start", json={"paper_id": PAPER, "lang": "en", "mode": "exam", "students": names,
                                         "class_name": class_name, **extra})
    assert r.status_code == 200, r.text
    return r.json()


def join(c, code):
    j = c.post("/api/join", json={"code": code})
    assert j.status_code == 200, j.text
    return j.json()["id"], {"X-Session-Token": j.json()["token"]}


def write(c, sid, h, texts=("oxygen", None, "Current flows.", None), finished=True):
    """Answers that arrive the proper way (through /api/clean and the audit log), so the paper verifies."""
    answers, events = [], [{"type": "start", "q": 0}]
    for q, text in enumerate(texts):
        if not text:
            answers.append([])
            continue
        r = c.post("/api/clean", json={"text": text, "session_id": sid}, headers=h)
        assert r.status_code == 200, r.text
        u = r.json()
        answers.append(u["sentences"])
        events.append({"type": "dictate", "q": q, "u": u["uid"]})
    body = {"id": sid, "paper_id": PAPER, "answers": answers, "events": events, "q": 0, "finished": finished}
    r = c.post("/api/session", json=body, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["integrity"]["ok"], r.json()


def submit(c, sid, h, texts=("oxygen", None, "Current flows.", None)):
    write(c, sid, h, texts, True)


def rows_of(c, sitting):
    r = c.get("/api/sessions", params={"sitting": sitting})
    return r, {x["student"]: x for x in r.json()}


def test_class_start_returns_a_sitting_and_stores_the_class_name(client):
    c, m = client
    r = start_class(c, ["Meena", "Arun"], class_name="  Class   10 A ")
    assert re.fullmatch(r"[a-f0-9]{12}", r["sitting"])
    assert [x["student"] for x in r["sessions"]] == ["Meena", "Arun"]  # the page still reads these keys
    cfg = json.loads((m.SESSIONS / r["sessions"][0]["id"] / "setup.json").read_text(encoding="utf-8"))
    assert cfg["sitting"] == r["sitting"] and cfg["class_name"] == "Class 10 A"
    assert "joined" not in cfg
    assert len(r["sitting"]) == 12 and start_class(c, ["Kavin"])["sitting"] != r["sitting"]


def test_two_class_exams_are_listed_with_counts(client):
    c, m = client
    a = start_class(c, ["Meena", "Arun", "Kavin"], class_name="Class 10 A")
    time.sleep(0.01)
    b = start_class(c, ["Zed", "Yara"], class_name="Class 9 B")
    ia, ha = join(c, a["sessions"][0]["code"])
    ib, hb = join(c, a["sessions"][1]["code"])
    submit(c, ia, ha)  # Meena: submitted, one written answer to mark
    write(c, ib, hb, ("oxygen", None, None, None), finished=False)  # Arun: writing
    got = c.get("/api/sittings").json()
    assert [x["id"] for x in got] == [b["sitting"], a["sitting"]]  # newest first
    g = {x["id"]: x for x in got}[a["sitting"]]
    assert (g["class_name"], g["paper_id"], g["lang"], g["mode"]) == ("Class 10 A", PAPER, "en", "exam")
    assert (g["students"], g["joined"], g["writing"], g["submitted"], g["to_mark"]) == (3, 2, 1, 1, 1)
    assert g["title"] and g["created"] > 0
    g2 = {x["id"]: x for x in got}[b["sitting"]]
    assert (g2["students"], g2["joined"], g2["writing"], g2["submitted"], g2["to_mark"]) == (2, 0, 0, 0, 0)


def test_sittings_are_capped_at_fifty_and_old_sessions_do_not_appear(client):
    c, m = client
    old = c.post("/api/setup", json={"paper_id": PAPER, "lang": "en", "student": "Solo", "mode": "exam"}).json()
    for i in range(52):
        start_class(c, [f"S{i}"], class_name=f"C{i}")
    got = c.get("/api/sittings").json()
    assert len(got) == 50 and got[0]["class_name"] == "C51"
    assert all(x["id"] != old["id"] for x in got)


def test_sessions_filter_by_sitting_and_total_count(client):
    c, m = client
    a = start_class(c, ["Meena", "Arun"], class_name="A")
    b = start_class(c, ["Zed"], class_name="B")
    solo = c.post("/api/setup", json={"paper_id": PAPER, "lang": "en", "student": "Solo", "mode": "exam"}).json()
    r, rows = rows_of(c, a["sitting"])
    assert set(rows) == {"Meena", "Arun"} and r.headers["X-Total-Count"] == "2"
    assert rows["Meena"]["sitting"] == a["sitting"] and rows["Meena"]["class_name"] == "A"
    r2, rows2 = rows_of(c, b["sitting"])
    assert set(rows2) == {"Zed"} and r2.headers["X-Total-Count"] == "1"
    everyone = c.get("/api/sessions")
    assert everyone.headers["X-Total-Count"] == "4"
    assert [x for x in everyone.json() if x["id"] == solo["id"]][0]["sitting"] is None  # an old-style session still lists
    assert c.get("/api/sessions", params={"sitting": "0" * 12}).json() == []
    assert c.get("/api/sessions", params={"sitting": "../etc"}).status_code == 400
    r3 = c.get("/api/sessions", params={"sitting": a["sitting"], "q": "mee"})
    assert [x["student"] for x in r3.json()] == ["Meena"] and r3.headers["X-Total-Count"] == "1"
    r4 = c.get("/api/sessions", params={"sitting": a["sitting"], "limit": 1})
    assert len(r4.json()) == 1 and r4.headers["X-Total-Count"] == "2"


def test_a_join_is_recorded_and_the_code_is_dropped(client):
    c, m = client
    a = start_class(c, ["Meena", "Arun"])
    _, rows = rows_of(c, a["sitting"])
    assert all(x["code"] and x["joined"] is False for x in rows.values())
    assert rows["Meena"]["code"] == a["sessions"][0]["code"]
    sid, h = join(c, a["sessions"][0]["code"])
    _, rows = rows_of(c, a["sitting"])
    assert rows["Meena"]["code"] is None and rows["Meena"]["joined"] is True and rows["Meena"]["started"] is False
    assert rows["Arun"]["code"] == a["sessions"][1]["code"] and rows["Arun"]["joined"] is False
    codes = c.get(f"/api/sittings/{a['sitting']}/codes").json()
    assert codes == [{"student": "Arun", "code": a["sessions"][1]["code"]}]


def test_a_new_code_shows_the_new_code_and_expired_codes_are_hidden(client):
    c, m = client
    a = start_class(c, ["Meena", "Arun", "Kavin"])
    join(c, a["sessions"][0]["code"])
    new = c.post(f"/api/session/{a['sessions'][0]['id']}/new-code").json()["code"]
    got = c.get(f"/api/sittings/{a['sitting']}/codes").json()
    assert [x["student"] for x in got] == ["Meena", "Arun", "Kavin"]  # class order
    assert got[0]["code"] == new and new != a["sessions"][0]["code"]
    # Arun's code is a day old: not listed, not shown on the row
    f = next(p for p in m.JOINS.glob("*.json") if json.loads(p.read_text())["sid"] == a["sessions"][1]["id"])
    f.write_text(json.dumps({"sid": a["sessions"][1]["id"], "created": time.time() - m.JOIN_TTL - 60}))
    (m.JOINS / "BROKEN00.json").write_text("{not json")  # an unreadable file is skipped, not an error
    got = c.get(f"/api/sittings/{a['sitting']}/codes").json()
    assert [x["student"] for x in got] == ["Meena", "Kavin"]
    _, rows = rows_of(c, a["sitting"])
    assert rows["Arun"]["code"] is None and rows["Meena"]["code"] == new


def test_bad_and_unknown_sitting_ids(client):
    c, m = client
    for bad in ("short", "ABCDEF123456", "g" * 12, "a" * 13):
        assert c.get(f"/api/sittings/{bad}/codes").status_code in (400, 404)
    assert c.get("/api/sittings/GGGGGGGGGGGG/codes").status_code == 400
    assert c.get("/api/sittings/" + "a" * 12 + "/codes").status_code == 404
    assert c.get("/api/marks.csv", params={"sitting": "nope"}).status_code == 400
    assert c.get("/api/marks.csv", params={"sitting": "a" * 12}).status_code == 404


def test_marks_csv_per_sitting_lists_only_its_students_and_the_ones_not_started(client):
    c, m = client
    a = start_class(c, ["Meena", "Arun", "Kavin"], class_name="Class 10 A")
    b = start_class(c, ["Zed"], class_name="Class 9 B")
    i1, h1 = join(c, a["sessions"][0]["code"])
    submit(c, i1, h1)
    i2, h2 = join(c, b["sessions"][0]["code"])
    submit(c, i2, h2)
    r = c.get("/api/marks.csv", params={"sitting": a["sitting"]})
    text = r.text.lstrip("﻿")
    assert "Meena" in text and "Zed" not in text
    assert "Arun" in text and "Kavin" in text and text.count("not started") == 2
    assert "Q1" in text.splitlines()[0]  # one column for each question
    assert re.fullmatch(r'attachment; filename="marks_class-10-a_\d{4}-\d\d-\d\d\.csv"', r.headers["content-disposition"])
    r2 = c.get("/api/marks.csv", params={"sitting": b["sitting"]})
    assert "Zed" in r2.text and "Meena" not in r2.text and "class-9-b" in r2.headers["content-disposition"]


def test_marks_csv_filename_without_a_class_name(client):
    c, m = client
    a = start_class(c, ["Meena"], class_name="")
    r = c.get("/api/marks.csv", params={"sitting": a["sitting"]})
    assert re.fullmatch(r'attachment; filename="marks_class_\d{4}-\d\d-\d\d\.csv"', r.headers["content-disposition"])


def test_old_sessions_without_a_sitting_still_work_everywhere(client):
    c, m = client
    ses = c.post("/api/setup", json={"paper_id": PAPER, "lang": "en", "student": "Old", "mode": "exam"}).json()
    h = {"X-Session-Token": ses["token"]}
    submit(c, ses["id"], h)
    p = m.SESSIONS / ses["id"] / "setup.json"
    cfg = json.loads(p.read_text(encoding="utf-8"))
    assert "sitting" not in cfg and "joined" not in cfg
    row = next(x for x in c.get("/api/sessions").json() if x["id"] == ses["id"])
    assert row["sitting"] is None and row["code"] is None and row["joined"] is False and row["class_name"] == ""
    assert "Old" in c.get("/api/marks.csv").text and "Old" in c.get("/api/marks.csv", params={"paper_id": PAPER}).text
    assert c.get("/api/sittings").json() == []
    assert c.get(f"/sheet/{ses['id']}").status_code == 200
