"""Uploading a question paper in the teacher's page: a Word file, a PDF, a refused old-font file, a scan,
the replace guard, and that nothing is saved until Save."""
import pytest

from tests import upload_fixtures as F

from .conftest import api

pytestmark = pytest.mark.e2e

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def papers(base):
    return api(base, "GET", "/api/papers").json()


def editor(new_page, base, lang):
    t = new_page()
    t.goto(f"{base}/teacher#papers")
    t.click("#new-paper")
    t.check(f"input[name=plang][value={lang}]")
    return t


def upload(t, name, data, mime):
    t.set_input_files("#pfile", files=[{"name": name, "mimeType": mime, "buffer": data}])


def test_word_file_fills_the_form_and_saves_nothing(new_page, base):
    before = papers(base)
    t = editor(new_page, base, "en")
    upload(t, "paper.docx", F.DOCX_EN, DOCX_MIME)
    t.wait_for_function("document.querySelectorAll('fieldset.pq').length === 6")
    assert "From “paper.docx”: we found 6 questions" in t.inner_text("#pmsg")
    assert "salt" in t.locator("#pq3 .pq-opt").evaluate_all("els => els.map(e => e.value)")
    assert papers(base) == before  # nothing is saved before Save
    assert t.input_value("#pfile") == ""
    assert t.errors == []


def test_tamil_pdf(new_page, base):
    t = editor(new_page, base, "ta")
    upload(t, "paper.pdf", F.PDF_TA, "application/pdf")
    t.wait_for_function("document.querySelectorAll('fieldset.pq').length === 3")
    assert "check the wording" in t.inner_text("#pmsg")
    assert "தமிழ்நாட்டின் தலைநகரம்" in "".join(
        t.locator("#pqs .pq-text").evaluate_all("els => els.map(e => e.value)"))
    assert t.errors == []


def test_old_tamil_font_is_refused_and_the_form_stays(new_page, base):
    t = editor(new_page, base, "ta")
    n = t.locator("fieldset.pq").count()
    upload(t, "old.docx", F.DOCX_BAMINI, DOCX_MIME)
    t.wait_for_selector("#pmsg.bad")
    assert "old Tamil font" in t.inner_text("#pmsg")
    assert t.locator("fieldset.pq").count() == n == 1
    assert t.errors == []


def test_scanned_pdf_is_refused(new_page, base):
    t = editor(new_page, base, "en")
    upload(t, "scan.pdf", F.PDF_SCANNED, "application/pdf")
    t.wait_for_selector("#pmsg.bad")
    assert "no text in it" in t.inner_text("#pmsg")
    assert t.errors == []


def test_replace_dialog_guards_typed_questions(new_page, base):
    t = editor(new_page, base, "en")
    t.fill("#pq0 .pq-text", "My own typed question")
    upload(t, "paper.docx", F.DOCX_EN, DOCX_MIME)
    t.wait_for_selector("#dlg[open]")
    assert "Replace the questions?" in t.inner_text("#dlg-h")
    t.click("#dlg-cancel")
    t.wait_for_function("!document.querySelector('#dlg').open")
    assert t.locator("fieldset.pq").count() == 1
    assert t.input_value("#pq0 .pq-text") == "My own typed question"
    t.wait_for_function("!document.querySelector('#pfile').disabled")
    upload(t, "paper.docx", F.DOCX_EN, DOCX_MIME)  # and when the teacher agrees
    t.wait_for_selector("#dlg[open]")
    t.click("#dlg-ok")
    t.wait_for_function("document.querySelectorAll('fieldset.pq').length === 6")
    assert t.errors == []


def test_teacher_page_links_to_the_check(new_page, base):
    t = new_page()
    t.goto(f"{base}/teacher")
    assert t.get_attribute("#check-open", "href") == "/static/check.html"
    assert t.errors == []
