"""Backend selection for screen grabbing. The real screen is never touched."""
import io
import subprocess
import sys
import types

import pytest
from PIL import Image

from rewind import capture

PORTAL = object()


@pytest.fixture(autouse=True)
def no_real_screen(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("unexpected capture")

    fake_portal = types.SimpleNamespace(grab=lambda: PORTAL)
    monkeypatch.setitem(sys.modules, "rewind.portal", fake_portal)
    monkeypatch.setattr(sys.modules["rewind"], "portal", fake_portal, raising=False)
    monkeypatch.setitem(sys.modules, "mss", types.SimpleNamespace(MSS=forbidden))
    monkeypatch.setattr(subprocess, "run", forbidden)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    monkeypatch.delenv("XDG_CURRENT_DESKTOP", raising=False)


def wayland(monkeypatch, desktop="Hyprland", code=0, stdout=b"", stderr=b"", grim=True):
    calls = []

    def run(cmd, **kwargs):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, code, stdout, stderr)

    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-1")
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", desktop)
    monkeypatch.setattr(capture.shutil, "which", lambda name: "/usr/bin/grim" if grim else None)
    monkeypatch.setattr(subprocess, "run", run)
    return calls


@pytest.mark.parametrize("desktop", ["GNOME", "ubuntu:GNOME", "KDE"])
def test_gnome_and_kde_use_the_portal(monkeypatch, desktop):
    calls = wayland(monkeypatch, desktop)
    assert capture.grab() is PORTAL
    assert not calls


def test_no_grim_uses_the_portal(monkeypatch):
    wayland(monkeypatch, grim=False)
    assert capture.grab() is PORTAL


@pytest.mark.parametrize("desktop", ["Hyprland", "niri", "sway"])
def test_wlroots_uses_grim_on_all_outputs(monkeypatch, desktop):
    png = io.BytesIO()
    Image.new("RGBA", (8, 4), "red").save(png, "PNG")
    calls = wayland(monkeypatch, desktop, stdout=png.getvalue())
    image = capture.grab()
    assert (image.mode, image.size) == ("RGB", (8, 4))
    assert calls == [["grim", "-t", "png", "-"]]


@pytest.mark.parametrize("message", [
    b"compositor doesn't support wlr-screencopy-unstable-v1\n",
    b"compositor doesn't support the screen capture protocol\n",
])
def test_unsupported_compositor_falls_back_to_the_portal(monkeypatch, message):
    wayland(monkeypatch, "", code=1, stderr=message)
    assert capture.grab() is PORTAL


def test_other_grim_failures_say_why(monkeypatch):
    wayland(monkeypatch, code=1, stderr=b"failed to create display\n")
    with pytest.raises(RuntimeError, match="failed to create display"):
        capture.grab()


def fake_mss(monkeypatch, monitors, name="MSS"):
    grabbed = []

    class Screen:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def grab(self, monitor):
            grabbed.append(monitor)
            return types.SimpleNamespace(size=(2, 1), bgra=bytes([1, 2, 3, 0] * 2))

    Screen.monitors = [{"all": True}, *monitors]
    monkeypatch.setitem(sys.modules, "mss", types.SimpleNamespace(**{name: Screen}))
    return grabbed


def test_mss_grabs_the_primary_even_when_listed_second(monkeypatch):
    side, main = {"id": "side", "is_primary": False}, {"id": "main", "is_primary": True}
    grabbed = fake_mss(monkeypatch, [side, main])
    image = capture.grab()
    assert grabbed == [main]
    assert image.getpixel((0, 0)) == (3, 2, 1)


def test_old_mss_without_primary_flags(monkeypatch):
    first, second = {"id": 1}, {"id": 2}
    grabbed = fake_mss(monkeypatch, [first, second], name="mss")
    capture.grab()
    assert grabbed == [first]
