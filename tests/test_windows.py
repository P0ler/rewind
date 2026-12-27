"""Windows backend. Win32 calls are faked, so no real window is read or opened."""
import sys
import types

import pytest

if sys.platform != "win32":
    pytest.skip("Windows backend", allow_module_level=True)

from rewind.desktop import windows


@pytest.fixture
def launched(monkeypatch):
    calls = []
    monkeypatch.setattr(windows.os, "startfile", calls.append)
    return calls


def fake_user32(monkeypatch, **functions):
    monkeypatch.setattr(windows, "user32", types.SimpleNamespace(**functions))


def test_signatures_are_declared_on_private_libraries():
    assert windows.user32 is not windows.ctypes.windll.user32
    for name in ("GetForegroundWindow", "GetWindowTextW", "GetWindowThreadProcessId",
                 "IsWindowVisible", "IsIconic", "EnumWindows", "GetLastInputInfo"):
        assert getattr(windows.user32, name).argtypes is not None
    assert windows.kernel32.GetTickCount.restype is windows.wintypes.DWORD


def test_real_calls_accept_the_signatures():
    # Only types are checked; titles and names are never printed or compared.
    assert isinstance(windows.visible_windows(), list)
    assert set(windows.active_window()) == {"title", "app", "files"}
    assert windows.idle_seconds() >= 0


def test_long_titles_are_not_cut(monkeypatch):
    title = "x" * 2000 + " made-up secret"

    def text(hwnd, buf, size):
        buf.value = title[:size - 1]

    fake_user32(monkeypatch, GetWindowTextLengthW=lambda h: len(title),
                GetWindowTextW=text, GetWindowThreadProcessId=lambda h, out: 0)
    assert windows._describe(1)[0] == title


@pytest.mark.parametrize("hwnd", [None, 5])
def test_no_focused_process_is_not_an_app(monkeypatch, hwnd):
    fake_user32(monkeypatch, GetForegroundWindow=lambda: hwnd)
    monkeypatch.setattr(windows, "_describe", lambda h: ("", 0))
    monkeypatch.setattr(windows, "process_info", lambda pid: ("System Idle Process", []))
    assert windows.active_window() == {"title": "", "app": "", "files": []}


@pytest.mark.parametrize("ok, last, now, expected", [
    (1, 1000, 6000, 5.0),
    (1, 0xFFFFFC18, 1000, 2.0),  # tick counter wrapped
    (1, 1016, 1000, 0),          # input newer than the tick count
    (0, 0, 9_000_000, 0),        # call failed
])
def test_idle_seconds(monkeypatch, ok, last, now, expected):
    def last_input(out):
        out._obj.dwTime = last
        return ok

    fake_user32(monkeypatch, GetLastInputInfo=last_input)
    monkeypatch.setattr(windows, "kernel32", types.SimpleNamespace(GetTickCount=lambda: now))
    assert windows.idle_seconds() == expected


@pytest.mark.parametrize("name", ["a.exe", "a.bat", "a.lnk", "a.py", "a.js", "a.html", "a"])
def test_refuses_anything_that_can_run(tmp_path, launched, name):
    (tmp_path / name).write_text("x")
    assert windows.open_path(str(tmp_path / name)) is False
    assert launched == []


def test_opens_documents(tmp_path, launched):
    (tmp_path / "a.txt").write_text("x")
    assert windows.open_path(str(tmp_path / "a.txt")) is True
    assert launched == [str(tmp_path / "a.txt")]


@pytest.mark.parametrize("path", ["", ".", "a.txt", "C:a.txt", "\\a.txt", "//host/share/a.txt",
                                  "\\\\host\\share\\a.txt", "\\\\?\\C:\\a.txt"])
def test_refuses_relative_and_network_paths(tmp_path, monkeypatch, launched, path):
    (tmp_path / "a.txt").write_text("x")
    monkeypatch.chdir(tmp_path)
    assert windows.open_path(path) is False
    assert launched == []


def test_refuses_mapped_drives(tmp_path, monkeypatch, launched):
    (tmp_path / "a.txt").write_text("x")
    monkeypatch.setattr(windows, "kernel32", types.SimpleNamespace(
        GetDriveTypeW=lambda root: windows.DRIVE_REMOTE))
    assert windows.open_path(str(tmp_path / "a.txt")) is False
    assert launched == []


def test_refuses_alternate_data_stream(tmp_path, launched):
    assert windows.open_path(str(tmp_path / "a.exe:notes.txt")) is False
    assert launched == []


@pytest.mark.parametrize("target", ["C:\\made-up\\tool.exe", "\\\\host\\share\\a.txt"])
def test_refuses_link_to_program_or_share(tmp_path, monkeypatch, launched, target):
    (tmp_path / "a.txt").write_text("x")
    # Creating real links needs extra rights on Windows, so fake where it leads.
    monkeypatch.setattr(windows.Path, "resolve", lambda self: windows.Path(target))
    assert windows.open_path(str(tmp_path / "a.txt")) is False
    assert launched == []


def test_launch_failure_is_reported(tmp_path, monkeypatch):
    def fail(path):
        raise OSError("no program for this type")

    monkeypatch.setattr(windows.os, "startfile", fail)
    (tmp_path / "a.txt").write_text("x")
    assert windows.open_path(str(tmp_path / "a.txt")) is False
