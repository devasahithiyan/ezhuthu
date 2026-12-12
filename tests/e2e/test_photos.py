"""Round 59: three photos during a timed exam, with Chrome's fake camera (the other tests run without one)."""
import time

import pytest

from .conftest import FAST, launch_chrome, api, begin, new_exam, speak, unique, wait_boot, wait_heard

pytestmark = pytest.mark.e2e


@pytest.fixture(scope="module")
def browser(pw):
    """Chrome with a fake camera (the other tests run without one, so their microphone behaviour is unchanged)."""
    b = launch_chrome(pw, ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"])
    yield b
    b.close()


def open_with_plan(page, base, ex, plan):
    page.goto(f"{base}/?session={ex['id']}&k={ex['token']}&debug=1&photoplan={plan}", wait_until="domcontentloaded")
    wait_boot(page)


def photos(base, sid):
    return api(base, "GET", f"/api/session/{sid}/photos").json()


def wait_items(page, base, sid, n, timeout=25):
    end = time.time() + timeout
    while time.time() < end:
        got = photos(base, sid)["items"]
        if len(got) >= n:
            return got
        page.wait_for_timeout(300)  # keeps the page routes served
    raise AssertionError(f"only {len(photos(base, sid)['items'])} photo records after {timeout} s")


def test_three_photos_taken_and_teacher_sees_them(new_page, base):
    ex = new_exam(base, unique("Photo"))
    page = new_page()
    open_with_plan(page, base, ex, "2,4,6")
    begin(page)
    page.focus("#wispr-box")
    items = wait_items(page, base, ex["id"], 3)
    assert [i["ok"] for i in items] == [True, True, True]
    assert page.evaluate("document.activeElement.id") == "wispr-box"  # focus stays where the student types
    speak(page, "oxygen")  # the exam still works
    assert page.errors == []
    # the camera is closed again after each frame
    assert page.evaluate("window.__ezhuthu.state().photoState.busy") is False
    sheet = new_page()
    sheet.goto(f"{base}/sheet/{ex['id']}")
    sheet.wait_for_selector("#photos-sec img")
    assert sheet.locator("#photos-sec li img").count() == 3
    assert sheet.evaluate("[...document.querySelectorAll('#photos-sec li img')].every(i => i.naturalWidth > 0 && i.naturalWidth <= 640)")
    assert "into the exam" in sheet.inner_text("#photos-sec")
    sheet.locator("#photos-sec button.th").first.click()
    assert sheet.locator("#photo-big").is_visible()
    assert sheet.emulate_media(media="print") is None
    assert sheet.locator("#photos-sec").is_hidden()  # not in the print
    assert api(base, "GET", f"/api/session/{ex['id']}/photo-count", headers={"X-Session-Token": ex["token"]}).json()["taken"] == 3


def test_camera_denied_exam_continues_and_teacher_is_told(new_page, base):
    ex = new_exam(base, unique("Denied"))
    page = new_page()
    page.add_init_script("""navigator.mediaDevices.getUserMedia = () => Promise.reject(Object.assign(new Error('x'), { name: 'NotAllowedError' }));""")
    open_with_plan(page, base, ex, "1,2,3")
    begin(page)
    items = wait_items(page, base, ex["id"], 3)
    assert [i["ok"] for i in items] == [False] * 3 and items[0]["reason"] == "camera blocked"
    speak(page, "oxygen")
    assert page.errors == []
    sheet = new_page()
    sheet.goto(f"{base}/sheet/{ex['id']}")
    sheet.wait_for_selector("#photos-sec .none")
    assert "No photo: camera not available (at " in sheet.inner_text("#photos-sec")


def test_no_camera_object_at_all(new_page, base):
    ex = new_exam(base, unique("NoCam"))
    page = new_page()
    page.add_init_script("Object.defineProperty(navigator, 'mediaDevices', { value: undefined, configurable: true });")
    open_with_plan(page, base, ex, "1,2,3")
    begin(page)
    items = wait_items(page, base, ex["id"], 1)
    assert items[0]["ok"] is False
    speak(page, "oxygen")


def test_photo_at_i_am_done_when_none_taken(new_page, base):
    ex = new_exam(base, unique("Done"))
    page = new_page()
    open_with_plan(page, base, ex, "9000,9001,9002")
    begin(page)
    speak(page, "oxygen")
    assert photos(base, ex["id"])["items"] == []
    speak(page, "I am done")
    wait_heard(page, "submit")
    speak(page, "yes")
    wait_heard(page, "Exam submitted")
    items = photos(base, ex["id"])["items"]
    assert len(items) == 1 and items[0]["ok"]


def test_practice_takes_no_photo_and_exam_page_says_so_once(new_page, base):
    prac = new_exam(base, unique("Prac"), mode="practice")
    page = new_page()
    open_with_plan(page, base, prac, "1,2,3")
    begin(page)
    page.wait_for_timeout(4000)
    assert photos(base, prac["id"])["items"] == []
    ex = new_exam(base, unique("Notice"))
    p2 = new_page()
    open_with_plan(p2, base, ex, "9000,9001,9002")
    begin(p2)
    said = [t for t in p2.evaluate("window.__spoken") if "camera takes 3 photos" in t]
    assert len(said) == 1

