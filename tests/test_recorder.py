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
        self.grabs = 0

    def grab(self):
        self.grabs += 1
        return self.image


@pytest.fixture
def fake(monkeypatch):
    fake = Fake()
    monkeypatch.setattr(desktop, "idle_seconds", lambda: fake.idle)
    monkeypatch.setattr(desktop, "active_window", lambda: fake.window)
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


@pytest.mark.xfail(strict=True, reason="BUG: excluded background tabs are stored in metadata")
def test_excluded_background_tab_is_not_saved(rec, store):
    rec.tabs = tabs(("Docs", True), ("My Bank - Accounts", False))
    moment = rec.step()
    assert "My Bank - Accounts" not in [t["title"] for t in store.meta(moment)["tabs"]]


@pytest.mark.xfail(strict=True, reason="BUG: a frame whose save failed is never retried")
def test_frame_is_retried_after_ocr_failure(rec, monkeypatch):
    def broken(image):
        raise RuntimeError("ocr failed")

    monkeypatch.setattr(ocr, "read_text", broken)
    with pytest.raises(RuntimeError):
        rec.step()
    monkeypatch.setattr(ocr, "read_text", lambda image: "screen words")
    assert rec.step() is not None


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
