"""Round 45, item 1: a mark typed on the answer paper is never lost when the teacher leaves at once."""
import app.main as m


def test_marking_script_guards_leaving():
    js = m.MARKING_JS
    assert "keepalive: true" in js          # the save survives the page going away
    assert "beforeunload" in js             # closing the tab with an unsaved mark is guarded
    assert ".no-print-head a" in js         # the page's own links wait for the save
