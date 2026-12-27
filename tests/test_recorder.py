import io
import time

import pytest
from PIL import Image, ImageDraw

from rewind import capture, config, desktop, ocr, recorder
from rewind.store import Store

EDITOR = {"title": "main.py - Editor", "app": "code", "files": ["main.py"]}


def frame(color="black", size=(320, 180)):
    return Image.new("RGB", size, color)


class Fake:
    """Stands in for the screen, the focused window and OCR."""

    def __init__(self):
        self.idle = 0
        self.window = dict(EDITOR)
        self.image = frame()
        self.others = []  # visible windows besides the focused one
        self.grabs = 0

    def grab(self):
        self.grabs += 1
        return self.image


@pytest.fixture
def fake(monkeypatch):
    fake = Fake()
    monkeypatch.setattr(desktop, "idle_seconds", lambda: fake.idle)
    monkeypatch.setattr(desktop, "active_window", lambda: fake.window)
    monkeypatch.setattr(desktop, "visible_windows", lambda: [fake.window, *fake.others])
    monkeypatch.setattr(desktop, "open_items", lambda: {"folders": ["docs"]})
    monkeypatch.setattr(capture, "grab", fake.grab)
    monkeypatch.setattr(ocr, "read_text", lambda image: "screen words")
    return fake


@pytest.fixture
def store(tmp_path):
    # Use a file key so tests never touch the real keyring.
    (tmp_path / "key").write_text("A" * 43 + "=")
    store = Store(tmp_path)
    yield store
    store.db.close()


@pytest.fixture
def rec(store, fake):
    return recorder.Recorder(store, dict(config.DEFAULTS), use_visual=False)


def tabs(*entries, age=0):
    return {"ts": time.time() - age,
            "urls": [{"url": "https://example.com", "title": title, "active": active}
                     for title, active in entries]}


def test_step_saves_a_moment(rec, store):
    moment = rec.step()
    assert moment is not None
    assert store.meta(moment) == {**EDITOR, "folders": ["docs"], "tabs": [],
                                  "text": "screen words"}
    assert Image.open(io.BytesIO(store.image(moment))).format == "JPEG"


@pytest.mark.parametrize("window", [
    {"title": "Bitwarden - Vault", "app": "chrome", "files": []},
    {"title": "Unlock", "app": "KeePassXC", "files": []},
    {"title": "New InPrivate tab", "app": "msedge", "files": []},
])
def test_excluded_window_is_never_grabbed(rec, fake, store, window):
    fake.window = window
    assert rec.step() is None
    assert fake.grabs == 0 and store.timeline() == []


VAULT = {"title": "Bitwarden - Vault", "app": "bitwarden"}


@pytest.mark.parametrize("other", [
    VAULT,
    {"title": "Unlock", "app": "org.keepassxc.KeePassXC keepassxc"},
    {"title": "Rewind - Google Chrome", "app": "chrome"},
])
def test_excluded_visible_window_is_never_grabbed(rec, fake, store, other):
    fake.others = [other]
    assert rec.step() is None
    assert fake.grabs == 0 and store.timeline() == []
    fake.others = [{"title": "Terminal", "app": "kitty"}]
    assert rec.step() is not None


@pytest.mark.parametrize("stage", ["grab", "ocr"])
def test_excluded_window_appearing_later_discards_frame(rec, fake, store, monkeypatch, stage):
    def appear(*args):
        fake.others = [VAULT]
        return fake.image if stage == "grab" else "screen words"

    monkeypatch.setattr(*((capture, "grab") if stage == "grab" else (ocr, "read_text")), appear)
    assert rec.step() is None
    assert store.timeline() == []


def test_failed_window_list_skips_with_error(rec, fake, monkeypatch):
    def broken():
        raise ValueError("no answer")

    monkeypatch.setattr(desktop, "visible_windows", broken)
    assert rec.step() is None
    assert fake.grabs == 0 and rec.error == recorder.NO_LIST
    monkeypatch.setattr(desktop, "visible_windows", lambda: [])
    assert rec.step() is not None
    assert rec.error == ""


def test_desktop_without_window_list_checks_focused_only(rec, monkeypatch):
    monkeypatch.setattr(desktop, "visible_windows", lambda: None)
    assert rec.step() is not None


def test_empty_workspace_is_a_quiet_skip(rec, fake):
    fake.window = {"title": "", "app": "", "files": [], "empty": True}
    assert rec.step() is None
    assert fake.grabs == 0 and rec.error == ""


def test_failed_retention_does_not_stop_recording(rec, store, monkeypatch):
    deletes = []

    def delete(**kwargs):
        deletes.append(kwargs)
        raise OSError("file is locked")

    class TwoRounds:
        rounds = 0

        def is_set(self):
            return self.rounds == 2

        def wait(self, seconds):
            self.rounds += 1

    steps = []
    monkeypatch.setattr(store, "delete", delete)
    monkeypatch.setattr(rec, "step", lambda: steps.append(1))
    rec._stop = TwoRounds()
    rec.run()
    assert len(steps) == 2 and len(deletes) == 1
    assert "file is locked" in rec.error


def test_custom_exclusion(rec, fake):
    rec.cfg["exclude"] = ["EDITOR"]
    assert rec.step() is None
    assert fake.grabs == 0


def test_excluded_active_tab_blocks(rec, fake):
    rec.tabs = tabs(("My Bank - Accounts", True))
    assert rec.step() is None
    assert fake.grabs == 0


def test_private_tab_blocks_until_cleared(rec, fake):
    rec.private_tab = True
    assert rec.step() is None
    assert fake.grabs == 0
    rec.private_tab = False
    assert rec.step() is not None


def test_pause_and_resume(rec, fake):
    assert rec.toggle() is True
    assert rec.step() is None
    assert fake.grabs == 0
    assert rec.toggle() is False
    assert rec.step() is not None


@pytest.mark.parametrize("idle, saved", [(0, True), (120, True), (121, False)])
def test_idle_limit(rec, fake, idle, saved):
    fake.idle = idle
    assert (rec.step() is not None) is saved
    assert fake.grabs == int(saved)


def test_unchanged_frame_is_skipped(rec, fake, store):
    assert rec.step() is not None
    assert rec.step() is None
    fake.image = frame("white")
    assert rec.step() is not None
    assert len(store.timeline()) == 2


def test_focus_moving_to_private_window_discards_frame(rec, fake, store, monkeypatch):
    def grab():
        fake.window = {"title": "Bitwarden", "app": "bitwarden", "files": []}
        return fake.image

    monkeypatch.setattr(capture, "grab", grab)
    assert rec.step() is None
    assert store.timeline() == []
    # The discarded frame must not count as already seen.
    fake.window = dict(EDITOR)
    monkeypatch.setattr(capture, "grab", fake.grab)
    assert rec.step() is not None


@pytest.mark.parametrize("age, kept", [(0, True), (300, False)])
def test_only_fresh_tabs_are_saved(rec, store, age, kept):
    rec.tabs = tabs(("Docs", True), age=age)
    moment = rec.step()
    assert store.meta(moment)["tabs"] == (rec.tabs["urls"] if kept else [])


def test_excluded_background_tab_is_not_saved(rec, store):
    rec.tabs = tabs(("Docs", True), ("My Bank - Accounts", False))
    moment = rec.step()
    assert "My Bank - Accounts" not in [t["title"] for t in store.meta(moment)["tabs"]]


def test_frame_is_retried_after_ocr_failure(rec, monkeypatch):
    def broken(image):
        raise RuntimeError("ocr failed")

    monkeypatch.setattr(ocr, "read_text", broken)
    with pytest.raises(RuntimeError):
        rec.step()
    monkeypatch.setattr(ocr, "read_text", lambda image: "screen words")
    assert rec.step() is not None


@pytest.mark.parametrize("change", ["pause", "private", "window", "delete"])
def test_change_during_ocr_discards_frame(rec, fake, store, monkeypatch, change):
    def read_text(image):
        if change == "pause":
            rec.toggle()
        elif change == "private":
            rec.private_tab = True
        elif change == "window":
            fake.window = {"title": "Bitwarden", "app": "bitwarden", "files": []}
        else:
            store.generation = getattr(store, "generation", 0) + 1
        return "screen words"

    monkeypatch.setattr(ocr, "read_text", read_text)
    assert rec.step() is None
    assert store.timeline() == []


def test_timestamp_is_taken_at_grab_time(rec, store, monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(recorder.time, "time", lambda: clock[0])

    def read_text(image):
        clock[0] += 30
        return "screen words"

    monkeypatch.setattr(ocr, "read_text", read_text)
    moment = rec.step()
    assert store.timeline() == [(moment, 1000.0)]


@pytest.mark.parametrize("title", [
    "Rewind", "Rewind - Google Chrome", "Rewind \u2014 Mozilla Firefox",
    "Rewind and 2 more pages - Microsoft Edge",
])
def test_own_window_is_never_grabbed(rec, fake, title):
    fake.window = {"title": title, "app": "chrome", "files": []}
    assert rec.step() is None
    assert fake.grabs == 0


@pytest.mark.parametrize("tab", [
    {"title": "Rewind", "url": "https://example.com"},
    {"title": "Loading", "url": "http://127.0.0.1:8737/?token=abc"},
    {"title": "Statement", "url": "https://mybank.example"},
])
def test_active_tab_blocks_by_title_or_url(rec, fake, tab):
    fake.window = {"title": "Page", "app": "chrome", "files": []}
    rec.tabs = {"ts": time.time(), "urls": [{**tab, "active": True}]}
    assert rec.step() is None
    assert fake.grabs == 0


def test_own_tab_left_behind_does_not_stop_recording(rec, store):
    rec.tabs = tabs(("Rewind", True))
    assert store.meta(rec.step())["tabs"] == []


def test_unknown_window_is_skipped_with_error(rec, fake):
    fake.window = {"title": "", "app": "", "files": []}
    assert rec.step() is None
    assert fake.grabs == 0 and rec.error == recorder.NO_WINDOW
    fake.window = dict(EDITOR)
    assert rec.step() is not None
    assert rec.error == ""


def test_excluded_files_and_folders_are_not_saved(rec, fake, store, monkeypatch):
    fake.window = {**EDITOR, "files": ["main.py", "passwords.txt"]}
    monkeypatch.setattr(desktop, "open_items", lambda: {"folders": ["docs", "bank"]})
    meta = store.meta(rec.step())
    assert meta["files"] == ["main.py"] and meta["folders"] == ["docs"]


@pytest.mark.parametrize("url, saved", [
    ("https://a.example/p?q=cats&page=2#secret", "https://a.example/p?q=cats&page=2"),
    ("https://u:pw@a.example/?access_token=x&api_key=y&code=z&id=7", "https://a.example/?id=7"),
    ("https://a.example/?v=eyJhbGciOi.x.y&r=abc123abc123abc123abc123abc123ab", "https://a.example/"),
])
def test_clean_url(url, saved):
    assert recorder.clean_url(url) == saved


@pytest.mark.parametrize("url, saved", [
    ("https://a.example/p;jsessionid=abc123?id=7", "https://a.example/p?id=7"),
    ("https://a.example/p;v=2/q", "https://a.example/p;v=2/q"),
    ("https://a.example/?next=%2Fcb%3Ftoken%3Dabc&id=7", "https://a.example/?id=7"),
    ("https://a.example/?u=https%3A%2F%2Fb.example%2F%23access_token%3Dx", "https://a.example/"),
    ("https://a.example/?next=%2Fsearch%3Fq%3Dcats", "https://a.example/?next=%2Fsearch%3Fq%3Dcats"),
    ("https://a.example/?SAMLResponse=x&AWSAccessKeyId=y&ticket=z&pin=1&spin=2",
     "https://a.example/?spin=2"),
])
def test_clean_url_hidden_secrets(url, saved):
    assert recorder.clean_url(url) == saved


@pytest.mark.parametrize("title", [
    "https://a.example/?token=abc", "a.example/?token=abc",
])
def test_address_used_as_title_is_cleaned(rec, store, title):
    rec.tabs = {"ts": time.time(), "urls": [
        {"url": "https://a.example/?token=abc", "title": title, "active": True}]}
    saved = store.meta(rec.step())["tabs"]
    assert saved == [{"url": "https://a.example/", "title": "https://a.example/",
                      "active": True}]


@pytest.mark.parametrize("interval, waited, warned", [
    (4, 4.0, False), ("2", 2.0, False), (0, 0.5, False), (-1, 0.5, False),
    ("soon", 4, True), (None, 4, True),
])
def test_bad_interval_does_not_kill_or_spin_the_thread(rec, monkeypatch, interval, waited, warned):
    waits = []

    class OneRound:
        def is_set(self):
            return bool(waits)

        def wait(self, seconds):
            waits.append(seconds)

    monkeypatch.setattr(rec, "step", lambda: None)
    rec.cfg["interval"] = interval
    rec._stop = OneRound()
    rec.run()
    assert waits == [waited]
    assert ("interval" in rec.error) is warned


def with_patch(width, height, color="white"):
    image = frame(size=(160, 90))
    ImageDraw.Draw(image).rectangle((0, 0, width - 1, height - 1), fill=color)
    return image


def test_changed_without_previous_frame():
    assert capture.changed(None, frame())


def test_changed_identical_frames():
    assert not capture.changed(frame(), frame())


def test_changed_area_threshold():
    # 0.4% of 160x90 is 57.6 pixels.
    assert not capture.changed(frame(size=(160, 90)), with_patch(19, 3))  # 57
    assert capture.changed(frame(size=(160, 90)), with_patch(29, 2))  # 58


def test_changed_ignores_faint_differences():
    assert not capture.changed(frame((0, 0, 0)), frame((24, 24, 24)))
    assert capture.changed(frame((0, 0, 0)), frame((25, 25, 25)))


def decode(data):
    image = Image.open(io.BytesIO(data))
    assert image.format == "JPEG"
    return image


def test_to_jpeg_shrinks_wide_images_keeping_aspect():
    assert decode(capture.to_jpeg(frame(size=(3200, 1800)))).size == (1600, 900)
    assert decode(capture.to_jpeg(frame(size=(400, 200)), width=100)).size == (100, 50)


@pytest.mark.parametrize("size", [(800, 600), (1600, 900)])
def test_to_jpeg_does_not_upscale(size):
    assert decode(capture.to_jpeg(frame(size=size))).size == size
