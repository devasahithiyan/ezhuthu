"""The teacher's paper builder in a real browser: paste, preview, save, use; the leave guard; a copy of a
sample; printing with and without the answers; the backup download."""
import json
import zipfile

import pytest

from .conftest import api, new_exam, unique

pytestmark = pytest.mark.e2e

PASTE = """1. Which gas do plants take in from the air? (1 mark)
(a) oxygen (b) carbon dioxide (c) nitrogen (d) hydrogen
Ans: b
2. The capital of Tamil Nadu is ______ . (1 mark)
Ans: Chennai
3. What is photosynthesis? (2 marks)
"""


def papers(base):
    return api(base, "GET", "/api/papers").json()


def card(t, title):
    return t.locator("#my-papers .paper-card", has_text=title)


def make_paper(new_page, base):
    """Paste, save, and return (page, title, id)."""
    t = new_page()
    title = unique("Unit test")
    t.goto(f"{base}/teacher#papers")
    t.click("#new-paper")
    t.fill("#ptitle", title)
    t.check('input[name=plang][value=en]')
    t.click("#paste-toggle")
    t.fill("#ppastetext", PASTE)
    t.click("#pfrompaste")
    t.wait_for_function("document.querySelectorAll('fieldset.pq').length === 3")
    t.click("#psave")
    card(t, title).wait_for()
    pid = next(p["id"] for p in papers(base) if p["title"] == title)
    return t, title, pid


def test_paste_preview_save_use(new_page, base):
    t = new_page()
    title = unique("Unit test")
    t.goto(f"{base}/teacher#papers")
    t.click("#new-paper")
    t.fill("#ptitle", title)
    t.check('input[name=plang][value=en]')
    t.click("#paste-toggle")
    t.fill("#ppastetext", PASTE)
    t.click("#pfrompaste")
    t.wait_for_function("document.querySelectorAll('fieldset.pq').length === 3")
    assert t.locator("fieldset.pq").count() == 3
    assert t.locator("#pq0 .pq-correct:checked").get_attribute("value") == "1"
    assert t.input_value("#pq1-acc") == "Chennai"
    assert "We found 3 questions" in t.inner_text("#pmsg")
    t.click("#pcheck")
    # three question lines, then one summary line
    t.wait_for_function("document.querySelectorAll('#pview li').length === 4")
    assert "3 questions, 4 marks" in t.inner_text("#pview li:last-child")
    t.wait_for_function("document.getElementById('pmsg').innerText.includes('4 marks in all')")
    t.click("#psave")
    t.wait_for_function("document.getElementById('toast').innerText.includes('Saved')")
    card(t, title).wait_for()
    pid = next(p["id"] for p in papers(base) if p["title"] == title)
    card(t, title).locator("button", has_text="Use for an exam").click()
    assert t.input_value("#paper") == pid
    assert t.is_visible("#view-exam")
    assert t.errors == []


def test_leaving_with_unsaved_changes_asks_first(new_page, base):
    t = new_page()
    t.goto(f"{base}/teacher#papers")
    t.click("#new-paper")
    t.fill("#ptitle", unique("Draft"))
    t.click("#back-to-papers")
    t.wait_for_selector("#dlg-ok", state="visible")
    assert t.inner_text("#dlg-h") == "Leave without saving?"
    t.click("#dlg-cancel")
    t.wait_for_selector("#dlg-ok", state="hidden")
    assert t.is_visible("#editor") and t.is_hidden("#papers-list")
    assert t.errors == []


def test_a_copy_of_a_sample_leaves_the_sample_alone(new_page, base):
    before = papers(base)
    sample = next(p for p in before if not p["by_teacher"])
    t = new_page()
    t.goto(f"{base}/teacher#papers")
    t.click(f'[aria-label="Make a copy of {sample["title"]} to change"]')
    t.wait_for_selector("#editor", state="visible")
    assert t.inner_text("#editor-h") == "Copy of a question paper"
    assert t.input_value("#ptitle").startswith("Copy of")
    assert t.is_hidden("#pdelete")
    title = unique("My copy")
    t.fill("#ptitle", title)
    t.click("#psave")
    card(t, title).wait_for()
    after = papers(base)
    assert len(after) == len(before) + 1
    again = next(p for p in after if p["id"] == sample["id"])
    assert again["questions"] == sample["questions"]
    assert api(base, "GET", f"/api/papers/{sample['id']}").json()["title"] == sample["title"]
    assert t.errors == []


def test_print_with_and_without_the_answers(new_page, base):
    t, title, _pid = make_paper(new_page, base)
    label = f'[aria-label="Print {title}"]'

    t.click(label)
    t.wait_for_selector("#print-key", state="visible")
    t.check("#print-key")
    with t.context.expect_page() as pi:
        t.click("#dlg-ok")
    p = pi.value
    p.wait_for_load_state()
    body = p.inner_text("body")
    assert "answers=1" in p.url
    assert "for teachers only" in body and "Chennai" in body
    p.close()

    t.click(label)
    t.wait_for_selector("#print-key", state="visible")
    with t.context.expect_page() as pi:
        t.click("#dlg-ok")
    p = pi.value
    p.wait_for_load_state()
    body = p.inner_text("body")
    assert "answers=1" not in p.url
    assert "for teachers only" not in body and "Chennai" not in body
    assert "What is photosynthesis?" in body
    assert t.errors == []


def test_backup_download_holds_every_exam_and_no_secrets(new_page, base, tmp_path):
    ex = new_exam(base, unique("Backup"))
    t = new_page()
    t.goto(f"{base}/teacher#results")
    with t.expect_download() as d:
        t.click("#export")
    out = tmp_path / "b.zip"
    d.value.save_as(out)
    with zipfile.ZipFile(out) as z:
        names = z.namelist()
        assert any(ex["id"] in n for n in names)
        setups = [n for n in names if n.endswith("setup.json")]
        assert setups
        for n in setups:
            cfg = json.loads(z.read(n))
            assert "token" not in cfg and "key" not in cfg, n
    t.wait_for_function("document.getElementById('toast').innerText.includes('Downloaded the backup copy')")
    assert t.errors == []
